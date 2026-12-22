"""Preview ASCII art in a terminal or export it to a local file."""

import argparse
import os
import shutil
import sys
import tempfile
import time
from collections.abc import Iterable, Iterator
from contextlib import closing, contextmanager
from fractions import Fraction
from pathlib import Path

from PIL import Image

from ascii_art import DEFAULT_CHARS, Renderer, as_text, grid_size
from media import load_image, save_video, video_frames, video_info


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path, help="image or video path")
    parser.add_argument(
        "-o", "--output", type=Path,
        help="save using a filename or format (txt/png for images, mp4 for video)",
    )
    parser.add_argument("-w", "--width", type=int, help="columns (default: fit terminal or export at 160)")
    parser.add_argument("--fps", type=int, help="video frames per second (default: source rate up to 30)")
    parser.add_argument("--invert", action="store_true", help="use spaces for white instead of black")
    parser.add_argument("--chars", default=DEFAULT_CHARS, help="printable characters from sparse to dense")
    args = parser.parse_args()
    if args.width is not None and not 1 <= args.width <= 500:
        parser.error("--width must be between 1 and 500")
    if args.fps is not None and not 1 <= args.fps <= 60:
        parser.error("--fps must be between 1 and 60")
    if not args.source:
        name = input("Image or video path: ").strip().strip("\"'")
        if not name:
            parser.error("Please enter a file path.")
        args.source = Path(name)
        if not args.output:
            destination = input("Save as a filename or format (txt/png for images, mp4 for video), or Enter to preview: ")
            destination = destination.strip().strip("\"'")
            if destination:
                args.output = Path(destination)
    if args.output:
        ext = str(args.output).lower().removeprefix(".")
        if ext in {"txt", "png", "mp4"}:
            source = args.source.expanduser()
            args.output = source.with_name(f"{source.stem}_ascii.{ext}")
            number = 2
            while args.output.exists():
                args.output = source.with_name(f"{source.stem}_ascii_{number}.{ext}")
                number += 1
    return args


@contextmanager
def staged_output(output: Path) -> Iterator[Path]:
    """Publish only complete exports and never replace an existing file."""
    if output.exists():
        raise FileExistsError(f"Already exists: {output}. Choose a new filename.")
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        temp = Path(folder) / ("art" + output.suffix)
        yield temp
        if os.name == "nt":
            temp.rename(output)
        else:
            os.link(temp, output)


@contextmanager
def terminal_mode() -> Iterator[None]:
    """Enable ANSI cursor movement and shading in the Windows console."""
    if os.name != "nt":
        yield
        return
    import ctypes

    kernel = ctypes.windll.kernel32
    kernel.GetStdHandle.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(kernel.GetStdHandle(-11))
    mode = ctypes.c_ulong()
    if not kernel.GetConsoleMode(handle, ctypes.byref(mode)) or not kernel.SetConsoleMode(
        handle, mode.value | 4
    ):
        raise OSError("Use Windows Terminal for playback.")
    try:
        yield
    finally:
        kernel.SetConsoleMode(handle, mode.value)


def preview(frames: Iterable[Image.Image], renderer: Renderer, fps: Fraction | None = None) -> None:
    if not sys.stdout.isatty():
        for frame in frames:
            sys.stdout.write(as_text(renderer.render(frame)))
        return
    with terminal_mode():
        format_frame = as_text if os.environ.get("NO_COLOR") else renderer.terminal
        period = 1 / float(fps) if fps else None
        start = None
        try:
            for i, frame in enumerate(frames):
                if period is None:
                    sys.stdout.write(format_frame(renderer.render(frame)))
                    return
                if start is None:
                    sys.stdout.write("\x1b[?25l\x1b[2J")
                    start = time.monotonic()
                deadline = start + i * period
                if time.monotonic() > deadline + period:
                    continue
                text = format_frame(renderer.render(frame))
                time.sleep(max(0, deadline - time.monotonic()))
                sys.stdout.write("\x1b[H" + text)
                sys.stdout.flush()
        finally:
            if start is not None:
                sys.stdout.write("\x1b[0m\x1b[?25h")
            sys.stdout.flush()


def output_size(aspect: float, args: argparse.Namespace) -> tuple[int, int]:
    if args.output:
        return grid_size(aspect, args.width or 160)
    cols, rows = shutil.get_terminal_size(fallback=(121, 41))
    width = min(args.width or 500, max(1, cols - 1))
    return grid_size(aspect, width, max(1, rows - 2))


def convert(args: argparse.Namespace) -> None:
    source = args.source.expanduser().absolute()
    if not source.is_file():
        raise ValueError(f"File not found: {source}")
    output = args.output.expanduser().absolute() if args.output else None
    renderer = Renderer(args.chars, args.invert)
    image = load_image(source, args.invert)
    if image is not None:
        size = output_size(image.width / image.height, args)
        frame = image.resize(size, Image.Resampling.LANCZOS)
        if not output:
            preview([frame], renderer)
            return
        art = renderer.render(frame)
        with staged_output(output) as temp:
            if output.suffix.lower() == ".txt":
                temp.write_text(as_text(art), encoding="ascii")
            elif output.suffix.lower() == ".png":
                Image.fromarray(renderer.raster(art)).save(temp)
            else:
                raise ValueError("Choose a .txt or .png output for an image.")
    else:
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            raise ValueError("Video requires FFmpeg and ffprobe on PATH. See README.md.")
        aspect, rate = video_info(source)
        size = output_size(aspect, args)
        fps = Fraction(args.fps) if args.fps else rate
        with closing(video_frames(source, size, fps, args.invert)) as frames:
            if not output:
                preview(frames, renderer, fps)
                return
            if output.suffix.lower() != ".mp4":
                raise ValueError("Choose an .mp4 output for a video or animation.")
            with staged_output(output) as temp:
                print(f"Exporting {size[0]} columns at {float(fps):g} fps...", file=sys.stderr)
                pixels = (renderer.raster(renderer.render(frame)) for frame in frames)
                save_video(source, temp, size, fps, pixels)
    print(f"Saved {output}", file=sys.stderr)


if __name__ == "__main__":
    try:
        convert(arguments())
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        sys.exit(130)
    except (ValueError, OSError, EOFError, Image.DecompressionBombError) as error:
        sys.exit(f"Error: {error}")
