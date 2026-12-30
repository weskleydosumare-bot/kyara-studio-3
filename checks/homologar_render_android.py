"""Captura o APK publicado e a interface de ensaio com a coleta diária."""

import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import time
from urllib.request import urlopen

from homologar_android import PACKAGE, RENDER_STATE, adb, render_connected, screen, tap, visible, wait_for


def prepare(fixture, copy):
    """Carrega a resposta observada em uma compilação exclusiva de ensaio."""
    android = Path(__file__).resolve().parents[1] / "android"
    shutil.copytree(android, copy, ignore=shutil.ignore_patterns("build", "private", ".gradle"))
    java = copy / "app/src/main/java/br/com/kyara/studio3"
    render = java / "RenderFeed.java"
    original = render.read_text(encoding="utf-8")
    start = original.index("    static RenderFeed fetch()")
    end = original.index("    static RenderFeed parse(", start)
    response = json.dumps(fixture.read_text(encoding="utf-8"), ensure_ascii=True)
    test_method = f"    static RenderFeed fetch() throws IOException, JSONException {{\n        return parse({response});\n    }}\n\n"
    render.write_text(original[:start] + test_method + original[end:], encoding="utf-8")
    activity = java / "MainActivity.java"
    activity.write_text(activity.read_text(encoding="utf-8").replace(
        '"Últimos resultados do Render"', '"Rio e LOOK · ensaio do Render"', 1), encoding="utf-8")


def launch():
    adb("shell", "input", "keyevent", "224")
    adb("shell", "wm", "dismiss-keyguard")
    print(adb("shell", "am", "start", "-W", "-n", f"{PACKAGE}/.MainActivity").decode(), flush=True)
    visible("KYARA STUDIO 3")
    render_connected()


def capture(fixture, evidence):
    adb("shell", "wm", "density", "370")
    launch()
    draws = json.loads(fixture.read_text(encoding="utf-8"))["live"]
    labels = {draw["label"] for draw in draws}
    prizes = {number for draw in draws for number in draw["prizes"] if number}
    visible("Rio e LOOK · ensaio do Render")
    wait_for(lambda: (labels | prizes) <= {node.get("text") for node in screen()})
    (evidence / "android-rio-look-ensaio.png").write_bytes(adb("exec-out", "screencap", "-p"))


def capture_published(evidence):
    with urlopen(RENDER_STATE, timeout=20) as response:
        state = json.load(response)
    assert state["ready"] and state["service"] == "kiara-online"
    games = {"rio", "look"}
    draws = [row for row in state["live"] if row["game"] in games]
    archived = {row["game"] for row in draws} != games
    if archived:
        latest = {}
        for row in state["history"]:
            if row["game"] in games:
                latest.setdefault(row["game"], row)
        draws = list(latest.values())
    withdrawals = {tuple(draw) for draw in state.get("withdrawals", [])}
    assert {row["game"] for row in draws} == games, "Rio e LOOK ausentes na produção"
    assert all((row["game"], row["draw_at"]) not in withdrawals for row in draws)
    assert all(len(row["prizes"]) == 7 and all(row["prizes"]) for row in draws)

    heading = "Histórico do Render" if archived else "Últimos resultados do Render"
    adb("shell", "svc", "power", "stayon", "true")
    adb("shell", "wm", "density", "350")
    if archived:
        adb("shell", "wm", "size", "1080x2840")
    time.sleep(2)
    try:
        launch()
        if archived:
            tap("Histórico")
        visible(heading)
        expected = Counter(row["label"] for row in draws)
        expected.update(number for row in draws for number in row["prizes"])
        wait_for(lambda: not (expected - Counter(node.get("text") for node in screen())), seconds=40)
    except Exception:
        (evidence / "android-303-diagnostico.png").write_bytes(adb("exec-out", "screencap", "-p"))
        texts = [node.get("text") for node in screen() if node.get("text")]
        print(f"Textos visíveis no APK publicado: {texts}", flush=True)
        raise
    (evidence / "android-303-render-publicado.png").write_bytes(adb("exec-out", "screencap", "-p"))
    report = {"endpoint": RENDER_STATE, "checked_at": state["checked_at"], "tela": heading, "resultados": draws}
    (evidence / "render-producao-apk-303.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    adb("shell", "wm", "size", "1080x2400")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    stage = commands.add_parser("prepare")
    stage.add_argument("fixture", type=Path)
    stage.add_argument("copy", type=Path)
    proof = commands.add_parser("capture")
    proof.add_argument("fixture", type=Path)
    proof.add_argument("evidence", type=Path)
    published = commands.add_parser("published")
    published.add_argument("evidence", type=Path)
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.fixture, args.copy)
    elif args.action == "capture":
        capture(args.fixture, args.evidence)
    else:
        capture_published(args.evidence)
