"""Testes locais usando os recursos da Kyara e vídeos sintéticos descartáveis."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

if __package__:
    from . import media
else:
    import media


class MediaTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)

    def test_bundled(self):
        with redirect_stdout(StringIO()):
            self.assertEqual(media.main([]), 0)

    def test_photo_formats(self):
        for suffix in (".jpg", ".webp"):
            with self.subTest(suffix=suffix):
                photo = self.folder / ("foto 100%" + suffix)
                subprocess.run(["ffmpeg", "-v", "error", "-i", str(media.ROOT / "web/bichos/01.png"),
                                "-frames:v", "1", "-update", "1", str(photo)], check=True, timeout=20)
                info, notes = media.inspect(photo)
                self.assertIn("256×246", info)
                self.assertFalse(notes)

    def test_profile_track_without_extension(self):
        track = self.folder / "musica" / ("A" * 26)
        track.parent.mkdir()
        shutil.copyfile(media.ROOT / "web/bingo.wav", track)
        info, notes = media.inspect(track)
        self.assertIn("48000 Hz", info)
        self.assertFalse(notes)

    def test_errors_do_not_interrupt_other_checks(self):
        fake = self.folder / "foto.png"
        shutil.copyfile(media.ROOT / "web/bingo.wav", fake)
        truncated = self.folder / "incompleta.png"
        truncated.write_bytes((media.ROOT / "web/bichos/01.png").read_bytes()[:60])
        files = [fake, truncated, self.folder / "ausente.webm", media.ROOT / "web/bingo.wav"]
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(media.main(list(map(str, files))), 1)
        self.assertEqual(err.getvalue().count("ERRO "), 3)
        self.assertIn("bingo.wav", out.getvalue())

    def test_upload_limits(self):
        for suffix, mb in [(".JPG", 12), (".wav", 48), (".mp4", 4)]:
            with self.subTest(suffix=suffix):
                file = self.folder / ("grande" + suffix)
                with file.open("wb") as stream:
                    stream.truncate((mb << 20) + 1)
                with self.assertRaisesRegex(ValueError, f"{mb} MB"):
                    media.inspect(file)

    def test_waiting_video(self):
        for size in ("624x768", "320x240"):
            with self.subTest(size=size):
                clip = self.folder / f"espera {size}.webm"
                subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                                f"color=size={size}:rate=5:duration=0.4", "-an",
                                "-c:v", "libvpx-vp9", "-pix_fmt", "yuv420p", str(clip)],
                               check=True, timeout=20)
                info, notes = media.inspect(clip)
                self.assertIn("vp9", info)
                self.assertEqual(bool(notes), size != "624x768")


if __name__ == "__main__":
    unittest.main()
