#!/usr/bin/env python3
"""
asciimovie - play any movie (local file or URL) as ASCII art in your terminal.

Every frame of the video is rebuilt out of ASCII characters chosen by pixel
brightness. In colour mode each glyph is tinted with the pixel's real colour
via ANSI truecolour escapes; in --mono mode it's classic grayscale ASCII.

Audio is extracted to a temp WAV and played in sync (winsound on Windows;
ffplay / paplay / aplay / afplay elsewhere).
Video decoding + scaling is done by a bundled ffmpeg (imageio-ffmpeg), so
nothing needs to be installed system-wide.

Usage:
    python asciimovie.py MOVIE.mp4
    python asciimovie.py https://youtu.be/...
    python asciimovie.py MOVIE.mkv --mono -w 100 --charset detailed
"""

from __future__ import annotations

import argparse
import atexit
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

import numpy as np
import imageio_ffmpeg

# Audio is played per-platform; see AudioPlayer / find_audio_player below.


# Brightness ramps, ordered dark -> light. All strictly ASCII.
RAMPS = {
    "standard": " .:-=+*#%@",
    "detailed": " .'`^\",:;Il!i><~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$",
    "blocks":   " .:oO0@",  # heavier mid-tones, still ASCII
}

CSI = "\x1b["
HIDE_CURSOR = CSI + "?25l"
SHOW_CURSOR = CSI + "?25h"
CLEAR = CSI + "2J"
HOME = CSI + "H"
RESET = CSI + "0m"


# --------------------------------------------------------------------------- #
# Terminal helpers
# --------------------------------------------------------------------------- #
def enable_ansi() -> None:
    """Enable ANSI/VT processing on legacy Windows consoles."""
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
            kernel32.SetConsoleMode(
                handle, mode.value | ENABLE_VIRTUAL_TERMINAL_PROCESSING
            )
    except Exception:
        pass


def restore_terminal() -> None:
    try:
        sys.stdout.write(SHOW_CURSOR + RESET + "\n")
        sys.stdout.flush()
    except Exception:
        pass


def find_audio_player():
    """Find a way to play a WAV on this platform.

    Returns (kind_or_exe, prefix_args). 'winsound' means use the stdlib module;
    otherwise the first value is a path to an external player executable.
    Returns (None, None) if nothing is available.
    """
    if os.name == "nt":
        try:
            import winsound  # noqa: F401  (stdlib, Windows only)
            return "winsound", []
        except ImportError:
            pass
    # Unix: probe common players in order of preference.
    candidates = (
        ("ffplay", ["-nodisp", "-autoexit", "-loglevel", "quiet"]),  # ffmpeg
        ("paplay", []),   # PulseAudio / PipeWire
        ("aplay",  ["-q"]),  # ALSA
        ("afplay", []),   # macOS built-in
        ("play",   ["-q"]),  # sox
    )
    for cmd, pre in candidates:
        exe = shutil.which(cmd)
        if exe:
            return exe, pre
    return None, None


class AudioPlayer:
    """Start/stop async audio playback in a platform-appropriate way."""

    def __init__(self):
        self._kind = None
        self._proc = None

    def start(self, wav):
        player, pre = find_audio_player()
        if not player:
            return None
        if player == "winsound":
            import winsound
            winsound.PlaySound(wav, winsound.SND_FILENAME | winsound.SND_ASYNC)
            self._kind = "winsound"
        else:
            self._proc = subprocess.Popen(
                [player, *pre, wav],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self._kind = "proc"
        return player

    def stop(self):
        try:
            if self._kind == "winsound":
                import winsound
                winsound.PlaySound(None, winsound.SND_PURGE)
            elif self._kind == "proc" and self._proc:
                self._proc.terminate()
        except Exception:
            pass
        self._kind = None
        self._proc = None


AUDIO = AudioPlayer()


def stop_audio() -> None:
    AUDIO.stop()


def fit_grid(src_w, src_h, max_cols, max_rows, char_aspect):
    """Pick (cols, rows) that fit the terminal while preserving aspect ratio.

    char_aspect compensates for terminal cells being taller than they are wide
    (~0.5 means a cell is twice as tall as it is wide).
    """
    src_w = max(1, src_w)
    src_h = max(1, src_h)
    ratio = src_h / src_w

    cols = max(1, max_cols)
    rows = max(1, round(cols * ratio * char_aspect))
    if rows > max_rows:
        rows = max(1, max_rows)
        cols = max(1, round(rows / (ratio * char_aspect)))
    cols = min(cols, max_cols)
    return cols, rows


# --------------------------------------------------------------------------- #
# Input resolution
# --------------------------------------------------------------------------- #
def is_url(s: str) -> bool:
    return s.startswith("http://") or s.startswith("https://")


def download_url(url: str, ffmpeg_exe: str, tmpdir: str) -> str:
    """Download a streaming URL to a local mp4 via yt-dlp. Returns file path."""
    out_tmpl = os.path.join(tmpdir, "asciimovie_dl.%(ext)s")
    ffmpeg_dir = os.path.dirname(ffmpeg_exe)
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "-f", "bv*+ba/b",
        "--merge-output-format", "mp4",
        "--ffmpeg-location", ffmpeg_dir,
        "--no-playlist",
        "-o", out_tmpl,
        url,
    ]
    print("Downloading via yt-dlp ...", file=sys.stderr)
    subprocess.run(cmd, check=True)
    # Find whatever file landed in tmpdir.
    for name in os.listdir(tmpdir):
        if name.startswith("asciimovie_dl."):
            return os.path.join(tmpdir, name)
    raise RuntimeError("yt-dlp did not produce an output file")


