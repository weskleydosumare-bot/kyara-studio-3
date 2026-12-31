"""Confere as mídias da Kyara e, opcionalmente, o vídeo e a faixa de espera."""

import argparse
from pathlib import Path
import sys

import av
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]


def image_info(path):
    if path.suffix == ".ico":
        with Image.open(path, formats=["ICO"]) as icon:
            for size in icon.info["sizes"]:
                icon.ico.getimage(size).load()
            return f"ICO com {len(icon.info['sizes'])} tamanhos"

    with Image.open(path, formats=["PNG"]) as image:
        image.verify()
    # verify() confere os blocos do PNG. Reabrir permite decodificar os pixels.
    with Image.open(path) as image:
        image.load()
        if not image.convert("RGBA").getbbox():
            raise ValueError("imagem totalmente transparente")
        return f"PNG {image.width} × {image.height}"


def check_mp3_index(source, header, size):
    # O tamanho de Xing/Info começa no primeiro quadro MPEG, após a etiqueta ID3.
    offset = 0
    if header.startswith(b"ID3"):
        for digit in header[6:10]:
            offset = offset * 128 + digit
        offset += 10
        if header[3] == 4 and header[5] & 0x10:
            offset += 10  # Rodapé opcional do ID3v2.4.
    source.seek(offset)
    first = source.read(56)
    if len(first) < 4:
        raise ValueError("cabeçalho MP3 incompleto")
    mono = first[3] >> 6 == 3
    if first[1] & 0x18 == 0x18:  # MPEG-1
        side_info = 17 if mono else 32
    else:
        side_info = 9 if mono else 17
    index = first[4 + side_info:]
    if index[:4] in (b"Info", b"Xing"):
        flags = int.from_bytes(index[4:8], "big")
        if flags & 2:
            start = 12 if flags & 1 else 8
            declared = int.from_bytes(index[start:start + 4], "big")
            if offset + declared > size:
                raise ValueError("arquivo MP3 menor que o tamanho informado no índice")


def check_last_mp3_frame(packet, rate):
    # Sem índice, o decodificador ainda pode aceitar um quadro final incompleto.
    header = bytes(packet)[:3]
    if len(header) < 3:
        raise ValueError("último quadro MP3 incompleto")
    if header[1] & 0x18 == 0x18:
        bitrates = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0)
        scale = 144000
    else:
        bitrates = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0)
        scale = 72000
    bitrate = bitrates[header[2] >> 4]
    padding = (header[2] >> 1) & 1
    if packet.size < scale * bitrate // rate + padding:
        raise ValueError("último quadro MP3 truncado")


def audio_info(path):
    size = path.stat().st_size
    if size > 48 << 20:
        raise ValueError("a faixa excede 48 MB")
    with path.open("rb") as source:
        header = source.read(12)
        if header.startswith(b"RIFF") and header[8:] == b"WAVE":
            if int.from_bytes(header[4:8], "little") + 8 > size:
                raise ValueError("arquivo WAV truncado")
            container = "wav"
        elif path.suffix.lower() != ".wav" and (
            header.startswith(b"ID3") or int.from_bytes(header[:2], "big") & 0xFFE6 == 0xFFE2
        ):
            container = "mp3"
            check_mp3_index(source, header, size)
        else:
            raise ValueError("esperado um arquivo WAV ou MP3 válido")

        source.seek(0)
        with av.open(source, format=container) as media:
            if not media.streams.audio:
                raise ValueError("faixa de áudio ausente")
            track = media.streams.audio[0]
            samples = 0
            last = None
            for packet in media.demux(track):
                if packet.is_corrupt:
                    raise ValueError("pacote de áudio corrompido ou truncado")
                if packet.size:
                    last = packet
                samples += sum(frame.samples for frame in packet.decode())
            if not samples:
                raise ValueError("faixa sem amostras")
            if container == "mp3" and last is not None:
                check_last_mp3_frame(last, track.rate)
            channels = "mono" if track.channels == 1 else f"{track.channels} canais"
            return f"{container.upper()} · {track.rate} Hz · {channels} · {samples / track.rate:.2f} s"


def video_info(path):
    with path.open("rb") as source:
        header = source.read(256)
        if not header.startswith(b"\x1aE\xdf\xa3") or b"webm" not in header:
            raise ValueError("esperado um vídeo WebM para a espera")
        # O índice final pode desaparecer sem erro de decodificação. O tamanho
        # do Segment em EBML tem largura variável e pode ser desconhecido.
        segment = header.find(b"\x18\x53\x80\x67")
        if segment >= 0:
            start = segment + 4
            if start >= len(header) or not header[start]:
                raise ValueError("tamanho do segmento WebM inválido")
            width = 9 - header[start].bit_length()
            mask = (1 << (7 * width)) - 1
            length = int.from_bytes(header[start:start + width], "big") & mask
            if length != mask and start + width + length > path.stat().st_size:
                raise ValueError("segmento WebM truncado")
        source.seek(0)
        with av.open(source, format="webm") as media:
            if not media.streams.video:
                raise ValueError("nenhuma faixa de vídeo")
            video = media.streams.video[0]
            if video.codec_context.name not in {"vp8", "vp9", "av1"}:
                raise ValueError("use VP8, VP9 ou AV1 no WebM")
            frames = sum(1 for _ in media.decode(video))
            if not frames:
                raise ValueError("vídeo sem quadros")
            audio = "áudio ignorado na espera" if media.streams.audio else "sem áudio"
            return f"WebM {video.codec_context.name} · {video.width} × {video.height} · {frames} quadros · {audio}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, help="vídeo de espera em WebM")
    parser.add_argument("--faixa", type=Path, help="faixa de espera em MP3 ou WAV, até 48 MB")
    args = parser.parse_args()

    checks = [(ROOT / "web/bichos" / f"{index:02d}.png", image_info) for index in range(1, 26)]
    checks.append((ROOT / "installer/Kyara.ico", image_info))
    checks.append((ROOT / "checks/fixtures/reprise/federal-look-20261223.png", image_info))
    checks.append((ROOT / "web/bingo.wav", audio_info))
    if args.video:
        checks.append((args.video, video_info))
    if args.faixa:
        checks.append((args.faixa, audio_info))

    av.logging.set_level(av.logging.ERROR)
    av.logging.set_skip_repeated(False)
    failures = 0
    for path, inspect in checks:
        try:
            if not path.is_file():
                raise ValueError("arquivo ausente")
            # O FFmpeg pode entregar os quadros iniciais e apenas registrar a falha no final.
            with av.logging.Capture() as errors:
                details = inspect(path)
            if errors:
                raise ValueError(errors[0][2].strip())
            print(f"OK · {path.name} · {details}")
        except (OSError, ValueError, SyntaxError, av.FFmpegError, Image.DecompressionBombError) as exc:
            failures += 1
            print(f"ERRO · {path.name} · {exc}", file=sys.stderr)
    print(f"{len(checks)} mídias verificadas · {failures} falha(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
