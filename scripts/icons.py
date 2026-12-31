"""The plane, car and train, seen from above and facing right."""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

WHITE, GLASS, BLACK = (255, 255, 255), (34, 44, 62), (0, 0, 0)


def _corner(x, y, r, a0):
    return [(x + r * np.cos(v), y + r * np.sin(v)) for v in np.radians(np.arange(a0, a0 + 91, 10))]


def _box(x0, x1, half, r):
    return (_corner(x1 - r, half - r, r, 0) + _corner(x0 + r, half - r, r, 90)
            + _corner(x0 + r, r - half, r, 180) + _corner(x1 - r, r - half, r, 270))


def _nose(x0, x1, tip, half, r):
    """Flat back with corner radius r, rounded front from x1 to the tip."""
    v = np.linspace(0, 1, 24)
    side = list(zip(x1 + (tip - x1) * v, half * (1 - v ** 2.3) ** 0.5))
    side = _corner(x0 + r, half - r, r, 90)[::-1] + side
    return side + [(x, -y) for x, y in side[::-1]]


def _bar(x0, x1, y0, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


_wing = [(1.0, 0), (.86, .1), (.35, .12), (-.22, .92), (-.42, .92), (-.12, .13), (-.62, .1), (-.86, .38), (-1, .38), (-.86, 0)]
_plane = [(a * 34, b * 34) for a, b in _wing + [(a, -b) for a, b in reversed(_wing[1:-1])]]

_train = [(_nose(-18, 7, 20, 6.5, 2.6), WHITE), (_nose(7, 9, 14, 4.2, 0.4), GLASS),
          (_bar(-13.5, 2.5, -4.2, -2.9), BLACK), (_bar(-13.5, 2.5, 2.9, 4.2), BLACK)]


def _grow(outline, by):
    return [(x * by, y * by) for x, y in outline]


# mode: ([(outline, color), ...] with the body first, length)
ICONS = {
    "flight": ([(_plane, WHITE)], 68),
    "drive": ([(_box(-25, 25, 12.5, 7), WHITE), (_box(3, 11, 9, 2), GLASS), (_box(-18, -12, 8.5, 2), GLASS)], 50),
    "train": ([(_grow(outline, 1.35), color) for outline, color in _train], 51),
}


def stamp(img, x, y, angle, parts, scale, k):
    """Draw an icon with a soft shadow. k is the frame's pixel scale."""
    rot = np.array([[np.cos(angle), np.sin(angle)], [-np.sin(angle), np.cos(angle)]]) * scale
    r = int(51 * scale) + 4
    ox, oy = int(x) - r, int(y) - r
    masks = []
    for outline, color in parts:
        m = Image.new("L", (r * 8, r * 8))
        ImageDraw.Draw(m).polygon([tuple(q) for q in (np.array(outline) @ rot + [x - ox, y - oy]) * 4], fill=255)
        masks.append((m.resize((r * 2, r * 2), Image.BOX), color))
    shadow = masks[0][0].filter(ImageFilter.GaussianBlur(5 * k)).point(lambda v: int(v * 0.7))
    img.paste((0, 0, 0), (ox, oy + int(5 * k)), shadow)
    for m, color in masks:
        img.paste(color, (ox, oy), m)
