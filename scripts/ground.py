"""Find cities, and real road and rail routes between them."""
import csv
import heapq
import io
import math
import re
import unicodedata
import zlib
from functools import lru_cache

import numpy as np

from places import ASSETS, EARTH_MILES, Place

SNAP = 40           # miles a place may be from the nearest road or railroad
DETOUR = 3.0        # a longer way round than this is not a believable route
STATES = dict(zip(
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD "
    "TN TX UT VT VA WA WV WI WY DC AB BC MB NB NL NS ON PE QC SK".split(),
    "Alabama,Alaska,Arizona,Arkansas,California,Colorado,Connecticut,Delaware,Florida,Georgia,Hawaii,Idaho,Illinois,Indiana,Iowa,"
    "Kansas,Kentucky,Louisiana,Maine,Maryland,Massachusetts,Michigan,Minnesota,Mississippi,Missouri,Montana,Nebraska,Nevada,"
    "New Hampshire,New Jersey,New Mexico,New York,North Carolina,North Dakota,Ohio,Oklahoma,Oregon,Pennsylvania,Rhode Island,"
    "South Carolina,South Dakota,Tennessee,Texas,Utah,Vermont,Virginia,Washington,West Virginia,Wisconsin,Wyoming,"
    "District of Columbia,Alberta,British Columbia,Manitoba,New Brunswick,Newfoundland and Labrador,Nova Scotia,Ontario,"
    "Prince Edward Island,Québec,Saskatchewan".split(",")))
COUNTRIES = {"usa": "US", "uk": "GB", "england": "GB", "scotland": "GB", "wales": "GB", "great britain": "GB", "uae": "AE"}


class PlaceError(Exception):
    """A place name that could not be settled."""


def plain(text):
    """Lower case, no accents or punctuation, so spellings compare equal."""
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    text = " ".join(re.sub(r"[^\w ]", " ", text.replace(".", "").casefold()).split())
    return re.sub(r"^st ", "saint ", text)


