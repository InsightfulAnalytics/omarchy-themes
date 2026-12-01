#!/usr/bin/env python3
"""Lift low-contrast text colors in an Omarchy colors.toml.

Generated variants sometimes put dim text (muted, comments, ANSI color8)
at about 2:1 against the background, and some hues just under the usual
4.5:1 text minimum. Each text color below its minimum is moved in HLS
lightness only (lighter on a dark theme, darker on a light one) until it
reaches the minimum, so its hue and saturation stay as generated. Colors
already at or above their minimum, backgrounds and selection colors are
left alone. The rewrite keeps every other line of the file as it is.

Minimums (WCAG 2 contrast ratio against `background`):
  4.5:1  body text, accents and the ANSI hues
  3.0:1  dim text and borders: muted, dark foreground, ANSI color8

Usage: readability.py <colors.toml>...   (rewrites each file in place)
Exit: 0 success (prints {"ok":true,"files":{path:[keys lifted]}}), 1 failure.
"""
import colorsys
import json
import os
import re
import sys
import tempfile
import tomllib

TEXT_MIN = 4.5
DIM_MIN = 3.0

_HUES = ("red", "green", "yellow", "blue", "magenta", "cyan", "orange", "purple")

TEXT_KEYS = frozenset(
    ("foreground", "fg", "light_fg", "light_foreground", "bright_fg",
     "bright_foreground", "cursor", "accent", "brown")
    + _HUES
    + tuple("bright_" + h for h in _HUES)
    + tuple("color%d" % i for i in list(range(1, 8)) + list(range(9, 16)))
)
DIM_KEYS = frozenset(("muted", "dark_fg", "dark_foreground", "color8"))

MARKER = "# Readability:"
_LINE = re.compile(r'^(?P<key>[A-Za-z0-9_]+)(?P<eq>\s*=\s*)"(?P<hex>#[0-9a-fA-F]{6})"')


def _channel(c):
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex6):
    r, g, b = (int(hex6[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _hex(r, g, b):
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(c * 255))) for c in (r, g, b))


def lift(color, background, minimum):
    """Return `color` moved in lightness until it has `minimum` contrast.

    Unchanged when it already has it. Moves away from the background:
    lighter on a dark background, darker on a light one.
    """
    if contrast(color, background) >= minimum:
        return color
    r, g, b = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    up = luminance(background) < 0.18
    best = color
    for _ in range(400):
        l = min(1.0, l + 0.0025) if up else max(0.0, l - 0.0025)
        best = _hex(*colorsys.hls_to_rgb(h, l, s))
        if contrast(best, background) >= minimum or l in (0.0, 1.0):
            break
    return best


def lift_text(text):
    """Rewrite colors.toml text. Returns (new_text, {key: (old, new)})."""
    theme = tomllib.loads(text)
    background = theme.get("background")
    if not isinstance(background, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", background):
        raise ValueError("colors.toml has no #rrggbb background")
    changes = {}
    out = []
    for line in text.splitlines(keepends=True):
        m = _LINE.match(line)
        if m:
            key = m.group("key")
            minimum = TEXT_MIN if key in TEXT_KEYS else DIM_MIN if key in DIM_KEYS else None
            if minimum is not None:
                old = m.group("hex")
                new = lift(old.lower(), background.lower(), minimum)
                if new != old.lower():
                    changes[key] = (old, new)
                    line = line[:m.start("hex")] + new + line[m.end("hex"):]
        out.append(line)
    if changes and not any(l.startswith(MARKER) for l in out):
        note = ("%s low-contrast text colors were lifted to %.1f:1 (dim text %.1f:1)"
                " against the background by gotar.omarchy-themes.\n"
                % (MARKER, TEXT_MIN, DIM_MIN))
        i = 0
        while i < len(out) and out[i].startswith("#"):
            i += 1
        out.insert(i, note)
    return "".join(out), changes


def lift_bytes(data):
    """colors.toml bytes in, (bytes, changes) out."""
    text, changes = lift_text(data.decode("utf-8"))
    return text.encode("utf-8"), changes


def _rewrite(path):
    with open(path, "rb") as f:
        data = f.read(1 << 20)
    new, changes = lift_bytes(data)
    if changes:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)))
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(new)
            os.replace(tmp, path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    return sorted(changes)


def main():
    if len(sys.argv) < 2:
        print(json.dumps({"ok": False, "error": "usage: readability.py <colors.toml>..."}))
        sys.exit(1)
    try:
        files = {p: _rewrite(p) for p in sys.argv[1:]}
    except Exception as ex:
        print(json.dumps({"ok": False, "error": str(ex)}))
        sys.exit(1)
    print(json.dumps({"ok": True, "files": files}))


if __name__ == "__main__":
    main()
