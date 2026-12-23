"""Recorte, leitura de texto, transcrição e confirmação do resultado."""

import json
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import config

UNIDADES = "zero um dois tres quatro cinco seis sete oito nove".split()
ATE_VINTE = "dez onze doze treze quatorze quinze dezesseis dezessete dezoito dezenove".split()
DEZENAS = "vinte trinta quarenta cinquenta sessenta setenta oitenta noventa".split()
NUMEROS_PT = {palavra: str(n) for n, palavra in enumerate(UNIDADES + ATE_VINTE)}
NUMEROS_PT.update({"uma": "1", "duas": "2", "catorze": "14"})
for numero, dezena in enumerate(DEZENAS, start=2):
    NUMEROS_PT[dezena] = str(numero * 10)
    for unidade, palavra in enumerate(UNIDADES[1:], start=1):
        NUMEROS_PT[f"{dezena} e {palavra}"] = str(numero * 10 + unidade)
EXTENSO = re.compile(r"\b(?:" + "|".join(sorted(NUMEROS_PT, key=len, reverse=True)) + r")\b")
NUMERICO = re.compile(r"0*(\d+)(?:\s*[x×a]\s*0*(\d+))?")
RESULTADO_FORMATADO = re.compile(r"^(\d+)\s*[x×a]\s*(\d+)$")


def normalizar(texto):
    texto = unicodedata.normalize("NFKD", texto.casefold())
    return " ".join("".join(c for c in texto if not unicodedata.combining(c)).split())


def resultados_com_premio(texto, padrao, *, falado=False):
    texto = normalizar(texto)
    if falado and config.IDIOMA_AUDIO == "pt":
        texto = EXTENSO.sub(lambda m: NUMEROS_PT[m.group()], texto)
        # Evita aceitar o prefixo de um número por extenso maior que o conversor cobre.
        texto = re.sub(r"\b\d+\s+(?:mil|milhao|milhoes)\b", " numero-longo ", texto)
    for casamento in padrao.finditer(texto):
        valor = (casamento.group("resultado") if "resultado" in padrao.groupindex
                 else casamento.group())
        if valor and valor.strip():
            premio = casamento.group("premio") if "premio" in padrao.groupindex else None
            yield RESULTADO_FORMATADO.sub(r"\1 x \2", valor.strip()), int(premio) if premio else None


def resultados(texto, padrao, *, falado=False):
    for valor, _ in resultados_com_premio(texto, padrao, falado=falado):
        yield valor


def chave(valor):
    numero = NUMERICO.fullmatch(valor)
    if numero:
        return " x ".join(str(int(n)) for n in numero.groups() if n is not None)
    return normalizar(valor)


@dataclass(frozen=True)
class Deteccao:
    valor: str
    origem: str
    inicio: float
    fim: float
    confianca: float = 0.0
    premio: int | None = None


class Confirmador:
    def __init__(self):
        self.ocr = []
        self.audio = []
        self.mais_recente = float("-inf")

    def aceitar(self, atual):
        self.mais_recente = max(self.mais_recente, atual.fim)
        limite = self.mais_recente - config.ATRASO_MAXIMO
        self.ocr = [d for d in self.ocr if d.fim >= limite]
        self.audio = [d for d in self.audio if d.fim >= limite]
        if atual.fim < limite:
            return None
        if atual.origem == "ocr":
            if atual.confianca < config.CONFIANCA_OCR_MINIMA:
                return None
            self.ocr.append(atual)
            if atual.confianca >= config.CONFIANCA_OCR_ALTA:
                return atual
            for audio in reversed(self.audio):
                if self.concordam(atual, audio):
                    return atual
        else:
            self.audio.append(atual)
            for ocr in reversed(self.ocr):
                if self.concordam(ocr, atual):
                    return ocr
        return None

    @staticmethod
    def concordam(ocr, audio):
        janela = config.JANELA_CONCORDANCIA
        return audio.inicio - janela <= ocr.inicio <= audio.fim + janela and chave(ocr.valor) == chave(audio.valor)


