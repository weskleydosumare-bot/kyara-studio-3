"""Execute python3 checks/homologar_cloud.py para validar a central no Linux.

Usa o ambiente Cloud por padrão. Para usar outras instalações, defina KYARA_GO,
KYARA_PYTHON, CHROMIUM_BIN e NODE_PATH. O ensaio de interface requer a porta
18876 livre. Cada execução cria um relatório e seus logs em build/.
"""

from datetime import datetime
import hashlib
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]
CLOUD = ROOT / "build/cloud"
GO_HOME = ROOT.parent / ".kyara-studio-3-go"
# O gabarito identifica o quadro de origem. Este hash é do recorte usado no ensaio.
REPLAY_SHA256 = "b03637e7c7fe25929f56a53d2d216abcc3ec968267cfb42fa8cd30219521d93c"


def run(command, env, log):
    with log.open("w", encoding="utf-8") as output, subprocess.Popen(
            command, cwd=ROOT, env=env, stdout=output,
            stderr=subprocess.STDOUT, start_new_session=True) as child:
        try:
            return child.wait(timeout=300)
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGKILL)


def summarize_go(log, record):
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    passed = sum(line.startswith("--- PASS: ") for line in lines)
    record(f"Go · {passed} testes principais passaram")
    for line in lines:
        if line.lstrip().startswith(("--- SKIP:", "--- FAIL:")):
            record(line.strip())
    return passed


def summarize_python(name, log, record):
    text = log.read_text(encoding="utf-8", errors="replace")
    match = re.search(r"^Ran (\d+) tests? in .+?\n\s*(OK|FAILED)(.*)$", text, re.MULTILINE)
    if not match or int(match[1]) == 0:
        raise RuntimeError("sem resultado de testes do unittest")
    label = "OCR" if name == "ocr" else "Render"
    record(f"{label} · {match[1]} testes · {match[2]}{match[3]}")


def check_media(root, log, record):
    frame = Path("checks/fixtures/reprise/federal-look-20261223.png")
    images = [Path(f"web/bichos/{n:02}.png") for n in range(1, 26)]
    errors = []
    with log.open("w", encoding="utf-8") as output:
        for path in [*images, Path("web/bingo.wav"), frame]:
            print(path, file=output, flush=True)
            format_name = "wav" if path.suffix == ".wav" else "png_pipe"
            result = subprocess.run([
                "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-abort_on", "empty_output",
                "-err_detect", "crccheck+explode", "-f", format_name, "-i", root / path,
                "-f", "null", "-"
            ], stderr=output, timeout=15)
            if result.returncode:
                errors.append(str(path))

        manifest = frame.with_suffix(".json")
        try:
            data = json.loads((root / manifest).read_text(encoding="utf-8"))
            if data["frame"] != frame.name or not re.fullmatch("[0-9a-f]{64}", data["original_sha256"]):
                raise ValueError("referência ao quadro de origem inválida")
            if sorted(row["Name"] for row in data["rounds"]) != ["FEDERAL", "LOOK 18"]:
                raise ValueError("rodadas incorretas no gabarito")
            for row in data["rounds"]:
                numbers = row["Numbers"]
                if not isinstance(numbers, list) or len(numbers) != 7:
                    raise ValueError("gabarito incompleto")
                if not re.fullmatch(r"(?:[0-9]{4},){6}[0-9]{3}", ",".join(numbers)):
                    raise ValueError("prêmios inválidos no gabarito")
            print("SHA-256 de origem informado", data["original_sha256"], file=output)
            digest = hashlib.sha256((root / frame).read_bytes()).hexdigest()
            print("SHA-256 do recorte calculado", digest, file=output)
            if digest != REPLAY_SHA256:
                errors.append("SHA-256 do recorte divergente")
        except (OSError, ValueError, KeyError, TypeError) as error:
            errors.append(f"{manifest} · {error}")
    if errors:
        raise RuntimeError(", ".join(errors))
    record("Mídias · 25 ilustrações PNG, alerta WAV, recorte e gabarito da reprise")


