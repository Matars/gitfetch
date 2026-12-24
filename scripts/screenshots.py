#!/usr/bin/env python3
"""
Make before/after screenshots of gitfetch for a pull request.

Compares the working tree with another version, in terminals of several
sizes. It shows a made-up profile, so nobody's private repositories end up in
a public pull request.

    pip install -e ".[dev]"
    python scripts/screenshots.py                       # Compared with main
    python scripts/screenshots.py --size 80x24 -- --no-date
    python scripts/screenshots.py --publish 84          # For pull request 84

Needs Chrome, Chromium, Brave or Edge to turn the output into images. Set
CHROME to its path if it isn't found.
"""

import argparse
import contextlib
import fcntl
import html
import json
import os
import pty
import shutil
import struct
import subprocess
import sys
import tempfile
import termios
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import pyte

ROOT = Path(__file__).resolve().parent.parent
BRANCH = "screenshots"  # Holds the published images
SIZES = ["160x40", "100x40", "100x24"]
CELL_WIDTH, CELL_HEIGHT, FONT_SIZE = 8, 18, 13

BROWSERS = [
    "google-chrome", "chromium", "chromium-browser", "brave-browser",
    "microsoft-edge",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
]

COLORS = {
    "default": "#c9d1d9", "black": "#484f58", "red": "#ff7b72",
    "green": "#3fb950", "brown": "#d29922", "blue": "#58a6ff",
    "magenta": "#bc8cff", "cyan": "#39c5cf", "white": "#b1bac4",
    "brightblack": "#6e7681", "brightred": "#ffa198",
    "brightgreen": "#56d364", "brightbrown": "#e3b341",
    "brightblue": "#79c0ff", "brightcyan": "#56d4dd",
    "brightwhite": "#f0f6fc",
    "bfightmagenta": "#d2a8ff",  # Spelled like this in pyte
    "brightmagenta": "#d2a8ff",
}

STYLE = f"""
        body {{ margin: 0; background: #010409 }}
        .screen {{ position: relative; margin: 0 8px;
                   border: 8px solid #0d1117; background: #0d1117;
                   border-radius: 8px }}
        i {{ position: absolute; white-space: pre; font-style: normal;
             font: {FONT_SIZE}px/{CELL_HEIGHT}px Menlo, "DejaVu Sans Mono",
             monospace }}"""

# Fills the cache through the version's own code, as its format may differ
FILL_CACHE = """
import json, sys
from gitfetch.cli import _create_cache_manager
from gitfetch.config import ConfigManager
config = ConfigManager()
cache = _create_cache_manager(config, config.get_provider_config())
cache.cache_user_data("octocat", *json.load(sys.stdin))
"""

CONFIG = """[DEFAULT]
username = octocat
provider = github
cache_expiry_minutes = 1000

[github]
username = octocat
url = https://api.github.com
"""


def sample_data() -> list:
    """Return the user data and statistics of a made-up profile."""
    def group(count, *titles):
        return {"total_count": count, "items": [
            {"title": title, "repo": "octocat/hello-world", "url": "",
             "number": i} for i, title in enumerate(titles)]}

    days = 371
    start = date.today() - timedelta(days=days - 1)
    contributions = [
        {"contributionCount": 0 if i % 11 == 0 else i * i % 17,
         "date": (start + timedelta(days=i)).isoformat()}
        for i in range(days)]
    weeks = [{"contributionDays": contributions[i:i + 7]}
             for i in range(0, days, 7)]

    user = {"login": "octocat", "name": "Octo Cat", "company": "@github",
            "bio": "Building things with tentacles",
            "blog": "https://example.com"}
    return [user, {
        "total_stars": 444, "total_forks": 12, "total_repos": 30,
        "languages": {"Python": 50.0, "TypeScript": 25.0, "Go": 12.5,
                      "Rust": 6.25, "C": 4.0, "Lua": 2.25},
        "contribution_graph": weeks,
        "active_repos": [
            {"name": f"octocat/{name}", "open_issues": issues,
             "ready_prs": ready, "draft_prs": draft}
            for name, issues, ready, draft in (
                ("hello-world", 12, 3, 1), ("spoon-knife", 1737, 118, 78),
                ("dotfiles", 0, 0, 0), ("linguist", 48, 9, 2),
                ("octokit", 5, 0, 1), ("website", 0, 1, 0))],
        # For versions up to 1.4.1
        "pull_requests": {
            "awaiting_review": group(1, "Update the docs"),
            "open": group(12, "Add dark mode", "Fix the flaky login test",
                          "Speed up the build"),
            "mentions": group(0),
        },
        "issues": {
            "assigned": group(3, "Crash on startup", "Typo in the README",
                              "Support Windows"),
            "created": group(2, "Add more themes", "Export as SVG"),
            "mentions": group(0),
        },
    }]


