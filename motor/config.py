"""Ajustes da Kyara. A central mantém este arquivo ao reiniciar.
Mantenha MODO_PLACAR=False para Rio e LOOK. True usa o padrão genérico.
"""
MODO_PLACAR = False
import os
from pathlib import Path

PASTA = Path(__file__).resolve().parent

# URL do canal, do canal com /live, ou URL da transmissão individual.
URL_LIVE = "https://www.youtube.com/@BomPalpiteOficial/live"
INTERVALO_LIVE = 15
CAPTURA_ISOLADA = True  # No Windows, mantém a captura independente da inferência.

# (X, Y, largura, altura) em pixels do vídeo, a partir do canto superior esquerdo.
# None exige que selecionar_area.py salve a área. Se definido, tem prioridade.
RECORTE = None
ARQUIVO_AREA = PASTA / "area.json"
ARQUIVO_ENVIOS = PASTA / "resultados.sqlite3"

# Exemplo genérico: "Resultado: 42" ou "Placar: 2 x 1".
# O grupo "resultado" é mostrado no OBS. O texto é normalizado (minúsculas e sem acentos).
PADRAO = r"\b(?:(?P<premio>[1-7])\s*(?:o|º|°)?\s*premio\s*[:=\-]?\s*)?(?:resultado|placar)\b\s*(?:(?:e|foi)\b|[:=\-])?\s*(?P<resultado>\d{1,4}(?:\s*(?:x|×|a)\s*\d{1,4})?)(?![\w/]|[.,]\d|\s*[%x×]|\s+a\s+\d)"
MODELO_OCR_LEITURA = "latin_PP-OCRv5_mobile_rec"
IDIOMA_AUDIO = "pt"
MODELO_WHISPER = "base"
CONFIANCA_OCR_MINIMA = 0.72
CONFIANCA_OCR_ALTA = 0.95
JANELA_CONCORDANCIA = 1.5  # segundos na linha do tempo do vídeo
INTERVALO_OCR = 0.75  # segundos entre quadros analisados
SEGUNDOS_AUDIO = 3
ATRASO_MAXIMO = 15  # descarta inferências que ficaram antigas

OBS_HOST = "127.0.0.1"
OBS_PORTA = 4455
OBS_SENHA = os.environ.get("OBS_WEBSOCKET_PASSWORD", "")  # ou informe "sua senha" aqui
OBS_FONTE = "Texto_Resultado"
OBS_EXECUTAVEL = ""  # opcional, exemplo: r"C:\Program Files\obs-studio\bin\64bit\obs64.exe"
INTERVALO_OBS = 3

ALERTA_WAV = ""  # opcional, informe um .wav, ex.: "alerta.wav"
FFMPEG = "ffmpeg"  # também aceita o caminho completo para ffmpeg.exe
