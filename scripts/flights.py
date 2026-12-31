"""Read and check a list of flights, drives and train rides."""
import csv
import datetime as dt
from dataclasses import dataclass, field, replace

import numpy as np

from places import ASSETS, Place, miles

MODES = {"flight": "flight", "fly": "flight", "plane": "flight", "air": "flight",
         "drive": "drive", "car": "drive", "road": "drive",
         "train": "train", "rail": "train"}
SAME_PLACE = 60  # miles; closer than this, a city and an airport count as one stop


class ListError(Exception):
    """The list has a problem the user needs to fix."""


@dataclass(frozen=True)
class Flight:
    """One trip: a flight, or a drive or train ride along a real route."""
    date: dt.date
    origin: Place
    dest: Place
    airline: str = ""
    mode: str = "flight"
    path: np.ndarray = field(default=None, compare=False, repr=False)  # ground trips only
    ground_miles: float = 0.0

    @property
    def miles(self):
        return miles(self.origin, self.dest) if self.mode == "flight" else self.ground_miles


def load_airports(labels=None):
    labels = labels or {}
    with open(ASSETS / "airports.csv", encoding="utf-8", newline="") as f:
        return {
            r["iata"]: Place(r["iata"], labels.get(r["iata"], r["city"]), r["country"], float(r["lat"]), float(r["lon"]))
            for r in csv.DictReader(f)
        }


def load(path, labels=None):
    """Return (trips in travel order, warnings). Raises ListError."""
    airports = load_airports(labels)
    out, rows, problems = [], [], []
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        reader.fieldnames = [(h or "").strip().lower() for h in reader.fieldnames or []]
        if not {"date", "from", "to"} <= set(reader.fieldnames):
            raise ListError("The list needs the columns: date,from,to (mode and airline are optional).")
        for r in reader:
            row = f"row {reader.line_num}"
            get = lambda k: (r.get(k) or "").strip()
            if not any(get(k) for k in ("date", "from", "to")):
                continue
            date = None
            try:
                date = dt.datetime.strptime(get("date"), "%Y-%m-%d").date()
            except ValueError:
                problems.append(f"{row}: '{get('date')}' is not a valid date (use YYYY-MM-DD)")
            mode = MODES.get(get("mode").lower() or "flight")  # flights unless the list says otherwise
            if not mode:
                problems.append(f"{row}: unknown mode '{get('mode')}' (use flight, drive or train)")
                continue
            ends = []
            for text in (get("from"), get("to")):
                try:
                    ends.append(_place(text, mode, airports, labels or {}))
                except ListError as e:
                    problems.append(f"{row}: {e}")
            if len(ends) == 2 and ends[0] == ends[1]:
                problems.append(f"{row}: origin and destination are the same ({ends[0].code})")
            elif date and len(ends) == 2:
                out.append(Flight(date, *ends, get("airline"), mode))
                rows.append(row)
    if problems:
        raise ListError("\n".join(problems))
    if not out:
        raise ListError("The list has no flights.")
    order = sorted(range(len(out)), key=lambda i: out[i].date)  # stable, so same-day order is kept
    out = _join([out[i] for i in order])
    for i, k in enumerate(order):
        if out[i].mode != "flight":
            try:
                out[i] = _follow(out[i])
            except ListError as e:
                problems.append(f"{rows[k]}: {e}")
    if problems:
        raise ListError("\n".join(problems))
    return out, _warnings(out)


def _place(text, mode, airports, labels):
    code = text.upper()
    if mode == "flight":
        if code not in airports:
            raise ListError(f"unknown airport code '{code}'")
        return airports[code]
    if text == code and code in airports:
        return airports[code]
    import ground
    try:
        return ground.find_city(text, labels.get(code))
    except ground.PlaceError as e:
        if code in airports:
            return airports[code]
        raise ListError(str(e)) from None


def _join(trips):
    """Use the airport's spot for a city that the list also flies to, so each city has one dot."""
    from ground import plain
    flown = [p for t in trips if t.mode == "flight" for p in (t.origin, t.dest)]

    def spot(place, neighbor):
        for p in ([neighbor] if neighbor else []) + flown:
            if p in flown and plain(p.city) == plain(place.city) and miles(p, place) < SAME_PLACE:
                return p
        return place

    out = []
    for i, t in enumerate(trips):
        if t.mode != "flight":
            a = spot(t.origin, trips[i - 1].dest if i else None)
            b = spot(t.dest, trips[i + 1].origin if i + 1 < len(trips) else None)
            if a != b:
                t = replace(t, origin=a, dest=b)
        out.append(t)
    return out


def _follow(trip):
    import ground
    found = ground.network(trip.mode).route(trip.origin, trip.dest)
    if not found:
        kind = "road" if trip.mode == "drive" else "rail"
        raise ListError(f"no {kind} route found from {trip.origin.city} to {trip.dest.city} "
                        "(check the places and the mode, or split it at a city on the way)")
    points, dist = found
    return replace(trip, path=ground.even(points), ground_miles=dist)


def connects(a, b):
    """True if trip b starts where trip a ended."""
    if a.dest.code == b.origin.code:
        return True
    return (a.mode, b.mode) != ("flight", "flight") and miles(a.dest, b.origin) < SAME_PLACE


def _warnings(trips):
    w, seen = [], set()
    for t in trips:
        key = (t.date, t.origin.code, t.dest.code, t.mode)
        if key in seen:
            w.append(f"{t.date} {t.origin.code}-{t.dest.code} is listed twice")
        seen.add(key)
    for a, b in zip(trips, trips[1:]):
        if not connects(a, b):
            w.append(f"gap: arrived {a.dest.code} on {a.date}, next {b.mode} leaves {b.origin.code} on {b.date}")
    return w


def totals(trips):
    return len(trips), sum(t.miles for t in trips)


def counts(trips):
    """[(how many, 'flight' or 'flights')] for each way of travel used."""
    out = []
    for mode in ("flight", "drive", "train"):
        n = sum(t.mode == mode for t in trips)
        if n:
            out.append((n, mode + ("" if n == 1 else "s")))
    return out
