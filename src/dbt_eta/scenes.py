"""The animated art at the top of a theme.

A scene is a small picture, two pixels to a character: the block "▀" has its
own colour on top and another behind it. Every scene gets a `Moment`, which
says how the run is going, and draws itself for the time `t` in seconds. It
always fills the same space, so nothing under it moves.
"""
import math
import random

DIGITS = {  # five wide and seven tall
    "0": "01110 10001 10011 10101 11001 10001 01110", "1": "00100 01100 00100 00100 00100 00100 01110",
    "2": "01110 10001 00001 00110 01000 10000 11111", "3": "11110 00001 00001 01110 00001 00001 11110",
    "4": "00010 00110 01010 10010 11111 00010 00010", "5": "11111 10000 11110 00001 00001 10001 01110",
    "6": "00110 01000 10000 11110 10001 10001 01110", "7": "11111 00001 00010 00100 01000 01000 01000",
    "8": "01110 10001 10001 01110 10001 10001 01110", "9": "01110 10001 10001 01111 00001 00010 01100",
    "h": "10000 10000 10110 11001 10001 10001 10001", "m": "00000 00000 11010 10101 10101 10101 10101",
    "s": "00000 00000 01111 10000 01110 00001 11110", "%": "11001 11010 00010 00100 01000 01011 10011",
}


class Moment:
    """How the run is going, as far as a picture needs to know."""

    def __init__(self, share, big, title="", side="", under=(), running=(), done=0, failed=0, over=False, graph=None):
        self.share, self.big, self.title, self.side = share, big, title, side
        self.under, self.running, self.done, self.failed = under, running, done, failed
        self.over, self.graph = over, graph


def mix(a, b, k):
    k = 0 if k < 0 else 1 if k > 1 else k
    return (int(a[0] + (b[0] - a[0]) * k), int(a[1] + (b[1] - a[1]) * k), int(a[2] + (b[2] - a[2]) * k))


def fade(stops, k):
    """A colour along a list of them."""
    at = max(0.0, min(k, 1.0)) * (len(stops) - 1)
    i = min(int(at), len(stops) - 2)
    return mix(stops[i], stops[i + 1], at - i)


