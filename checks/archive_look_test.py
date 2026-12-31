"""A recuperação consulta uma URL datada e não interrompe a live."""
import sys
from pathlib import Path
from threading import Event
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "motor"))
import archive_look

NUMBERS = dict(enumerate(("1234", "2345", "3456", "4567", "5678", "7280", "893"), 1))


def run():
    urls, actions = [], []

    def fetch(source, url):
        urls.append((source, url))
        return b"<html></html>"

    def send(**action):
        actions.append(action)
        return True

    snapshot = {"day": "2026-12-31", "prefs": {"Running": True}, "previewID": ""}
    with patch.object(archive_look.look, "parse_page", return_value={"LOOK 23": NUMBERS}) as parse:
        assert archive_look.recover(snapshot, send, fetch) == 1
        parse.assert_called_once_with("Loterias", b"<html></html>", "2026-12-30")
    assert urls == [("Loterias", archive_look.look.SOURCES["Loterias"] + "30-12-26/")]
    batch = actions[0]["Archive"]
    assert [row["Prize"] for row in batch] == list(range(1, 8))
    assert all(row["Day"] == "2026-12-30" and row["Origin"] == archive_look.ORIGIN for row in batch)
    assert actions[0]["Ack"] is True
    snapshot["previewID"] = "live-em-captura"
    assert archive_look.recover(snapshot, send, fetch) == 0 and len(urls) == 1
    snapshot["previewID"] = ""
    with patch.object(archive_look.look, "parse_page", return_value={"LOOK 23": {1: "1234"}}):
        assert archive_look.recover(snapshot, send, fetch) == 0 and len(actions) == 1
    print("Arquivo LOOK · URL datada, sete posições e live preservada OK")


def test_live_and_midnight():
    class Done(Exception):
        pass

    # O sinal de captura do leitor também vale para respostas sem previewID.
    current = {"day": "2026-12-31", "prefs": {"Running": True}}
    active = Event()
    active.set()
    days, sent = [], []

    def collect(day, fetch):
        days.append(day)
        if len(days) == 1:
            active.set()  # A live começou enquanto o portal respondia.
        elif len(days) == 2:
            current["day"] = "2027-01-01"
        return {"LOOK 23": NUMBERS}

    def send(**action):
        sent.append(action["Archive"][0]["Day"])
        return True

    ticks = 0

    def pause(seconds):
        nonlocal ticks
        ticks += 1
        if ticks == 1:
            assert not days, "Consulta iniciada durante a captura"
        active.clear()
        if ticks == 5:
            raise Done

    with patch.object(archive_look, "collect", collect), patch.object(archive_look.time, "sleep", pause):
        try:
            archive_look.monitor(lambda: current, send, active)
        except Done:
            pass
    assert days == ["2026-12-30", "2026-12-30", "2026-12-31"], days
    assert sent == ["2026-12-31"], sent
    print("Arquivo LOOK · retomada após a captura e descarte da consulta na virada de ano OK")


if __name__ == "__main__":
    run()
    test_live_and_midnight()
