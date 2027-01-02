"""Fornece ao Leitor somente a imagem do player autorizado do Chrome."""

import base64
import os
import struct
import subprocess
import time
from fractions import Fraction
from pathlib import Path
from threading import Event, Thread

from stream_capture import EntregaVideoRestrita, url_do_video


def capturar_chrome(video, parada):
    import av
    import cv2
    import numpy as np

    if os.name != "nt" or not url_do_video(video):
        raise EntregaVideoRestrita("Player do Chrome indisponível para esta live.")
    if parada.is_set():
        return

    def solicitar_fim():
        try:
            processo.stdin.close()
        except OSError:
            pass

    def vigiar():
        while not encerrado.wait(0.2):
            if parada.is_set() or time.monotonic() >= prazo:
                solicitar_fim()
                try:
                    processo.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    processo.kill()
                break

    script = Path(__file__).with_suffix(".ps1").read_text(encoding="utf-8")
    instrucoes = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / (
        "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    try:
        processo = subprocess.Popen(
            [str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive", "-STA",
             "-EncodedCommand", instrucoes],
            env={**os.environ, "KYARA_CHROME_VIDEO": video},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except OSError as erro:
        raise EntregaVideoRestrita("Não foi possível abrir o player do Chrome.") from erro

    encerrado = Event()
    inicio = time.monotonic()
    prazo = inicio + 30
    vigia = Thread(target=vigiar, daemon=True)
    vigia.start()
    try:
        while not parada.is_set():
            prefixo = processo.stdout.read(4)
            if len(prefixo) != 4:
                break
            tamanho, = struct.unpack("<I", prefixo)
            if not 0 < tamanho <= 8 * 1024 * 1024:
                break
            dados = processo.stdout.read(tamanho)
            if len(dados) != tamanho or parada.is_set():
                break
            imagem = cv2.imdecode(np.frombuffer(dados, dtype=np.uint8), cv2.IMREAD_COLOR)
            # Só quadros com conteúdo renovam o prazo do player.
            if imagem is None or not np.any(imagem != imagem[0, 0]):
                continue
            agora = time.monotonic()
            prazo = agora + 15
            quadro = av.VideoFrame.from_ndarray(imagem, format="bgr24")
            quadro.time_base = Fraction(1, 1000)
            quadro.pts = round((agora - inicio) * 1000)
            yield quadro
    finally:
        encerrado.set()
        solicitar_fim()
        processo.stdout.close()
        vigia.join(timeout=3.5)
        try:
            processo.wait(timeout=3)
        except subprocess.TimeoutExpired:
            processo.kill()
            processo.wait()
    if not parada.is_set():
        raise EntregaVideoRestrita("O Chrome não entregou quadros recentes da live autorizada.")
