"""Themes. Each one but basic brings a scene (see scenes.py), a background and its own colours.

Colours are terminal codes: "38;5;N" is one of the 256 every terminal has.
The basic theme leaves your terminal's background alone. A theme never changes
the layout, and every character it uses is one column wide, so no emoji.
"""
import os
from pathlib import Path

BASIC = {
    "about": "calm and still",
    "colours": {"bold": "1", "dim": "38;5;244", "track": "38;5;238", "accent": "38;5;209", "good": "38;5;78",
                "bad": "1;38;5;203", "warn": "38;5;221", "run": "38;5;81"},
    "orange": "orange",  # what to call the accent colour
    "road": "━",         # the part of a bar still to come, repeated
    "head": "",          # what flies along the front of a bar
    "hues": (),          # colours to paint finished things with, in turn. No red, which means failed
    "words": {},
    "back": None,        # the whole window's background, and the plain text on it
    "fore": None,
}

THEMES = {
    "basic": {},
    "dbt": {
        "about": "your own lineage, lighting up as it runs",
        "colours": {"accent": "1;38;5;209", "good": "38;5;209", "run": "38;5;223", "bad": "1;38;5;197",
                    "warn": "38;5;228", "dim": "38;5;138", "track": "38;5;95"},
        "back": (26, 15, 14), "fore": (255, 240, 230),
    },
    "space": {
        "about": "a rocket, and a shooting star for every model",
        "colours": {"accent": "38;5;177", "good": "38;5;117", "run": "38;5;147", "track": "38;5;61",
                    "dim": "38;5;103"},
        "orange": "purple",
        "road": "·    ✦   ·  .     ·  ✦     .   ",
        "head": "≡═▶",
        "words": {"Running now": "In flight", "Next": "On the pad", "Finished": "Landed"},
        "back": (9, 9, 30), "fore": (232, 234, 255),
    },
    "rainbow": {
        "about": "a unicorn, balloons, and a flower for every model",
        "colours": {"accent": "38;5;219", "good": "38;5;121", "run": "38;5;159", "track": "38;5;61",
                    "dim": "38;5;146"},
        "orange": "pink",
        "hues": ((255, 150, 80), (255, 224, 90), (110, 224, 130), (90, 200, 255), (130, 150, 255), (205, 130, 255)),
        "words": {"Running now": "In the air", "Finished": "Over the rainbow"},
        "back": (24, 26, 66), "fore": (245, 245, 255),
    },
}


def get(name):
    chosen = THEMES[name]
    return {**BASIC, **chosen, "colours": {**BASIC["colours"], **chosen.get("colours", {})}}


def saved_path():
    root = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return Path(root) / "dbt-eta" / "theme"


def current():
    """The theme to use: DBT_ETA_THEME first, then the one chosen before."""
    name = os.environ.get("DBT_ETA_THEME")
    if name not in THEMES:
        try:
            name = saved_path().read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            name = None
    return name if name in THEMES else "basic"


def save(name):
    path = saved_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(name + "\n", encoding="utf-8")


def after(name):
    names = list(THEMES)
    return names[(names.index(name) + 1) % len(names)]
