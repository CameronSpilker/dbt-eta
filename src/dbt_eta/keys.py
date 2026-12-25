"""Reading the arrow keys without waiting for Enter, on any system."""
import os
import re
import sys

MOVES = {"A": "up", "B": "down", "5~": "page up", "6~": "page down", "H": "top", "F": "bottom", "1~": "top",
         "4~": "bottom", "k": "up", "j": "down", "b": "page up", " ": "page down", "g": "top", "G": "bottom", "t": "theme",
         "l": "log"}
WINDOWS = {"H": "up", "P": "down", "I": "page up", "Q": "page down", "G": "top", "O": "bottom"}


def moves(text):
    """Turn what was typed into moves. The mouse wheel arrives as arrow keys."""
    found = re.findall(r"\x1b[\[O](\d*~|[A-Z])|([kjbgGtl ])", text)
    return [MOVES[a or b] for a, b in found if (a or b) in MOVES]


class Keys:
    """Off when there is no keyboard to read, such as input from a pipe."""

    def __init__(self):
        self.on, self.saved = False, None

    def start(self):
        try:
            if not sys.stdin.isatty():
                return
            if os.name == "nt":
                self.on = True
                return
            import termios
            self.fd = sys.stdin.fileno()
            if os.tcgetpgrp(self.fd) != os.getpgrp():
                return  # in the background, where touching the keyboard would pause us
            self.saved = termios.tcgetattr(self.fd)
            quiet = termios.tcgetattr(self.fd)
            quiet[3] &= ~(termios.ICANON | termios.ECHO)  # Ctrl+C still works as always
            termios.tcsetattr(self.fd, termios.TCSADRAIN, quiet)
            self.on = True
        except (OSError, ValueError, ImportError, AttributeError):
            self.on = False

    def read(self):
        if not self.on:
            return []
        if os.name == "nt":
            import msvcrt
            out = []
            while msvcrt.kbhit():
                key = msvcrt.getwch()
                out += [WINDOWS.get(msvcrt.getwch())] if key in "\x00\xe0" else moves(key)
            return [m for m in out if m]
        import select
        try:
            if select.select([self.fd], [], [], 0)[0]:
                return moves(os.read(self.fd, 4096).decode("ascii", "ignore"))
        except OSError:
            self.on = False
        return []

    def stop(self):
        if self.saved is not None:
            import termios
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.saved)
        self.on, self.saved = False, None
