"""Prepara células do placar para uma segunda leitura local."""

from io import BytesIO
from collections import OrderedDict
import hashlib
import os
import re
from pathlib import Path
import shutil
import subprocess
import threading


PORTABLE_TESSERACT = Path(__file__).resolve().parent / "tesseract"


def white_cell(image):
    """Campo numérico branco, sem tinta no centro; mantém bordas fora do teste."""
    import cv2
    if image.size == 0:
        return False
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    h,w = gray.shape
    center = gray[h//3:max(h//3+1,2*h//3), w//3:max(w//3+1,2*w//3)]
    if not (center.size and center.min()>235 and int(center.max())-int(center.min())<12
            and (gray>235).mean()>.5):
        return False
    # O fundo fora de uma célula arredondada toca a borda do recorte.
    # Um zero continua contendo tinta interna, mesmo com o centro branco.
    count,_,stats,_=cv2.connectedComponentsWithStats((gray<225).astype('uint8'),8)
    for x,y,width,height,area in stats[1:count]:
        if area and x>0 and y>0 and x+width<w and y+height<h:
            return False
    return True


class CellReader:
    """Cache limitado da inferência; os cabeçalhos exigem pixels idênticos."""
    def __init__(self,predict,limit=256,confidence=.95):
        self.predict,self.limit,self.confidence=predict,limit,confidence
        self.cache=OrderedDict()
        self.lock=threading.Lock()

    def __call__(self,images,batch_size,*,numeric=()):
        import cv2
        numeric=set(numeric)
        output=[None]*len(images)
        pending=OrderedDict()
        with self.lock:
            for index,image in enumerate(images):
                digits=index in numeric
                if digits and white_cell(image):
                    output[index]=('',0)
                    continue
                if digits:
                    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY) if image.ndim==3 else image
                    # Dois níveis preservam traços fracos e toleram variações
                    # de cor da compressão. Não são usados em datas ou títulos.
                    pixels=(gray<128).astype('uint8')+2*(gray<224).astype('uint8')
                    contrast=(round(float(gray.mean())/4),round(float(gray.std())/4))
                else:
                    pixels=image
                    contrast=None
                key=(digits,image.shape,contrast,hashlib.blake2s(pixels.tobytes()).digest())
                if key in self.cache:
                    output[index]=self.cache[key]
                    self.cache.move_to_end(key)
                else:
                    pending.setdefault(key,[]).append(index)
            if pending:
                representatives=[images[indices[0]] for indices in pending.values()]
                values=self.predict(representatives,min(batch_size,len(representatives)))
                for (key,indices),value in zip(pending.items(),values):
                    for index in indices:output[index]=value
                    text,score=value
                    if score>=self.confidence and (not key[0] or re.fullmatch(r'[0-9]{1,5}(?:[.,][0-9]{3})?',text)):
                        self.cache[key]=value
                        while len(self.cache)>self.limit:self.cache.popitem(last=False)
            return [value if value is not None else ('',0) for value in output]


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


def _tesseract_page(image):
    """Uniformiza a altura da tinta mesmo quando a célula tem muito espaço em branco."""
    import cv2
    from PIL import Image, ImageOps

    _, _, stats, _ = cv2.connectedComponentsWithStats((image < 128).astype('uint8'))
    # Ignore linhas verticais da grade. O maior dígito define a escala,
    # sem ampliar mais de 2 vezes fragmentos pequenos ou o ponto dos milhares.
    height = max((h for _, _, w, h, _ in stats[1:] if w * 6 >= h), default=0)
    if height >= 12 and height != 24:
        scale = 24 / height
        interpolation = cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=interpolation)
    return ImageOps.expand(Image.fromarray(image), border=5, fill=255)


def recognize_digits(executable, images):
    """Obtém um resultado por célula, inclusive quando uma página fica em branco."""
    pages = [_tesseract_page(image) for image in images]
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

    def __init__(self, raw, get_images, predict, reserve, *, numeric=()):
        self.raw = raw
        self.get_images = get_images
        self.predict = predict
        self.reserve = reserve
        self.images = None
        self.prepared = {}
        self.paddle = {}
        self.digits = {}
        self.numeric = set(numeric)

    def crops(self, indices):
        if self.images is None:
            self.images = self.get_images()
        for index in indices:
            if index not in self.prepared:
                image=self.images[index]
                self.prepared[index] = None if index in self.numeric and white_cell(image) else prepare_crop(image)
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
