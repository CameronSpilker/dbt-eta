"""Record a command for the README: a GIF of it all, or a picture of one moment.

    pip install pyte pillow
    python scripts/record.py docs/demo.gif dbt-eta demo
    python scripts/record.py docs/end.png dbt-eta demo           # the last screen
    SHOT=0.4 python scripts/record.py docs/live.png dbt-eta demo # 40% of the way in

Needs macOS or Linux, ffmpeg and the JetBrains Mono font (set FONT_DIR to its folder).
"""
import fcntl
import os
import pty
import re
import struct
import subprocess
import sys
import tempfile
import termios
import time

import pyte
from PIL import Image, ImageDraw, ImageFont

COLS, ROWS, FPS, SIZE = int(os.environ.get("COLS", 92)), int(os.environ.get("ROWS", 30)), 8, 22
FONT_DIR = os.environ.get("FONT_DIR", "/usr/share/fonts/truetype/jetbrains-mono")
SPARE = ImageFont.truetype(os.environ.get("SPARE_FONT", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), SIZE)
FONTS = {b: ImageFont.truetype(f"{FONT_DIR}/JetBrainsMono-{'Bold' if b else 'Regular'}.ttf", SIZE) for b in (0, 1)}
CW, CH, PAD = round(FONTS[0].getlength("M")), round(SIZE * 1.36), 26
BACK, FORE = "#16181d", "#d7dae0"
NAMED = {"default": FORE, "red": "#ff6b6b", "green": "#5fd787", "brown": "#ffd75f", "blue": "#6cb6ff"}


def draw(screen):
    img = Image.new("RGB", (COLS * CW + PAD * 2, ROWS * CH + PAD * 2), BACK)
    d = ImageDraw.Draw(img)
    for y in range(ROWS):
        for x in range(COLS):
            c = screen.buffer[y][x]
            if c.data != " ":
                fg = NAMED.get(c.fg) or f"#{c.fg}"
                d.text((PAD + x * CW, PAD + y * CH), c.data, font=SPARE if "\u2800" <= c.data <= "\u28ff" else FONTS[int(c.bold)], fill=fg)
    return img


def capture(command):
    """Run it on a pseudo terminal. Returns what it wrote and when."""
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
    env = {**os.environ, "TERM": "xterm-256color"}
    child = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave, env=env, start_new_session=True)
    os.close(slave)
    start, chunks = time.time(), []
    while True:
        try:
            data = os.read(master, 65536)
        except OSError:
            break
        if not data:
            break
        # Frame marks and tab titles, which pyte would print
        chunks.append((time.time() - start, re.sub(rb"\x1b\[\?2026[hl]|\x1b\[2[23];2t|\x1b\]2;.*?\x07", b"", data)))
    return chunks, child.wait()


def crop(img, screen):
    """Cut the empty rows off the end."""
    used = max((y for y, row in enumerate(screen.display) if row.strip()), default=0) + 1
    return img.crop((0, 0, img.width, PAD * 2 + used * CH))


def main(out, command):
    chunks, code = capture(command)
    screen = pyte.Screen(COLS, ROWS)
    feed = pyte.ByteStream(screen)
    end = chunks[-1][0]
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)

    if out.endswith(".png"):
        for moment, data in chunks:
            if moment > end * float(os.environ.get("SHOT", 1)):
                break
            feed.feed(data)
        crop(draw(screen), screen).save(out, optimize=True)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            count = int(end * FPS) + 1
            for i in range(count):
                while chunks and chunks[0][0] <= (i + 1) / FPS:
                    feed.feed(chunks.pop(0)[1])
                draw(screen).save(f"{tmp}/{i:05d}.png", compress_level=1)
            for i in range(FPS * 5):  # rest on the last frame
                os.link(f"{tmp}/{count - 1:05d}.png", f"{tmp}/{count + i:05d}.png")
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", f"{tmp}/%05d.png",
                            "-vf", "split[a][b];[a]palettegen=max_colors=48[p];[b][p]paletteuse=dither=none",
                            out], check=True)
    print(out, os.path.getsize(out) // 1024, "KB, exit", code, f"ran {end:.0f}s")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