def carregar_area():
    if config.RECORTE is not None:
        area = config.RECORTE
        if len(area) != 4 or any(type(v) is not int for v in area):
            raise ValueError("RECORTE deve ter quatro números inteiros: X, Y, largura e altura.")
        if min(area[:2]) < 0 or min(area[2:]) < 2:
            raise ValueError("RECORTE inválido. Use X/Y positivos ou zero e dimensões maiores que 1.")
        return area, False
    try:
        area = json.loads(Path(config.ARQUIVO_AREA).read_text(encoding="utf-8"))["recorte"]
        x, y, largura, altura = area
        if (not all(type(v) in (float, int) and 0 <= v <= 1 for v in area)
                or min(largura, altura) <= 0 or max(x + largura, y + altura) > 1.000001):
            raise ValueError
        return area, True
    except FileNotFoundError as erro:
        return (0.0, 0.0, 1.0, 1.0), True
    except (ValueError, KeyError, TypeError) as erro:
        raise ValueError("A área salva é inválida. Execute selecionar_area.py novamente.") from erro


def limites_area(area, normalizada, largura, altura):
    x, y, dx, dy = area
    if normalizada:
        x1, y1 = round(x * largura), round(y * altura)
        x2, y2 = round((x + dx) * largura), round((y + dy) * altura)
    else:
        x1, y1, x2, y2 = x, y, x + dx, y + dy
    if x1 < 0 or y1 < 0 or x2 > largura or y2 > altura or min(x2 - x1, y2 - y1) < 2:
        raise ValueError(f"O recorte está fora do vídeo de {largura}×{altura}. Ajuste RECORTE ou refaça a seleção.")
    return x1, y1, x2, y2


class LeitorOCR:
    def __init__(self, padrao, area):
        os.environ.setdefault("FLAGS_use_mkldnn", "0")
        from paddleocr import PaddleOCR

        self.padrao = padrao
        self.area, self.normalizada = area
        self.motor = PaddleOCR(
            device="cpu", text_recognition_model_name=config.MODELO_OCR_LEITURA,
            text_detection_model_name="PP-OCRv5_mobile_det",
            enable_mkldnn=False, cpu_threads=2, use_doc_orientation_classify=False,
            use_doc_unwarping=False, use_textline_orientation=False,
        )

    def ler(self, img, instante):
        import cv2

        altura, largura = img.shape[:2]
        x1, y1, x2, y2 = limites_area(self.area, self.normalizada, largura, altura)
        recorte = img[y1:y2, x1:x2]
        escala = min(3, 1280 / (x2 - x1), max(1, 100 / (y2 - y1)))
        recorte = cv2.resize(recorte, None, fx=escala, fy=escala, interpolation=cv2.INTER_CUBIC)
        recorte = cv2.copyMakeBorder(recorte, 12, 12, 12, 12, cv2.BORDER_REPLICATE)
        candidatos = {}
        for item in self.motor.predict(recorte):
            textos = item["rec_texts"]
            scores = item["rec_scores"]
            caixas = item["rec_boxes"]
            linhas = []
            for texto, score, caixa in zip(textos, scores, caixas):
                x, y, _, base = map(int, caixa)
                meio = (y + base) / 2
                linha = next((l for l in linhas if abs(l[0] - meio) <= (base - y) * 0.45), None)
                if linha is None:
                    linha = (meio, [])
                    linhas.append(linha)
                linha[1].append((x, texto, float(score)))
            for _, linha in linhas:
                ordenada = sorted(linha)
                texto = " ".join(p[1] for p in ordenada)
                score = min(p[2] for p in ordenada)
                if score < config.CONFIANCA_OCR_MINIMA:
                    continue
                for valor, premio in resultados_com_premio(texto, self.padrao):
                    k = chave(valor)
                    if k not in candidatos or candidatos[k].confianca < score:
                        candidatos[k] = Deteccao(valor, "ocr", instante, instante, score, premio)
        # Um recorte ambíguo não confirma nenhum dos resultados.
        return list(candidatos.values()) if len(candidatos) == 1 else []


class Transcritor:
    def __init__(self, padrao):
        from voice_runtime import preparar_voz

        _, WhisperModel = preparar_voz()

        self.padrao = padrao
        self.motor = WhisperModel(config.MODELO_WHISPER, device="cpu", compute_type="int8", cpu_threads=3)

    def ler(self, bloco, inicio):
        segmentos, _ = self.motor.transcribe(
            bloco, language=config.IDIOMA_AUDIO, beam_size=2, vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 300},
            condition_on_previous_text=False,
        )
        segmentos = list(segmentos)
        if segmentos:
            texto = " ".join(s.text for s in segmentos)
            for valor in resultados(texto, self.padrao, falado=True):
                yield Deteccao(valor, "audio", inicio + segmentos[0].start, inicio + segmentos[-1].end)
