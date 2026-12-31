"""Marca o quadro do canal pelo mouse. Pode aplicar a área na central local."""

import argparse
from contextlib import closing
import json
from pathlib import Path
from threading import Event
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener, ProxyHandler

import config
from stream_capture import Entrada, ErroCaptura, Midia, capturar, resolver

CENTRAL = "http://127.0.0.1:18863"
http = build_opener(ProxyHandler({}))


def captura_central():
    with http.open(CENTRAL + "/api/state", timeout=3) as resposta:
        estado = json.load(resposta)
    prefs = estado["Settings"]
    captura = estado.get("CaptureID")
    if not captura or not prefs["Running"] or estado["Status"].get("reader") != prefs["Channel"]:
        raise ValueError("Aguarde a imagem do canal preferencial no Leitor da live.")
    return captura, estado.get("PreviewID", ""), prefs["Crop"]


def quadro_central(captura):
    import cv2
    import numpy as np

    selecao, previa, _ = captura
    try:
        with http.open(CENTRAL + "/frame.jpg?" + urlencode({"captura": selecao, "previa": previa}), timeout=3) as resposta:
            imagem = cv2.imdecode(np.frombuffer(resposta.read(), dtype=np.uint8), cv2.IMREAD_COLOR)
    except HTTPError as erro:
        if erro.code == 404:
            raise ValueError("A imagem do canal mudou ou ainda não chegou. Abra o seletor novamente.") from erro
        raise
    if imagem is None:
        raise ValueError("Ainda não há um quadro válido do canal preferencial.")
    return imagem


def aplicar_recorte(captura, area):
    selecao, previa, anterior = captura
    dados = {"Op": "crop", "CaptureID": selecao, "PreviewID": previa,
             "ExpectedCrop": anterior, "Settings": {"Crop": area}}
    req = Request(CENTRAL + "/api/action", json.dumps(dados).encode(),
                  {"Content-Type": "application/json", "Origin": CENTRAL})
    try:
        with http.open(req, timeout=3):
            pass
    except HTTPError as erro:
        if erro.code == 409:
            mensagem = erro.read().decode("utf-8", errors="replace").strip()
            raise ValueError(mensagem or "O recorte não foi salvo. Abra o seletor novamente.") from erro
        raise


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
    parser.add_argument("--aplicar", action="store_true", help="usa a imagem do leitor e aplica a seleção na Kyara aberta")
    origem = parser.add_mutually_exclusive_group()
    origem.add_argument("--url", help="URL de live ou replay do YouTube")
    origem.add_argument("--imagem", type=Path, help="captura do vídeo inteiro, sem interface do navegador")
    origem.add_argument("--arquivo", type=Path, help="usa o primeiro quadro de um vídeo local")
    args = parser.parse_args()

    try:
        captura = captura_central() if args.aplicar else None
        origem_explicita = args.url or args.imagem or args.arquivo
        imagem = quadro_central(captura) if captura and not origem_explicita else obter_quadro(args)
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
        area = [x / w, y / h, dx / w, dy / h]
        if args.aplicar:
            aplicar_recorte(captura, area)
            print("Recorte aplicado na central.")
            return 0
        destino = Path(config.ARQUIVO_AREA)
        temporario = destino.with_suffix(".json.tmp")
        temporario.write_text(json.dumps({"recorte": area}, indent=2) + "\n",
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
