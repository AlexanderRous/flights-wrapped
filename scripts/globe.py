"""Draw the satellite globe from any camera position."""
import hashlib
import os
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from flights import ASSETS
from timeline import FULL_GLOBE, MIN_WIDTH, tangent, unit

HALF_FOV = np.tan(np.radians(20))
SPACE = np.array([3, 5, 12], np.float32)
AIR = np.array([95, 160, 255], np.float32)


class Camera:
    """Looks at a point on the globe, leaning back so routes arch upward."""

    def __init__(self, target, width, size):
        self.size, self.width = size, width
        w, h = size
        dist = width / (2 * HALF_FOV)
        x = np.clip(np.log(width / MIN_WIDTH) / np.log(FULL_GLOBE / MIN_WIDTH), 0, 1)
        tilt = np.radians(36 * (1 - x) + 6 * x)
        _, north = tangent(target)
        self.pos = target + dist * (np.cos(tilt) * target - np.sin(tilt) * north)
        self.f = unit(target - self.pos)
        self.r = unit(np.cross(self.f, north))
        self.u = np.cross(self.r, self.f)
        self.focal = min(w, h) / 2 / HALF_FOV

    def project(self, pts):
        """Screen x, y and whether each point is visible (not behind the globe)."""
        d = np.atleast_2d(pts) - self.pos
        z = d @ self.f
        safe = np.maximum(z, 1e-6)
        x = self.size[0] / 2 + self.focal * (d @ self.r) / safe
        y = self.size[1] / 2 - self.focal * (d @ self.u) / safe
        dist = np.linalg.norm(d, axis=1)
        ray = d / dist[:, None]
        b = ray @ self.pos
        disc = b * b - (self.pos @ self.pos - 1)
        hit = np.where(disc > 0, -b - np.sqrt(np.maximum(disc, 0)), np.inf)
        return x, y, (z > 0) & ((hit < 0) | (hit > dist - 0.004))


class Earth:
    """Satellite texture with smaller copies for distant views."""

    def __init__(self):
        self.levels = [np.load(p, mmap_mode="r") for p in prepare_texture()]
        rng = np.random.default_rng(7)
        self.stars = unit(rng.normal(size=(2600, 3)))
        self.star_light = 70 + 185 * rng.random(2600) ** 3

    def _pick(self, cam):
        # Radians of globe per output pixel at the center of the view.
        need = 2 * np.pi / (cam.width / min(cam.size)) * 1.15
        for lv in reversed(self.levels):
            if lv.shape[1] >= need:
                return lv
        return self.levels[0]

    def render(self, cam):
        w, h = cam.size
        f32 = np.float32
        px = ((np.arange(w) + 0.5 - w / 2) / cam.focal).astype(f32)
        py = ((h / 2 - np.arange(h) - 0.5) / cam.focal).astype(f32)
        X, Y = np.meshgrid(px, py)
        inv = 1 / np.sqrt(1 + X * X + Y * Y)
        f, r, u, pos = (v.astype(f32) for v in (cam.f, cam.r, cam.u, cam.pos))
        b = (f @ pos + X * (r @ pos) + Y * (u @ pos)) * inv
        c = float(cam.pos @ cam.pos)
        near2 = c - b * b                      # squared distance of ray from center
        img = np.empty((h, w, 3), f32)
        img[:] = SPACE
        self._draw_stars(img, cam)
        near = np.sqrt(np.maximum(near2, 0))
        px_size = np.sqrt(c - 1) / cam.focal   # one pixel, at the edge of the globe
        halo = np.exp(-np.maximum(near - 1, 0) / 0.022) * 0.75 * (b < 0)
        img += halo[..., None] * AIR

        hit = (near2 < 1) & (b < 0)
        X, Y, inv, b, n2 = X[hit], Y[hit], inv[hit], b[hit], near2[hit]
        cosv = np.sqrt(1 - n2)
        t = -b - cosv
        P = [pos[i] + t * inv * (f[i] + X * r[i] + Y * u[i]) for i in range(3)]
        tex = self._pick(cam)
        th, tw = tex.shape[:2]
        tu = (np.arctan2(P[1], P[0]) / (2 * np.pi) + 0.5) * tw - 0.5
        tv = (0.5 - np.arcsin(np.clip(P[2], -1, 1)) / np.pi) * th - 0.5
        rgb = _sample(tex, tu, tv)
        rim = (1 - cosv) ** 3
        rgb = rgb * (0.62 + 0.38 * cosv)[:, None]
        rgb = rgb * (1 - 0.7 * rim)[:, None] + AIR * (0.7 * rim)[:, None]
        edge = np.clip((1 - near[hit]) / px_size, 0, 1)[:, None]
        img[hit] = rgb * edge + img[hit] * (1 - edge)
        return np.clip(img, 0, 255).astype(np.uint8)

    def _draw_stars(self, img, cam):
        h, w = img.shape[:2]
        z = self.stars @ cam.f
        ok = z > 0.1
        x = (w / 2 + cam.focal * (self.stars[ok] @ cam.r) / z[ok])
        y = (h / 2 - cam.focal * (self.stars[ok] @ cam.u) / z[ok])
        keep = (x > 1) & (x < w - 2) & (y > 1) & (y < h - 2)
        x, y, light = x[keep], y[keep], self.star_light[ok][keep]
        xi, yi = x.astype(int), y.astype(int)
        fx, fy = x - xi, y - yi
        for dx, dy, a in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
            np.add.at(img, (yi + dy, xi + dx), (light * a)[:, None])


def _sample(tex, u, v):
    """Smooth lookup that wraps east-west and stops at the poles."""
    th, tw = tex.shape[:2]
    u0, v0 = np.floor(u), np.floor(v)
    fu, fv = (u - u0)[:, None], (v - v0)[:, None]
    u0, v0 = u0.astype(np.int32), v0.astype(np.int32)
    u1, v1 = (u0 + 1) % tw, np.clip(v0 + 1, 0, th - 1)
    u0, v0 = u0 % tw, np.clip(v0, 0, th - 1)
    top = tex[v0, u0] * (1 - fu) + tex[v0, u1] * fu
    bot = tex[v1, u0] * (1 - fu) + tex[v1, u1] * fu
    return top * (1 - fv) + bot * fv


def prepare_texture():
    """Unpack the satellite image once, so every worker can share it."""
    src = ASSETS / "earth.jpg"
    tag = hashlib.sha256(f"{src.stat().st_size}-{src.stat().st_mtime_ns}".encode()).hexdigest()[:12]
    folder = Path(tempfile.gettempdir()) / f"flights-wrapped-{os.getuid() if hasattr(os, 'getuid') else 'user'}-{tag}"
    folder.mkdir(mode=0o700, exist_ok=True)
    paths = [folder / f"{i}.npy" for i in range(4)]
    if not all(p.exists() for p in paths):
        Image.MAX_IMAGE_PIXELS = None  # our own bundled file
        im = Image.open(src).convert("RGB")
        for i, p in enumerate(paths):
            a = np.asarray(im, np.uint8)
            part = p.with_suffix(f".{os.getpid()}.tmp")
            with open(part, "wb") as f:
                np.save(f, a)
            os.replace(part, p)
            im = im.resize((im.width // 2, im.height // 2), Image.BOX)
    return paths
