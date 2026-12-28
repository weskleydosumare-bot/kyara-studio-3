"""Prepara células do placar para uma segunda leitura local."""

from io import BytesIO
import os
from pathlib import Path
import shutil
import subprocess


PORTABLE_TESSERACT = Path(__file__).resolve().parent / "tesseract"


def prepare_crop(image):
    import cv2
    import numpy as np

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    edge = np.concatenate((gray[0], gray[-1], gray[:, 0], gray[:, -1]))
    low, high = np.percentile(gray, (2, 98))
    if high - low < 18:
        return None
    gray = ((gray.astype(np.float32) - low) * (255 / (high - low))).clip(0, 255).astype(np.uint8)
    if np.median(edge) < (low + high) / 2:
        gray = cv2.bitwise_not(gray)
    scale = max(1.0, min(3.0, 60 / gray.shape[0]))
    gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    return cv2.copyMakeBorder(gray, 5, 5, 7, 7, cv2.BORDER_CONSTANT, value=255)


def find_tesseract():
    if os.name == "nt":
        bundled = PORTABLE_TESSERACT / "tesseract.exe"
        if bundled.is_file() and (PORTABLE_TESSERACT / "tessdata" / "eng.traineddata").is_file():
            return str(bundled)
    executable = shutil.which("tesseract")
    if executable:
        return executable
    if os.name == "nt":
        for key in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
            root = os.environ.get(key)
            if root:
                candidate = Path(root) / "Tesseract-OCR" / "tesseract.exe"
                if candidate.is_file():
                    return str(candidate)
    return None


def recognize_digits(executable, images):
    """Obtém um resultado por célula, inclusive quando uma página fica em branco."""
    from PIL import Image

    pages = [Image.fromarray(image) for image in images]
    buffer = BytesIO()
    pages[0].save(buffer, format="TIFF", save_all=True, append_images=pages[1:])
    command = [executable, "stdin", "stdout", "-l", "eng", "--psm", "7", "--dpi", "150",
               "-c", "tessedit_char_whitelist=0123456789."]
    if Path(executable) == PORTABLE_TESSERACT / "tesseract.exe":
        command += ["--tessdata-dir", str(PORTABLE_TESSERACT / "tessdata")]
    # A abertura do processo conta no prazo, além da leitura de cada página.
    timeout = min(3.5, 1.0 + 0.20 * len(images))
    try:
        result = subprocess.run(
            command, input=buffer.getvalue(), capture_output=True, check=True,
            timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env={**os.environ, "OMP_THREAD_LIMIT": "1"},
        )
    except (OSError, subprocess.SubprocessError):
        return []
    outputs = result.stdout.decode("utf-8", errors="replace").split("\f")
    if len(outputs) == len(images) + 1 and not outputs[-1].strip():
        outputs.pop()
    if len(outputs) != len(images):
        return []
    return [(value.strip(), .90) for value in outputs]


class CropReads:
    """Reaproveita as células quando o mesmo quadro tem várias rodadas candidatas."""

    def __init__(self, raw, get_images, predict, reserve):
        self.raw = raw
        self.get_images = get_images
        self.predict = predict
        self.reserve = reserve
        self.images = None
        self.prepared = {}
        self.paddle = {}
        self.digits = {}

    def crops(self, indices):
        if self.images is None:
            self.images = self.get_images()
        for index in indices:
            if index not in self.prepared:
                self.prepared[index] = prepare_crop(self.images[index])
        return [index for index in indices if self.prepared[index] is not None]

    def retry(self, indices):
        if not indices:
            return {}
        import cv2

        missing = self.crops([i for i in indices if i not in self.paddle])
        if missing:
            images = [cv2.cvtColor(self.prepared[i], cv2.COLOR_GRAY2BGR) for i in missing]
            self.paddle.update(zip(missing, self.predict(images, len(images))))
        return {i: self.paddle[i] for i in indices if i in self.paddle}

    def fallback(self, indices):
        missing = self.crops([i for i in indices if i not in self.digits]) if indices else []
        if missing:
            self.digits.update(dict.fromkeys(missing, ("", 0)))
            self.digits.update(zip(missing, self.reserve([self.prepared[i] for i in missing])))
        return {i: self.digits[i] for i in indices if i in self.digits}
