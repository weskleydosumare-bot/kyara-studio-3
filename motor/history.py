"""Primeiros prêmios anteriores, separados da publicação do dia."""
import json
import logging
import os
import re
import time
from datetime import date, timedelta
from pathlib import Path

from lxml import html
import look
import rio

CACHE = Path(__file__).resolve().with_name("historico-primeiros.json")
SOURCES = {"Rio": rio, "LOOK": look}
LOG = logging.getLogger("kyara")


def read_first(body, key, day):
    """Usa o cabeçalho da própria tabela, e só o 1º da série de sete."""
    root = html.fromstring(body.decode("utf-8", "replace"))
    result = {}
    stamp = date.fromisoformat(day).strftime("%d/%m/%Y")
    for table in root.xpath("//table"):
        card = table.getparent()
        headings = card.xpath("./h2|./h3|./h4|.//h3|.//h2")
        if len(headings) != 1:
            continue
        title = look.text(headings[0])
        if stamp not in title or re.search(r'1[º°o]?\s*ao\s*10', title, re.I):
            continue
        if key == "Rio":
            m = re.search(r'PT-RIO,\s*RJ,\s*(\d{1,2}):\d\d', title, re.I)
            name = rio.HOURS.get(int(m[1])) if m else None
        else:
            m = re.search(r'LOOK\s*-\s*GOIÁS,\s*(\d{1,2})h', title, re.I)
            name = f"LOOK {int(m[1]):02}" if m and int(m[1]) < 24 else None
        if not name:
            continue
        rows = look.read_seven(card, table, 'Fácil')
        if 1 in rows:
            result[name] = rows[1]
    return result


def fetch_day(key, day):
    module = SOURCES[key]
    url = module.SOURCES["Fácil"].replace("de-hoje", "do-dia-" + day)
    try:
        body = look.get_one("Fácil", url)
        rows = read_first(body, key, day) if body else {}
        if rows:
            return rows
    except Exception as exc:
        LOG.warning("Histórico %s %s", key, type(exc).__name__)
    suffix = date.fromisoformat(day).strftime("%d-%m-%y/")
    body = look.get_one("Loterias", module.SOURCES["Loterias"] + suffix)
    return {n: row[1] for n, row in module.parse_page("Loterias", body, day).items()
            if 1 in row} if body else {}


def load_cache(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {k: v for k, v in data.items() if isinstance(v, dict)}
    except (OSError, ValueError, AttributeError):
        return {}


def publish(cache, report):
    rows = [{"Day": k[:10], "Name": name, "Number": number}
            for k, entries in cache.items() for name, number in entries.items()
            if isinstance(number, str) and re.fullmatch("[0-9]{4}", number)]
    report("history", f"{len(rows)} primeiros prêmios anteriores", History=rows)


def refresh(state, report, path=CACHE):
    day = state()["day"]
    days = [str(date.fromisoformat(day) - timedelta(days=i)) for i in range(1, 31)]
    cache = load_cache(path)
    keys = [(d, key) for d in days for key in SOURCES]
    cache = {d + "/" + key: cache[d + "/" + key] for d, key in keys if cache.get(d + "/" + key)}
    publish(cache, report)
    failures = 0
    for d, key in keys:
        if state()["day"] != day or not state()["prefs"]["Running"]:
            break
        id_day = d + "/" + key
        if id_day in cache:
            continue
        try:
            items = fetch_day(key, d)
            if items:
                cache[id_day] = items
                temp = path.with_suffix(".tmp")
                temp.write_text(json.dumps(cache), encoding="utf-8")
                os.replace(temp, path)
                failures = 0
                if len(cache) < 5 or len(cache) % 6 == 0:
                    publish(cache, report)
            else:
                failures += 1
        except Exception as exc:
            failures += 1
            LOG.warning("Arquivo de resultados %s", type(exc).__name__)
        if failures >= 4:
            break
        time.sleep(1.5)
    publish(cache, report)
    return len(cache)


def monitor(state, report):
    due = 0
    previous = None
    while True:
        current = state()
        if current["prefs"]["Running"] and (time.monotonic() >= due or previous != current["day"]):
            previous = current["day"]
            try:
                loaded = refresh(state, report)
                due = time.monotonic() + (21600 if loaded >= 60 else 1800)
            except Exception as exc:
                LOG.warning("Histórico indisponível %s", type(exc).__name__)
                due = time.monotonic() + 300
        time.sleep(4)
