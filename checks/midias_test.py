"""Exercita o verificador com silêncio e quadros sintéticos em arquivos temporários."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import av

from validar_midias import audio_info, main


def write_silence(path, codec, options=None):
    with av.open(str(path), "w", options=options) as output:
        track = output.add_stream(codec, rate=16000)
        track.layout = "mono"
        frame = av.AudioFrame(format="s16", layout="mono", samples=16000)
        frame.sample_rate = 16000
        for plane in frame.planes:
            plane.update(bytes(plane.buffer_size))
        output.mux(track.encode(frame))
        output.mux(track.encode())


def write_webm(path):
    with av.open(str(path), "w") as output:
        video = output.add_stream("libvpx-vp9", rate=12)
        video.width, video.height = 96, 64
        video.pix_fmt = "yuv420p"
        for index in range(12):
            frame = av.VideoFrame(96, 64, "yuv420p")
            for plane in frame.planes:
                plane.update(bytes([index * 12]) * plane.buffer_size)
            output.mux(video.encode(frame))
        output.mux(video.encode())


class MediaTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_indexed_mp3_rejects_truncated_file(self):
        path = self.folder / "faixa.mp3"
        write_silence(path, "libmp3lame")
        self.assertIn("MP3", audio_info(path))
        data = path.read_bytes()
        for cut in (1, len(data) // 2):
            with self.subTest(cut=cut):
                path.write_bytes(data[:-cut])
                with self.assertRaisesRegex(ValueError, "índice"):
                    audio_info(path)

    def test_unindexed_mp3_rejects_partial_last_frame(self):
        path = self.folder / "sem-indice.mp3"
        write_silence(path, "libmp3lame", {"write_xing": "0"})
        self.assertIn("MP3", audio_info(path))
        path.write_bytes(path.read_bytes()[:-1])
        with self.assertRaisesRegex(ValueError, "quadro MP3"):
            audio_info(path)

    def test_truncated_wav_even_after_riff_size_is_updated(self):
        path = self.folder / "faixa.wav"
        write_silence(path, "pcm_s16le")
        self.assertIn("WAV", audio_info(path))
        data = bytearray(path.read_bytes()[:-1000])
        path.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "WAV truncado"):
            audio_info(path)
        data[4:8] = (len(data) - 8).to_bytes(4, "little")
        path.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "pacote de áudio"):
            audio_info(path)

    def test_webm_cli_rejects_repeated_truncation(self):
        path = self.folder / "espera.webm"
        write_webm(path)
        data = path.read_bytes()
        self.addCleanup(av.logging.set_level, av.logging.get_level())
        self.addCleanup(av.logging.set_skip_repeated, av.logging.get_skip_repeated())
        # Tamanho desconhecido, como em um fluxo WebM ao vivo. Neste caso é
        # o decodificador que deve registrar cada corte dentro de um quadro.
        segment = data.index(b"\x18\x53\x80\x67") + 4
        width = 9 - data[segment].bit_length()
        unknown = ((1 << (7 * width + 1)) - 1).to_bytes(width, "big")
        stream = data[:segment] + unknown + data[segment + width:]
        with av.open(str(path)) as media:
            last = [p for p in media.demux(video=0) if p.size][-1]
        partial = stream[:last.pos + last.size // 2]
        for expected, payload in [(0, data), (1, data[:-17]), (0, stream), (1, partial), (1, partial)]:
            path.write_bytes(payload)
            errors = StringIO()
            with patch.object(sys, "argv", ["validar_midias.py", "--video", str(path)]):
                with redirect_stdout(StringIO()), redirect_stderr(errors):
                    self.assertEqual(main(), expected, errors.getvalue())
            if expected:
                self.assertIn(path.name, errors.getvalue())


if __name__ == "__main__":
    unittest.main()
