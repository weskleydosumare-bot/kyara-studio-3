"""Resultados públicos para o /v1/state do Render, coletados no servidor."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
import logging
from threading import Event, Lock, Thread
from zoneinfo import ZoneInfo

from lxml.etree import ParserError

import look
import rio


BRASILIA = ZoneInfo("America/Sao_Paulo")
PORTALS = {"rio": rio, "look": look}
SOURCES = {"Certo": "Bicho Certo", "Loterias": "Bicho Loterias", "Fácil": "Resultado Fácil"}
DISPLAY = {"rio": "Rio", "look": "Look"}


def brasilia_now():
    return datetime.now(BRASILIA)


def collect_day(day):
    with ThreadPoolExecutor(max_workers=len(PORTALS)) as workers:
        requests = {game: workers.submit(portal.fetch) for game, portal in PORTALS.items()}
        pages = {game: result.result() for game, result in requests.items()}
    return confirm_day(day, pages)


def confirm_day(day, pages):
    """Confirma cada posição com duas fontes independentes da mesma data."""
    votes = defaultdict(lambda: defaultdict(lambda: defaultdict(set)))
    for game, sources in pages.items():
        portal = PORTALS[game]
        for source, body in sources.items():
            try:
                if game == "rio":
                    rounds = portal.parse_page(source, body, day.isoformat(), by_hour=True)
                else:
                    parsed = portal.parse_page(source, body, day.isoformat())
                    rounds = {int(name.split()[1]): positions for name, positions in parsed.items()}
            except (ParserError, ValueError, TypeError):
                continue
            for hour, positions in rounds.items():
                for position, number in positions.items():
                    votes[game, hour][position][number].add(SOURCES[source])
    return confirmed_rows(day, votes)


def confirmed_rows(day, votes):
    results = []
    for (game, hour), positions in votes.items():
        prizes = [""] * 7
        sources = set()
        for position, candidates in positions.items():
            number, publishers = max(candidates.items(), key=lambda candidate: len(candidate[1]))
            if len(publishers) >= 2:
                prizes[position - 1] = number
                sources.update(publishers)
        if any(prizes):
            at = datetime.combine(day, time(hour, 20), BRASILIA)
            results.append({
                "game": game,
                "label": f"{DISPLAY[game]} {at:%H:%M}",
                "date": at.strftime("%d/%m/%Y %H:%M"),
                "draw_at": at.isoformat(),
                "prizes": prizes,
                "sources": sorted(sources),
                "status": "Conferido em duas fontes públicas",
            })
    return results


def draw_key(game, timestamp):
    if not isinstance(timestamp, str):
        return None
    if timestamp.endswith("Z"):
        timestamp = timestamp[:-1] + "+00:00"
    try:
        at = datetime.fromisoformat(timestamp)
    except ValueError:
        return None
    if at.tzinfo is None:
        return None
    at = at.astimezone(BRASILIA)
    # A edição Rio pode registrar a Coruja às 21:20 ou 21:30. É a mesma rodada.
    slot = at.hour if game in PORTALS else at.time()
    return game, at.date(), slot


def row_key(row):
    return draw_key(row.get("game"), row.get("draw_at"))


def withheld(row):
    status = (row.get("status") or "").lower()
    verification = row.get("verification") or {}
    publication = row.get("publication") or {}
    return (row.get("withdrawn") or row.get("canceled") or row.get("canceled_at")
            or row.get("position_state") == "conflict" or verification.get("status") == "conflito"
            or publication.get("action") in ("withdraw", "retirado")
            or any(marker in status for marker in ("conflito", "cancelad", "retirad")))


def fill_missing(row, observed):
    existing = row.get("prizes") or []
    prizes = [previous if look.NUMBER.fullmatch(str(previous)) else current
              for previous, current in zip(existing, observed["prizes"])]
    prizes.extend(observed["prizes"][len(existing):])
    return {**row, "prizes": prizes, "sources": sorted(set(row.get("sources", ())) | set(observed["sources"]))}


def merge_state(state, daily, today):
    """Compõe o contrato atual do APK e preserva as retiradas e o histórico do serviço."""
    if not state.get("ready"):
        return state
    blocked = {draw_key(game, timestamp) for game, timestamp in state.get("withdrawals") or []}
    history = {}
    for row in state["history"] + state["live"]:
        key = row_key(row)
        if key is None:
            continue
        # Preserve o registro de retirada mesmo se houver uma cópia antiga em outra lista.
        if withheld(row):
            blocked.add(key)
        elif key in blocked:
            continue
        history[key] = row
    live = {key: row for row in state["live"]
            if (key := row_key(row)) is not None and key[1] == today and key not in blocked}
    for row in daily:
        key = row_key(row)
        if key is None or key in blocked:
            continue
        previous = history.get(key)
        combined = fill_missing(previous, row) if previous else row
        history[key] = combined
        if key[1] == today:
            live[key] = combined
    return {**state,
            "live": sorted(live.values(), key=lambda row: row["draw_at"], reverse=True),
            "history": sorted(history.values(), key=lambda row: row["draw_at"], reverse=True)[:60]}


class DailyResults:
    """Mantém o último resultado validado durante falhas transitórias das fontes."""

    def __init__(self, *, interval=60, clock=brasilia_now, collect=collect_day):
        self.interval = interval
        self.clock = clock
        self.collect = collect
        self.lock = Lock()
        self.stopping = Event()
        self.results = {}
        self.worker = None

    def refresh(self):
        day = self.clock().astimezone(BRASILIA).date()
        rows = self.collect(day)
        if self.clock().astimezone(BRASILIA).date() != day:
            return
        yesterday = day - timedelta(days=1)
        with self.lock:
            for row in rows:
                key = row_key(row)
                previous = self.results.get(key)
                self.results[key] = fill_missing(previous, row) if previous else row
            self.results = {key: row for key, row in self.results.items() if key[1] >= yesterday}

    def enrich(self, state):
        with self.lock:
            rows = tuple(self.results.values())
        return merge_state(state, rows, self.clock().astimezone(BRASILIA).date())

    def start(self):
        with self.lock:
            if self.worker is None:
                self.worker = Thread(target=self._run, name="render-rio-look", daemon=True)
                self.worker.start()

    def stop(self):
        self.stopping.set()
        if self.worker is not None:
            self.worker.join()

    def _run(self):
        while not self.stopping.is_set():
            try:
                self.refresh()
            except Exception:
                logging.getLogger(__name__).exception("A coleta de Rio e LOOK falhou")
            self.stopping.wait(self.interval)
