# cinemascii

Play **any movie** in your terminal, rebuilt entirely out of ASCII characters.
Every frame is decoded, scaled, and converted to ASCII glyphs chosen by pixel
brightness — in colour (ANSI truecolour) or classic monochrome — with the
movie's audio playing in sync.

![cinemascii — an animated Mandelbrot zoom playing as coloured ASCII](demo.gif)

> The GIF above is a sample clip rendered to coloured ASCII with
> [`tools/make_demo_gif.py`](tools/make_demo_gif.py). In a real terminal it runs
> at full size with synced audio.

## How it works

- **Decoding/scaling:** a bundled `ffmpeg` (via `imageio-ffmpeg`) decodes the
  video and scales each frame straight down to the terminal grid size, then
  pipes raw RGB frames to the player. No system ffmpeg install required.
- **ASCII conversion:** `numpy` maps each pixel's luminance to a character on a
  brightness ramp. In colour mode each glyph is tinted with the pixel's real
  RGB via `\x1b[38;2;r;g;bm`, with run-length compression so unchanged colours
  aren't re-emitted.
- **Audio:** the audio track is extracted to a temp WAV and played in sync with
  `winsound` (Windows). Frames are timed against a clock; if rendering falls
  behind, frames are dropped to keep audio aligned.
- **URLs:** `yt-dlp` downloads YouTube/other links to a temp file first, then
  plays them like any local file.

## Setup

Already set up in this folder (a `.venv` with the dependencies). To recreate
elsewhere:

```powershell
# Windows (PowerShell)
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

```bash
# Linux / macOS
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
chmod +x play.sh
```

## Usage

From PowerShell or cmd in this folder:

```powershell
# Local file, colour + synced audio (defaults)
.\play.cmd "C:\path\to\movie.mp4"

# YouTube / URL
.\play.cmd "https://youtu.be/dQw4w9WgXcQ"

# Monochrome, fixed width, finer ramp
.\play.cmd movie.mkv --mono -w 100 --charset detailed

# No audio, force 15 fps
.\play.cmd movie.mp4 --no-audio --fps 15
```

On **Linux/macOS** use `./play.sh` instead of `.\play.cmd`:

```bash
./play.sh movie.mp4                 # colour + synced audio
./play.sh "https://youtu.be/<id>"
./play.sh movie.mkv --mono -w 120 --charset detailed
```

Or call Python directly:

```powershell
.\.venv\Scripts\python asciimovie.py movie.mp4 [options]      # Windows
./.venv/bin/python  asciimovie.py movie.mp4 [options]         # Linux/macOS
```

### Options

| Option | Description |
| --- | --- |
| `--mono` | Monochrome grayscale ASCII (default is colour). |
| `-w, --width N` | Max columns (default: terminal width). |
| `-H, --height N` | Max rows (default: terminal height). |
| `--charset {standard,detailed,blocks}` | Brightness ramp. |
| `--fps N` | Force a target framerate (default: source fps). |
| `--max-fps N` | Cap framerate when using source fps (default 30). |
| `--char-aspect F` | Cell width/height correction (default 0.5). |
| `--gamma G` | `<1` brightens shadows (try `0.6` for dark films). |
| `--brightness N` | Add a constant to luminance (`-255..255`). |
| `--no-contrast` | Disable the default auto-contrast. |
| `--no-audio` | Disable audio. |
| `--no-resize` | Lock the grid to the startup size (don't reflow on resize). |
| `--loop` | Replay until Ctrl+C. |

**Auto-contrast is on by default:** each frame's brightness is stretched to the
full range (with temporal smoothing) so dark footage stays visible. Disable it
with `--no-contrast` if you want the raw, literal brightness.

## Make your own demo GIF

`tools/make_demo_gif.py` renders any clip to a coloured-ASCII GIF (it's what
produced the banner above). It needs Pillow:

```powershell
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python tools\make_demo_gif.py input.mp4 out.gif --cols 72 --fps 12 --seconds 3 --charset detailed
```

## Tips

- **Use a fast terminal.** Modern terminals (Windows Terminal, kitty,
  alacritty, WezTerm, iTerm2, GNOME Terminal) handle truecolour + high refresh
  far better than legacy consoles. Maximise the window and use a small font for
  more "resolution".
- **Live resizing.** The picture reflows to fit when you resize the window
  (debounced — it re-seeks the decoder so playback continues from where it is,
  audio uninterrupted). This needs a terminal whose size Python can read:
  Windows Terminal, conhost, and Unix terminals work. If resizing doesn't
  reflow (e.g. under Git Bash's mintty), run it in Windows Terminal, or pass
  `--no-resize` to lock the size.
- **If colour mode stutters** on large windows, shrink with `-w 120` or use
  `--mono` (mono is fully vectorised and much faster).
- **Aspect looks squashed/stretched?** Tune `--char-aspect` for your font
  (0.5 is a good default; try 0.45–0.55).
- **Dark films (e.g. The Matrix)?** Auto-contrast already helps; push further
  with `--gamma 0.6` or `--brightness 30`. Note that small on-screen text
  (subtitles, UI) can't survive terminal resolution — shapes and faces read,
  fine print doesn't.
- Press **Ctrl+C** to stop; the cursor and colours are restored on exit.

## Requirements

- **Python 3.9+** — tested on Windows (CPython 3.14) and Linux (CPython 3.13).
- Runs on **Windows, Linux, and macOS**. The video path is identical on all
  three (bundled ffmpeg + numpy + ANSI escapes).
- **Audio** is played per-platform and degrades gracefully to video-only if no
  player is found:
  - **Windows:** `winsound` — built in, nothing to install.
  - **macOS:** `afplay` — built in.
  - **Linux:** the first of `ffplay`, `paplay`, `aplay`, or sox `play` that is
    installed. Most desktops already have `paplay`/`aplay`; `ffplay` ships with
    a system `ffmpeg`.
