<div align="center">

# GlyphReel

**Turn photos, GIFs, and videos into ASCII art right in your terminal.**

[Quick start](#quick-start) · [Export](#export-your-art) · [Controls](#controls) · [Troubleshooting](#troubleshooting)

![Four-second loop showing the original video on the left and the same motion rendered in ASCII on the right](Test%20Folder/Vids/comparison.gif)

[Original video](Test%20Folder/Vids/vid.mp4) · [Full ASCII video with audio](Test%20Folder/Vids/vid_ascii.mp4)

</div>

## From pixels to characters

GlyphReel uses spaces for shadows and denser characters for highlights. It sharpens edges at the final character size and adjusts contrast gradually between frames to reduce flicker. Everything runs locally.

| Original image | ASCII export |
| :---: | :---: |
| ![Original monochrome manga illustration](Test%20Folder/Image/Hypnotic%20Monochrome%20Manga%20Girl.png) | ![The same illustration rendered with shaded ASCII characters](Test%20Folder/Image/converted_img.png) |

Open the ASCII image at full size to see the individual characters.

## Quick start

With **Python 3.10+** installed, open a terminal in the project folder and run

```sh
python -m pip install -r requirements.txt
python main.py
```

For videos and animated images, install **FFmpeg** with both `ffmpeg` and `ffprobe` on your PATH. On Windows, run `winget install Gyan.FFmpeg` and reopen your terminal.

**Try the included samples** by running either command.

```sh
python main.py "Test Folder/Image/Hypnotic Monochrome Manga Girl.png"
python main.py "Test Folder/Vids/vid.mp4"
```

Preview size follows your terminal. Zoom out before starting for more detail. Press **Ctrl+C** to stop playback or cancel an export.

## Export your art

Run `python main.py` and paste a file path. At the second prompt, press **Enter** to preview, enter a format to save beside the source, or provide a full output filename.

| Input | Enter | Result |
| --- | --- | --- |
| `photo.jpg` | `txt` | `photo_ascii.txt` — editable, plain ASCII |
| `photo.jpg` | `png` | `photo_ascii.png` — shaded, with fixed spacing |
| `clip.mp4` | `mp4` | `clip_ascii.mp4` — H.264 video with the first audio track if present |

Both `mp4` and `.mp4` work. Repeated exports get numbered filenames such as `clip_ascii_2.mp4`. Explicit filenames are relative to your working directory unless you give an absolute path. Existing files are never overwritten.

To skip the prompts, pass the input and output directly.

```sh
python main.py photo.jpg -o art.txt
python main.py sketch.png --invert -w 180 -o sketch_ascii.png
python main.py loop.gif -o loop.mp4
python main.py clip.mp4 --fps 24 -o movie.mp4
```

## Controls

| Option | What it changes |
| --- | --- |
| `-w`, `--width` | Set 1–500 character columns. Exports default to 160. A 16:9 video at 160 columns yields a 1600 × 900 MP4. |
| `--fps` | Set 1–60 frames per second. The default follows the source up to 30 fps. Variable-rate video is sampled at a constant rate. |
| `--chars " ._-*"` | Choose characters from sparse to dense. Keep the leading space for a blank background. |
| `--invert` | Map white pixels to spaces. Useful for ink drawings on white paper. |
| `-o`, `--output` | Save to a filename or specify a format to generate a name automatically. |

## Troubleshooting

- **Playback stutters** — Try `--fps 20 -w 100`. The player skips late frames to stay in time.
- **No sound in the terminal** — Previews are silent. Export an MP4 to include audio.
- **Text looks distorted** — Open TXT files in a monospaced font with line wrapping off. Use PNG to preserve the layout across devices.
- **Output too tall** — Lower the width to stay within the 500-row limit.
- **Unexpected terminal colors** — Set `NO_COLOR=1` to disable shading. Redirected output is always plain text.
- **Unsupported media** — Input support depends on Pillow and the installed FFmpeg decoders. MP4 export requires libx264 and AAC encoding.

## Tests

Run `python -m unittest -v` from the project folder. Video integration tests use temporary files and skip when FFmpeg or ffprobe is unavailable.
