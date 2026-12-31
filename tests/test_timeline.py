import numpy as np
import pytest

import flights as F
import timeline as T


def make(tmp_path, pairs):
    p = tmp_path / "f.csv"
    p.write_text("date,from,to\n" + "".join(f"2026-01-{i % 28 + 1:02d},{a},{b}\n" for i, (a, b) in enumerate(pairs)))
    return F.load(p)[0]


@pytest.mark.parametrize("speed", list(T.SPEEDS))
@pytest.mark.parametrize("n", [1, 25, 100])
def test_every_flight_is_under_two_seconds(tmp_path, n, speed):
    tl = T.build(make(tmp_path, [("SEA", "DEN") if i % 2 == 0 else ("DEN", "SEA") for i in range(n)]), 30, (1080, 1920), speed)
    assert len(tl.legs) == n
    assert all(0.2 < leg.end - leg.start < 2 for leg in tl.legs)
    assert tl.frames == len(tl.target) == len(tl.width)


def test_pacific_takes_the_short_way(tmp_path):
    f = make(tmp_path, [("NRT", "SEA")])[0]
    path = T.arc(f.origin.vec, f.dest.vec, np.linspace(0, 1, 50))
    lon = np.degrees(np.arctan2(path[:, 1], path[:, 0]))
    assert np.all(np.abs(lon) > 115)


def test_camera_survives_opposite_airports(tmp_path):
    tl = T.build(make(tmp_path, [("MAD", "WLG"), ("WLG", "MAD")]), 30, (1080, 1920))
    assert np.isfinite(tl.target).all() and np.isfinite(tl.width).all()
    assert np.allclose(np.linalg.norm(tl.target, axis=1), 1)


def test_camera_never_jumps(tmp_path):
    tl = T.build(make(tmp_path, [("SEA", "DEN"), ("SYD", "LHR"), ("LHR", "JFK")]), 30, (1080, 1920))
    step = np.linalg.norm(np.diff(tl.target, axis=0), axis=1)
    assert step.max() < 0.2


def test_every_airport_gets_a_label_and_gap_adds_departure(tmp_path):
    tl = T.build(make(tmp_path, [("SEA", "DEN"), ("PHX", "DEN")]), 30, (1080, 1920))
    assert [l.airport.code for l in tl.labels] == ["SEA", "DEN", "PHX", "DEN"]
    assert all(l.off - l.on > 0.4 for l in tl.labels)


def test_totals_only_in_finale(tmp_path):
    tl = T.build(make(tmp_path, [("SEA", "DEN")]), 30, (1080, 1920))
    assert tl.finale >= tl.legs[-1].end


WORLD = [("SEA", "GRU"), ("GRU", "CPT"), ("CPT", "VIE"), ("VIE", "SIN"), ("SIN", "NRT"), ("NRT", "AKL"), ("AKL", "SEA")]
PACIFIC = [("SEA", "BOS"), ("BOS", "SEA"), ("SEA", "NRT"), ("NRT", "SIN"), ("SIN", "BKK"), ("BKK", "SEA")]


@pytest.mark.parametrize("trips", [WORLD, PACIFIC])
@pytest.mark.parametrize("size", [(1080, 1920), (1920, 1080), (1080, 1080)])
def test_spread_out_trips_spin_past_every_airport(tmp_path, trips, size):
    fl = make(tmp_path, trips)
    tl = T.build(fl, 30, size)
    view = tl.target[int((tl.finale + 0.3) * 30):]
    for f in fl:
        assert (view @ f.origin.vec).max() > 0.55, f.origin.code  # well inside the globe


def test_one_distant_trip_is_not_on_the_edge_of_the_finale(tmp_path):
    fl = make(tmp_path, [("DEN", "SEA"), ("SEA", "DEN")] * 6 + [("DEN", "VIE"), ("VIE", "DEN")])
    tl = T.build(fl, 30, (1080, 1920))
    assert min(a.vec @ tl.target[-1] for f in fl for a in (f.origin, f.dest)) > 0.5


