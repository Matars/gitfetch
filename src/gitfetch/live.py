"""
Live mode: gitfetch stays open, follows the window size and refreshes.
"""

import os
import subprocess
import sys
import time
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from .display import DisplayFormatter
from .terminal import clip

if os.name == 'nt':
    import msvcrt
else:
    import select
    import signal
    import termios

POLL_SECONDS = 0.1  # How quickly a resize or key press is noticed
QUIT_KEYS = ('q', 'Q', '\x03')  # \x03 is Ctrl+C
REFRESH_KEYS = ('r', 'R')

# Use a separate screen, hide the cursor and don't wrap long lines
ENTER_SCREEN = '\033[?1049h\033[?25l\033[?7l'
LEAVE_SCREEN = '\033[?7h\033[?25h\033[?1049l'
# Terminals that support this show the whole frame at once
BEGIN_FRAME = '\033[?2026h\033[H'
END_FRAME = '\033[J\033[?2026l'

Data = Tuple[Dict[str, Any], Dict[str, Any]]


def is_supported() -> bool:
    """Return whether there is a terminal to draw on and read keys from."""
    return (sys.stdin.isatty() and sys.stdout.isatty()
            and os.environ.get('TERM') != 'dumb')


class LiveView:
    """Shows the statistics until the user quits."""

    def __init__(self, formatter: DisplayFormatter, data: Data,
                 start_refresh: Optional[
                     Callable[[], subprocess.Popen]] = None,
                 load: Optional[Callable[[], Optional[Data]]] = None,
                 interval: float = 15 * 60):
        """
        Initialize the live view.

        Args:
            formatter: Arranges the data to fit the window
            data: User data and statistics to start with
            start_refresh: Starts a process that updates the cache, or None
                if this data can't be refreshed
            load: Reads the data from the cache after a refresh
            interval: Seconds between refreshes
        """
        self.formatter = formatter
        self.data = data
        self.start_refresh = start_refresh
        self.load = load
        self.interval = interval
        self.process: Optional[subprocess.Popen] = None
        self.next_refresh = time.time() + interval
        self.message = ''

    def run(self, refresh_now: bool = False) -> None:
        """
        Draw until the user quits.

        Args:
            refresh_now: Whether the data is outdated already
        """
        if refresh_now:
            self.next_refresh = 0
        drawn = None
        with _screen():
            while True:
                self._update_data()
                size = os.get_terminal_size(sys.stdout.fileno())
                state = (size, self.status(), id(self.data))
                if state != drawn:
                    self._draw(size.columns, size.lines)
                    drawn = state

                for key in _read_keys(POLL_SECONDS):
                    if key in QUIT_KEYS:
                        return
                    if key in REFRESH_KEYS:
                        self.next_refresh = 0

    def _update_data(self) -> None:
        """Start a refresh when it's due, and pick up a finished one."""
        if self.start_refresh is None or self.load is None:
            return

        if self.process is not None:
            code = self.process.poll()
            if code is None:
                return
            self.process = None
            self.next_refresh = time.time() + self.interval
            data = self.load() if code == 0 else None
            if data is None:
                self.message = 'refresh failed'
            else:
                self.data = data
                self.message = time.strftime('updated %H:%M')
        elif time.time() >= self.next_refresh:
            try:
                self.process = self.start_refresh()
            except OSError:
                self.next_refresh = time.time() + self.interval
                self.message = 'refresh failed'

    def status(self) -> str:
        """Return the text of the bottom line."""
        parts = ['q quit']
        if self.start_refresh is not None:
            parts.append('r refresh')
            message = 'refreshing…' if self.process else self.message
            if message:
                parts.append(message)
        return ' · '.join(parts)

    def frame(self, width: int, height: int) -> List[str]:
        """Return the lines for a window, with the status at the bottom."""
        if height < 3:
            return self.formatter.render(*self.data, width, height)
        lines = self.formatter.render(*self.data, width, height - 2)
        lines += [''] * (height - 1 - len(lines))
        return lines + [f"\033[2m{clip(self.status(), width)}\033[0m"]

    def _draw(self, width: int, height: int) -> None:
        # Clear the rest of each line, as the last frame may have been wider
        lines = '\r\n'.join(
            line + '\033[K' for line in self.frame(width, height))
        sys.stdout.write(BEGIN_FRAME + lines + END_FRAME)
        sys.stdout.flush()


@contextmanager
def _screen() -> Iterator[None]:
    """Take over the terminal, and always give it back as it was."""
    restore_input = _capture_keys()
    try:
        sys.stdout.write(ENTER_SCREEN)
        sys.stdout.flush()
        yield
    finally:
        restore_input()
        sys.stdout.write(LEAVE_SCREEN)
        sys.stdout.flush()


def _capture_keys() -> Callable[[], None]:
    """Get keys right away and unprinted. Returns a function to undo it."""
    if os.name == 'nt':
        return lambda: None

    fd = sys.stdin.fileno()
    before = termios.tcgetattr(fd)
    settings = termios.tcgetattr(fd)
    # Without ISIG, Ctrl+C is a normal key and Ctrl+Z can't leave the
    # terminal in a broken state
    settings[3] &= ~(termios.ICANON | termios.ECHO | termios.ISIG)
    termios.tcsetattr(fd, termios.TCSADRAIN, settings)
    # Clean up when the process is stopped from outside
    handler = signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))

    def restore() -> None:
        signal.signal(signal.SIGTERM, handler)
        termios.tcsetattr(fd, termios.TCSAFLUSH, before)
    return restore


def _read_keys(timeout: float) -> str:
    """Return the keys that were pressed, waiting for up to timeout."""
    if os.name == 'nt':
        if not msvcrt.kbhit():
            time.sleep(timeout)
        keys = ''
        while msvcrt.kbhit():
            keys += msvcrt.getwch()
        return keys

    fd = sys.stdin.fileno()
    if not select.select([fd], [], [], timeout)[0]:
        return ''
    keys = os.read(fd, 1024)
    if not keys:
        return 'q'  # The terminal was closed
    if keys.startswith(b'\033'):
        return ''  # Arrow keys and the like
    return keys.decode(errors='ignore')
