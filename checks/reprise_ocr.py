"""Reproduz os quadros de uma extração através do leitor e de um OBS Portátil isolado."""

from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from threading import Event, Thread
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener
from zipfile import ZipFile
import base64
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
OBS_ZIP_SHA256 = "0d9436451c2d772b33428e3fdae9776f071895c335de17283176306fb72651d3"
TOXIPROXY_SHA256 = "04b710eefd7690c89f7cc67289e3e14618f1ff3c26e4a5f752a34a879b895bab"
VIDEO_ID = "KyaraFed231"
PROGRAM = "Kyara 3 | Resultados"
SOURCE = "Texto_Resultado"
HTTP = build_opener(ProxyHandler({}))


def request(url, payload=None, *, token=None, timeout=4):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Kyara"] = token
    data = None if payload is None else json.dumps(payload).encode()
    with HTTP.open(Request(url, data, headers), timeout=timeout) as response:
        body = response.read()
        return json.loads(body) if body else None


def await_value(label, check, seconds, processes=()):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        for name, proc in processes:
            if proc.poll() is not None:
                raise RuntimeError(f"{name} encerrou durante {label} com código {proc.returncode}.")
        try:
            value = check()
        except (OSError, URLError):
            value = None
        if value:
            return value
        time.sleep(.35)
    raise TimeoutError(f"Prazo excedido ao conferir {label}.")


def verify_sha(path, expected):
    with path.open("rb") as file:
        value = hashlib.file_digest(file, "sha256").hexdigest()
    if value != expected:
        raise ValueError(f"SHA-256 inesperado para {path.name}.")


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def managed_process(command, log, cwd=None, *, tree=False):
    with log.open("wb") as output:
        child = subprocess.Popen([str(arg) for arg in command], cwd=cwd, stdin=subprocess.DEVNULL,
                                 stdout=output, stderr=subprocess.STDOUT)
        try:
            yield child
        finally:
            if child.poll() is None:
                if tree:
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(child.pid)],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   timeout=12, check=False)
                if child.poll() is None:
                    child.terminate()
                try:
                    child.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


class Toxiproxy:
    def __init__(self, port):
        self.url = f"http://127.0.0.1:{port}"

    def define(self, name, listen, upstream):
        return request(self.url + "/proxies", {
            "name": name, "listen": f"127.0.0.1:{listen}",
            "upstream": f"127.0.0.1:{upstream}", "enabled": True,
        })

    def enable(self, name, enabled):
        info = request(self.url + "/proxies/" + name, {"enabled": enabled})
        if info["enabled"] != enabled:
            raise RuntimeError(f"O Toxiproxy não aplicou a alteração em {name}.")


class ReplayHandler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path != "/extracao.ts":
            self.send_error(404)
            return
        if self.server.refuse_delivery.is_set():
            self.send_error(403)
            return
        filename = self.server.frame
        self.server.connections.append(filename.name)
        self.send_response(200)
        self.send_header("Content-Type", "video/mp2t")
        self.end_headers()
        command = [
            self.server.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
            "-re", "-loop", "1", "-framerate", "4", "-i", str(filename), "-an",
            "-c:v", "libx264", "-threads:v", "1", "-preset", "ultrafast",
            "-tune", "zerolatency", "-g", "4", "-pix_fmt", "yuv420p",
            "-flush_packets", "1", "-f", "mpegts", "pipe:1",
        ]
        with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as stream:
            try:
                for chunk in iter(lambda: stream.stdout.read1(16384), b""):
                    if self.server.finished.is_set():
                        break
                    self.wfile.write(chunk)
            except OSError:
                pass
            finally:
                if stream.poll() is None:
                    stream.terminate()


