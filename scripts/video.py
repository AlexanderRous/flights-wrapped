"""Compose frames and encode the video."""
import csv
import multiprocessing as mp
import os
import shutil
import subprocess
import sys
from collections import Counter
from functools import lru_cache

import numpy as np
from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter, ImageFont

from flights import counts, totals
from globe import Camera, Earth
from icons import ICONS, stamp
from places import ASSETS
from timeline import arc

# line and dots, glow, and the smaller finale text
COLORS = {
    "gold": ((255, 201, 89), (255, 120, 20), (255, 214, 153)),
    "blue": ((92, 200, 255), (20, 110, 255), (178, 226, 255)),
    "white": ((255, 255, 255), (120, 140, 170), (222, 230, 240)),
}
WHITE = (255, 255, 255)
BOXES = {"dark": ((8, 12, 22), 165), "frosted": (WHITE, 50)}  # color, opacity out of 255
KM = 1.609344
DASH, GAP = 10, 7  # railroad line pattern
SS = 2  # overlay lines are drawn at this multiple, then shrunk, to look smooth


def ease(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def pop(x):
    """0 to 1 with a small overshoot."""
    x = min(max(x, 0.0), 1.0) - 1
    return 1 + 2.4 * x ** 3 + 1.4 * x ** 2


def find_font():
    """(path, index) of real Helvetica Bold if installed, else the bundled lookalike."""
    for folder in ("/System/Library/Fonts", "/Library/Fonts"):
        path = os.path.join(folder, "Helvetica.ttc")
        for i in range(8):
            try:
                if ImageFont.truetype(path, 10, index=i).getname() == ("Helvetica", "Bold"):
                    return path, i
            except OSError:
                break
    return str(ASSETS / "texgyreheros-bold.otf"), 0


@lru_cache(None)
def flag_boxes():
    """Where each country's flag sits in flags.png."""
    with open(ASSETS / "flags.csv", encoding="utf-8", newline="") as f:
        return {r["country"]: tuple(int(r[k]) for k in ("x", "y", "width", "height")) for r in csv.DictReader(f)}


def palette(color):
    """Line, glow and text colors for a preset, a color name or a #hex code."""
    if color.lower() in COLORS:
        return COLORS[color.lower()]
    line = ImageColor.getrgb(color)[:3]  # ValueError if it is not a color
    low = min(line) * 0.6
    glow = tuple(int((c - low) * 0.8) for c in line)
    return line, glow, tuple(int(c * 0.6 + 255 * 0.4) for c in line)


class Renderer:
    def __init__(self, flights, timeline, size, title, km=False, box="dark", color="gold"):
        self.flights, self.tl, self.size, self.title, self.km = flights, timeline, size, title, km
        self.box = box
        self.line, self.glow, self.accent = palette(color)
        self.k = min(size) / 1080
        self.earth = Earth()
        self.font_file, self.font_index = find_font()
        self.fonts, self.flags = {}, {}
        self.paths = [self._path(f, np.linspace(0, 1, 73 if f.path is None else 400)) for f in flights]

    @staticmethod
    def _path(f, t):
        if f.path is not None:  # on the ground, a hair above it so it never sinks in
            i = np.linspace(0, 1, len(f.path))
            return 1.0008 * np.stack([np.interp(np.atleast_1d(t), i, f.path[:, k]) for k in range(3)], 1)
        a, b = f.origin.vec, f.dest.vec
        angle = np.arctan2(np.linalg.norm(np.cross(a, b)), a @ b)
        lift = 0.16 * angle * np.sin(np.pi * np.atleast_1d(t)) ** 0.9
        return arc(a, b, t) * (1 + np.minimum(lift, 0.13 * np.sin(np.pi * np.atleast_1d(t))))[:, None]

    def font(self, px):
        px = max(int(round(px * self.k)), 1)
        if px not in self.fonts:
            self.fonts[px] = ImageFont.truetype(self.font_file, px, index=self.font_index)
        return self.fonts[px]

    def flag(self, country, height):
        """Flag emoji at the given pixel height, or None if there is none."""
        key = (country, height)
        if key not in self.flags:
            im = None
            if country in flag_boxes():
                x, y, w, h = flag_boxes()[country]
                with Image.open(ASSETS / "flags.png") as sheet:
                    im = sheet.convert("RGBA").crop((x, y, x + w, y + h))
                im = im.resize((round(im.width * height / im.height), height), Image.LANCZOS)
            self.flags[key] = im
        return self.flags[key]

    def frame(self, n):
        t = n / self.tl.fps
        cam = Camera(self.tl.target[n], self.tl.width[n], self.size)
        img = Image.fromarray(self.earth.render(cam))
        img = self._routes(img, cam, t)
        self._dots(img, cam, t)
        self._traveler(img, cam, t)
        self._labels(img, cam, t)
        self._captions(img, t)
        return img

    # --- routes -----------------------------------------------------------
    def _routes(self, img, cam, t):
        done, live = Counter(), None
        shape = {}
        for i, leg in enumerate(self.tl.legs):
            if t < leg.start:
                break
            f = leg.flight
            key = frozenset((f.origin.code, f.dest.code, f.mode))
            if t >= leg.end:
                done[key] += 1
                shape.setdefault(key, i)
            else:
                live = (i, leg.progress(t))
        w, h = self.size
        past = Image.new("L", (w * SS, h * SS))
        d = ImageDraw.Draw(past)
        for key, count in sorted(done.items(), key=lambda x: x[1]):
            i = shape[key]
            strength = min(105 + 45 * count, 255)
            self._line(d, cam, self.paths[i], strength, 2.6 + 0.6 * min(count, 6), self.flights[i].mode)
        if live and live[1] > 0:
            i, p = live
            f = self.flights[i]
            path = self._path(f, np.linspace(0, p, 60 if f.path is None else 400))
            self._line(d, cam, path, 255, 6 if f.mode == "flight" else 4.2, f.mode)
        core = past.resize((w, h), Image.BOX)
        glow = core.resize((w // 4, h // 4), Image.BOX).filter(ImageFilter.GaussianBlur(4 * self.k))
        glow = glow.resize((w, h), Image.BILINEAR).point(lambda v: min(int(v * 1.5), 255))
        tint = Image.merge("RGB", [glow.point(lambda v, c=c: v * c // 255) for c in self.glow])
        img = ImageChops.screen(img, tint)
        img.paste(self.line, (0, 0), core)
        return img

    def _line(self, d, cam, path, strength, width, mode="flight"):
        x, y, ok = cam.project(path)
        lim = 4 * max(self.size)
        ok &= (np.abs(x) < lim) & (np.abs(y) < lim)
        width = max(int(round(width * SS * self.k)), 1)
        run = []
        for px, py, good in list(zip(x * SS, y * SS, ok)) + [(0, 0, False)]:
            if good:
                run.append((px, py))
                continue
            if len(run) > 1:
                for piece in self._dashes(run) if mode == "train" else [run]:
                    d.line(piece, fill=int(strength), width=width, joint="curve")
            run = []

    def _dashes(self, run):
        """Cut a line into dashes that start and end exactly where they should."""
        q = np.array(run)
        s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(q, axis=0).T))])
        on, step = DASH * SS * self.k, (DASH + GAP) * SS * self.k
        for a in np.arange(0, s[-1], step):
            b = min(a + on, s[-1])
            at = np.concatenate([[a], s[(s > a) & (s < b)], [b]])
            yield list(zip(np.interp(at, s, q[:, 0]).tolist(), np.interp(at, s, q[:, 1]).tolist()))

    # --- stops and travelers -----------------------------------------------
    def _dots(self, img, cam, t):
        seen = {}
        for lb in self.tl.labels:
            if t >= lb.on:
                seen.setdefault(lb.airport.code, lb.airport)
        if not seen:
            return
        # Shrink as the camera pulls back, where airports sit close together.
        r = (8 - 2.5 * ease((t - self.tl.legs[-1].end) / 0.7)) * self.k
        x, y, ok = cam.project(np.array([a.vec for a in seen.values()]))
        for px, py, good in zip(x, y, ok):
            if good and -50 < px < self.size[0] + 50 and -50 < py < self.size[1] + 50:
                _disc(img, px, py, r, self.line)

    def _traveler(self, img, cam, t):
        for i, leg in enumerate(self.tl.legs):
            if leg.start <= t < leg.end:
                break
        else:
            return
        p, f = leg.progress(t), leg.flight
        if not 0 < p < 1:
            return
        grow = min(1, 6 * p + 0.3, 6 * (1 - p) + 0.3)
        parts, long = ICONS[f.mode]
        if f.path is None:
            x, y, ok = cam.project(self._path(f, np.array([p, min(p + 0.01, 1), max(p - 0.01, 0)])))
        else:
            # Point along the average direction of the road under the icon, and
            # stay small enough that a short trip is not hidden behind it.
            x, y, ok = cam.project(self.paths[i])
            s = np.concatenate([[0], np.cumsum(np.hypot(np.diff(x), np.diff(y)))])
            here = np.interp(p, np.linspace(0, 1, len(s)), s)
            grow *= float(np.clip(s[-1] / (3 * long * self.k), 0.45, 1))
            reach = 0.35 * long * self.k * grow
            at = np.array([here, min(here + reach, s[-1]), max(here - reach, 0)])
            ok = [bool(ok[int(p * (len(s) - 1))])]
            x, y = np.interp(at, s, x), np.interp(at, s, y)
        if ok[0]:
            stamp(img, x[0], y[0], np.arctan2(y[1] - y[2], x[1] - x[2]), parts, self.k * grow, self.k)

    # --- words ---------------------------------------------------------------
    def _text(self, img, lines, cx, y, alpha, scale=1.0, below=False, country=None):
        """Centered lines of (text, size, color), kept inside the frame.

        With a country, its flag goes in front and a glass box behind."""
        if alpha <= 0.01:
            return
        w, h = self.size
        rows = []
        for i, (text, px, color) in enumerate(lines):
            for attempt in range(2):
                f = self.font(px)
                flag = self.flag(country, max(round(f.size * 0.62), 1)) if country and i == 0 else None
                lead = flag.width + round(f.size * 0.26) if flag else 0
                width = lead + f.getlength(text)
                if width <= w * 0.88:
                    break
                px *= w * 0.88 / width
            rows.append((text, f, color, width, int(f.size * 1.2), flag, lead))
        pad = int(24 * self.k)
        bw, bh = int(max(r[3] for r in rows)) + 2 * pad, sum(r[4] for r in rows) + 2 * pad
        block, ty = Image.new("RGBA", (bw, bh)), pad
        glass = None
        if country:
            edge, tall = int(22 * self.k), int(65 * self.k)
            top = (bh - tall) // 2
            shape = Image.new("L", (bw * 4, bh * 4))
            ImageDraw.Draw(shape).rounded_rectangle([(pad - edge) * 4, top * 4, (bw - pad + edge) * 4, (top + tall) * 4],
                                                    18 * self.k * 4, fill=255)
            glass = shape.resize((bw, bh), Image.BOX)
            color, opacity = BOXES[self.box]
            block.paste(color + (255,), (0, 0, bw, bh))
            block.putalpha(glass.point(lambda v: v * opacity // 255))
        for text, f, color, tw, lh, flag, lead in rows:
            x, base = (bw - tw) / 2, ty + lh / 2 + f.size * 0.36
            if flag:  # centered on the capital letters
                block.alpha_composite(flag, (int(x), int(base - f.size * 0.36 - flag.height / 2)))
            letters = Image.new("L", (bw, bh))
            ImageDraw.Draw(letters).text((x + lead, base), text, font=f, fill=255, anchor="ls")
            row = Image.new("RGBA", (bw, bh), color)
            row.putalpha(letters)  # keeps edges the text color, with no dark fringe
            block.alpha_composite(row)
            ty += lh
        if abs(scale - 1) > 0.005:
            block = block.resize((max(int(bw * scale), 1), max(int(bh * scale), 1)), Image.BICUBIC)
            glass = glass and glass.resize(block.size, Image.BICUBIC)
        a = block.getchannel("A").point(lambda v: int(v * alpha))
        m = int(20 * self.k)
        out = 0 if country else pad  # a box stays fully inside the margin
        x0 = int(np.clip(cx - block.width / 2, m - out, max(w - block.width - m + out, m - out)))
        top = y - pad * scale if below else y - block.height + pad * scale
        y0 = int(np.clip(top, m, h - block.height - m))
        if glass and self.box == "frosted":
            r = int(36 * self.k)
            behind = img.crop((x0 - r, y0 - r, x0 + block.width + r, y0 + block.height + r))
            behind = behind.filter(ImageFilter.GaussianBlur(12 * self.k)).crop((r, r, r + block.width, r + block.height))
            img.paste(behind, (x0, y0), glass.point(lambda v: int(v * alpha)))
        img.paste(block.convert("RGB"), (x0, y0), a)

    def _labels(self, img, cam, t):
        for lb in self.tl.labels:
            if not lb.on <= t <= lb.off:
                continue
            x, y, ok = cam.project(lb.airport.vec)
            if not ok[0]:
                continue
            a = min((t - lb.on) / 0.12, (lb.off - t) / 0.2, 1)
            self._text(img, [(lb.airport.city, 45, WHITE)],
                       x[0], y[0] + (-28 if lb.above else 28) * self.k, a,
                       max(pop((t - lb.on) / 0.26), 0.3), below=not lb.above, country=lb.airport.country)

    def _captions(self, img, t):
        w, h = self.size
        cx = w / 2
        s = t - self.tl.finale
        if s < 0:
            return
        _, dist = totals(self.flights)
        unit_name, dist = ("kilometers", dist * KM) if self.km else ("miles", dist)
        x = 1 - (1 - min(max((s - 0.5) / 1.6, 0), 1)) ** 3
        a = ease((s - 0.4) / 0.4)
        trips = " \u00b7 ".join(f"{round(n * x):,} {word}" for n, word in counts(self.flights))
        self._text(img, [(self.title, 38, self.accent)], cx, h * 0.14, a)
        self._text(img, [(trips, 73, WHITE),
                         (f"{round(dist * x):,} {unit_name}", 50, self.accent)], cx, h * (0.86 if h > w else 0.97), a)


def _disc(img, x, y, r, color):
    n = int(r) + 2
    ox, oy = int(x) - n, int(y) - n
    m = Image.new("L", (n * 8, n * 8))
    cx, cy = (x - ox) * 4, (y - oy) * 4
    ImageDraw.Draw(m).ellipse([cx - r * 4, cy - r * 4, cx + r * 4, cy + r * 4], fill=255)
    img.paste(color, (ox, oy), m.resize((n * 2, n * 2), Image.BOX))


# --- encoding ----------------------------------------------------------------
_R = None


def _start(args):
    global _R
    _R = Renderer(*args)


def _bytes(n):
    return _R.frame(n).tobytes()


def find_ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        raise RuntimeError("ffmpeg was not found. Install it, or run: pip install imageio-ffmpeg") from None


def encode(args, out, workers=None, quiet=False):
    timeline, (w, h) = args[1], args[2]
    exe = find_ffmpeg()
    from globe import prepare_texture
    prepare_texture()  # once, before the workers start
    workers = workers or os.cpu_count() or 1
    cmd = [exe, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(timeline.fps),
           "-i", "-", "-an", "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-c:v", "libx264", "-preset", "medium",
           "-crf", "19", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
           "-movflags", "+faststart", str(out)]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        with mp.Pool(workers, _start, (args,)) as pool:
            for n, data in enumerate(pool.imap(_bytes, range(timeline.frames), chunksize=2), 1):
                enc.stdin.write(data)
                if not quiet and (n % 60 == 0 or n == timeline.frames):
                    print(f"  {n}/{timeline.frames} frames", file=sys.stderr, flush=True)
    except BrokenPipeError:
        pass  # ffmpeg stopped early; its exit code is checked below
    finally:
        try:
            enc.stdin.close()
        except BrokenPipeError:
            pass
        code = enc.wait()
    if code:
        raise RuntimeError(f"ffmpeg failed (exit code {code})")
