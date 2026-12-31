"""Confere a decodificação das mídias locais da Kyara com ffprobe, sem abrir a central."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PHOTOS = {".jpg": "jpeg_pipe", ".jpeg": "jpeg_pipe", ".png": "png_pipe", ".webp": "webp_pipe"}
FORMATS = {**PHOTOS, ".ico": "ico", ".wav": "wav", ".mp3": "mp3", ".webm": "webm", ".mp4": "mp4"}


def bundled():
    # Uma lista explícita também detecta a remoção acidental de uma ilustração.
    for number in range(1, 26):
        yield ROOT / f"web/bichos/{number:02}.png"
    yield ROOT / "web/bingo.wav"
    yield ROOT / "installer/Kyara.ico"
    yield ROOT / "checks/fixtures/reprise/federal-look-20261223.png"


def inspect(path):
    if not path.is_file():
        raise ValueError("arquivo local não encontrado")
    suffix = path.suffix.lower()
    audio = suffix in (".mp3", ".wav")
    fmt = FORMATS.get(suffix)
    if not suffix and path.parent.name == "musica":
        # As faixas já importadas no perfil são salvas sem extensão.
        fmt, audio = "mp3,wav", True
    if not fmt:
        raise ValueError("extensão não reconhecida")
    size = path.stat().st_size
    if not size:
        raise ValueError("arquivo vazio")
    if suffix in PHOTOS and size > 12 << 20:
        raise ValueError("foto acima de 12 MB para Meus Palpites")
    if audio and size > 48 << 20:
        raise ValueError("faixa acima de 48 MB para a espera")
    if suffix == ".mp4" and size > 4 << 20:
        raise ValueError("vídeo acima de 4 MB para importação pelo APK")

    # -count_frames exige decodificação, inclusive da última imagem do vídeo.
    command = ["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-format_whitelist", fmt,
               "-count_frames", "-of", "json", "-show_entries",
               "stream=codec_type,codec_name,nb_read_frames,width,height,channels,sample_rate:"
               "stream_disposition=attached_pic:format=duration"]
    if suffix in PHOTOS:
        # Trate nomes com % ou dígitos como um arquivo, nunca como sequência image2.
        command += ["-f", fmt, "-max_pixels", "24000000"]
    probe = subprocess.run(command + [str(path.resolve())], timeout=120, capture_output=True,
                           stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace")
    if probe.returncode or probe.stderr.strip():
        detail = probe.stderr.strip().splitlines()
        raise ValueError(detail[0] if detail else "falha de decodificação")
    data = json.loads(probe.stdout)
    streams = [s for s in data["streams"] if not s.get("disposition", {}).get("attached_pic")]
    kind = "audio" if audio else "video"
    tracks = [s for s in streams if s.get("codec_type") == kind]
    if not tracks or any(s.get("nb_read_frames") in (None, "0", "N/A") for s in tracks):
        raise ValueError("nenhum quadro decodificado na faixa esperada")
    first = tracks[0]
    codec = first["codec_name"]
    notes = []
    if audio:
        if fmt == "mp3" and codec != "mp3":
            raise ValueError("a faixa precisa usar o codec MP3")
        info = f"{codec}, {first['sample_rate']} Hz, {first['channels']} canais"
    else:
        width, height = first["width"], first["height"]
        if suffix in PHOTOS and width * height > 24_000_000:
            raise ValueError("foto acima de 24 megapixels para Meus Palpites")
        info = f"{codec}, {width}×{height}"
        if suffix == ".ico":
            info = ", ".join(f"{s['width']}×{s['height']}" for s in tracks)
        if suffix == ".webm":
            if codec not in ("vp8", "vp9", "av1"):
                raise ValueError("codec de vídeo incompatível com WebM")
            if any(s["codec_type"] == "audio" for s in streams):
                notes.append("a espera reproduz o vídeo sem som")
            if (width, height) != (624, 768):
                notes.append("o tamanho recomendado para a espera é 624×768")
    duration = data.get("format", {}).get("duration")
    if duration:
        info += f", {float(duration):.3f} s"
    return info, notes


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arquivos", nargs="*", type=Path,
                        help="fotos, ícones, faixas da espera, WebM ou MP4 do APK. Padrão: mídias do repositório.")
    args = parser.parse_args(argv)
    if not shutil.which("ffprobe"):
        parser.error("instale o FFmpeg com ffprobe no PATH")
    paths = args.arquivos or list(bundled())
    failures = 0
    for path in paths:
        label = path if args.arquivos else path.relative_to(ROOT)
        try:
            info, notes = inspect(path)
        except (ValueError, OSError, subprocess.TimeoutExpired) as error:
            failures += 1
            print(f"ERRO {label} — {error}", file=sys.stderr)
            continue
        print(f"OK {label} — {info}")
        for note in notes:
            print(f"AVISO {label} — {note}")
    print(f"{len(paths)} arquivo(s) analisado(s), {failures} erro(s).")
    return int(failures > 0)


if __name__ == "__main__":
    sys.exit(main())
