"""Mantém a imagem do Leitor perto da borda da mesma transmissão."""

import logging
import time
from collections import deque
from contextlib import closing
from threading import Event

from stream_capture import ErroCaptura, capturar

log = logging.getLogger("kyara")
VALIDADE_HLS = 2
VALIDADE_QUADRO = 2


class Previa:
    def __init__(self, gravar):
        self.gravar = gravar
        self.original = deque(maxlen=1)
        self.hls = deque(maxlen=1)
        self.novo = Event()

    def receber(self, quadro):
        # O produtor usado pelo OCR só oferece o quadro. A gravação do JPEG
        # roda em outro thread e cada fonte conserva apenas seu último quadro.
        self.original.append((time.monotonic(), quadro))
        self.novo.set()

    @staticmethod
    def recente(fila, agora):
        try:
            recebido, quadro = fila.pop()
        except IndexError:
            return None
        if agora - recebido < VALIDADE_QUADRO:
            return quadro

    def mostrar(self, parada):
        ultimo_hls = float("-inf")
        while not parada.is_set():
            self.novo.wait(0.25)
            self.novo.clear()
            if parada.is_set():
                return
            agora = time.monotonic()
            quadro = self.recente(self.hls, agora)
            if quadro is not None:
                if self.gravar(quadro):
                    ultimo_hls = agora
            elif agora - ultimo_hls >= VALIDADE_HLS:
                quadro = self.recente(self.original, agora)
                if quadro is not None:
                    self.gravar(quadro)

    def acompanhar_hls(self, midia, parada):
        while not parada.is_set():
            try:
                with closing(capturar(midia, parada, com_audio=False, previa_hls=True)) as quadros:
                    for quadro in quadros:
                        self.hls.append((time.monotonic(), quadro.to_ndarray(format="bgr24")))
                        self.novo.set()
            except (ErroCaptura, OSError) as erro:
                if not parada.is_set():
                    log.warning("Prévia HLS %s · nova tentativa no mesmo vídeo", type(erro).__name__)
            parada.wait(5)
