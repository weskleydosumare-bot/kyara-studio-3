"""Execute python3 checks/homologar_cloud.py para validar a central no Linux.

Usa o ambiente Cloud por padrão. Para usar outras instalações, defina KYARA_GO,
KYARA_PYTHON, CHROMIUM_BIN e NODE_PATH. O ensaio de interface requer a porta
18876 livre. Cada execução cria relatórios em texto e HTML, capturas e logs
em build/. KYARA_SHOTS pode redirecionar as capturas para outro diretório.
"""

import argparse
from base64 import b64encode
from datetime import datetime
import hashlib
from html import escape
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


def run(command, env, log, cwd=ROOT):
    with log.open("w", encoding="utf-8") as output, subprocess.Popen(
            command, cwd=cwd, env=env, stdout=output,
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
    record(f"Mídias · {len(images)} ilustrações PNG, alerta WAV, recorte e gabarito da reprise")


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


REPORT_CSS = """
* {box-sizing:border-box}
body {margin:0 auto; max-width:1080px; padding:clamp(12px,3vw,36px); background:#f2f5f8;
      color:#152740; font:16px/1.5 system-ui,sans-serif; overflow-wrap:anywhere}
header {background:#102036; color:white; border-radius:16px; padding:clamp(18px,4vw,40px)}
header strong {color:#66e5cd}
h1 {margin:.5rem 0; font-size:clamp(1.6rem,4vw,2.5rem); line-height:1.18; letter-spacing:-.03em}
header p, figcaption {margin:6px 0 0}
h2 {font-size:1.25rem; margin:1.6rem 0 .6rem}
section, details {background:white; border-radius:10px; margin:8px 0; padding:12px 16px}
ul {padding-left:1.25em; margin:0}
li + li {margin-top:6px}
.error {border-left:4px solid #bb362f; background:#fff2ef; color:#842720}
.skipped {border-left:4px solid #c68519; background:#fff7e1; color:#694615}
summary {cursor:pointer; font-weight:600}
summary:focus-visible {outline:3px solid #007669}
summary span {float:right; font-size:.85rem; color:#006c59}
.error summary span {color:inherit}
pre {font:13px/1.5 ui-monospace,monospace; white-space:pre-wrap; margin:10px 0 0}
.gallery {display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,395px),1fr)); gap:18px}
figure {margin:0; color:#466078; font-size:.9rem}
img {width:100%; max-height:410px; object-fit:contain; display:block; border-radius:9px}
@media print {body {background:white} figure {break-inside:avoid}}
"""


def write_html(results):
    """Monta uma cópia autônoma usando os registros e as capturas desta execução."""
    report = results / "relatorio.txt"
    lines = report.read_text(encoding="utf-8").splitlines()
    logs = {path.stem: path.read_text(encoding="utf-8", errors="replace")
            for path in sorted(results.glob("*.log")) if path.is_file() and not path.is_symlink()}
    version = re.search(r"^Kyara Studio [\d.]+", logs.get("http", ""), re.MULTILINE)
    title = version[0] if version else "Kyara Studio"
    timestamp = datetime.fromtimestamp(report.stat().st_mtime).astimezone().strftime("%d/%m/%Y · %H:%M %Z")
    passed = [line.removeprefix("OK · ") for line in lines if line.startswith("OK · ")]
    failed = [line for line in lines if line.startswith(("FALHA · ", "--- FAIL:"))]
    skipped = [line for line in lines if line.startswith(("--- SKIP:", "Não executados"))]
    summary = [line for line in lines if not line.startswith(("OK · ", "FALHA · ", "--- ", "Não executados"))]
    approved = "1 etapa aprovada" if len(passed) == 1 else f"{len(passed)} etapas aprovadas"
    parts = [f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:">
<title>{escape(title)} · Homologação local</title><style>{REPORT_CSS}</style></head>
<body><header><strong>{escape(title)}</strong><h1>Homologação local</h1>
<p>{escape(timestamp)} · {approved}</p></header><main>"""]

    for heading, style, items in [("Falhas", "error", failed), ("Resultados", "", summary),
                                  ("Testes ignorados e etapas não executadas", "skipped", skipped)]:
        if items:
            parts.append(f'<h2>{heading}</h2><section class="{style}"><ul>')
            parts.extend(f"<li>{escape(item)}</li>" for item in items)
            parts.append("</ul></section>")

    shots = [path for path in sorted(results.glob("*.png")) if path.is_file() and not path.is_symlink()]
    if shots:
        parts.append('<h2>Capturas do ensaio</h2><div class="gallery">')
        for path in shots:
            caption = escape(path.stem.replace("-", " ").replace("_", " "))
            image = b64encode(path.read_bytes()).decode("ascii")
            parts.append(f'<figure><img alt="{caption}" loading="lazy" src="data:image/png;base64,{image}">'
                         f'<figcaption>{caption}</figcaption></figure>')
        parts.append("</div>")

    if logs:
        parts.append("<h2>Registros por etapa</h2>")
    for name, text in logs.items():
        error = any(line.startswith(f"FALHA · {name} · ") for line in failed)
        status = "OK" if name in passed else ""
        attributes = ""
        if error:
            status = "Falha"
            attributes = ' class="error" open'
        parts.append(f'<details{attributes}><summary><span>{status}</span>{escape(name)}</summary>'
                     f'<pre>{escape(text.strip()) or "Sem mensagens."}</pre></details>')
    parts.append("</main></body></html>")
    destination = results / "homologacao.html"
    destination.write_text("\n".join(parts), encoding="utf-8")
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--modelos-reais", action="store_true",
                        help="Executar também PaddleOCR e Whisper com fala em português e silêncio.")
    args = parser.parse_args()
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
    if args.modelos_reais:
        # A central usa um cache descartável. O Whisper reaproveita os pesos já baixados.
        cache = Path(env.get("XDG_CACHE_HOME", Path.home() / ".cache"))
        env.setdefault("HF_HOME", str(cache / "huggingface"))
        env.update(PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK="True", OMP_NUM_THREADS="1",
                   OPENBLAS_NUM_THREADS="1")
    env.setdefault("GOPATH", str(GO_HOME / "work"))
    env.setdefault("GOCACHE", str(GO_HOME / "cache"))
    env.setdefault("NODE_PATH", str(CLOUD / "ui/node_modules"))
    env.setdefault("CHROMIUM_BIN", shutil.which("chromium") or "chromium")
    env.setdefault("KYARA_SHOTS", str(results))
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    # Os testes Python usam assert e os ensaios integrados têm perfis próprios.
    for key in ("PYTHONOPTIMIZE", "KYARA_ANDROID_TEST_READY", "KYARA_REPLAY_OBS_ZIP"):
        env.pop(key, None)

    failed = []

    def check(name, command=None, cwd=ROOT):
        log = results / f"{name}.log"
        print(f"Executando {name}…", flush=True)
        try:
            if name == "http":
                check_http(binary, temp / "perfil", log)
            elif name == "midias":
                check_media(ROOT, log, record)
            else:
                code = run(command, env, log, cwd)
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
        for suite in ("look", "archive_look", "rio", "history", "process", "reader", "ocr", "obs", "render_daily"):
            command = [python, f"checks/{suite}_test.py"]
            if suite == "ocr" and args.modelos_reais:
                command.append("--real")
            check(suite, command)
        if args.modelos_reais:
            # O validador também atende ao perfil instalado no Windows e importa o motor do diretório atual.
            interpreter = shutil.which(python) or python
            check("voz", [os.path.abspath(interpreter), ROOT / "checks/validar_windows.py", "voz"],
                  cwd=ROOT / "motor")

    modelos = "PaddleOCR e Whisper com fala sintética e silêncio" if args.modelos_reais else "OCR sintético"
    record(f"Escopo · perfil manual, {modelos} e OBS simulado")
    record("Não executados · encerramento da árvore de processos no Windows e transmissão com OBS real")
    record("Falhas · " + (", ".join(failed) if failed else "nenhuma"))
    print(f"Relatório HTML em {write_html(results)}", flush=True)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