def test_speeds_run_in_order(tmp_path):
    fl = make(tmp_path, [("SEA", "DEN"), ("DEN", "SEA")] * 5)
    times = [T.build(fl, 30, (1080, 1920), s).legs[-1].end for s in ("slow", "standard", "fast", "extra-fast")]
    assert times == sorted(times, reverse=True) and len(set(times)) == 4


LOCAL = [("SEA", "DEN"), ("DEN", "BNA"), ("BNA", "BOS"), ("BOS", "DEN"), ("DEN", "PHX"), ("PHX", "SEA")] * 4


@pytest.mark.parametrize("trips", ["LOCAL", "WORLD", "PACIFIC"])
@pytest.mark.parametrize("size", [(1080, 1920), (1920, 1080), (1080, 1080)])
@pytest.mark.parametrize("speed", list(T.SPEEDS))
def test_plane_stays_in_frame_and_close(tmp_path, speed, size, trips):
    from globe import Camera
    from video import Renderer
    tl = T.build(make(tmp_path, globals()[trips]), 30, size, speed)
    for leg in tl.legs:
        for n in range(int(leg.start * 30) + 1, int(leg.end * 30)):
            p = Renderer._path(leg.flight, np.array([leg.progress(n / 30)]))
            x, y, seen = Camera(tl.target[n], tl.width[n], size).project(p)
            assert seen[0] and 0 < x[0] < size[0] and 0 < y[0] < size[1]
    assert tl.width[int(tl.legs[1].start * 30):int((tl.legs[-1].end - 1) * 30)].max() <= T.FOLLOW + 0.01


def test_nearby_trips_do_not_spin(tmp_path):
    tl = T.build(make(tmp_path, [("SEA", "BOS"), ("BOS", "PHX")]), 30, (1080, 1920))
    assert np.abs(tl.target[-60] - tl.target[-1]).max() < 1e-6


@pytest.mark.parametrize("trip", [("SEA", "DEN"), ("SEA", "SIN")])
@pytest.mark.parametrize("size", [(1080, 1920), (1920, 1080), (1080, 1080)])
def test_opens_on_the_first_airport(tmp_path, trip, size):
    from globe import Camera
    tl = T.build(make(tmp_path, [trip]), 30, size)
    first = tl.labels[0]
    assert first.airport.code == "SEA" and first.on < 0 and tl.legs[0].start <= 0.5
    x, y, seen = Camera(tl.target[0], tl.width[0], size).project(first.airport.vec)
    assert seen[0] and 0 < x[0] < size[0] and 0 < y[0] < size[1]


@pytest.mark.parametrize("size", [(1080, 1920), (1920, 1080), (1080, 1080)])
@pytest.mark.parametrize("speed", list(T.SPEEDS))
def test_ground_trips_stay_in_frame(tmp_path, speed, size):
    from globe import Camera
    p = tmp_path / "g.csv"
    p.write_text("date,from,to,mode\n2026-01-01,New York,Philadelphia,train\n2026-01-02,Philadelphia,Los Angeles,drive\n"
                 "2026-01-03,LAX,CDG,\n2026-01-04,Paris,Milan,drive\n2026-01-05,Milan,Vladivostok,train\n")
    trips, _ = F.load(p)
    tl = T.build(trips, 30, size, speed)
    assert max(l.end - l.start for l in tl.legs) < 2
    for leg in tl.legs:
        if leg.flight.path is None:
            continue
        for n in range(int(leg.start * 30) + 1, int(leg.end * 30)):
            here = leg.flight.path[round(leg.progress(n / 30) * (len(leg.flight.path) - 1))]
            x, y, ok = Camera(tl.target[n], tl.width[n], size).project(here)
            assert ok[0] and 0 < x[0] < size[0] and 0 < y[0] < size[1], (leg.flight.dest.city, n)
