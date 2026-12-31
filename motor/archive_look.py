"""Recupera tabelas LOOK do dia anterior sem republicá-las na transmissão."""
import logging
import time
from datetime import date, timedelta

import look

LOG = logging.getLogger("kyara")
ORIGIN = "LOOK · Loterias · arquivo"
SOURCE = "Portal · Loterias"


def collect(day, fetch=look.get_one):
    stamp = date.fromisoformat(day).strftime("%d-%m-%y/")
    body = fetch("Loterias", look.SOURCES["Loterias"] + stamp)
    return look.parse_page("Loterias", body, day) if body else {}


def available_day(snapshot):
    if snapshot.get("prefs", {}).get("Running") and not snapshot.get("previewID"):
        return snapshot.get("day")


def recover(snapshot, send, fetch=look.get_one, *, still_current=None):
    day = available_day(snapshot)
    if not day:
        return 0
    yesterday = str(date.fromisoformat(day) - timedelta(days=1))
    rounds = collect(yesterday, fetch)
    accepted = 0
    for name, prizes in sorted(rounds.items()):
        if (len(prizes) != 7 or set(prizes) != set(range(1, 8))
                or not name.startswith("LOOK ")):
            continue
        hour = name[5:]
        slot = {"Day": yesterday, "Name": name, "Time": hour + ":20",
                "Source": SOURCE, "Video": ""}
        batch = [{**slot, "Prize": i, "Number": prizes[i],
                  "Group": look.group(prizes[i]), "Origin": ORIGIN}
                 for i in range(1, 8)]
        # A consulta ao portal e os envios anteriores podem atravessar a meia-noite.
        if still_current is not None and not still_current():
            return None
        if send(Key="archiveLook", Archive=batch, Ack=True) is not None:
            accepted += 1
    return accepted


def monitor(state, send, active):
    def still_current():
        return not active.is_set() and available_day(state()) == day

    due, previous = 0, None
    while True:
        snapshot = state()
        day = available_day(snapshot)
        if day and not active.is_set() and (previous != day or time.monotonic() >= due):
            previous = day
            try:
                accepted = recover(snapshot, send, still_current=still_current)
                if accepted is None:
                    # Retome assim que a captura terminar.
                    due = 0
                else:
                    due = time.monotonic() + (21600 if accepted >= 7 else 1800)
            except Exception as exc:
                LOG.warning("Arquivo LOOK indisponível %s", type(exc).__name__)
                due = time.monotonic() + 300
        time.sleep(5)
