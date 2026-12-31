"""Verifica a atualização do Render e gera a amostra usada no emulador."""

from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from xml.etree.ElementTree import Element

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "motor"))

import homologar_android as android
from look import group
from render_daily import BRASILIA, DailyResults, confirm_day, merge_state


DAY = date(2026, 12, 29)
# Rodadas de 29/12/2026, 14:20, conferidas no Bicho Certo e no Bicho Loterias.
RIO = ["2671", "1924", "0078", "0536", "6134", "1343", "139"]
LOOK = ["8993", "5010", "0048", "8107", "4919", "7077", "054"]


def page(game, publisher, numbers, day=DAY):
    if publisher == "Certo":
        tag = 'id="div_display_1420"'
        title = ("Resultado PT-RJ" if game == "rio" else "Resultado LOOK-GO") + " 14:20"
        table = [f"<tr><td>{i}º</td><td>-</td><td>{n}</td><td>{group(n):02d}</td><td>Bicho</td></tr>"
                 for i, n in enumerate(numbers, 1)]
    else:
        tag = 'class="caixa-tabela"'
        title = ("Deu no Poste RJ" if game == "rio" else "Jogo do Bicho Look") + " 14 Horas"
        table = [f"<tr><td>{i}º</td><td>{n}</td><td>{group(n):02d}</td><td>Soma</td></tr>"
                 for i, n in enumerate(numbers, 1)]
    return f'<div {tag}><h3>{title} {day:%d/%m/%Y}</h3><table>{"".join(table)}</table></div>'.encode()


def observed():
    pages = {game: {source: page(game, source, numbers) for source in ("Certo", "Loterias")}
             for game, numbers in (("rio", RIO), ("look", LOOK))}
    return confirm_day(DAY, pages)


def state():
    federal = {"game": "federal", "label": "Federal · concurso 6128", "date": "23/12/2026",
               "draw_at": "2026-12-23T00:00:00-03:00", "prizes": ["33701", "79844", "07417", "80704", "69054"]}
    agenda = {"game": "look", "label": "Look 07:20 · referência", "date": "30/12/2026 07:20",
              "draw_at": "2026-12-30T07:20:00-03:00"}
    return {"schema": 1, "service": "kiara-online", "ready": True, "feed_mode": "public_readonly",
            "checked_at": "2026-12-29T23:54:30-03:00", "live": [federal], "history": [federal],
            "agenda": [agenda], "withdrawals": []}


class AndroidScreenTest(unittest.TestCase):
    def visible(self, source, *texts):
        nodes = [Element("node", text=text) for text in texts]
        with patch.object(android, "screen", return_value=nodes):
            return android.render_prize_visible(android.render_cards(source))

    def test_matches_date_and_position_in_one_card(self):
        draw = {"game": "rio", "label": "Rio 21:20", "draw_at": "2026-12-30T00:20:00Z",
                "prizes": ["", "0078"]}
        source = {**state(), "live": [draw]}
        header = ("Rio 21:20", "29/12/2026 21:20")
        prizes = ("1º", "–––", "2º", "0078")
        self.assertTrue(self.visible(source, *header, *prizes))
        self.assertFalse(self.visible(source, "Rio 21:20", "28/12/2026 21:20", *prizes))
        self.assertFalse(self.visible(source, *header, "1º", "0078"))
        self.assertFalse(self.visible(source, *header, "Look 21:20", header[1], *prizes))
        draw["date"] = ""
        self.assertTrue(self.visible(source, "Rio 21:20", "", *prizes))

    def test_first_visible_history_after_withdrawal(self):
        rio = next(row for row in observed() if row["game"] == "rio")
        original = state()
        original["history"].append({**rio, "publication": {"action": "withdraw"}})
        source = merge_state(original, [rio], DAY)
        self.assertEqual(source["live"], [])
        self.assertEqual(source["history"][0]["game"], "rio")
        federal = original["history"][0]
        self.assertTrue(self.visible(source, federal["label"], federal["date"], "1º", "33701"))
        self.assertFalse(self.visible(source, rio["label"], rio["date"], "1º", RIO[0]))
        source["live"] = [rio]
        self.assertTrue(self.visible(source, federal["label"], federal["date"], "1º", "33701"))

    def test_withdrawal_by_brasilia_hour_preserves_other_games(self):
        rio = {"game": "rio", "label": "Rio 21:20", "draw_at": "2026-12-29T21:20:00-03:00",
               "prizes": ["0123"]}
        look = {**rio, "game": "look", "label": "Look 21:20"}
        source = {**state(), "live": [rio, look], "withdrawals": [["rio", "2026-12-30T00:30:00Z"]]}
        self.assertFalse(self.visible(source, "Rio 21:20", "29/12/2026 21:20", "1º", "0123"))
        self.assertTrue(self.visible(source, "Look 21:20", "29/12/2026 21:20", "1º", "0123"))


