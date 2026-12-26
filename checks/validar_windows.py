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
    sys.path.insert(0, str(Path.cwd()))
    from voice_runtime import preparar_voz
    import config
    versao, whisper = preparar_voz()
    import numpy as np
    modelo = whisper(config.MODELO_WHISPER, device="cpu", compute_type="int8",cpu_threads=2)
    seg, _ = modelo.transcribe(np.zeros(48000, dtype=np.float32), language="pt", vad_filter=True)
    list(seg)
    print("CTranslate2", versao, "e Whisper carregados. Teste de 3 s com silêncio concluído.")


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