def probe(path: str):
    """Return (src_w, src_h, fps, duration) using imageio-ffmpeg's reader."""
    gen = imageio_ffmpeg.read_frames(path)
    meta = next(gen)
    gen.close()
    size = meta.get("size") or meta.get("source_size") or (640, 480)
    fps = meta.get("fps") or 24.0
    duration = meta.get("duration")
    return int(size[0]), int(size[1]), float(fps), duration


def extract_audio(ffmpeg_exe: str, path: str, tmpdir: str):
    """Extract audio track to a temp WAV. Returns path or None if no audio."""
    wav = os.path.join(tmpdir, "asciimovie_audio.wav")
    cmd = [
        ffmpeg_exe, "-y", "-nostdin", "-loglevel", "error",
        "-i", path,
        "-vn", "-ac", "2", "-ar", "44100", "-acodec", "pcm_s16le",
        wav,
    ]
    try:
        subprocess.run(cmd, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.CalledProcessError:
        return None
    if os.path.exists(wav) and os.path.getsize(wav) > 44:  # bigger than WAV header
        return wav
    return None


def frame_reader(ffmpeg_exe, path, cols, rows, fps):
    """Yield raw rgb24 frame bytes scaled to cols x rows at the given fps."""
    frame_bytes = cols * rows * 3
    cmd = [
        ffmpeg_exe, "-nostdin", "-loglevel", "error",
        "-i", path,
        "-an",
        "-vf", f"scale={cols}:{rows}:flags=bilinear",
        "-r", f"{fps:.6f}",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, bufsize=frame_bytes * 4)
    try:
        read = proc.stdout.read
        while True:
            buf = read(frame_bytes)
            if not buf or len(buf) < frame_bytes:
                break
            yield buf
    finally:
        try:
            proc.stdout.close()
        except Exception:
            pass
        proc.terminate()
        try:
            proc.wait(timeout=1)
        except Exception:
            proc.kill()


# --------------------------------------------------------------------------- #
# Frame -> ASCII
# --------------------------------------------------------------------------- #
def make_luma_index(buf, cols, rows, n):
    """Return an (rows x cols) int array of ramp indices, plus the rgb array."""
    a = np.frombuffer(buf, dtype=np.uint8).reshape(rows, cols, 3).astype(np.int32)
    # Integer luminance approximation (0.299, 0.587, 0.114 scaled by 256).
    luma = (a[:, :, 0] * 77 + a[:, :, 1] * 150 + a[:, :, 2] * 29) >> 8
    idx = (luma * n) // 255
    return idx, a


def render_mono(buf, cols, rows, ramp_bytes, n):
    idx, _ = make_luma_index(buf, cols, rows, n)
    chars = ramp_bytes[idx]  # rows x cols of uint8 ascii codes
    lines = [chars[y].tobytes().decode("latin-1") for y in range(rows)]
    return "\n".join(lines)


def render_color(buf, cols, rows, ramp, n):
    idx, a = make_luma_index(buf, cols, rows, n)
    idx_l = idx.tolist()
    rgb_l = a.tolist()
    parts = []
    ap = parts.append
    last = None
    for y in range(rows):
        ridx = idx_l[y]
        rrgb = rgb_l[y]
        for x in range(cols):
            px = rrgb[x]
            if px != last:
                ap("%s38;2;%d;%d;%dm" % (CSI, px[0], px[1], px[2]))
                last = px
            ap(ramp[ridx[x]])
        ap("\n")
    return "".join(parts)


# --------------------------------------------------------------------------- #
# Playback
# --------------------------------------------------------------------------- #
def play(args, ffmpeg_exe, path, tmpdir):
    src_w, src_h, src_fps, duration = probe(path)
    target_fps = args.fps if args.fps else min(src_fps, args.max_fps)
    if target_fps <= 0:
        target_fps = 24.0

    term = shutil.get_terminal_size((100, 30))
    max_cols = args.width if args.width else term.columns
    max_rows = args.height if args.height else (term.lines - 1)
    cols, rows = fit_grid(src_w, src_h, max_cols, max_rows, args.char_aspect)

    ramp = RAMPS[args.charset]
    n = len(ramp) - 1
    ramp_bytes = np.frombuffer(ramp.encode("latin-1"), dtype=np.uint8)

    # Audio
    wav = None
    if not args.no_audio:
        if find_audio_player()[0]:
            wav = extract_audio(ffmpeg_exe, path, tmpdir)
        else:
            print("(no audio player found; running video-only. On Linux install "
                  "ffplay, paplay, aplay, or sox 'play')", file=sys.stderr)

    sys.stdout.write(HIDE_CURSOR + CLEAR + HOME)
    sys.stdout.flush()

    frame_interval = 1.0 / target_fps
    out = sys.stdout.buffer

    if wav:
        AUDIO.start(wav)
    t0 = time.perf_counter()

    rendered = 0
    dropped = 0
    for i, buf in enumerate(frame_reader(ffmpeg_exe, path, cols, rows, target_fps)):
        target = t0 + i * frame_interval
        now = time.perf_counter()

        # If we're badly behind, drop this frame to keep audio in sync.
        if i > 0 and now > target + frame_interval * 1.5:
            dropped += 1
            continue

        delay = target - now
        if delay > 0:
            time.sleep(delay)

        if args.mono:
            frame = render_mono(buf, cols, rows, ramp_bytes, n)
        else:
            frame = render_color(buf, cols, rows, ramp, n)

        out.write((HOME + frame + RESET).encode("utf-8"))
        out.flush()
        rendered += 1

    stop_audio()
    return rendered, dropped, cols, rows, target_fps


def main(argv=None):
    p = argparse.ArgumentParser(
        description="Play any movie as ASCII art in the terminal.")
    p.add_argument("source", help="Local video file or a URL (YouTube, etc.)")
    p.add_argument("--mono", action="store_true",
                   help="Monochrome grayscale ASCII (default is colour).")
    p.add_argument("--color", "--colour", dest="color", action="store_true",
                   help="Colour ASCII (default; flag kept for clarity).")
    p.add_argument("-w", "--width", type=int, default=0,
                   help="Max columns (default: terminal width).")
    p.add_argument("-H", "--height", type=int, default=0,
                   help="Max rows (default: terminal height).")
    p.add_argument("--charset", choices=list(RAMPS.keys()), default="standard",
                   help="Brightness ramp to use.")
    p.add_argument("--fps", type=float, default=0,
                   help="Force a target framerate (default: source fps).")
    p.add_argument("--max-fps", type=float, default=30.0,
                   help="Cap framerate when using source fps (default 30).")
    p.add_argument("--char-aspect", type=float, default=0.5,
                   help="Cell width/height ratio correction (default 0.5).")
    p.add_argument("--no-audio", action="store_true", help="Disable audio.")
    p.add_argument("--loop", action="store_true", help="Replay until Ctrl+C.")
    args = p.parse_args(argv)

    enable_ansi()
    atexit.register(restore_terminal)
    atexit.register(stop_audio)

    def on_sigint(_sig, _frm):
        stop_audio()
        restore_terminal()
        sys.exit(0)

    signal.signal(signal.SIGINT, on_sigint)

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    tmpdir = tempfile.mkdtemp(prefix="asciimovie_")

    def cleanup_tmp():
        shutil.rmtree(tmpdir, ignore_errors=True)
    atexit.register(cleanup_tmp)

    try:
        if is_url(args.source):
            path = download_url(args.source, ffmpeg_exe, tmpdir)
        else:
            path = os.path.abspath(args.source)
            if not os.path.exists(path):
                print(f"File not found: {path}", file=sys.stderr)
                return 1

        while True:
            stats = play(args, ffmpeg_exe, path, tmpdir)
            if not args.loop:
                break
    except subprocess.CalledProcessError as e:
        restore_terminal()
        print(f"\nffmpeg/yt-dlp failed: {e}", file=sys.stderr)
        return 1
    finally:
        stop_audio()
        restore_terminal()

    rendered, dropped, cols, rows, fps = stats
    print(f"Done. {cols}x{rows} grid @ {fps:.1f}fps  "
          f"({rendered} frames rendered, {dropped} dropped to stay in sync).",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