def create_home(source: Path, home: Path) -> None:
    """Create a home folder where the made-up profile is cached."""
    config = home / ".config" / "gitfetch" / "gitfetch.conf"
    config.parent.mkdir(parents=True)
    config.write_text(CONFIG)
    subprocess.run(
        [sys.executable, "-c", FILL_CACHE],
        input=json.dumps(sample_data()), text=True, check=True,
        env=environment(source, home))


def environment(source: Path, home: Path) -> dict:
    env = {**os.environ, "HOME": str(home), "PYTHONPATH": str(source / "src"),
           "TERM": "xterm-256color"}
    # These would override the size of the terminal
    env.pop("COLUMNS", None)
    env.pop("LINES", None)
    return env


def run_in_terminal(source: Path, home: Path, size: tuple,
                    options: list) -> pyte.Screen:
    """Run gitfetch in a terminal and return what is on the screen."""
    columns, lines = size
    terminal, inner = pty.openpty()
    fcntl.ioctl(inner, termios.TIOCSWINSZ,
                struct.pack("HHHH", lines, columns, 0, 0))
    process = subprocess.Popen(
        [sys.executable, "-m", "gitfetch.cli", *options],
        stdin=inner, stdout=inner, stderr=inner,
        env=environment(source, home), cwd=source)
    os.close(inner)

    screen = pyte.Screen(columns, lines)
    stream = pyte.ByteStream(screen)
    with contextlib.suppress(OSError):  # Raised on Linux when it exits
        while True:
            output = os.read(terminal, 65536)
            if not output:
                break
            stream.feed(output)
    os.close(terminal)
    if process.wait() != 0:
        raise SystemExit("gitfetch failed:\n" + "\n".join(screen.display))
    return screen


def used_lines(screen: pyte.Screen) -> int:
    """Return the number of lines up to the last one with text."""
    return max((y + 1 for y, line in enumerate(screen.display)
                if line.strip()), default=1)


def screen_to_html(screen: pyte.Screen, lines: int) -> str:
    """Draw every character in its own cell, like a terminal does."""
    cells = []
    for y in range(lines):
        for x in range(screen.columns):
            char = screen.buffer[y][x]
            if not char.data.strip():
                continue
            color = COLORS.get(char.fg, f"#{char.fg}")
            weight = ";font-weight:bold" if char.bold else ""
            cells.append(
                f'<i style="left:{x * CELL_WIDTH}px;top:{y * CELL_HEIGHT}px;'
                f'color:{color}{weight}">{html.escape(char.data)}</i>')
    return (f'<div class="screen" style="width:{screen.columns * CELL_WIDTH}'
            f'px;height:{lines * CELL_HEIGHT}px">{"".join(cells)}'
            '</div>')


def page(before: pyte.Screen, after: pyte.Screen) -> tuple:
    """Return a page with both screens, and its width and height."""
    columns = before.columns
    # Leave out the empty lines at the bottom
    lines = max(used_lines(before), used_lines(after))
    side_by_side = columns <= 110
    width = columns * CELL_WIDTH + 32
    height = lines * CELL_HEIGHT + 64
    parts = "".join(
        f'<section><h1>{title} · {columns}×{before.lines}</h1>'
        f'{screen_to_html(screen, lines)}</section>'
        for title, screen in (("Before", before), ("After", after)))
    style = f"""{STYLE}
        body {{ display: flex;
                flex-direction: {'row' if side_by_side else 'column'} }}
        section {{ width: {width}px; height: {height}px; flex: none }}
        h1 {{ font: 600 15px/24px sans-serif; color: #f0f6fc;
              margin: 12px 16px 4px }}"""
    document = (f'<!doctype html><meta charset="utf-8"><style>{style}</style>'
                f'<body>{parts}')
    if side_by_side:
        return document, width * 2, height
    return document, width, height * 2