class Canvas:
    def __init__(self, rows):
        self.px = [row[:] for row in rows]
        self.clear = rows  # what words sit on, so a cloud or a star never hides them
        self.h, self.w = len(rows), len(rows[0])
        self.text = {}

    def dot(self, x, y, colour, k=1.0):
        x, y = int(x), int(y)
        if 0 <= x < self.w and 0 <= y < self.h:
            self.px[y][x] = colour if k >= 1 else mix(self.px[y][x], colour, k)

    def sprite(self, art, x, y, colours):
        for j, row in enumerate(art):
            for i, c in enumerate(row):
                if c in colours:
                    self.dot(x + i, y + j, colours[c])

    def write(self, x, row, text, colour, bold=False):
        for i, c in enumerate(text):
            if 0 <= x + i < self.w and 0 <= row < self.h // 2:
                self.text[(row, x + i)] = (c, colour, bold)

    def lines(self):
        """As lines of (text, (front, back, bold)), with neighbours that match joined up."""
        out = []
        for r in range(self.h // 2):
            top, low, line = self.px[2 * r], self.px[2 * r + 1], []
            run, style = "", None
            for x in range(self.w):
                a, b = top[x], low[x]
                said = self.text.get((r, x))
                if said:
                    cell, now = said[0], (said[1], mix(self.clear[2 * r][x], self.clear[2 * r + 1][x], 0.5), said[2])
                elif a == b:
                    cell, now = " ", (None, b, False)
                else:
                    cell, now = "▀", (a, b, False)
                if now != style and run:
                    line.append((run, style))
                    run = ""
                run, style = run + cell, now
            out.append(line + [(run, style)])
        return out


class Scene:
    """What every scene shares: a backdrop kept between frames, and what just finished."""

    ink, soft = (255, 255, 255), (170, 170, 190)

    def __init__(self):
        self.size, self.back, self.seen, self.sparks = None, None, 0, []

    def draw(self, w, rows, m, t):
        """`rows` lines of the picture, `w` wide."""
        if self.size is None:
            self.seen = m.done  # what finished before this scene began is old news
        if self.size != (w, rows):
            self.size, self.back = (w, rows), self.backdrop(w, rows * 2)
        if m.done > self.seen:  # one spark for each thing that has just finished
            self.sparks = (self.sparks + [t + i * 0.12 for i in range(min(m.done - self.seen, 4))])[-6:]
        self.seen = m.done
        self.sparks = [s for s in self.sparks if t - s < 1.2]
        c = Canvas(self.back)
        self.paint(c, m, t)
        c.write(2, 0, m.title, self.ink, True)
        c.write(w - 2 - len(m.side), 0, m.side, self.soft)
        top = self.number_top(c.h)
        end = self.number(c, 2, top, m.big, t)
        x, row = (2, top // 2 + 5) if self.below else (end + 2, (top + 1) // 2 + 1)
        for i, words in enumerate(m.under):
            c.write(x, row + i, words, self.ink if i == 0 else self.soft, i == 0)
        return c.lines()

    def number_top(self, h):
        return 3 if h < 22 else 4

    def number(self, c, x, y, text, t):
        for ch in text:
            if ch == " ":
                x += 2
                continue
            for j, row in enumerate(DIGITS.get(ch, "").split()):
                for i, on in enumerate(row):
                    if on == "1":
                        self.stroke(c, x + i, y + j, j, t)
            x += 6 + self.wider
        return x

    wider, below = 0, False  # space between digits, and whether the words go under them

    def wide(self, text):
        return sum(2 if ch == " " else 6 + self.wider for ch in text)

    def number_top(self, h):
        return 3 if h < 22 else 4

    def number(self, c, x, y, text, t):
        for ch in text:
            if ch == " ":
                x += 2
                continue
            for j, row in enumerate(DIGITS.get(ch, "").split()):
                for i, on in enumerate(row):
                    if on == "1":
                        self.stroke(c, x + i, y + j, j, t)
            x += 6 + self.wider
        return x

    wider, below = 0, False  # space between digits, and whether the words go under them

    def wide(self, text):
        return sum(2 if ch == " " else 6 + self.wider for ch in text)

    def behind(self, c, m, top):
        """Something to put the number on."""

    def stroke(self, c, x, y, j, t):
        c.dot(x, y, self.ink)


# ------------------------------------------------------------------ space

ROCKET = ["rrr.............",
          ".rrrwwwwwww.....",
          "..wwwwwwbbwww...",
          "ggwwwwwwbbwwwrrr",
          "..llllllbblll...",
          ".rrrlllllll.....",
          "rrr............."]


class Space(Scene):
    """A rocket on its way to a ringed planet. Every finished model is a shooting star."""

    def backdrop(self, w, h):
        rows = []
        for y in range(h):
            row = []
            for x in range(w):
                cloud = math.sin(x * 0.045 + y * 0.10) + math.sin(x * 0.021 - y * 0.16 + 2) + math.sin(y * 0.21 + 1)
                k = max(0, int((cloud + 0.6) * 5)) / 13  # in steps, which keeps each frame small
                row.append(mix(mix((7, 8, 26), (14, 12, 44), y // 3 * 3 / h), (74, 26, 104), k * 0.55))
            rows.append(row)
        dice = random.Random(7)
        self.stars = [(dice.random() * w, dice.randrange(h), depth, dice.random() * 6)
                      for depth, n in ((1, w // 5), (2, w // 9), (3, w // 16)) for _ in range(n)]
        self.planet(rows, w, h)
        return rows

    def planet(self, rows, w, h):
        r = min(9, h * 0.36)
        self.px, self.py = px, py = w - r - 9, h * 0.56
        self.covered = set()
        bands = [(255, 190, 120), (240, 140, 110), (255, 205, 150), (214, 104, 120), (250, 170, 120)]
        for y in range(h):
            for x in range(w):
                dx, dy = x - px, y - py
                far = math.hypot(dx, dy)
                tilt = dy + dx * 0.22
                ring = math.hypot(dx / 1.85, tilt * 2.5)
                in_front = tilt > 0
                if far <= r and not (in_front and r * 0.8 < ring < r * 1.06):
                    light = 0.28 + 0.72 * max(0, 1 - math.hypot(dx + r * 0.4, dy + r * 0.45) / (r * 1.6))
                    rows[y][x] = mix((20, 10, 40), bands[int((dy + dx * 0.15 + r) / 2.4) % 5], light)
                    self.covered.add((x, y))
                elif r * 0.8 < ring < r * 1.06:
                    rows[y][x] = mix((120, 90, 160), (235, 215, 255), 0.5 + dx / r / 4)
                    self.covered.add((x, y))
                elif far < r * 1.25:
                    rows[y][x] = mix(rows[y][x], (255, 150, 120), 0.22)

    def paint(self, c, m, t):
        drift = 0 if m.over else t
        for x, y, depth, phase in self.stars:
            x = int((x - drift * depth * depth * 0.9) % c.w)
            if (x, y) in self.covered:
                continue
            shine = 0.35 + 0.2 * depth + 0.25 * math.sin(t * 2 + phase)
            c.dot(x, y, (225, 230, 255), shine)
            if depth == 3 and not m.over:
                c.dot(x + 1, y, (150, 160, 255), shine * 0.5)
        for i, born in enumerate(self.sparks):
            age = t - born
            if 0 <= age < 0.9:
                x, y = c.w * (0.35 + 0.13 * (int(born * 10) % 4)) + age * 34, age * 11 + int(born * 7) % 4
                for k in range(9):
                    if (int(x - k), int(y - k * 0.33)) not in self.covered:
                        c.dot(x - k, y - k * 0.33, (255, 250, 215), (1 - k / 9) * (1 - age * 0.8))

        first, last = 2, max(4, self.px - 9 * 1.0 - 17)
        x = first + (last - first) * m.share
        y = min(c.h - 8, int(c.h * 0.62)) + (0 if m.over else round(math.sin(t * 1.7) * 0.8))
        if c.h < 22:
            y = c.h - 7
        for i in range(int(x)):  # where it has been
            if i % 3 == 0:
                c.dot(i, y + 3, (150, 120, 255), 0.15 + 0.35 * i / max(x, 1))
        for i in range(int(c.w)):  # and the way still to go
            if x + 18 < i < self.px - 10 and i % 5 == 0:
                c.dot(i, y + 3, (150, 150, 200), 0.35)
        if m.failed:  # smoke, and a warning light
            for k in range(16):
                puff = (t * 5 + k * 1.7) % 22
                c.dot(x - puff, y + 2 - puff * 0.22 + math.sin(k * 2.1) * 2, (150, 140, 150), 0.75 - puff / 32)
        elif not m.over or m.share < 1:
            for j, reach in ((2, 5), (3, 9), (4, 5)):
                reach += math.sin(t * 23 + j * 2) * 1.5 + math.sin(t * 37 + j) * 1.5
                for k in range(max(int(reach), 1)):
                    c.dot(x - k, y + j, fade([(255, 255, 225), (255, 205, 80), (255, 100, 40), (120, 30, 80)], k / 9))
        glass = (255, 70, 70) if m.failed and int(t * 3) % 2 == 0 else (90, 215, 255)
        c.sprite(ROCKET, x, y, {"w": (240, 242, 255), "l": (178, 182, 220), "r": (255, 84, 112), "b": glass,
                                "g": (110, 114, 150)})

    ink, soft = (240, 240, 255), (176, 178, 224)

    def stroke(self, c, x, y, j, t):
        shine = max(0, 1 - abs(x - y - (t * 26) % 110) / 4)  # a gleam that crosses now and then
        c.dot(x, y, mix(fade([(235, 250, 255), (120, 215, 255), (190, 130, 255)], j / 6), (255, 255, 255), shine))


# ---------------------------------------------------------------- rainbow

RAINBOW = [(255, 72, 88), (255, 150, 50), (255, 224, 70), (84, 214, 110), (70, 160, 255), (160, 100, 250)]
UNICORN = ["............y..",
           "..........my...",
           ".........mwww..",
           "........mmwkww.",
           "...wwwwwmwwwpp.",
           "..wwwwwwwwww...",
           "..wwwwwwwwl....",
           "..llwwwlwll...."]
LEGS = [["..l.w...l.w....", ".l...w.l...w..."], ["...lw....lw....", "...lw....lw...."]]
POT = [".ogogogo.", "ogogogogo", "kkkkkkkkk", ".kkkkkkk.", "kksskkkkk", "kkskkkkkk", ".kkkkkkk."]
BALLOON = [".aba.", "ababa", "ababa", ".aba.", "..s..", ".kkk."]


class Rainbow(Scene):
    """A unicorn paints a rainbow on its way to a pot of gold.

    Balloons are the models running now, and each flower is one that finished.
    When something fails, it rains.
    """

    ink, soft = (255, 255, 255), (222, 236, 255)
    wider = 2

    def backdrop(self, w, h):
        self.ground = h - 3
        return [[fade([(52, 84, 196), (82, 146, 236), (166, 212, 250)], y // 2 * 2 / h)] * w for y in range(h)]

    def paint(self, c, m, t):
        go, ground = 0 if m.over else t, self.ground
        if m.failed:
            for row in c.px:
                shades = {}
                for x, colour in enumerate(row):
                    if colour not in shades:
                        shades[colour] = mix(colour, (62, 66, 92), 0.72)
                    row[x] = shades[colour]
            c.clear = [row[:] for row in c.px]
        else:
            sx, sy = c.w * 0.62, 3
            for y in range(12):  # the sun, with rays that turn
                for x in range(int(sx) - 14, int(sx) + 15):
                    far, angle = math.hypot(x - sx, y - sy), math.atan2(y - sy, x - sx)
                    if far <= 4.3:
                        c.dot(x, y, (255, 240, 150))
                    elif far < 13 and math.sin(angle * 9 + go * 0.8) > 0.45:
                        c.dot(x, y, (255, 244, 180), 0.45 * (1 - far / 13))
        puff = (120, 124, 146) if m.failed else (255, 255, 255)
        for i in range(max(3, c.w // 28)):  # clouds
            x, y = (i * 37 + 20 - go * (1.2 + i % 3 * 0.7)) % (c.w + 24) - 12, 2 + i * 5 % 7
            for dx, dy, r in ((0, 0, 2.2), (4, -1, 2.9), (8, 0, 2.3)):
                for j in range(-3, 4):
                    for k in range(-3, 4):
                        if math.hypot(j, k * 1.25) <= r and dy + k <= 1:
                            c.dot(x + dx + j, y + dy + k, puff, 0.85)
        for x in range(c.w):  # hills, then grass
            for y in range(int(ground - 3 - 2.4 * math.sin((x + go * 2.5) * 0.07) - 1.4 * math.sin(x * 0.03 + go * 0.2)),
                           ground):
                c.dot(x, y, (70, 170, 120) if not m.failed else (58, 96, 92))
            blade = int(x + go * 16) % 5 == 0
            for y in range(ground, c.h):
                c.dot(x, y, (92, 206, 96) if blade and y == ground else (54, 164, 78) if not m.failed else (48, 118, 74))
        for k in range(min(m.done, c.w // 4)):  # a flower for each finished model
            x = (k * 61 + 7) % (c.w - 2) + 1
            c.dot(x, ground + 1, (255, 236, 120))
            for dx, dy in ((-1, 0), (1, 0), (0, -1)):
                c.dot(x + dx, ground + 1 + dy, RAINBOW[(k * 5) % 6] if k % 3 else (255, 170, 220))

        if c.h >= 22 and not m.over:
            for seat, share in m.running:  # up they go, and away when they are done
                x = c.w * 0.5 + (seat * 11) % max(c.w * 0.42, 11) + math.sin(t * 0.9 + seat) * 1.2
                y = ground - 9 - (ground - 11) * min(share, 1)
                c.sprite(BALLOON, x, y, {"a": RAINBOW[seat % 6], "b": mix(RAINBOW[seat % 6], (255, 255, 255), 0.6),
                                         "s": (240, 230, 220), "k": (130, 84, 50)})

        pot = c.w - 12
        x, y = 1 + (pot - 17) * m.share, ground - 8 - (int(go * 7) % 2 if not m.over else 0)
        for i in range(int(x) + 4):  # the rainbow it leaves
            lift = 0 if m.over else math.sin(i * 0.22 - t * 5) * 1.3 * min(1, (x + 4 - i) / 12)
            for j, colour in enumerate(RAINBOW):
                c.dot(i, ground - 7 + j + round(lift), mix(colour, (255, 255, 255), 0.3 * ((int(i - t * 20) % 26) < 2)))
        gold = 0.5 + 0.5 * math.sin(t * 3)
        c.sprite(POT, pot, ground - 6, {"o": mix((255, 200, 40), (255, 250, 190), gold), "s": (120, 124, 140),
                                        "g": mix((255, 236, 130), (240, 170, 20), gold), "k": (40, 38, 52)})
        for k in range(4):  # a twinkle over the gold
            if not m.failed and math.sin(t * 4 + k * 1.7) > 0.5:
                c.dot(pot + k * 3 - 1, ground - 9 - k % 2 * 2, (255, 250, 200))
        flow = int(t * 6)
        mane = {"w": (255, 255, 255), "l": (214, 208, 240), "y": (255, 214, 70), "k": (40, 30, 70),
                "p": (255, 176, 206), "m": RAINBOW[flow % 6] if not m.over else (236, 110, 220)}
        c.sprite(UNICORN + LEGS[int(go * 7) % 2], x, y, mane)
        for k in range(5):  # its tail
            c.dot(x + 1 - k // 2, y + 4 + k, RAINBOW[(flow + k) % 6])
        for i, born in enumerate(self.sparks):
            age = t - born
            if 0 <= age < 0.8:
                for k in range(8):
                    c.dot(x + 13 + math.cos(k * 0.785) * age * 11, y + 1 + math.sin(k * 0.785) * age * 7,
                          RAINBOW[(k + i) % 6], 1 - age)
        if m.failed:
            for k in range(c.w // 2):
                fall = (t * 24 + k * 5.3) % c.h
                for j in range(2):
                    c.dot((k * 29 - fall * 0.4) % c.w, fall - j, (190, 214, 255), 0.5)
        elif m.over:
            dice = random.Random(3)
            for _ in range(c.w // 2):  # confetti
                c.dot(dice.randrange(c.w // 3, c.w), dice.randrange(ground), dice.choice(RAINBOW))

    def number(self, c, x, y, text, t):
        for ch in text:
            if ch == " ":
                x += 2
                continue
            spots = [(i, j) for j, row in enumerate(DIGITS.get(ch, "").split()) for i, on in enumerate(row) if on == "1"]
            for i, j in spots:  # a dark edge all round, so it reads on any sky
                for dx in (-1, 0, 1, 2):
                    for dy in (-1, 0, 1):
                        c.dot(x + i + dx, y + j + dy, (34, 32, 92))
            for i, j in spots:
                colour = fade(RAINBOW + RAINBOW[:1], ((x + i + j - t * 9) % 42) / 42)
                for dx in (0, 1):
                    c.dot(x + i + dx, y + j, mix(colour, (255, 255, 255), 0.25))
            x += 8
        return x


# -------------------------------------------------------------------- dbt

class Lineage(Scene):
    """The project's own graph. Models light up as they finish, and what they made runs down the lines."""

    ink, soft = (255, 240, 230), (226, 176, 152)
    wider, below = 2, True

    def __init__(self):
        super().__init__()
        self.shape, self.lit = None, {}

    def backdrop(self, w, h):
        self.shape = None
        return [[mix((26, 15, 14), (66, 27, 16), y // 2 * 2 / h)] * w for y in range(h)]

    def arrange(self, graph, c, start):
        """Where each model goes: a column for each step down the graph."""
        parents = graph["parents"]
        depth = {}
        for n in graph["order"]:  # parents come before children, or are found on the way
            stack = [n]
            while stack:
                top = stack[-1]
                left = [p for p in parents[top] if p not in depth and p not in stack]
                if left:
                    stack.append(left[0])
                else:
                    depth[top] = 1 + max((depth.get(p, -1) for p in parents[top]), default=-1)
                    stack.pop()
        first, last, top, low = max(start, c.w * 2 // 5), c.w - 6, 4, c.h - 5
        most, deep = max(2, (low - top) // 3 + 1), max(depth.values(), default=0) + 1
        room = max(2, (last - first) // 9)  # a graph deeper than this shares columns
        steps = max(min(deep, room) - 1, 1)
        columns = {}
        for n in graph["order"]:
            columns.setdefault(depth[n] * min(deep, room) // deep, []).append(n)
        self.place = {}
        for d, nodes in columns.items():
            nodes = nodes[:most]
            for i, n in enumerate(nodes):
                y = (top + low) / 2 + (i - (len(nodes) - 1) / 2) * min(5, (low - top) / max(len(nodes) - 1, 1))
                self.place[n] = (int(first + (last - first) * d / steps), int(y) + d % 2)
        self.wires = []
        for n in self.place:
            for p in parents[n]:
                if p in self.place and len(self.wires) < 160:
                    (ax, ay), (bx, by) = self.place[p], self.place[n]
                    if ax == bx:
                        continue
                    path = []
                    for x in range(ax + 3, bx):
                        k = (x - ax - 3) / max(bx - ax - 4, 1)
                        path.append((x, round(ay + (by - ay) * k * k * (3 - 2 * k))))
                    self.wires.append((p, n, path))
        self.shape = graph["key"]

    def paint(self, c, m, t):
        for k in range(c.w // 5):  # embers
            rise = (t * (1.5 + k % 4) + k * 7.3) % c.h
            c.dot((k * 37 + math.sin(t + k) * 1.5) % c.w, c.h - 2 - rise, (255, 120, 60), 0.4 * (1 - rise / c.h))
        if m.graph:
            if self.shape != m.graph["key"]:
                self.lit = {n: -9e9 for n in m.graph["order"] if m.graph["state"](n) == "done"}
                self.arrange(m.graph, c, self.wide(m.big) + 6)
            self.wire(c, m.graph["state"], m, t)
        for x in range(c.w):
            on = x < c.w * m.share
            near = max(0, 1 - abs(x - c.w * m.share) / 10) if not m.over else 0
            c.dot(x, c.h - 1, mix((255, 105, 74), (255, 250, 220), near) if on else (84, 44, 32))

    def wire(self, c, state, m, t):
        for a, b, path in self.wires:
            before, now = state(a), state(b)
            colour = {"bad": (96, 40, 36), "skip": (62, 44, 40)}.get(now, (255, 105, 74) if before == "done" else None)
            strong = 0.3 if now == "wait" else 0.6
            for x, y in path:
                c.dot(x, y, colour or (112, 68, 52), strong if colour else 0.5)
            if before == "done" and (now == "run" or (now == "wait" and not m.over)) and path:
                count = 2 if now == "run" else 1
                for k in range(count):  # what is flowing down it
                    head = int((t * (16 if now == "run" else 5) + k * len(path) / count + len(a)) % (len(path) + 3))
                    for tail in range(4):
                        if 0 <= head - tail < len(path):
                            c.dot(*path[head - tail], (255, 246, 214), (1 - tail / 4) * (1 if now == "run" else 0.45))
        for n, (x, y) in self.place.items():
            now = state(n)
            if now == "done" and n not in self.lit:
                self.lit[n] = t
            colour = {"done": (255, 105, 74), "bad": (255, 40, 60), "skip": (92, 76, 74), "wait": (112, 78, 66)}.get(now)
            glow, flash = 0, max(0, 1 - (t - self.lit.get(n, t)) / 0.8) if now == "done" and not m.over else 0
            if now == "run":
                glow = 0.5 + 0.5 * math.sin(t * 6 + x)
                colour = mix((255, 150, 90), (255, 255, 235), glow)
            elif now == "done":
                colour, glow = mix(colour, (255, 255, 240), flash), 0.25 + flash
            elif now == "bad":
                glow = 0.6 + 0.4 * math.sin(t * 5)
            for i in range(-1, 4):
                for j in range(-1, 3):
                    inside = 0 <= i < 3 and 0 <= j < 2
                    if inside:
                        c.dot(x + i, y + j, colour)
                    elif glow:
                        c.dot(x + i, y + j, colour, glow * 0.4)

    def number(self, c, x, y, text, t):
        for ch in text:
            if ch == " ":
                x += 2
                continue
            rows = DIGITS.get(ch, "").split()
            for part in (0, 1):  # every shadow first, so none falls on a letter
                for j, row in enumerate(rows):
                    for i, on in enumerate(row):
                        if on == "1" and part == 0:
                            c.dot(x + i + 2, y + j + 1, (90, 28, 14))
                        elif on == "1":
                            colour = fade([(255, 222, 190), (255, 128, 88), (255, 92, 58)], j / 6)
                            c.dot(x + i, y + j, colour)
                            c.dot(x + i + 1, y + j, colour)
            x += 8
        return x


SCENES = {"space": Space, "rainbow": Rainbow, "dbt": Lineage}