class RenderDailyTest(unittest.TestCase):
    def test_daily_feed_keeps_archive_and_agenda(self):
        original = state()
        snapshot = merge_state(original, observed(), DAY)
        self.assertEqual({row["game"]: row["prizes"] for row in snapshot["live"]}, {"rio": RIO, "look": LOOK})
        self.assertEqual(snapshot["history"][-1], original["history"][0])
        self.assertEqual(snapshot["agenda"], original["agenda"])
        self.assertEqual(snapshot, merge_state(snapshot, observed(), DAY))

    def test_confirms_positions_without_waiting_for_the_full_draw(self):
        disputed = [RIO[0], "9999", RIO[2]]
        pages = {"rio": {"Certo": page("rio", "Certo", RIO), "Loterias": page("rio", "Loterias", disputed)}}
        self.assertEqual(confirm_day(DAY, pages)[0]["prizes"], ["2671", "", "0078", "", "", "", ""])

    def test_rejects_other_dates(self):
        pages = {"look": {"Certo": page("look", "Certo", LOOK),
                          "Loterias": page("look", "Loterias", LOOK, DAY - timedelta(days=1))}}
        self.assertEqual(confirm_day(DAY, pages), [])

    def test_keeps_published_prizes_and_respects_a_withdrawal(self):
        rows = observed()
        rio_row = next(row for row in rows if row["game"] == "rio")
        prior = {**rio_row, "prizes": ["1234", "", "", "", "", "", ""]}
        original = state()
        original["live"].append(prior)
        original["withdrawals"] = [["look", "2026-12-29T17:20:00Z"]]
        patched = merge_state(original, rows, DAY)
        self.assertEqual(len(patched["live"]), 1)
        self.assertEqual(patched["live"][0]["prizes"], ["1234", *RIO[1:]])
        self.assertEqual(patched["withdrawals"], original["withdrawals"])

    def test_history_withdrawal_overrides_stale_live_and_daily_results(self):
        rows = observed()
        rio = next(row for row in rows if row["game"] == "rio")
        original = state()
        withdrawn = {**rio, "publication": {"action": "withdraw"}}
        original["history"].append(withdrawn)
        original["live"].append(rio)
        snapshot = merge_state(original, rows, DAY)
        self.assertEqual([row["game"] for row in snapshot["live"]], ["look"])
        self.assertEqual([row for row in snapshot["history"] if row["game"] == "rio"], [withdrawn])
        self.assertEqual(merge_state(snapshot, rows, DAY), snapshot)

    def test_withdrawal_blocks_existing_coruja_even_if_minutes_differ(self):
        rio = next(row for row in observed() if row["game"] == "rio")
        coruja = {**rio, "draw_at": "2026-12-29T21:20:00-03:00"}
        original = state()
        original["history"].append(coruja)
        original["live"].append(coruja)
        original["withdrawals"] = [["rio", "2026-12-30T00:30:00Z"]]
        snapshot = merge_state(original, [coruja, rio], DAY)
        self.assertEqual(snapshot["live"], [rio])
        self.assertNotIn(coruja, snapshot["history"])

    def test_keeps_consensus_through_an_outage_and_rolls_over_in_brasilia(self):
        instant = datetime(2026, 12, 30, 1, 25, tzinfo=timezone.utc)
        polls = iter([observed(), [], []])
        daily = DailyResults(clock=lambda: instant, collect=lambda _: next(polls))
        daily.refresh()
        daily.refresh()
        self.assertEqual(len(daily.enrich(state())["live"]), 2)
        instant += timedelta(hours=3)
        daily.refresh()
        snapshot = daily.enrich(state())
        self.assertEqual(snapshot["live"], [])
        self.assertEqual(len(snapshot["history"]), 3)

    def test_discards_a_poll_crossing_midnight(self):
        late = datetime.combine(DAY, datetime.min.time(), BRASILIA) + timedelta(hours=23, minutes=59)
        instants = iter([late, late + timedelta(minutes=2), late + timedelta(minutes=2)])
        daily = DailyResults(clock=lambda: next(instants), collect=lambda _: observed())
        daily.refresh()
        self.assertEqual(len(daily.enrich(state())["history"]), 1)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--android-fixture":
        path = Path(sys.argv[2])
        path.write_text(json.dumps(merge_state(state(), observed(), DAY), ensure_ascii=False), encoding="utf-8")
    else:
        unittest.main()
