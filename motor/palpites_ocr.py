"""Extrai texto de listas locais sem iniciar o leitor da live ou o OBS."""
import json
import re
import sys

import cv2
import numpy as np


def line_images(image):
    height, width = image.shape[:2]
    scale = min(1, 1800 / max(width, height))
    if scale < 1:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    if np.median(grey) < 128:
        grey = 255 - grey
    _, ink = cv2.threshold(grey, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    width = grey.shape[1]
    ruling = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, max(40, width // 3)), np.uint8))
    ink = cv2.subtract(ink, ruling)
    active = np.flatnonzero(np.count_nonzero(ink, axis=1) >= 3)
    if len(active) == 0:
        return []
    lines = np.split(active, np.flatnonzero(np.diff(active) > 4) + 1)
    boxes = []
    for line in lines:
        top, bottom = int(line[0]), int(line[-1]) + 1
        if not 7 <= bottom - top <= 160:
            continue
        columns = np.flatnonzero(np.any(ink[top:bottom], axis=0))
        left, right = int(columns[0]), int(columns[-1]) + 1
        if right - left < 9:
            continue
        crop = grey[max(0, top - 2):bottom + 2, max(0, left - 2):right + 2]
        padded = cv2.copyMakeBorder(crop, 8, 8, 10, 10, cv2.BORDER_CONSTANT, value=255)
        boxes.append(cv2.cvtColor(padded, cv2.COLOR_GRAY2BGR))
    if len(boxes) > 120:
        raise ValueError("Há linhas demais nesta imagem. Divida a lista em partes.")
    return boxes


class LocalReader:
    def __init__(self):
        self.board = None

    def read(self, image):
        rows = line_images(image)
        if not rows:
            return ""
        if self.board is None:
            from voice_runtime import preparar_voz
            preparar_voz()
            from board import Board
            self.board = Board()
        text = []
        for start in range(0, len(rows), 12):
            predictions = self.board.predict(rows[start:start + 12], 12)
            text.extend(label for label, score in predictions if score >= .90)
        return "\n".join(text)


def pdf_text(path, reader):
    import pypdfium2 as pdfium

    blocks = []
    with pdfium.PdfDocument(path) as document:
        if len(document) > 15:
            raise ValueError("O PDF deve ter até 15 páginas.")
        for page in document:
            try:
                text_page = page.get_textpage()
                try:
                    text = text_page.get_text_bounded()
                finally:
                    text_page.close()
                if not re.search(r"\b\d{2,4}\b", text):
                    width, height = page.get_size()
                    bitmap = page.render(scale=min(2.5, 1800 / max(width, height)))
                    try:
                        rgb = np.asarray(bitmap.to_pil().convert("RGB"))
                        text = reader.read(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
                    finally:
                        bitmap.close()
                blocks.append(text)
            finally:
                page.close()
    return "\n".join(blocks)


def run(motor, path, mime):
    sys.path.insert(0, motor)
    reader = LocalReader()
    if mime == "application/pdf":
        return pdf_text(path, reader)
    frame = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise ValueError("A foto não pôde ser aberta.")
    return reader.read(frame)


if __name__ == "__main__":
    try:
        result = {"Text": run(*sys.argv[1:])}
    except ValueError as exc:
        result = {"Error": str(exc)}
    print("KYARA_PALPITES " + json.dumps(result, ensure_ascii=True), flush=True)
