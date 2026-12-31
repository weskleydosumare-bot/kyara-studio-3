"""Exercita o aplicador nativo com perfil descartável e sem iniciar o motor."""
import hashlib
import json
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener


http = build_opener(ProxyHandler({}))


def wait_until(check, description, seconds=15):
    limit = time.monotonic() + seconds
    while time.monotonic() < limit:
        try:
            value = check()
            if value:
                return value
        except OSError:
            pass
        time.sleep(0.1)
    raise AssertionError(description)


def request(base, path, data=None):
    headers = {"Origin": base, "Content-Type": "application/json"}
    with http.open(Request(base + path, data=data, headers=headers), timeout=1) as response:
        return json.load(response)


def shutdown(base):
    try:
        request(base, "/api/action", b'{"Op":"quit"}')
    except OSError:
        pass


def applied(exe, *, broken):
    with tempfile.TemporaryDirectory(prefix="kyara-atualizacao-teste-") as temp:
        root = Path(temp)
        profile = root / "perfil"
        profile.mkdir()
        preferences = b'{"Settings":{"Channel":"@JB.palpites","Port":4457,"Source":"Texto_Resultado"}}'
        (profile / "estudio.json").write_bytes(preferences)
        target = root / exe.name
        shutil.copyfile(exe, target)
        installed = target.read_bytes()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        address = f"127.0.0.1:{port}"
        base = "http://" + address
        args = ["-dir", str(profile), "-manual", "-quiet", "-port", str(port)]
        parent = subprocess.Popen([target, *args], creationflags=subprocess.CREATE_NO_WINDOW)
        helper = None
        try:
            state = wait_until(lambda: request(base, "/api/state"), "A central de teste não abriu.")
            assert state["Status"]["engine"] == "Modo manual"
            stage = root / ".kyara-atualizacao-teste"
            stage.mkdir()
            replacement = b"MZ executavel corrompido para verificar a recuperacao" if broken else installed
            (stage / exe.name).write_bytes(replacement)
            applier = stage / "aplicar.exe"
            shutil.copyfile(target, applier)
            (stage / "plano.json").write_text(json.dumps({
                "Target": str(target), "Address": address, "Profile": str(profile),
                "Version": state["Version"], "SHA512": hashlib.sha512(replacement).hexdigest(),
                "Parent": parent.pid, "Args": args,
            }), encoding="utf-8")
            helper = subprocess.Popen([applier, "-aplicar-atualizacao-validada"],
                                      creationflags=subprocess.CREATE_NO_WINDOW)
            wait_until(lambda: (stage / "pronto").is_file(), "O aplicador não ficou pronto.")
            shutdown(base)
            assert parent.wait(timeout=10) == 0
            status = helper.wait(timeout=35)
            assert (status != 0) == broken, (status, (profile / "atualizacao.log").read_text(encoding="utf-8"))
            reopened = wait_until(lambda: request(base, "/api/state"), "A central não reabriu.")
            assert reopened["Version"] == state["Version"]
            assert reopened["BootID"] != state["BootID"]
            assert reopened["Settings"]["Channel"] == "@JB.palpites"
            assert reopened["Settings"]["Port"] == 4457
            assert reopened["Status"]["engine"] == "Modo manual"
            assert target.read_bytes() == installed
            assert (profile / "estudio.json").read_bytes() == preferences
            assert (stage / "concluido").is_file()
            backup = root / (exe.name + ".anterior")
            manifest = root / "SHA512.txt"
            if not broken:
                assert backup.read_bytes() == installed
                assert manifest.read_text().split() == [hashlib.sha512(installed).hexdigest(), exe.name]
            else:
                assert not manifest.exists()
        finally:
            shutdown(base)
            for proc in (parent, helper):
                if proc is not None and proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
            wait_until(lambda: remove_executable(target), "A central não encerrou após o teste.")


def remove_executable(path):
    path.unlink(missing_ok=True)
    return True


if __name__ == "__main__":
    executable = Path("Kyara-Studio-3.exe").resolve(strict=True)
    applied(executable, broken=False)
    applied(executable, broken=True)
    print("Troca do executável, reabertura com o mesmo perfil e recuperação após falha conferidas no Windows.")
