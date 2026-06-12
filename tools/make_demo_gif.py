#!/usr/bin/env python3
"""
Render a video clip as coloured ASCII into an animated GIF for the README.

It reuses cinemascii's own frame->ASCII conversion, then draws each ASCII frame
with the Consolas monospace font on black, so the GIF matches the terminal look.

Usage:
    python tools/make_demo_gif.py SOURCE.mp4 OUT.gif [--cols 80] [--fps 12]
                                  [--seconds 3] [--font PATH] [--size 14]
"""
import argparse
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import asciimovie as am  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("source")
    p.add_argument("out")
    p.add_argument("--cols", type=int, default=80)
    p.add_argument("--fps", type=float, default=12.0)
    p.add_argument("--seconds", type=float, default=3.0)
    p.add_argument("--charset", default="standard", choices=list(am.RAMPS))
    p.add_argument("--font", default=r"C:\Windows\Fonts\consola.ttf")
    p.add_argument("--size", type=int, default=14)
    args = p.parse_args()

    ramp = am.RAMPS[args.charset]
    n = len(ramp) - 1

    font = ImageFont.truetype(args.font, args.size)
    char_w = int(round(font.getlength("M")))
    ascent, descent = font.getmetrics()
    line_h = ascent + descent
    char_aspect = char_w / line_h

    ffmpeg = am.imageio_ffmpeg.get_ffmpeg_exe()
    src_w, src_h, src_fps, _ = am.probe(args.source)
    cols, rows = am.fit_grid(src_w, src_h, args.cols, 10_000, char_aspect)

    img_w, img_h = cols * char_w, rows * line_h
    max_frames = int(args.seconds * args.fps)

    print(f"source {src_w}x{src_h}@{src_fps:.1f}  ->  grid {cols}x{rows}  "
          f"image {img_w}x{img_h}  ({max_frames} frames @ {args.fps}fps)")

    frames = []
    reader = am.frame_reader(ffmpeg, args.source, cols, rows, args.fps)
    for buf in reader:
        idx, rgb = am.make_luma_index(buf, cols, rows, n)
        idx_l = idx.tolist()
        rgb_l = rgb.tolist()

        im = Image.new("RGB", (img_w, img_h), (0, 0, 0))
        draw = ImageDraw.Draw(im)
        for y in range(rows):
            ry = y * line_h
            ridx = idx_l[y]
            rrgb = rgb_l[y]
            for x in range(cols):
                ci = ridx[x]
                if ci == 0:  # space -> nothing to draw
                    continue
                px = rrgb[x]
                draw.text((x * char_w, ry), ramp[ci], anchor="la",
                          font=font, fill=(px[0], px[1], px[2]))
        frames.append(im)
        if len(frames) >= max_frames:
            break

    if not frames:
        sys.exit("No frames produced.")

    duration = int(round(1000.0 / args.fps))
    frames[0].save(args.out, save_all=True, append_images=frames[1:],
                   duration=duration, loop=0, optimize=True, disposal=2)
    print(f"wrote {args.out}  ({os.path.getsize(args.out) / 1024:.0f} KB, "
          f"{len(frames)} frames)")


if __name__ == "__main__":
    main()
