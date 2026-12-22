import io
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from ascii_art import DEFAULT_CHARS, Renderer, as_text, grid_size
from main import arguments, convert, staged_output
from media import load_image


class AsciiTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def run_cli(self, *args):
        with (
            patch("sys.argv", ["main.py", *map(str, args)]),
            redirect_stdout(io.StringIO()) as out,
            redirect_stderr(io.StringIO()),
        ):
            convert(arguments())
        return out.getvalue()

    def test_all_byte_values_and_ansi_agree(self):
        gray = Image.frombytes("L", (256, 1), bytes(range(256)))
        renderer = Renderer(DEFAULT_CHARS, False)
        art = renderer.render(gray)
        text = as_text(art)
        self.assertEqual(text[0], " ")
        self.assertEqual(text[-2], "@")
        self.assertEqual(set(text[:-1]), set(DEFAULT_CHARS))
        self.assertEqual(re.sub(r"\x1b\[[0-9;]*m", "", renderer.terminal(art)), text)
        with self.assertRaises(ValueError):
            Renderer(" \x1b@", False)

    def test_format_only_saves_beside_source(self):
        source = self.folder / "vid.mp4"
        for entry in ("mp4", ".mp4", "MP4"):
            with patch("sys.argv", ["main.py"]), patch("builtins.input", side_effect=[str(source), entry]):
                self.assertEqual(arguments().output, self.folder / "vid_ascii.mp4")
        (self.folder / "vid_ascii.mp4").touch()
        with patch("sys.argv", ["main.py", str(source), "-o", "mp4"]):
            self.assertEqual(arguments().output, self.folder / "vid_ascii_2.mp4")

    def test_terminal_bounds(self):
        self.assertEqual(grid_size(16 / 9, 160), (160, 45))
        self.assertEqual(grid_size(0.5, 120, 20), (20, 20))
        self.assertEqual(grid_size(100, 1, 1), (1, 1))

    def test_mpeg_sequence_header_goes_to_video_decoder(self):
        source = self.folder / "video.m2v"
        source.write_bytes(bytes.fromhex("000001b328016833ffffe018000001b5148a00010000000001b8000800400000"))
        self.assertIsNone(load_image(source, False))

    def test_alpha_and_inversion(self):
        path = self.folder / "transparent.png"
        image = Image.new("RGBA", (3, 1))
        image.putdata([(255, 255, 255, 0), (0, 0, 0, 255), (255, 255, 255, 255)])
        image.save(path)
        self.assertEqual(self.run_cli(path, "-w", 3), "  @\n")
        self.assertEqual(self.run_cli(path, "-w", 3, "--invert"), " @ \n")

    def test_exif_and_image_exports(self):
        source = self.folder / "portrait photo.jpg"
        exif = Image.Exif()
        exif[274] = 6
        Image.new("RGB", (40, 20), "white").save(source, exif=exif)
        self.assertEqual(load_image(source, False).size, (20, 40))
        txt, png = self.folder / "art.txt", self.folder / "art.png"
        self.run_cli(source, "-w", 8, "-o", txt, "--chars", " *")
        self.assertEqual(txt.read_text(), ("********\n" * 8))
        self.run_cli(source, "-w", 8, "-o", png)
        with Image.open(png) as result:
            self.assertEqual(result.size, (80, 160))
            self.assertEqual(result.getextrema(), (0, 255))
        with self.assertRaises(FileExistsError):
            self.run_cli(source, "-o", txt)
        self.assertEqual(txt.read_text(), ("********\n" * 8))

    def test_cancelled_export_does_not_publish(self):
        output = self.folder / "interrupted.mp4"
        with self.assertRaises(KeyboardInterrupt):
            with staged_output(output) as temp:
                temp.write_bytes(b"partial")
                raise KeyboardInterrupt
        self.assertEqual(list(self.folder.iterdir()), [])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
    def test_transparent_animation_and_silent_mp4(self):
        source = self.folder / "animation.gif"
        output = self.folder / "silent.mp4"
        first = Image.new("RGBA", (40, 20))
        first.paste("white", (0, 0, 20, 20))
        first.save(
            source, save_all=True, append_images=[first.transpose(Image.Transpose.FLIP_LEFT_RIGHT)],
            duration=200, disposal=2,
        )
        preview = self.run_cli(source, "-w", 16).splitlines()
        self.assertEqual(len(preview), 8)
        self.assertEqual((preview[0][0], preview[0][-1]), ("@", " "))
        self.assertEqual((preview[-1][0], preview[-1][-1]), (" ", "@"))
        self.run_cli(source, "-w", 16, "-o", output)
        self.assertEqual(self.streams(output)[0]["nb_frames"], "2")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
    def test_mp4_with_audio_and_rate_conversion(self):
        source = self.folder / "sample video.mp4"
        output = self.folder / "converted.mp4"
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=10:d=1",
            "-f", "lavfi", "-i", "sine=d=0.5", "-c:v", "libx264", "-c:a", "aac", str(source),
        ], check=True)
        self.run_cli(source, "-w", 32, "--fps", 5, "-o", output)
        video, audio = self.streams(output)
        self.assertEqual((video["codec_name"], audio["codec_name"]), ("h264", "aac"))
        self.assertEqual((video["width"], video["height"]), (320, 180))
        self.assertEqual(video["nb_frames"], "5")
        self.assertAlmostEqual(float(video["duration"]), 1.0, places=2)

    @staticmethod
    def streams(path):
        data = subprocess.check_output([
            "ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)
        ])
        return json.loads(data)["streams"]
