"""Homologa o painel em perfil descartável usando as ferramentas locais, sem instalar dependências."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]


def go_results(output):
    """Conte os testes principais uma vez, sem somar os subtestes."""
    passed, skipped, failed = 0, [], []
    for line in output.splitlines():
        if line.startswith("--- PASS: "):
            passed += 1
        elif line.startswith("--- SKIP: "):
            skipped.append(line.split()[2])
        elif line.startswith("--- FAIL: "):
            failed.append(line.split()[2])
    return {"aprovados": passed, "pulados": skipped, "falharam": failed}


def run_suite(folder):
    env = os.environ.copy()
    for name in ("KYARA_ANDROID_TEST_READY", "KYARA_REPLAY_OBS_ZIP", "KYARA_TEST_UPDATE_JOB",
                 "KYARA_SHOTS", "GOOS", "GOARCH"):
        env.pop(name, None)
    exe = folder / ("kyara.exe" if os.name == "nt" else "kyara")
    env.update(GOPROXY="off", GONOPROXY="none", GOTOOLCHAIN="local", GOFLAGS="-mod=readonly", PYTHONUTF8="1", KYARA_EXE=str(exe),
               TMPDIR=str(folder), TMP=str(folder), TEMP=str(folder))
    if env.get("KYARA_VIDEO"):
        env["KYARA_VIDEO"] = str(Path(env["KYARA_VIDEO"]).resolve())
    steps = []

    def run(name, *command, skip=None):
        step = {"etapa": name, "status": "falhou", "segundos": 0, "codigo": None}
        steps.append(step)
        if skip:
            step.update(status="não executada", motivo=skip)
            print(f"{name}: {skip}", flush=True)
            return False
        print(f"Executando {name}...", flush=True)
        start = time.monotonic()
        try:
            result = subprocess.run(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    encoding="utf-8", errors="replace")
            step["codigo"] = result.returncode
            output = result.stdout
            if name == "Testes Go":
                step["testes"] = go_results(output)
                output = "\n".join(line for line in output.splitlines()
                                   if not line.lstrip().startswith(("=== RUN", "--- PASS")))
                if not result.returncode and not step["testes"]["aprovados"]:
                    raise ValueError("Nenhum teste Go executado com sucesso.")
            if result.returncode:
                step["erro"] = output.strip()[-6000:] or f"Código de saída {result.returncode}"
            else:
                step["status"] = "aprovada"
                if output and "testes" not in step:
                    step["saida"] = output.strip()[-6000:]
        except (OSError, ValueError) as exc:
            step["erro"] = str(exc)
        step["segundos"] = round(time.monotonic() - start, 3)
        print(f"{name}: {step['status']} ({step['segundos']} s)", flush=True)
        if "erro" in step:
            print(step["erro"], file=sys.stderr)
        return step["status"] == "aprovada"

    run("Testes Go", "go", "test", "-count=1", "-v", "./...")
    run("Análise estática", "go", "vet", "./...")
    built = run("Compilação nativa", "go", "build", "-o", str(exe), ".")
    run("Mídias do repositório", sys.executable, "checks/media.py")
    if env.get("KYARA_VIDEO"):
        run("Vídeo de espera", sys.executable, "checks/media.py", env["KYARA_VIDEO"])

    # Cada ensaio usa um perfil e uma porta próprios para permitir execuções em paralelo.
    reason = None
    if not built:
        reason = "A compilação nativa falhou."
    else:
        try:
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                env["KYARA_TEST_PORT"] = str(probe.getsockname()[1])
        except OSError as exc:
            reason = f"Não foi possível selecionar uma porta local de ensaio. {exc}"
    run("Chromium", "node", "checks/ui.cjs", skip=reason)
    return steps


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--relatorio", type=Path, default=ROOT / "build/homologacao-painel.json",
                        help="destino JSON (padrão: build/homologacao-painel.json)")
    args = parser.parse_args(argv)
    start = time.monotonic()
    report = {"inicio": datetime.now(timezone.utc).isoformat(), "plataforma": sys.platform}
    with tempfile.TemporaryDirectory(prefix="kyara-painel-") as folder:
        steps = run_suite(Path(folder).resolve())
    ok = all(step["status"] == "aprovada" for step in steps)
    report.update(aprovado=ok, segundos=round(time.monotonic() - start, 3), etapas=steps)
    try:
        args.relatorio.parent.mkdir(parents=True, exist_ok=True)
        args.relatorio.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        parser.error(f"Não foi possível salvar o relatório. {exc}")
    print(f"Relatório: {args.relatorio}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
