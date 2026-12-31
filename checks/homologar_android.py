"""Confere a consulta ao Render, o pareamento e a volta automática ao OBS."""

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import time
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo


PACKAGE = "br.com.kyara.studio3"
BRASILIA = ZoneInfo("America/Sao_Paulo")
RENDER_STATE = "https://kiara-android-online.onrender.com/v1/state"


def adb(*args):
    return subprocess.check_output(["adb", *args], timeout=22)


def wait_for(check, seconds=25):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.25)
    raise AssertionError("A Kyara não exibiu o estado esperado dentro da espera do teste.")


def screen():
    path = "/data/local/tmp/kyara-screen.xml"
    if b"dumped to:" not in adb("shell", "uiautomator", "dump", path):
        return []
    return ET.fromstring(adb("exec-out", "cat", path)).iter("node")


def find_node(label, field="text"):
    return next((node for node in screen() if node.get(field) == label), None)


def tap(label, field="text"):
    def locate():
        node = find_node(label, field)
        return node.attrib if node is not None else None

    try:
        bounds = wait_for(locate)["bounds"]
    except AssertionError as error:
        present = [node.get("resource-id") for node in screen() if node.get("resource-id")]
        raise AssertionError(f"Controle {label!r} ausente. IDs visíveis: {present}") from error
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", bounds))
    adb("shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))


def visible(text):
    assert wait_for(lambda: find_node(text) is not None), text


def open_app(evidence, label):
    """Abre o aplicativo no emulador acordado e registra falhas de inicialização."""
    for attempt in range(2):
        adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
        adb("shell", "wm", "dismiss-keyguard")
        reply = adb("shell", "am", "start", "-W", "-n", f"{PACKAGE}/.MainActivity")
        try:
            wait_for(lambda: find_node("KYARA STUDIO 3") is not None)
            return
        except AssertionError as error:
            if attempt == 0:
                continue
            (evidence / f"android-{label}-falha.png").write_bytes(adb("exec-out", "screencap", "-p"))
            crash = adb("logcat", "-b", "crash", "-d", "-t", "60")
            (evidence / f"android-{label}-inicio.log").write_bytes(reply + b"\n" + crash)
            raise AssertionError(f"A tela inicial da Kyara não apareceu no ensaio {label}.") from error


def render_connected():
    wait_for(lambda: any(node.get("text", "").startswith("Render  ·  Consulta") for node in screen()),
             seconds=42)


def render_time(stamp):
    if not isinstance(stamp, str):
        return None
    try:
        at = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    return at.astimezone(BRASILIA) if at.tzinfo else None


def render_cards(source):
    """Selecione os cartões de showRender antes de consultar a tela do aparelho."""
    # O ensaio roda fora do ambiente do coletor, sem lxml.
    def identity(game, at):
        if at is None:
            raise ValueError("Retirada do Render sem horário válido.")
        return (game, at.date(), at.hour) if game in ("rio", "look") else (game, at)

    blocked = {identity(game, render_time(stamp)) for game, stamp in source.get("withdrawals") or []}
    live, history = [], []
    for rows, cards in ((source["live"], live), (source["history"], history)):
        for row in rows:
            if not isinstance(row, dict):
                continue
            game = row.get("game")
            at = render_time(row.get("draw_at"))
            if not at or game not in ("rio", "look", "federal"):
                continue
            key = identity(game, at)
            status = (row.get("status") or "").lower()
            if (row.get("withdrawn") or row.get("canceled") or row.get("canceled_at")
                    or row.get("position_state") == "conflict"
                    or (row.get("verification") or {}).get("status") == "conflito"
                    or (row.get("publication") or {}).get("action") in ("withdraw", "retirado")
                    or any(tag in status for tag in ("conflito", "cancelad", "retirad"))):
                blocked.add(key)
                continue
            label = (row.get("label") or "").strip()
            numbers = row.get("prizes")
            if not label or not isinstance(numbers, list) or len(numbers) > (5 if game == "federal" else 7):
                continue
            prizes = [str(n) if re.fullmatch(r"[0-9]{3,5}", str(n)) else "" for n in numbers]
            if any(prizes):
                date = row.get("date", at.strftime("%d/%m/%Y %H:%M"))
                cards.append((key, [label, date] if date else [label], prizes))

    # Uma retirada no histórico também pode invalidar uma cópia em live.
    def allowed(cards):
        return [(header, prizes) for key, header, prizes in cards if key not in blocked]

    return allowed(live) or allowed(history)[:1]


def render_prize_visible(cards):
    texts = [node.get("text") for node in screen() if node.get("text")]
    for header, prizes in cards:
        for offset in range(len(texts)):
            index = offset + len(header)
            if texts[offset:index] != header:
                continue
            for position, number in enumerate(prizes, 1):
                if index + 1 >= len(texts) or texts[index] != f"{position}º":
                    break
                if number and texts[index + 1] == number:
                    return True
                index += 2
    return False


def smoke(info, evidence):
    def call(path, body=None, worker=False):
        headers = {"Content-Type": "application/json", "Origin": info["url"]}
        if worker:
            headers["X-Kyara"] = info["token"]
        data = None if body is None else json.dumps(body).encode()
        with urlopen(Request(info["url"] + path, headers=headers, data=data), timeout=5) as response:
            return json.load(response)

    assert not call("/api/mobile")["enabled"]
    open_app(evidence, "pareamento")
    render_connected()
    visible("Últimos resultados do Render")
    with urlopen(Request(RENDER_STATE, headers={"Accept": "application/json"}), timeout=22) as response:
        source = json.load(response)
    assert source["ready"] and source["service"] == "kiara-online"
    cards = render_cards(source)
    if cards:
        wait_for(lambda: render_prize_visible(cards))
    else:
        visible("Nenhum resultado disponível no Render.")
    (evidence / "android-render-sem-pc.png").write_bytes(adb("exec-out", "screencap", "-p"))
    tap("Agenda")
    visible("Agenda do Render")
    tap("Histórico")
    visible("Histórico do Render")

    enabled = call("/api/mobile", {"Op": "enable"})
    assert enabled["enabled"] and enabled["addresses"], "A central precisa de IPv4 privado."
    address = enabled["addresses"][0]
    result = call("/api/mobile", {"Op": "pair", "Address": address})
    code = result["code"]
    # O Android Emulator expõe o loopback do PC como 10.0.2.2. A identidade TLS é a mesma.
    code = code.replace(f"|{address}|", "|10.0.2.2|", 1)
    tap("Central")
    tap("Conectar ao PC")
    tap("android.widget.EditText", "class")
    # Injetar todos os eventos de uma vez perde teclas durante a abertura do teclado.
    time.sleep(1)
    for offset in range(0, len(code), 12):
        adb("shell", "input", "text", shlex.quote(code[offset:offset + 12]))
        time.sleep(0.15)

    def entered_code():
        entered = find_node("android.widget.EditText", "class")
        return entered.get("text", "") if entered is not None else ""

    try:
        wait_for(lambda: entered_code() == code, seconds=9)
    except AssertionError as error:
        entered = entered_code()
        raise AssertionError(f"O emulador digitou {len(entered)} dos {len(code)} caracteres do pareamento.") from error
    if find_node("android:id/button1", "resource-id") is None:
        adb("shell", "input", "keyevent", "BACK")
    tap("android:id/button1", "resource-id")
    try:
        wait_for(lambda: any(node.get("text", "").startswith(("Conectado ao PC", "Conectado à Kyara"))
                             for node in screen()))
    except AssertionError as error:
        pair_status = call("/api/mobile")
        labels = [node.get("text") for node in screen() if node.get("class") == "android.widget.TextView"]
        raise AssertionError(f"Pareamentos na central: {len(pair_status['devices'])}. "
                             f"Textos na tela: {labels}") from error
    device = call("/api/mobile")["devices"][0]
    assert not call("/api/mobile")["code"], "O código deve ser consumido no pareamento."

    now = dt.datetime.now(BRASILIA)
    if now.hour == 23 and now.minute == 59:
        time.sleep(61 - now.second)
        now = dt.datetime.now(BRASILIA)
    future = min(now + dt.timedelta(minutes=40), now.replace(hour=23, minute=59))
    date, slot = now.date().isoformat(), future.strftime("%H:%M")
    assert now.strftime("%H:%M") < slot
    rio = {"Name": "PT", "Day": date, "Time": slot, "Source": "Homologação Android"}
    look = {**rio, "Name": "LOOK 14"}
    capture = {"CaptureID": info["capture"], "PreviewID": "1234567890abcdef" * 2}
    call("/api/worker", {**capture, "Key": "youtube", "Value": "Ao vivo",
                         "Reader": info["channel"]}, worker=True)
    capture["Channel"] = info["channel"]
    call("/api/worker", {**capture, "LiveRounds": [rio, look]}, worker=True)
    call("/api/worker", {"Key": "obs", "Value": "Conectado · OBS de ensaio"}, worker=True)
    for round_, number in [(rio, "0784"), (look, "6307")]:
        prize = {**round_, "Prize": 1, "Number": number, "Origin": "OCR"}
        state = call("/api/worker", {**capture, "Result": prize}, worker=True)
        assert sum(r["Number"] == number and r["Origin"] == "OCR" for r in state["results"]) == 1
        visible(number)
    (evidence / "android-resultados.png").write_bytes(adb("exec-out", "screencap", "-p"))

    adb("shell", "am", "force-stop", PACKAGE)
    open_app(evidence, "retomada")
    visible("0784")
    tap("Histórico")
    tap("Consultar últimos 30 dias")
    wait_for(lambda: any("0784" in node.get("text", "") for node in screen()))
    assert not call("/api/mobile", {"Op": "disable"})["enabled"]
    visible("Histórico do Render")
    render_connected()
    tap("Central")
    visible("Sem conexão com o PC. Tentando novamente…")
    assert find_node("Pausar exibição") is None

    assert call("/api/mobile", {"Op": "enable"})["enabled"]
    visible("Kyara Studio 3 conectada")
    tap("Pausar exibição")
    tap("android:id/button1", "resource-id")
    wait_for(lambda: call("/api/state")["Visual"]["Paused"])
    visible("Retomar exibição")
    tap("Retomar exibição")
    tap("android:id/button1", "resource-id")
    wait_for(lambda: not call("/api/state")["Visual"]["Paused"])
    visible("Pausar exibição")
    (evidence / "android-controle-obs.png").write_bytes(adb("exec-out", "screencap", "-p"))

    call("/api/mobile", {"Op": "revoke", "ID": device["ID"]})
    visible("Acesso revogado. Gere um novo código no PC.")
    render_connected()
    (evidence / "android-relatorio.json").write_text(
        json.dumps({"renderSemPareamento": True, "agendaRender": True, "historicoRender": True,
                    "renderDuranteQueda": True, "reconexaoAutomatica": True, "comandosOBS": True,
                    "pareou": True, "posicoesOCR": 2, "antesDoHorario": True, "persistiu": True,
                    "historicoPC": True, "revogacao": True,
                    "prêmiosNaTelaRender": bool(cards)}, indent=2),
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("central", type=Path)
    parser.add_argument("apk", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    adb("install", str(args.apk.resolve()))
    with tempfile.TemporaryDirectory(dir=args.evidence) as lab:
        ready = Path(lab).resolve() / "central.json"
        with subprocess.Popen(
            [str(args.central.resolve()), "-test.run", "^TestServidorParaHomologarAndroid$"],
            stdin=subprocess.PIPE,
            env={**os.environ, "KYARA_ANDROID_TEST_READY": str(ready)},
        ) as studio:
            try:
                wait_for(ready.is_file)
                smoke(json.loads(ready.read_bytes()), args.evidence)
            finally:
                studio.stdin.close()
                try:
                    studio.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    studio.kill()
                    studio.wait()
            assert studio.returncode == 0
    print("Render sem PC, reconexão, posições de ensaio e comandos da central aprovados.", flush=True)


if __name__ == "__main__":
    main()