@contextmanager
def stream_replay(profile, image, ffmpeg):
    from PIL import Image
    with Image.open(image) as source:
        frame = source.convert("RGB")
    complete = profile / "placar-completo.png"
    frame.save(complete)
    partial = profile / "apenas-federal.png"
    # A primeira parte preserva todos os pixels dos prêmios da Federal.
    frame.paste((33, 35, 45), (frame.width // 2, 0, frame.width, frame.height))
    frame.save(partial)
    with ThreadingHTTPServer(("127.0.0.1", 0), ReplayHandler) as server:
        server.ffmpeg, server.frame = ffmpeg, partial
        server.connections, server.finished = [], Event()
        server.refuse_delivery = Event()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server, complete
        finally:
            server.finished.set()
            server.shutdown()
            thread.join()


def unpack_obs(archive, directory, port, password):
    verify_sha(archive, OBS_ZIP_SHA256)
    with ZipFile(archive) as package:
        package.extractall(directory)
    exe = directory / "bin" / "64bit" / "obs64.exe"
    if not exe.is_file():
        raise RuntimeError("O pacote oficial não contém obs64.exe na pasta portátil.")
    (directory / "portable_mode.txt").touch()
    config = directory / "config" / "obs-studio"
    websocket = config / "plugin_config" / "obs-websocket"
    websocket.mkdir(parents=True)
    (websocket / "config.json").write_text(json.dumps({
        "server_enabled": True, "server_port": port, "auth_required": True,
        "server_password": password, "alerts_enabled": False, "first_load": False,
    }), encoding="utf-8")
    profile = config / "basic" / "profiles" / "Reprise"
    profile.mkdir(parents=True)
    (profile / "basic.ini").write_text(
        "[General]\nName=Reprise\n[Video]\nBaseCX=1600\nBaseCY=900\n"
        "OutputCX=1600\nOutputCY=900\nFPSCommon=30\n",
        encoding="utf-8",
    )
    for name in ("user.ini", "global.ini"):
        (config / name).write_text(
            "[General]\nFirstRun=true\n[Basic]\nProfile=Reprise\nProfileDir=Reprise\n",
            encoding="utf-8",
        )
    return exe


def program_image(ws, board, expected, destination):
    from obs_updater import program_name
    if program_name(ws) != PROGRAM:
        return None
    items = ws.get_scene_item_list(PROGRAM).scene_items
    if not any(item["sourceName"] == "Tela " + PROGRAM and item["sceneItemEnabled"] for item in items):
        return None
    shot = ws.send("GetSourceScreenshot", {
        "sourceName": PROGRAM, "imageFormat": "png", "imageWidth": 1600, "imageHeight": 900,
    })
    if program_name(ws) != PROGRAM:
        return None
    data = base64.b64decode(shot.image_data.split(",", 1)[1], validate=True)
    destination.write_bytes(data)
    return check_pixels(data, board, expected)


def check_pixels(data, board, expected):
    import cv2
    import numpy as np
    from PIL import Image
    with Image.open(BytesIO(data)) as image:
        if image.size != (1600, 900):
            raise RuntimeError(f"A captura do Programa tem dimensões inesperadas: {image.size}.")
        screenshot = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2BGR)
    # Colunas numéricas e centros das sete posições dos dois cartões de web/tv.css.
    samples = [screenshot[y-30:y+30, x:x+120]
               for x in (151, 905) for y in (346, 413, 480, 547, 614, 681, 748)]
    found = [text for text, _ in board.predict(samples, len(samples))]
    return found, found == expected


def results_from(state):
    return {(row["Name"], row["Prize"]): row["Number"] for row in state["Results"]
            if row["Origin"].startswith("OCR")}


def confirm_outage(url, token):
    try:
        request(url + "/api/worker", {}, token=token, timeout=2)
    except HTTPError as error:
        # HTTPError também é URLError. Um servidor que respondeu continua acessível.
        raise RuntimeError(f"A central respondeu HTTP {error.code} após o corte do proxy.") from error
    except (URLError, ConnectionError, TimeoutError):
        return
    raise RuntimeError("O proxy da central permaneceu acessível.")


def verify_capture(proof, recording, expected):
    if proof["Scene"] != PROGRAM:
        raise RuntimeError("O Guardian capturou uma cena diferente do Programa de resultados.")
    slots = Counter((slot["Name"], slot["Time"]) for slot in proof["Rounds"])
    if slots != Counter((slot["Name"], slot["Time"]) for slot in recording["rounds"]):
        raise RuntimeError("As rodadas ou horários da captura divergem do gabarito.")
    prizes = [(slot, prize) for slot in proof["Rounds"] for prize in slot["Prizes"]]
    actual = Counter((slot["Day"], slot["Name"], p["Prize"], p["Number"]) for slot, p in prizes)
    wanted = Counter((recording["day"], name, i, n) for (name, i), n in expected.items())
    if actual != wanted:
        raise RuntimeError("Os prêmios no relatório do Guardian divergem do gabarito.")
    if not all(p.get("Reader") == recording["channel"] and p["Origin"].startswith("OCR")
               for _, p in prizes):
        raise RuntimeError("Origem ou canal ausente no relatório da reprise.")
    if proof["Streaming"] or proof["Recording"]:
        raise RuntimeError("O OBS de ensaio estava transmitindo ou gravando na captura.")


def run(manifest, report):
    import main as motor
    from board import Board
    from obs_updater import StudioOBS, program_name
    from obsws_python import ReqClient
    from stream_capture import Entrada, Midia

    backend, token = (os.environ[name] for name in ("KYARA_REPLAY_BACKEND", "KYARA_REPLAY_TOKEN"))
    profile = Path(os.environ["KYARA_REPLAY_PROFILE"]).resolve()
    output = Path(os.environ["KYARA_REPLAY_OUTPUT"]).resolve()
    recording = json.loads(manifest.read_text(encoding="utf-8"))
    frame = manifest.with_name(recording["frame"])
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg indisponível para a reprodução.")
    toxi = Path(os.environ["KYARA_REPLAY_TOXIPROXY"]).resolve()
    verify_sha(toxi, TOXIPROXY_SHA256)
    initial = request(backend + "/api/worker", {}, token=token)
    obs_proxy = initial["prefs"]["Port"]
    if initial["prefs"]["Channel"] != recording["channel"] or initial["results"]:
        raise RuntimeError("A central de ensaio precisa começar no perfil descartável.")
    report.update(gravacao=recording["day"], canal=recording["channel"],
                  quadro_original_sha256=recording["original_sha256"],
                  inicio=datetime.now(timezone.utc).isoformat(), etapas=[])
    expected = {(round_["Name"], i): n for round_ in recording["rounds"]
                for i, n in enumerate(round_["Numbers"], 1)}
    first_expected = {k: n for k, n in expected.items() if k[0] == "FEDERAL"}
    rounds = [{"Name": round_["Name"], "Time": round_["Time"], "Day": recording["day"],
               "Video": VIDEO_ID, "Source": "Canal · " + recording["channel"]}
              for round_ in recording["rounds"]]
    obs_port = free_port()
    exe = unpack_obs(Path(os.environ["KYARA_REPLAY_OBS_ZIP"]), profile / "obs-portatil",
                     obs_port, initial["password"])
    print("Carregando o PaddleOCR para a reprise.", flush=True)
    board = Board()
    motor.board = board
    motor.proof = motor.ProgramProof(profile / "guardian-programa")
    motor.config.FFMPEG = ffmpeg
    os.chdir(profile / "motor")
    report["etapas"].append("PaddleOCR carregado")

    api_port, video_port, central_port = [free_port() for _ in range(3)]
    proxy = Toxiproxy(api_port)
    def state():
        return request(backend + "/api/state")

    with managed_process([toxi, "-host", "127.0.0.1", "-port", api_port], output / "toxiproxy.log") as toxi_process:
        await_value("API do Toxiproxy", lambda: request(proxy.url + "/version"), 15,
                    (("Toxiproxy", toxi_process),))
        with stream_replay(profile, frame, ffmpeg) as (video, complete):
            proxy.define("video", video_port, video.server_port)
            proxy.define("central", central_port, urlsplit(backend).port)
            proxy.define("obs", obs_proxy, obs_port)
            command = [exe, "--portable", "--multi", "--disable-shutdown-check", "--profile", "Reprise"]
            with managed_process(command, output / "obs-console.log", exe.parent, tree=True) as obs_process:
                processes = (("OBS Portátil", obs_process), ("Toxiproxy", toxi_process))
                ws = await_value("WebSocket do OBS Portátil", lambda: connect_obs(ReqClient, obs_port, initial["password"]),
                                 70, processes)
                try:
                    if ws.get_stream_status().output_active or ws.get_record_status().output_active:
                        raise RuntimeError("A instância de ensaio deve estar com transmissão e gravação inativas.")
                    motor.url, motor.token = f"http://127.0.0.1:{central_port}", token
                    motor.state = motor.send(Schedule=rounds)
                    title = f"FEDERAL {rounds[0]['Time']} {date.fromisoformat(recording['day']):%d/%m/%Y}"
                    media = Midia(VIDEO_ID, (Entrada(f"http://127.0.0.1:{video_port}/extracao.ts"),), title=title)
                    announced_url = motor.url_do_video(VIDEO_ID)
                    channel_url = "https://www.youtube.com/" + recording["channel"] + "/live"
                    expired, restored, cancelled = Event(), Event(), Event()

                    def resolve(url, *, parada, confirmar_fim=False):
                        if not expired.is_set():
                            return media if url == announced_url else None
                        if url == announced_url:
                            # O endereço direto fica pendente mesmo com o sinal de volta.
                            # A consulta de /live precisa resgatar o mesmo ID e cancelar esta.
                            if parada.wait(22):
                                cancelled.set()
                                return None
                            raise motor.TempoConsultaYouTube("Consulta direta sem resposta no ensaio")
                        if url == channel_url and restored.wait(10) and not parada.is_set():
                            return media

                    motor.resolver = resolve
                    video.refuse_delivery.set()
                    Thread(target=motor.control_obs, args=(StudioOBS(backend),), daemon=True).start()
                    Thread(target=motor.live, daemon=True).start()

                    def delivery_refused():
                        current = state()
                        status = current["Status"].get("youtube", "")
                        if status == "Entrega de vídeo recusada · próxima tentativa em 15 s":
                            if results_from(current):
                                raise RuntimeError("A entrega recusada não pode produzir resultado.")
                            return status

                    refusal = await_value("recusa HTTP 403 na entrega do vídeo", delivery_refused, 35, processes)
                    report["recusa_entrega"] = {"http": 403, "leitor": refusal}
                    video.refuse_delivery.clear()

                    def first_session():
                        current = state()
                        via = current["Status"].get("youtube", "")
                        if (results_from(current) == first_expected and via.startswith("Ao vivo")
                                and "vídeo anunciado" in via):
                            return current["PreviewID"]
                        return None

                    first_preview = await_value("sete prêmios antes da interrupção", first_session, 100, processes)
                    await_value("Programa e OBS conectados antes da interrupção",
                                lambda: state()["Status"].get("obs") == "Conectado · GDI+ verificado"
                                and program_name(ws) == PROGRAM,
                                20, processes)
                    previous = state()

                    def preview_available(current):
                        preview_url = backend + "/frame.jpg?" + urlencode({
                            "captura": current["CaptureID"], "previa": current["PreviewID"],
                        })
                        try:
                            with HTTP.open(Request(preview_url, method="HEAD"), timeout=3) as response:
                                return response.status == 200
                        except HTTPError as error:
                            if error.code != 404:
                                raise
                            return False

                    await_value("prévia de vídeo ativa", lambda: preview_available(previous), 8, processes)
                    report["antes_da_queda"] = {"publicados": len(first_expected), "previa_disponivel": True,
                                                "via": previous["Status"]["youtube"]}
                    print("Primeira rodada publicada. Interrompendo vídeo, central e OBS de ensaio.", flush=True)
                    interrupted = time.monotonic()
                    expired.set()
                    proxy.enable("video", False)
                    proxy.enable("obs", False)

                    def lost():
                        current = state()
                        if preview_available(current):
                            return None
                        # Consulte de novo após o 404 para não comparar com o instante anterior à queda.
                        checked = state()
                        if checked["PreviewID"] != current["PreviewID"]:
                            return None
                        status = checked["Status"]
                        if status.get("youtube", "").startswith("Ao vivo"):
                            if preview_available(checked):  # último quadro em trânsito
                                return None
                            raise RuntimeError("Leitor ainda indica Ao vivo com a prévia indisponível.")
                        if status.get("youtube") and not status.get("obs", "").startswith("Conectado"):
                            return status
                        return None

                    cut = await_value("prévia indisponível e OBS desconectado", lost, 60, processes)
                    report["durante_a_queda"] = {"previa_disponivel": False, "obs": cut.get("obs"),
                                                "leitor": cut.get("youtube")}
                    if cut.get("obs", "").startswith("Verifique as fontes"):
                        raise RuntimeError("A interrupção do WebSocket foi atribuída às fontes do OBS.")
                    proxy.enable("central", False)
                    confirm_outage(motor.url, token)
                    report["etapas"].append("central inacessível pelo proxy")
                    time.sleep(3)
                    interrupted_state = state()
                    if interrupted_state["Status"].get("youtube", "").startswith("Ao vivo") or preview_available(interrupted_state):
                        raise RuntimeError("O sinal reapareceu antes da reconexão.")
                    if results_from(interrupted_state) != first_expected:
                        raise RuntimeError("O resultado foi alterado durante a interrupção.")
                    count = len(video.connections)
                    video.frame = complete
                    proxy.enable("central", True)
                    proxy.enable("video", True)
                    resumed = time.monotonic()
                    restored.set()

                    def new_frame():
                        current = state()
                        if (current["PreviewID"] and current["PreviewID"] != first_preview
                                and len(video.connections) > count and preview_available(current)
                                and current["Status"].get("youtube", "").startswith("Ao vivo")):
                            return current

                    await_value("primeiro quadro da nova sessão", new_frame, 60, processes)
                    report["segundos_ate_previa"] = round(time.monotonic() - resumed, 2)
                    session = request(backend + "/api/worker", {}, token=token)
                    live = session.get("resumeLive") or session.get("completedLive")
                    if (not live or live["Video"] != VIDEO_ID or live["Reader"] != recording["channel"]
                            or not cancelled.wait(3)):
                        raise RuntimeError("Retomada sem confirmação do vídeo, canal ou cancelamento da consulta.")
                    report.update(video_retomado=live["Video"], consulta_lenta_cancelada=True)

                    def complete_session():
                        current = state()
                        if (results_from(current) == expected and current["PreviewID"]
                                and current["PreviewID"] != first_preview and len(video.connections) > count
                                and current["Status"].get("youtube", "").startswith("Ao vivo")
                                and preview_available(current)):
                            return current
                        return None

                    recovered = await_value("captura e OCR após a reconexão", complete_session, 145, processes)
                    report.update(segundos_interrupcao=round(resumed-interrupted, 2),
                                  segundos_para_completar=round(time.monotonic()-resumed, 2),
                                  depois_da_queda={"novos": len(expected)-len(first_expected),
                                                  "total": len(expected), "previa_disponivel": True,
                                                  "via": recovered["Status"]["youtube"]})
                    # A desconexão do OBS continua enquanto o OCR completa a segunda rodada.
                    # A fonte precisa receber um prêmio novo, não apenas reter o da Federal.
                    new_texts = {f"{name} · {i}º prêmio • {n}" for (name, i), n in expected.items()
                                 if (name, i) not in first_expected}

                    def restored_text():
                        if state()["Status"].get("obs") != "Conectado · GDI+ verificado":
                            return None
                        gdi = ws.get_input_settings(SOURCE)
                        if not gdi.input_kind.startswith("text_gdiplus"):
                            raise RuntimeError("Texto_Resultado deixou de ser uma fonte GDI+.")
                        text = gdi.input_settings.get("text", "")
                        return text if text in new_texts else None

                    proxy.enable("obs", True)
                    obs_resumed = time.monotonic()
                    latest = await_value("reconexão e novo prêmio no GDI+", restored_text, 60, processes)
                    report["segundos_para_gdi"] = round(time.monotonic() - obs_resumed, 2)

                    values = list(expected.values())
                    def check_program():
                        reading = program_image(ws, board, values, output / "programa.png")
                        if reading:
                            report["programa_lido"] = reading[0]
                        return reading and reading[1]

                    await_value("catorze números na imagem do Programa", check_program, 45, processes)
                    report["segundos_ate_conferir_programa"] = round(time.monotonic() - obs_resumed, 2)
                    def auto_image():
                        captures = request(backend + "/api/guardian/programa")
                        return next((item for item in captures if len(item["Rounds"]) == 2), None)

                    proof = await_value("captura automática do Guardian", auto_image, 45, processes)
                    digest = proof["SHA256"]
                    with HTTP.open(backend + "/api/guardian/programa/" + digest, timeout=6) as reply:
                        png = reply.read()
                    if hashlib.sha256(png).hexdigest() != digest or not check_pixels(png, board, values)[1]:
                        raise RuntimeError("A captura automática não contém as duas tabelas completas.")
                    verify_capture(proof, recording, expected)
                    (output / "programa.png").write_bytes(png)
                    report["captura_automatica"] = proof
                    accepted = [r for r in request(backend + "/__reprise/publicacoes") if 200 <= r["HTTP"] < 300]
                    actual = Counter((r["Name"], r["Prize"], r["Number"]) for r in accepted)
                    if actual != Counter((name, i, n) for (name, i), n in expected.items()):
                        raise RuntimeError(f"Publicações divergentes ou repetidas: {actual}.")
                    if any(not r["Origin"].startswith("OCR") for r in accepted) or len(state()["Results"]) != len(expected):
                        raise RuntimeError("O perfil final contém resultado sem origem OCR ou em duplicidade.")
                    report.update(publicacoes=accepted, duplicadas=0, visiveis=len(values),
                                  programa=PROGRAM, captura="programa.png", texto_gdi=latest,
                                  obs_version=ws.get_version().obs_version,
                                  transmissao=ws.get_stream_status().output_active,
                                  gravacao_obs=ws.get_record_status().output_active)
                    if report["transmissao"] or report["gravacao_obs"]:
                        raise RuntimeError("O OBS de ensaio encerrou a validação transmitindo ou gravando.")
                except Exception:
                    final = state()
                    report["diagnostico"] = {"estado_leitor": final["Status"],
                                             "resultados": final["Results"],
                                             "conexoes_video": video.connections.copy()}
                    raise
                finally:
                    ws.disconnect()


def connect_obs(req_client, port, password):
    from obsws_python.error import OBSSDKRequestError, OBSSDKTimeoutError
    from websocket import WebSocketException
    ws = None
    try:
        ws = req_client(host="127.0.0.1", port=port, password=password, timeout=6)
        ws.get_current_program_scene()
        ws.get_stream_status()
        ws.get_record_status()
        return ws
    except OBSSDKRequestError as error:
        if error.code != 207:
            raise
    except (OSError, WebSocketException, OBSSDKTimeoutError):
        pass
    if ws is not None:
        ws.disconnect()
    return None


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "motor"))
    output = Path(os.environ["KYARA_REPLAY_OUTPUT"]).resolve()
    output.mkdir(parents=True, exist_ok=True)
    report = {"estado": "falhou"}
    try:
        run(Path(sys.argv[1]), report)
        report["estado"] = "aprovado"
    except Exception as error:
        report["erro"] = str(error)
        raise
    finally:
        (output / "relatorio.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                               encoding="utf-8")