@lru_cache(None)
def _cities():
    index = {}
    with open(ASSETS / "cities.csv", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            keys = {plain(r["name"]), plain(r["ascii"]), plain(r["name"].split(",")[0])}
            for k in keys:
                index.setdefault(k, []).append(r)
    return index


def _in_region(row, region):
    want = plain(region)
    names = {plain(row["region"]), plain(row["country_name"]), row["country"].lower()}
    state = STATES.get(region.strip().upper().replace(".", ""))
    return (want in names or COUNTRIES.get(want) == row["country"]
            or bool(state and row["country"] in ("US", "CA") and plain(state) == plain(row["region"])))


def find_city(text, label=None):
    """A Place for 'Detroit', 'Portland, OR', 'Paris, France' or 'Moab, US @ 38.57 -109.55'."""
    name, at, spot = text.partition("@")
    first, _, region = (s.strip() for s in name.partition(","))
    if at:
        try:
            lat, lon = (float(v) for v in spot.replace(",", " ").split())
        except ValueError:
            lat = lon = 999
        if not first or abs(lat) > 90 or abs(lon) > 180:
            raise PlaceError(f"'{text}' needs a name, then @ latitude longitude, e.g. Moab, US @ 38.57 -109.55")
        country = COUNTRIES.get(plain(region), region.upper())
        return Place(f"{first} @ {lat:g} {lon:g}", label or first, country, lat, lon)
    rows = _cities().get(plain(name)) or [r for r in _cities().get(plain(first), []) if not region or _in_region(r, region)]
    if not rows:
        raise PlaceError(f"'{text}' is not in the city list (use a larger city nearby, an airport code, or add its position: "
                         f"{first or 'Name'}, US @ latitude longitude)")
    rows = sorted(rows, key=lambda r: -int(r["people"]))
    full = lambda r: f"{r['name'].split(',')[0]}, {r['region'] or r['country_name']}, {r['country']}"
    # A name shared by several cities is only safe when one is far better known.
    if len(rows) > 1 and int(rows[0]["people"]) < 20 * max(int(rows[1]["people"]), 1):
        raise PlaceError(f"'{text}' could be " + " or ".join(full(r) for r in rows[:4]) + "; add the state or country")
    r = rows[0]
    return Place(full(r), label or r["name"].split(",")[0], r["country"], float(r["lat"]), float(r["lon"]))


class Network:
    """Roads or railroads as a graph of points."""

    def __init__(self, file):
        data = io.BytesIO(zlib.decompress((ASSETS / file).read_bytes()))
        scale, count, ferry, start, step = (np.load(data) for _ in range(5))
        count, start, step = count.astype(int), start.T, step.T
        first = np.concatenate([[0], np.cumsum(count)[:-1]])
        moves = np.zeros((count.sum(), 2), int)
        inner = np.ones(len(moves), bool)
        inner[first] = False
        moves[inner] = step
        total = np.cumsum(moves, axis=0)
        points = total - np.repeat(total[first], count, 0) + np.repeat(start, count, 0)
        nodes, ids = np.unique(points, axis=0, return_inverse=True)
        ids = ids.ravel()
        b = np.flatnonzero(inner)
        u, v = ids[b - 1], ids[b]
        lon, lat = np.radians(nodes / scale).T
        self.vec = np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], 1)
        length = np.linalg.norm(self.vec[u] - self.vec[v], axis=1) * EARTH_MILES
        cost = length * np.where(np.repeat(ferry, count)[b], 3, 1)  # prefer land when there is a choice
        a, c, w, m = np.r_[u, v], np.r_[v, u], np.r_[cost, cost], np.r_[length, length]
        order = np.argsort(a, kind="stable")
        self.to, self.cost, self.length = c[order].tolist(), w[order].tolist(), m[order].tolist()
        self.first = np.searchsorted(a[order], np.arange(len(nodes) + 1)).tolist()

    def route(self, a, b):
        """(points as unit vectors, miles) along the shortest route, or None."""
        gap_a, gap_b = (np.linalg.norm(self.vec - p.vec, axis=1) * EARTH_MILES for p in (a, b))
        s, t = int(gap_a.argmin()), int(gap_b.argmin())
        if gap_a[s] > SNAP or gap_b[t] > SNAP:
            return None
        ahead = gap_b  # straight-line distance left, which never overestimates
        best, prev, closed, heap = {s: 0.0}, {}, set(), [(ahead[s], s)]
        while heap:
            _, n = heapq.heappop(heap)
            if n == t:
                break
            if n in closed:
                continue
            closed.add(n)
            for e in range(self.first[n], self.first[n + 1]):
                m, g = self.to[e], best[n] + self.cost[e]
                if g < best.get(m, math.inf):
                    best[m], prev[m] = g, (n, self.length[e])
                    heapq.heappush(heap, (g + ahead[m], m))
        else:
            return None
        path, miles = [t], float(gap_a[s] + gap_b[t])
        while path[-1] != s:
            n, d = prev[path[-1]]
            path.append(n)
            miles += d
        points = np.vstack([a.vec, self.vec[path[::-1]], b.vec])
        straight = np.linalg.norm(a.vec - b.vec) * EARTH_MILES
        return None if miles > DETOUR * straight + 30 else (points, miles)


@lru_cache(None)
def network(mode):
    return Network("roads.bin" if mode == "drive" else "rails.bin")


def even(points, n=400):
    """The same route as n evenly spaced, slightly softened points."""
    d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))])
    t = np.linspace(0, d[-1], n)
    v = np.stack([np.interp(t, d, points[:, i]) for i in range(3)], 1)
    k = np.hanning(9)[1:-1]
    p = np.pad(v, ((3, 3), (0, 0)), mode="edge")
    out = np.stack([np.convolve(p[:, i], k / k.sum(), "valid") for i in range(3)], 1)
    out[[0, -1]] = points[[0, -1]]
    return out / np.linalg.norm(out, axis=1, keepdims=True)
