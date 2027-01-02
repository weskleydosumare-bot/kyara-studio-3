"""Ensaiar a atualização interna entre duas revisões em um Windows descartável do GitHub."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from urllib.request import Request

from atualizacao_windows import http, request, shutdown, wait_until

NAME = "Kyara-Studio-3.exe"
LOCATE = Path(__file__).with_name("localizar_kyara.ps1").resolve()


def locate(env, port, version):
    for shell in ("powershell.exe", "pwsh.exe"):
        raw = subprocess.check_output([
            shell, "-NoProfile", "-NonInteractive", "-Command",
            "& $env:KYARA_CHECK | Where-Object { $_.porta -eq " + str(port) + " } | ConvertTo-Json -Compress"
        ], env={**env, "KYARA_CHECK": str(LOCATE)}, timeout=40)
        found = json.loads(raw)
        assert found["perfil"] == "SentinelX" and found["estado"] == "confirmada", found
        assert found["versao"] == version, found
    return found["pid"]


def update(base, data, digest):
    headers = {"Origin": base, "Content-Type": "application/octet-stream", "X-Kyara-SHA512": digest}
    with http.open(Request(base + "/api/atualizacao/instalar", data=data, headers=headers), timeout=40) as reply:
        assert reply.status == 202
        return json.load(reply)


def simulate_failed_start(base, target, installed, before):
    payload = b"MZ amostra de teste que o Windows nao consegue iniciar"
    update(base, payload, hashlib.sha512(payload).hexdigest())

    def recovered():
        state = request(base, "/api/state")
        if state["BootID"] != before["BootID"] and state["Version"] == before["Version"]:
            return state

    state = wait_until(recovered, "A versão anterior não reabriu após a falha.", 45)
    assert state["Settings"] == before["Settings"] and target.read_bytes() == installed
    assert not target.with_name("SHA512.txt").exists()
    print(f"Falha na abertura reproduzida. {state['Version']} restaurada na mesma pasta e porta.", flush=True)
    return state


def exercise(root, previous, current, previous_version, current_version):
    # O processo é real. Só o leitor fica inativo, sem OBS, captura ou instalação de dependências.
    env = {**os.environ, "LOCALAPPDATA": str(root)}
    profile = root / "SentinelX" / "workspace" / "Kyara-Studio-3"
    motor = profile / "motor"
    motor.mkdir(parents=True)
    (profile / "perfil-kyara.txt").write_text("Kyara Studio 3")
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(motor / "venv")], check=True)
    (motor / "pronto-3.0-look").touch()
    config = b"""MODO_PLACAR = False
import json
import sys
import time
from urllib.request import ProxyHandler, build_opener

client = build_opener(ProxyHandler({}))
boot = ""
while True:
    try:
        with client.open(sys.argv[-1] + "/api/state", timeout=2) as reply:
            current = json.load(reply)["BootID"]
    except OSError:
        break
    if boot and boot != current:
        break
    boot = current
    time.sleep(.5)
