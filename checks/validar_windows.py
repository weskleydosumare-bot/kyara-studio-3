"""Verificações opcionais do perfil ativo. Nenhuma escreve resultados no OBS."""
import json
import os
import sys
import time
from pathlib import Path
from urllib.request import build_opener, ProxyHandler

http = build_opener(ProxyHandler({}))


def estado():
    with http.open("http://127.0.0.1:18863/api/state", timeout=5) as f:
        return json.load(f)


def amostra():
    s = estado()
    st = s["Status"]
    chaves = {(r["Day"], r["Name"], r["Prize"]) for r in s["Results"]}
    print(s["Clock"], s["Stage"], st["engine"], st["obs"],
          "LOOK", st.get("look", "aguardando"), "Rio", st.get("rio", "aguardando"),
          "pendentes", len(s["Pending"]), flush=True)
    if len(chaves) != len(s["Results"]):
        raise ValueError("Há registros duplicados")
    if len(s.get("Channels", [])) != 6:
        raise ValueError("Confira se a central atualizada está aberta")
    return st["engine"] == "Pronto" and st["obs"].startswith("Conectado") and st["obs"].find("GDI+") >= 0


def voz():
    import queue
    import threading
    import wave
    from unittest.mock import patch
    sys.path.insert(0, str(Path.cwd()))
    from voice_runtime import preparar_voz
    import config
    versao, whisper = preparar_voz()
    import main
    import numpy as np
    modelo = whisper(config.MODELO_WHISPER, device="cpu", compute_type="int8", cpu_threads=3)
    seg, _ = modelo.transcribe(np.zeros(48000, dtype=np.float32), language="pt", vad_filter=True)
    if list(seg):
        raise ValueError("Whisper detectou fala nos 3 s de silêncio.")
    print("CTranslate2", versao, "e Whisper carregados. Silêncio sem transcrição em 3 s.")

    arquivo = Path(__file__).resolve().parent / "fixtures" / "voz" / "4321.wav"
    with wave.open(str(arquivo), "rb") as wav:
        if wav.getparams()[:4] != (1, 2, 16000, 48000):
            raise ValueError("A amostra de voz precisa de 3 s em PCM mono de 16 bits a 16 kHz.")
        fala = np.frombuffer(wav.readframes(48000), dtype="<i2").astype(np.float32) / 32768
    entrada = queue.SimpleQueue()
    entrada.put((fala, 1.5))
    parar = threading.Event()
    leituras = []

    class Saida:
        def put(self, leitura):
            leituras.append(leitura)
            parar.set()

    # Usa o mesmo caminho da live, sem conectar a central nem alterar o perfil.
    with patch.object(main, "state", {"prefs": {"Voice": True}}), \
         patch.object(main, "whisper", modelo), patch.object(config, "MODO_PLACAR", False):
        main.speak(entrada, Saida(), parar, notify=lambda *args: None)
    if leituras != [({"4321"}, 1.5)]:
        raise ValueError(f"Esperava apenas 4321 na fala sintética, recebi {leituras!r}.")
    conferir = main.Verify("PPT")
    if list(conferir.video({1: ("4321", .84), 2: ("4320", .84)}, 2)):
        raise ValueError("A leitura visual incerta foi aceita antes da fala.")
    if list(conferir.speech(*leituras[0])) != [(1, "4321", "OCR + voz")]:
        raise ValueError("A fala deve confirmar somente o prêmio correspondente.")
    print("Fala sintética em português confirmou 4321 por OCR + voz e rejeitou 4320.")


def acompanhar(duracao=1800):
    inicio = time.monotonic()
    falhas = 0
    while True:
        try:
            if not amostra():
                falhas += 1
        except (OSError, ValueError, KeyError) as exc:
            falhas += 1
            print("Falha de leitura", type(exc).__name__, flush=True)
        restante = duracao - (time.monotonic() - inicio)
        if restante <= 0:
            break
        time.sleep(min(15, restante))
    print("Amostras com falhas", falhas)
    return falhas == 0


if __name__ == "__main__":
    modo = sys.argv[1]
    if modo == "voz":
        voz()
    elif modo == "obs":
        sys.exit(0 if amostra() else 1)
    elif modo == "monitor":
        sys.exit(0 if acompanhar() else 1)
    else:
        sys.exit("Modo desconhecido")
