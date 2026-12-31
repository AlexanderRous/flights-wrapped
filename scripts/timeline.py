"""Decide what happens, and where the camera is, at every frame."""
from dataclasses import dataclass

import numpy as np

from flights import connects

INTRO, GLIDE, FINALE = 0.5, 0.7, 5.0
MIN_WIDTH = 0.30      # closest view, in Earth radii across the short side
GROUND_WIDTH = 0.22   # drives and trains are short, so look a little closer
FULL_GLOBE = 2.9
SMOOTH = 0.28         # seconds of camera smoothing
FOLLOW = 0.72         # widest view during a flight; longer routes follow the plane
SPIN = 7.5            # finale length when the globe spins
EDGE = 0.42           # cosine of the angle from the center, about 65 degrees
SPEEDS = {"slow": 1 / 1.5, "standard": 1, "fast": 1.5, "extra-fast": 2.2}


@dataclass
class Leg:
    flight: object
    start: float
    end: float

    def progress(self, t):
        """Position of the plane along the route, 0 to 1."""
        x = np.clip(((t - self.start) / (self.end - self.start) - 0.06) / 0.78, 0, 1)
        return float(x * x * (3 - 2 * x))


@dataclass
class Label:
    airport: object
    on: float
    off: float
    above: bool = True   # which side of the airport keeps clear of the routes


@dataclass
class Timeline:
    fps: int
    legs: list
    labels: list
    finale: float
    duration: float
    target: np.ndarray   # unit vector the camera looks at, per frame
    width: np.ndarray    # view width in Earth radii, per frame

    @property
    def frames(self):
        return len(self.target)


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def arc(a, b, t):
    """Points along the great circle from a to b. t is a 1-D array."""
    t = np.atleast_1d(t)[:, None]
    w = np.arctan2(np.linalg.norm(np.cross(a, b)), a @ b)
    if np.pi - w < 1e-3:  # exactly opposite: any way round is shortest
        side = unit(np.cross(a, [0.0, 0.0, 1.0] if abs(a[2]) < 0.9 else [1.0, 0.0, 0.0]))
        return np.cos(w * t) * a + np.sin(w * t) * side
    if w < 1e-9:
        return np.repeat(a[None], len(t), 0)
    return (np.sin((1 - t) * w) * a + np.sin(t * w) * b) / np.sin(w)


def tangent(v):
    """East and north directions at a point on the globe."""
    east = np.cross([0.0, 0.0, 1.0], v)
    n = np.linalg.norm(east)
    east = east / n if n > 1e-6 else np.array([0.0, 1.0, 0.0])
    return east, np.cross(v, east)


def fit_width(points, center, size, margin=1.0, closest=MIN_WIDTH):
    """View width that keeps all the points comfortably in frame."""
    short = min(size)
    e, n = tangent(center)
    d = np.asarray(points)
    ew, ns = np.ptp(d @ e), np.ptp(d @ n)
    if (d @ center).min() < 0.1:
        return FULL_GLOBE
    w = max(ew / (0.62 * size[0] / short), ns / (0.5 * size[1] / short))
    return float(np.clip(w * margin, closest, FULL_GLOBE))


class View:
    """Where the camera looks during one trip."""

    def __init__(self, trip, size):
        self.a, self.b = trip.origin.vec, trip.dest.vec
        self.path = trip.path
        if self.path is None:
            points, self.mid = arc(self.a, self.b, np.linspace(0, 1, 9)), arc(self.a, self.b, 0.5)[0]
            angle = np.arctan2(np.linalg.norm(np.cross(self.a, self.b)), self.a @ self.b)
            fit = fit_width(points, self.mid, size)
        else:
            points = self.path[::20]
            self.mid = _middle(points, unit(points.mean(0)))
            angle = 2 * np.arccos(np.clip((points @ self.mid).min(), -1, 1))
            fit = fit_width(points, self.mid, size, closest=GROUND_WIDTH)
        # Lean from the middle of the route toward the traveler. On a long route,
        # stay close to the traveler instead of pulling back to fit it all.
        self.follow = 1 - 0.5 * min(1, FOLLOW / max(angle / 0.62, 1e-6))
        self.width = min(fit, FOLLOW)

    def aim(self, p):
        if self.path is None:
            return arc(self.a, self.b, 0.5 + self.follow * (p - 0.5))[0]
        here = self.path[int(round(p * (len(self.path) - 1)))]
        return unit(self.mid + self.follow * (here - self.mid))


