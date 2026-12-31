"""A recuperação consulta uma URL datada e não interrompe a live."""
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "motor"))
import archive_look


def run():
    numbers = dict(enumerate(("1234", "2345", "3456", "4567", "5678", "7280", "893"), 1))
    urls, actions = [], []

    def fetch(source, url):
        urls.append((source, url))
        return b"<html></html>"

    def send(**action):
        actions.append(action)
        return True

    snapshot = {"day": "2026-12-31", "prefs": {"Running": True}, "previewID": ""}
    with patch.object(archive_look.look, "parse_page", return_value={"LOOK 23": numbers}) as parse:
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


if __name__ == "__main__":
    run()
