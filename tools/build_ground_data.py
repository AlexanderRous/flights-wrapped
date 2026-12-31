"""Rebuild assets/roads.bin, assets/rails.bin and assets/cities.csv from Natural Earth.

    python3 tools/build_ground_data.py FOLDER

FOLDER holds ne_10m_roads.zip, ne_10m_railroads.zip and ne_10m_populated_places.zip
from https://www.naturalearthdata.com (public domain).
"""
import csv
import io
import struct
import sys
import zipfile
import zlib
from collections import Counter
from pathlib import Path

import numpy as np

ASSETS = Path(__file__).resolve().parent.parent / "assets"
SCALE = 100        # coordinates are stored in 1/100 degree, about 0.7 miles
TOLERANCE = 1.5    # detail to drop, in those units
BRIDGE = 6         # join a loose end to a line this close, in those units


def records(path):
    """[(attributes, geometry bytes)] from a zipped shapefile."""
    z = zipfile.ZipFile(path)
    get = lambda ext: z.read(next(n for n in z.namelist() if n.endswith(ext)))
    d, b = get(".dbf"), get(".shp")
    _, head, size = struct.unpack("<IHH", d[4:12])
    fields, p, at = [], 32, 1
    while d[p] != 0x0D:
        fields.append((d[p:p + 11].split(b"\0")[0].decode().lower(), at, d[p + 16]))
        at += d[p + 16]
        p += 32
    out, p, i = [], 100, 0
    while p < len(b):
        n = struct.unpack(">i", b[p + 4:p + 8])[0] * 2
        row = d[head + i * size:head + (i + 1) * size]
        out.append(({k: row[o:o + w].decode("utf8", "replace").strip(" \0") for k, o, w in fields}, b[p + 8:p + 8 + n]))
        p, i = p + 8 + n, i + 1
    return out


def lines(path):
    for at, r in records(path):
        if struct.unpack("<i", r[:4])[0] not in (3, 13, 23):
            continue
        k, m = struct.unpack("<2i", r[36:44])
        s = list(struct.unpack(f"<{k}i", r[44:44 + 4 * k])) + [m]
        a = np.frombuffer(r, "<f8", 2 * m, 44 + 4 * k).reshape(-1, 2)
        for j in range(k):
            q = np.rint(a[s[j]:s[j + 1]] * SCALE).astype(int)
            q = q[np.r_[True, (np.diff(q, axis=0) != 0).any(1)]]
            if len(q) > 1:
                yield q, "ferry" in at.get("type", "").lower()


def simplify(a, keep):
    """Douglas-Peucker, always keeping the marked points."""
    keep = keep.copy()
    stack = list(zip(np.flatnonzero(keep)[:-1], np.flatnonzero(keep)[1:]))
    while stack:
        i, j = stack.pop()
        if j - i < 2:
            continue
        d, v = a[j] - a[i], a[i + 1:j] - a[i]
        n = np.hypot(*d)
        e = np.abs(d[0] * v[:, 1] - d[1] * v[:, 0]) / n if n else np.hypot(v[:, 0], v[:, 1])
        m = int(e.argmax())
        if e[m] > TOLERANCE:
            m += i + 1
            keep[m] = True
            stack += [(i, m), (m, j)]
    return a[keep]


def network(path, out):
    all_lines = list(lines(path))
    uses = Counter(p for q, _ in all_lines for p in set(map(tuple, q)))
    # Join loose ends to the nearest other line, so that routes connect.
    grid = {}
    for i, (q, _) in enumerate(all_lines):
        for p in map(tuple, q):
            grid.setdefault((p[0] // BRIDGE, p[1] // BRIDGE), []).append((p, i))
    bridges, joined = [], set()
    for i, (q, _) in enumerate(all_lines):
        for end in (tuple(q[0]), tuple(q[-1])):
            if uses[end] > 1:
                continue
            gx, gy = end[0] // BRIDGE, end[1] // BRIDGE
            near = [(np.hypot(p[0] - end[0], p[1] - end[1]), p) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                    for p, k in grid.get((gx + dx, gy + dy), ()) if k != i]
            near = [x for x in near if x[0] <= BRIDGE]
            if near:
                p = min(near)[1]
                bridges.append((np.array([end, p]), False))
                joined.add(p)
    small = []
    for q, ferry in all_lines:
        keep = np.array([uses[p] > 1 or p in joined for p in map(tuple, q)])
        keep[[0, -1]] = True
        small.append((simplify(q, keep), ferry))
    small += bridges
    # Not .npz, which is a zip: Claude refuses skills with a zip inside.
    data = io.BytesIO()
    for a in (np.array(SCALE), np.array([len(q) for q, _ in small], "<u2"), np.array([f for _, f in small]),
              np.array([q[0] for q, _ in small], "<i4").T, np.concatenate([np.diff(q, axis=0) for q, _ in small]).astype("<i2").T):
        np.save(data, a)
    out.write_bytes(zlib.compress(data.getvalue(), 9))
    print(f"{out.name}: {len(small)} lines, {sum(len(q) for q, _ in small)} points, {len(bridges)} joins, {out.stat().st_size / 1e6:.2f} MB")


def cities(path, out):
    fix = {"Kosovo": "XK", "Northern Cyprus": "CY", "Somaliland": "SO"}
    rows = []
    for at, _ in records(path):
        cc = at["iso_a2"] if len(at["iso_a2"]) == 2 and at["iso_a2"].isalpha() else fix.get(at["adm0name"], "")
        rows.append((at["name"], at["nameascii"], at["adm1name"], at["adm0name"], cc,
                     round(float(at["latitude"]), 3), round(float(at["longitude"]), 3), int(float(at["pop_max"]))))
    rows.sort(key=lambda r: (r[1], r[4], r[2]))
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["name", "ascii", "region", "country_name", "country", "lat", "lon", "people"])
        w.writerows(rows)
    print(f"{out.name}: {len(rows)} cities, {out.stat().st_size / 1e6:.2f} MB, no country code: {[r[0] for r in rows if not r[4]]}")


if __name__ == "__main__":
    src = Path(sys.argv[1])
    network(src / "ne_10m_roads.zip", ASSETS / "roads.bin")
    network(src / "ne_10m_railroads.zip", ASSETS / "rails.bin")
    cities(src / "ne_10m_populated_places.zip", ASSETS / "cities.csv")