def build(flights, fps, size, speed="standard"):
    rate = SPEEDS[speed]
    # No flight ever reaches 2 seconds, even at the slowest speed.
    slot = float(np.clip(32 / len(flights), 0.5, 1.28)) / rate
    glide = GLIDE / rate
    smooth = min(SMOOTH, 0.3 * slot)
    legs, glides, labels = [], [], []
    t = INTRO
    labels.append(Label(flights[0].origin, -1, 0))
    for i, f in enumerate(flights):
        if i and not connects(flights[i - 1], f):
            glides.append((t, t + glide, flights[i - 1].dest, f.origin))
            labels[-1].off = t + 0.36 * glide
            labels.append(Label(f.origin, t + 0.5 * glide, 0))
            t += glide
        legs.append(Leg(f, t, t + slot))
        labels[-1].off = t + 0.42 * slot
        labels.append(Label(f.dest, t + 0.70 * slot, 0))
        t += slot
    finale = t + 0.4
    labels[-1].off = finale
    # Routes arch north, so a name sits above only at the northern end.
    for lb in labels:
        near = [l.flight for l in legs if l.start < lb.off and l.end > lb.on]
        others = [a.lat for f in near for a in (f.origin, f.dest) if a.code != lb.airport.code]
        lb.above = not others or lb.airport.lat > max(others)

    ends = np.array([a.vec for f in flights for a in (f.origin, f.dest)])
    mean = ends.mean(0)
    center = unit(mean) if np.linalg.norm(mean) > 0.05 else ends[0]
    # Lean from the busiest area toward the middle of the full spread, so that
    # one distant trip is not stuck on the edge of the globe.
    center = unit(center + 1.5 * _middle(ends, center))
    final_width = max(fit_width(ends, center, size, 1.05), 0.8)
    # If any airport would sit near the edge of the globe, no single view works,
    # so spin once, starting from the last stop.
    world = (ends @ center).min() < EDGE
    if world:
        lats = [a.lat for f in flights for a in (f.origin, f.dest)]
        lat = np.radians(np.clip((min(lats) + max(lats)) / 2, -25, 25))
        lon = np.radians(flights[-1].dest.lon)
        center = np.array([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])
        final_width = FULL_GLOBE
    duration = finale + (SPIN if world else FINALE)
    n = int(round(duration * fps))
    target, width = np.zeros((n, 3)), np.zeros(n)
    views = [View(l.flight, size) for l in legs]
    li = gi = 0
    for k in range(n):
        s = k / fps
        if s < INTRO:
            # Open on the first airport, ready for takeoff.
            target[k], width[k] = views[0].aim(0), views[0].width
            continue
        if s >= legs[-1].end:
            target[k], width[k] = center, final_width
            if world:
                target[k] = _spin(center, 2 * np.pi * (s - legs[-1].end) / (duration - legs[-1].end))
            continue
        while gi < len(glides) and s >= glides[gi][1]:
            gi += 1
        while li < len(legs) - 1 and s >= legs[li].end:
            li += 1
        if gi < len(glides) and s >= glides[gi][0]:
            g0, g1, a, b = glides[gi]
            x = (s - g0) / (g1 - g0)
            x = x * x * (3 - 2 * x)
            target[k] = arc(a.vec, b.vec, x)[0]
            hop = fit_width([a.vec, b.vec], arc(a.vec, b.vec, 0.5)[0], size)
            width[k] = max(hop * 0.8, MIN_WIDTH)
            continue
        leg = legs[li]
        target[k], width[k] = views[li].aim(leg.progress(s)), views[li].width
    return Timeline(fps, legs, labels, finale, duration, _smooth_dirs(target, fps, smooth), np.exp(_smooth(np.log(width), fps, smooth)))


def _middle(points, start):
    """Center of the smallest circle on the globe that holds all the points."""
    c = start
    for i in range(1, 400):
        far = points[np.argmin(points @ c)]
        c = unit(c + (far - c) / (i + 1))
    return c


def _spin(v, angle):
    c, s = np.cos(angle), np.sin(angle)
    return np.array([c * v[0] - s * v[1], s * v[0] + c * v[1], v[2]])


def _smooth(x, fps, sigma):
    r = int(3 * sigma * fps)
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / (sigma * fps)) ** 2)
    k /= k.sum()
    p = np.pad(x, (r, r), mode="edge")
    return np.convolve(p, k, "valid")


def _smooth_dirs(v, fps, sigma):
    return unit(np.stack([_smooth(v[:, i], fps, sigma) for i in range(3)], 1))
