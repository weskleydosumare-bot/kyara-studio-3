"""Marca o quadro do canal pelo mouse. Pode aplicar a área na central local."""

import argparse
from contextlib import closing
import json
from pathlib import Path
from threading import Event

import config
from stream_capture import Entrada, ErroCaptura, Midia, capturar, resolver


def obter_quadro(args):
    import cv2
    import numpy as np

    if args.imagem:
        img = cv2.imdecode(np.fromfile(args.imagem, dtype=np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("Não foi possível abrir a imagem.")
        return img
    if args.arquivo:
        if not args.arquivo.is_file():
            raise ValueError("O vídeo local não existe.")
        midia = Midia("local", (Entrada(str(args.arquivo.resolve())),), local=True)
    else:
        from stream_capture import url_da_live

        midia = resolver(url_da_live(args.url or config.URL_LIVE), so_live=not args.url)
        if midia is None:
            raise ValueError("Sem live ativa. Tente --url com um replay ou --imagem com uma captura do vídeo.")
    with closing(capturar(midia, Event(), apenas_video=True)) as quadros:
        quadro = next(quadros, None)
        if quadro is None:
            raise ValueError("Não foi possível obter o primeiro quadro.")
        return quadro.to_ndarray(format="bgr24")


def main():
    import cv2

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aplicar", action="store_true", help="aplica a seleção na Kyara aberta")
    origem = parser.add_mutually_exclusive_group()
    origem.add_argument("--url", help="URL de live ou replay do YouTube")
    origem.add_argument("--imagem", type=Path, help="captura do vídeo inteiro, sem interface do navegador")
    origem.add_argument("--arquivo", type=Path, help="usa o primeiro quadro de um vídeo local")
    args = parser.parse_args()

    try:
        imagem = obter_quadro(args)
        altura, largura = imagem.shape[:2]
        escala = min(1, 1100 / largura, 620 / altura)
        if escala < 1:
            imagem = cv2.resize(imagem, None, fx=escala, fy=escala, interpolation=cv2.INTER_AREA)
        janela = "Marque o resultado com o mouse | Enter salva | Esc cancela"
        print("Marque o vídeo completo sem as bordas extras." if args.aplicar else "Marque o texto do placar. Pressione Enter para salvar.")
        try:
            x, y, dx, dy = cv2.selectROI(janela, imagem, showCrosshair=True, fromCenter=False)
        finally:
            cv2.destroyAllWindows()
        if min(dx, dy) < 2:
            print("Seleção cancelada.")
            return 0
        h, w = imagem.shape[:2]
        if args.aplicar:
            from urllib.request import Request, build_opener, ProxyHandler
            base = "http://127.0.0.1:18863"
            http = build_opener(ProxyHandler({}))
            with http.open(base + "/api/state", timeout=3) as r:
                cfg = json.load(r)["Settings"]
            cfg["Crop"] = [x / w, y / h, dx / w, dy / h]
            req = Request(base + "/api/action", json.dumps({"Op":"settings","Settings":cfg}).encode(),
                          {"Content-Type":"application/json", "Origin":base})
            with http.open(req, timeout=3) as r:
                print("Recorte aplicado na central.")
            return 0
        destino = Path(config.ARQUIVO_AREA)
        temporario = destino.with_suffix(".json.tmp")
        temporario.write_text(json.dumps({"recorte": [x / w, y / h, dx / w, dy / h]}, indent=2) + "\n",
                              encoding="utf-8")
        temporario.replace(destino)
        print(f"Área salva em {destino.name}.")
        if config.RECORTE is not None:
            print("Para usar esta seleção, defina RECORTE = None em config.py.")
        return 0
    except (ValueError, OSError, ErroCaptura, cv2.error) as erro:
        print(f"Erro: {erro}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