raise SystemExit
"""
    (motor / "config.py").write_bytes(config)
    today = datetime.now(timezone(timedelta(hours=-3))).date().isoformat()
    data = {"Settings": {"Channel": "@JB.palpites", "Port": 4457, "Source": "Texto_Resultado",
                         "Running": False, "Startup": False, "Launch": False},
            "Guardian": {"Automatic": False},
            "Results": [{"Day": today, "Name": "PPT", "Time": "09:20", "Prize": 1,
                         "Number": "0078", "Origin": "Manual"}]}
    preferences = json.dumps(data).encode()
    (profile / "estudio.json").write_bytes(preferences)
    target = root / NAME
    shutil.copyfile(previous, target)
    installed = target.read_bytes()
    payload = current.read_bytes()
    digest = hashlib.sha512(payload).hexdigest()
    assert installed != payload
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    with subprocess.Popen([target, "-quiet", "-port", str(port)], env=env) as parent:
        try:
            before = wait_until(lambda: request(base, "/api/state"), "A central de referência não abriu.")
            assert before["Version"] == previous_version and not before["Settings"]["Running"]
            assert before["Settings"]["Port"] == 4457 and before["Results"][0]["Number"] == "0078"
            assert locate(env, port, previous_version) == parent.pid
            print(f"{previous_version} em execução no perfil de ensaio SentinelX, apuração pausada.", flush=True)
            try:
                update(base, payload, "0" * 128)
            except HTTPError as error:
                assert error.code == 400, error.code
            else:
                raise AssertionError("SHA-512 divergente aceito.")
            assert request(base, "/api/state")["BootID"] == before["BootID"]
            assert target.read_bytes() == installed
            print("SHA-512 divergente recusado, central original preservada.", flush=True)
            before = simulate_failed_start(base, target, installed, before)
            assert parent.wait(timeout=15) == 0
            pid_before = locate(env, port, previous_version)
            reply = update(base, payload, digest)
            assert reply["SHA512"] == digest and reply["BootID"] == before["BootID"]
            backup = root / (NAME + ".anterior")
            wait_until(backup.is_file, "A troca não foi confirmada pelo aplicador.", 45)
            after = request(base, "/api/state")
            assert after["Version"] == current_version and after["BootID"] != before["BootID"]
            assert locate(env, port, current_version) != pid_before
            assert after["Settings"] == before["Settings"] and after["Results"] == before["Results"]
            assert (profile / "estudio.json").read_bytes() == preferences
            assert (motor / "config.py").read_bytes() == config
            assert target.read_bytes() == payload and backup.read_bytes() == installed
            assert (root / "SHA512.txt").read_text().split() == [digest, NAME]
            print(f"{previous_version} → {current_version} pelo endpoint da central. Mesma porta, perfil, ajustes e prêmio 0078.")
            print("Processo reaberto, cópia da versão anterior e SHA-512 conferidos.")
        finally:
            shutdown(base)
            if parent.poll() is None:
                try:
                    parent.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    parent.kill()
            # Aguarda as instâncias que o aplicador reabriu no mesmo caminho.
            def released():
                try:
                    with target.open("rb+"):
                        return True
                except OSError:
                    return False
            wait_until(released, "A central de ensaio permaneceu aberta.", 10)

    # Abrir o executável instalado sem -dir deve usar os dados da própria instalação.
    default_profile = root / "KyaraStudio3"
    default_profile.mkdir()
    default_settings = b'{"Settings":{"Channel":"@BomPalpiteOficial","Port":4455}}'
    (default_profile / "estudio.json").write_bytes(default_settings)
    (profile / "perfil-kyara.txt").unlink()
    installed_target = profile / NAME
    installed_target.write_bytes(payload)
    with subprocess.Popen([installed_target, "-manual", "-quiet", "-port", str(port)], env=env) as parent:
        try:
            reopened = wait_until(lambda: request(base, "/api/state"), "O executável instalado não reabriu.")
            assert reopened["Version"] == current_version
            assert reopened["Settings"] == after["Settings"] and reopened["Results"] == after["Results"]
            assert (profile / "estudio.json").read_bytes() == preferences
            assert (default_profile / "estudio.json").read_bytes() == default_settings
            print("Abertura sem -dir preservou o perfil instalado, o canal, a porta 4457 e os prêmios.")
        finally:
            shutdown(base)
            try:
                parent.wait(timeout=8)
            except subprocess.TimeoutExpired:
                parent.kill()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origem", type=Path, required=True)
    parser.add_argument("--destino", type=Path, required=True)
    parser.add_argument("--versao-origem", required=True)
    parser.add_argument("--versao-destino", required=True)
    args = parser.parse_args()
    if os.name != "nt" or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted" or not __debug__:
        sys.exit("Execute no Windows hospedado pelo GitHub com as verificações Python ativas.")
    with tempfile.TemporaryDirectory(prefix="kyara perfil de ensaio ") as directory:
        exercise(Path(directory), args.origem, args.destino, args.versao_origem, args.versao_destino)