def check_http(binary, profile, log):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    command = [binary, "-dir", profile, "-port", str(port), "-manual", "-quiet"]
    with log.open("w", encoding="utf-8") as output, subprocess.Popen(
            command, cwd=ROOT, stdout=output, stderr=subprocess.STDOUT) as server:
        connection = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            deadline = time.monotonic() + 10
            while server.poll() is None:
                try:
                    connection.connect()
                    break
                except ConnectionRefusedError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("a central demorou para iniciar")
                    time.sleep(0.1)
            else:
                raise RuntimeError("a central encerrou antes de aceitar conexões")

            for path, marker in [("/api/state", None), ("/", 'id="mesa"'), ("/tv", 'id="tv"')]:
                connection.request("GET", path)
                response = connection.getresponse()
                body = response.read().decode("utf-8")
                print(path, response.status, file=output)
                if response.status != 200 or (marker and marker not in body):
                    raise RuntimeError(f"resposta inválida em {path}")
                if path == "/api/state":
                    state = json.loads(body)
                    status = state.get("Status") if isinstance(state, dict) else None
                    if not isinstance(status, dict) or status.get("engine") != "Modo manual":
                        raise RuntimeError("modo manual ausente")
                    print("Kyara Studio", state.get("Version"), "· Modo manual", file=output)
        finally:
            connection.close()
            if server.poll() is None:
                server.terminate()


def main():
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    results = Path(tempfile.mkdtemp(prefix=f"homologacao-{stamp}-", dir=build))
    report = results / "relatorio.txt"
    print(f"Relatório em {report}", flush=True)

    def record(message):
        print(message, flush=True)
        with report.open("a", encoding="utf-8") as output:
            print(message, file=output)

    env = os.environ.copy()
    version = re.search(r"^go (\S+)", (ROOT / "go.mod").read_text(), re.MULTILINE)[1]
    go = env.get("KYARA_GO", GO_HOME / "toolchains" / f"go{version}/bin/go")
    python = env.get("KYARA_PYTHON", CLOUD / "venv/bin/python")
    env.setdefault("GOPATH", str(GO_HOME / "work"))
    env.setdefault("GOCACHE", str(GO_HOME / "cache"))
    env.setdefault("NODE_PATH", str(CLOUD / "ui/node_modules"))
    env.setdefault("CHROMIUM_BIN", shutil.which("chromium") or "chromium")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    # Os testes Python usam assert e os ensaios integrados têm perfis próprios.
    for key in ("PYTHONOPTIMIZE", "KYARA_ANDROID_TEST_READY", "KYARA_REPLAY_OBS_ZIP"):
        env.pop(key, None)

    failed = []

    def check(name, command=None):
        log = results / f"{name}.log"
        print(f"Executando {name}…", flush=True)
        try:
            if name == "http":
                check_http(binary, temp / "perfil", log)
            elif name == "midias":
                check_media(ROOT, log, record)
            else:
                code = run(command, env, log)
                if name == "go-test" and not summarize_go(log, record) and not code:
                    raise RuntimeError("nenhum teste Go passou")
                if name in ("ocr", "render_daily"):
                    summarize_python(name, log, record)
                if code:
                    raise RuntimeError(f"código de saída {code}")
            record(f"OK · {name}")
        except (OSError, RuntimeError, ValueError, HTTPException, subprocess.TimeoutExpired) as error:
            record(f"FALHA · {name} · {error} · consulte {log.name}")
            failed.append(name)

    with tempfile.TemporaryDirectory(dir=build) as directory:
        temp = Path(directory)
        binary = temp / "kyara"
        env.update(KYARA_EXE=str(binary), TMPDIR=directory,
                   XDG_CONFIG_HOME=str(temp / "config"), XDG_CACHE_HOME=str(temp / "cache"))
        check("go-test", [go, "test", "-mod=readonly", "-count=1", "-v", "./..."])
        check("go-vet", [go, "vet", "-mod=readonly", "./..."])
        check("midias")
        check("build", [go, "build", "-mod=readonly", "-trimpath", "-buildvcs=false", "-o", binary, "."])
        if "build" in failed:
            record("Não executados · http e interface dependem da compilação")
        else:
            check("http")
            check("interface", ["node", "checks/ui.cjs"])
        for suite in ("look", "archive_look", "rio", "history", "reader", "ocr", "obs", "render_daily"):
            check(suite, [python, f"checks/{suite}_test.py"])

    record("Escopo · perfil manual, OCR sintético e OBS simulado")
    record("Falhas · " + (", ".join(failed) if failed else "nenhuma"))
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