def save_image(browser: str, document: str, size: tuple, image: Path,
               scale: float = 1) -> None:
    """Save a picture of an HTML document."""
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "page.html"
        source.write_text(document, encoding="utf-8")
        subprocess.run(
            [browser, "--headless", "--disable-gpu", "--hide-scrollbars",
             f"--user-data-dir={folder}/profile",
             "--window-size={},{}".format(*size),
             f"--force-device-scale-factor={scale}",
             f"--screenshot={image}", source.as_uri()],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=60)


def find_browser() -> str:
    for name in [os.environ.get("CHROME"), *BROWSERS]:
        path = shutil.which(name) if name else None
        if path:
            return path
    raise SystemExit("No browser found. Set CHROME to the path of Chrome.")


def git(*arguments: str, **options) -> str:
    return subprocess.run(["git", *arguments], cwd=ROOT, check=True,
                          stdout=subprocess.PIPE, text=True,
                          **options).stdout.strip()


def publish(images: list, number: int, title: str) -> str:
    """
    Push the images to their own branch, away from the code.

    Returns:
        Markdown that shows them in a pull request
    """
    remote = git("remote", "get-url", "origin")
    repository = remote.removesuffix(".git").replace(":", "/").split("/")[-2:]

    found = git("ls-remote", "--heads", "origin", BRANCH).split()
    parent = found[0] if found else None
    with tempfile.TemporaryDirectory() as folder:
        # A separate index leaves the user's files and staged changes alone
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(folder) / "index")}
        if parent:
            git("fetch", "--quiet", "origin", BRANCH)
            git("read-tree", parent, env=env)
        for image in images:
            blob = git("hash-object", "-w", str(image))
            git("update-index", "--add", "--cacheinfo",
                f"100644,{blob},pr-{number}/{image.name}", env=env)
        tree = git("write-tree", env=env)
    commit = git("commit-tree", tree, *(["-p", parent] if parent else []),
                 "-m", f"Screenshots for pull request {number}")
    git("push", "--quiet", "origin", f"{commit}:refs/heads/{BRANCH}")

    # The commit in the address keeps older pull requests from changing
    address = "https://raw.githubusercontent.com/{}/{}/{}/pr-{}/{}"
    return "\n\n".join(
        f"![{title} {image.stem}]("
        f"{address.format(*repository, commit, number, image.name)})"
        for image in images)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base", default="main",
                        help="Version to compare with (default: main)")
    parser.add_argument("--size", action="append", metavar="WxH",
                        help="Terminal size, can be repeated "
                             f"(default: {', '.join(SIZES)})")
    parser.add_argument("--output", type=Path, default=ROOT / "screenshots",
                        help="Folder for the images (default: screenshots)")
    parser.add_argument("--publish", type=int, metavar="PR",
                        help="Push the images for this pull request to the "
                             f"{BRANCH} branch and print Markdown for them")
    parser.add_argument("options", nargs="*",
                        help="Options for gitfetch, after --")
    args = parser.parse_args()

    sizes = [tuple(map(int, size.split("x"))) for size in args.size or SIZES]
    browser = find_browser()
    args.output.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as folder:
        temporary = Path(folder)
        base = temporary / "base"
        base.mkdir()
        archive = subprocess.run(["git", "archive", args.base], cwd=ROOT,
                                 stdout=subprocess.PIPE, check=True).stdout
        subprocess.run(["tar", "-x", "-C", str(base)], input=archive,
                       check=True)

        sources = {"before": base, "after": ROOT}
        for name, source in sources.items():
            create_home(source, temporary / name)

        def take(size: tuple) -> Path:
            screens = [run_in_terminal(source, temporary / name, size,
                                       args.options)
                       for name, source in sources.items()]
            document, width, height = page(*screens)
            name = "{}x{}".format(*size)
            image = args.output.resolve() / f"{name}.png"
            save_image(browser, document, (width, height), image, scale=1.5)
            return image

        with ThreadPoolExecutor() as executor:
            images = list(executor.map(take, sizes))

    if args.publish:
        print(publish(images, args.publish, "Before and after at"))
    else:
        print(*images, sep="\n")


if __name__ == "__main__":
    main()
