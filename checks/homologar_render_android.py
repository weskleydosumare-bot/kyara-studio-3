"""Captura o APK publicado e a interface de ensaio com a coleta diária."""

import argparse
import json
from pathlib import Path
import shutil

from homologar_android import PACKAGE, adb, render_connected, screen, visible, wait_for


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
    adb("shell", "input", "keyevent", "82")
    adb("shell", "am", "start", "-W", "-n", f"{PACKAGE}/.MainActivity")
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
        launch()
        visible("Últimos resultados do Render")
        (args.evidence / "android-303-render-publicado.png").write_bytes(adb("exec-out", "screencap", "-p"))
