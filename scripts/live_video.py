#!/usr/bin/env python3
"""
Record live mode in a terminal that is being resized, as an animated GIF.

    python scripts/live_video.py
    python scripts/live_video.py --publish 84           # For pull request 84

Needs ffmpeg, and the same things as screenshots.py.
"""

import argparse
import fcntl
import os
import pty
import select
import struct
import subprocess
import sys
import tempfile
import termios
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pyte

from screenshots import (
    CELL_HEIGHT, CELL_WIDTH, ROOT, STYLE, create_home, environment,
    find_browser, publish, save_image, screen_to_html)

FRAMES_PER_SECOND = 10
PAUSE = 12  # Frames to wait at each size
# The window is dragged from each size to the next
PATH = [(160, 40), (100, 40), (60, 40), (60, 20), (100, 24), (160, 40)]
STEP = 5  # Columns per frame
END_FRAME = b"\033[?2026l"


def window_sizes() -> list:
    """Return the window size in every frame."""
    sizes = [PATH[0]] * PAUSE
    for (width, height), (next_width, next_height) in zip(PATH, PATH[1:]):
        steps = max(abs(next_width - width) // STEP,
                    abs(next_height - height) // 2)
        sizes += [(width + (next_width - width) * i // steps,
                   height + (next_height - height) * i // steps)
                  for i in range(1, steps + 1)]
        sizes += [(next_width, next_height)] * PAUSE
    return sizes


def record(home: Path, sizes: list) -> list:
    """Resize a running gitfetch and return a page for every frame."""
    terminal, inner = pty.openpty()

    def resize(columns: int, lines: int) -> None:
        fcntl.ioctl(inner, termios.TIOCSWINSZ,
                    struct.pack("HHHH", lines, columns, 0, 0))

    def read_frame() -> None:
        output = b""
        deadline = time.time() + 10
        while END_FRAME not in output:
            if time.time() > deadline:
                raise SystemExit("gitfetch did not redraw")
            if select.select([terminal], [], [], 0.1)[0]:
                output += os.read(terminal, 65536)
        stream.feed(output)

    resize(*sizes[0])
    screen = pyte.Screen(*sizes[0])
    stream = pyte.ByteStream(screen)
    process = subprocess.Popen(
        [sys.executable, "-m", "gitfetch.cli", "--live"], cwd=ROOT,
        stdin=inner, stdout=inner, stderr=inner, env=environment(ROOT, home))
    pages = []
    size = None
    try:
        for new_size in sizes:
            if new_size != size:
                size = new_size
                screen.resize(size[1], size[0])
                resize(*size)
                read_frame()
                pages.append(draw_page(screen))
            else:
                pages.append(pages[-1])
        os.write(terminal, b"q")
        process.wait(timeout=10)
    finally:
        process.kill()
    return pages


def draw_page(screen: pyte.Screen) -> str:
    style = f"""{STYLE}
        .screen {{ margin: 8px; overflow: hidden;
                   outline: 1px solid #6e7681 }}
        p {{ position: absolute; right: 12px; bottom: 8px; margin: 0;
             font: 600 15px/24px sans-serif; color: #f0f6fc }}"""
    return (f'<!doctype html><meta charset="utf-8"><style>{style}</style>'
            f'<body>{screen_to_html(screen, screen.lines)}'
            f'<p>gitfetch --live · {screen.columns}×{screen.lines}</p>')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--output", type=Path,
                        default=ROOT / "screenshots" / "live.gif",
                        help="The GIF to write (default: screenshots/live.gif)")
    parser.add_argument("--publish", type=int, metavar="PR",
                        help="Push the GIF for this pull request and print "
                             "Markdown for it")
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)

    browser = find_browser()
    columns = max(width for width, _ in PATH)
    lines = max(height for _, height in PATH)
    canvas = (columns * CELL_WIDTH + 32, lines * CELL_HEIGHT + 64)

    with tempfile.TemporaryDirectory() as folder:
        temporary = Path(folder)
        create_home(ROOT, temporary / "home")
        pages = record(temporary / "home", window_sizes())

        # Draw each different frame once
        images = {page: temporary / f"{i}.png"
                  for i, page in enumerate(dict.fromkeys(pages))}
        with ThreadPoolExecutor(max_workers=4) as executor:
            list(executor.map(
                lambda item: save_image(browser, item[0], canvas, item[1]),
                images.items()))

        frames = temporary / "frames.txt"
        frames.write_text("".join(
            f"file '{images[page]}'\nduration {1 / FRAMES_PER_SECOND}\n"
            for page in pages))
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0",
             "-i", str(frames), "-vf",
             f"fps={FRAMES_PER_SECOND},split[a][b];[a]palettegen=128[p];"
             "[b][p]paletteuse=dither=none", str(args.output)], check=True)

    if args.publish:
        print(publish([args.output.resolve()], args.publish,
                      "Resizing gitfetch"))
    else:
        print(args.output)


if __name__ == "__main__":
    main()
