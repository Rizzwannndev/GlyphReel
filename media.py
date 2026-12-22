"""Local image loading and streaming FFmpeg video I/O."""

import json
import subprocess
import sys
from collections.abc import Iterable, Iterator
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from ascii_art import CELL


def flatten(image: Image.Image, invert: bool) -> Image.Image:
    """Composite transparent pixels onto the sparse end of the character ramp."""
    gray = Image.new("L", image.size, 255 if invert else 0)
    gray.paste(image.convert("L"), mask=image.getchannel("A"))
    return gray


def load_image(path: Path, invert: bool) -> Image.Image | None:
    """Return a still image, leaving moving media to FFmpeg."""
    try:
        source = Image.open(path)
    except UnidentifiedImageError:
        return None
    with source:
        # Pillow recognizes MPEG headers but cannot decode their pixels.
        if source.format == "MPEG" or getattr(source, "is_animated", False):
            return None
        image = ImageOps.exif_transpose(source)
        if "A" in image.getbands() or "transparency" in image.info:
            return flatten(image.convert("RGBA"), invert)
        return image.convert("L")


def video_info(path: Path) -> tuple[float, Fraction]:
    probe = subprocess.run(
        [
            "ffprobe", "-v", "error", "-protocol_whitelist", "file",
            "-select_streams", "V:0", "-show_entries",
            "stream=width,height,display_aspect_ratio,avg_frame_rate,r_frame_rate:"
            "stream_side_data=rotation:stream_tags=rotate",
            "-of", "json", str(path),
        ],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if probe.returncode or not (streams := json.loads(probe.stdout).get("streams")):
        raise ValueError("No readable image or video stream. Check the file and codec.")
    stream = streams[0]
    if not stream.get("width") or not stream.get("height"):
        raise ValueError("Cannot determine the video dimensions.")
    try:
        aspect = float(Fraction(stream["display_aspect_ratio"].replace(":", "/")))
        if aspect <= 0:
            raise ValueError("Invalid display aspect ratio")
    except (KeyError, ValueError, ZeroDivisionError):
        aspect = stream["width"] / stream["height"]
    rotation = float(stream.get("tags", {}).get("rotate", 0))
    for item in stream.get("side_data_list", []):
        rotation = item.get("rotation", rotation)
    if round(rotation / 90) % 2:
        aspect = 1 / aspect

    for key in ("avg_frame_rate", "r_frame_rate"):
        try:
            rate = Fraction(stream[key])
        except (KeyError, ValueError, ZeroDivisionError):
            continue
        if rate > 0:
            return aspect, min(rate, Fraction(30))
    return aspect, Fraction(24)


def video_frames(
    path: Path, size: tuple[int, int], fps: Fraction, invert: bool
) -> Iterator[Image.Image]:
    width, height = size
    # Downscale before crossing the pipe. Keep alpha for transparent animations.
    frame_bytes = width * height * 2
    filters = f"fps={fps}:eof_action=pass,scale={width}:{height}:flags=lanczos,format=ya8"
    command = [
        "ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file",
        "-i", str(path), "-map", "0:V:0", "-vf", filters, "-f", "rawvideo", "pipe:1",
    ]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as decoder:
        try:
            count = 0
            while data := decoder.stdout.read(frame_bytes):
                if len(data) != frame_bytes:
                    raise ValueError("Incomplete video frame.")
                count += 1
                yield flatten(Image.frombytes("LA", size, data), invert)
            if decoder.wait() or not count:
                raise ValueError("FFmpeg could not decode the video.")
        finally:
            if decoder.poll() is None:
                decoder.kill()


def save_video(
    source: Path, output: Path, size: tuple[int, int], fps: Fraction, frames: Iterable[np.ndarray]
) -> None:
    width, height = size
    command = [
        "ffmpeg", "-v", "error", "-stats" if sys.stderr.isatty() else "-nostats",
        "-nostdin", "-n",
        "-f", "rawvideo", "-pixel_format", "gray", "-framerate", str(fps),
        "-video_size", f"{width * CELL[0]}x{height * CELL[1]}", "-i", "pipe:0",
        "-protocol_whitelist", "file", "-i", str(source),
        "-map", "0:v:0", "-map", "1:a:0?", "-c:a", "aac", "-af", "apad", "-shortest",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(output),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        try:
            for frame in frames:
                encoder.stdin.write(frame)
            encoder.stdin.close()
            if encoder.wait():
                raise ValueError("MP4 export failed. Check FFmpeg's H.264 and AAC support.")
        finally:
            if encoder.poll() is None:
                encoder.kill()
