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


def recover(snapshot, send, fetch=look.get_one):
    if not snapshot.get("prefs", {}).get("Running") or snapshot.get("previewID"):
        return 0
    yesterday = str(date.fromisoformat(snapshot["day"]) - timedelta(days=1))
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
        if send(Key="archiveLook", Archive=batch, Ack=True) is not None:
            accepted += 1
    return accepted


def monitor(state, send):
    due, previous = 0, None
    while True:
        snapshot = state()
        day = snapshot.get("day")
        if (snapshot.get("prefs", {}).get("Running") and not snapshot.get("previewID")
                and day and (previous != day or time.monotonic() >= due)):
            previous = day
            try:
                accepted = recover(snapshot, send)
                due = time.monotonic() + (21600 if accepted >= 7 else 1800)
            except Exception as exc:
                LOG.warning("Arquivo LOOK indisponível %s", type(exc).__name__)
                due = time.monotonic() + 300
        time.sleep(5)
