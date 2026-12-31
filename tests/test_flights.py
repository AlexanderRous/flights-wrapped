import pytest

import flights as F


def write(tmp_path, body, header="date,from,to,airline"):
    p = tmp_path / "f.csv"
    p.write_text(header + "\n" + body)
    return p


def test_sorts_by_date_and_keeps_same_day_order(tmp_path):
    fl, _ = F.load(write(tmp_path, "2026-05-02,JFK,LHR,\n2026-04-07,SEA,DEN,\n2026-04-07,DEN,BNA,\n"))
    assert [(f.origin.code, f.dest.code) for f in fl] == [("SEA", "DEN"), ("DEN", "BNA"), ("JFK", "LHR")]


def test_airline_optional_and_codes_case_insensitive(tmp_path):
    fl, _ = F.load(write(tmp_path, "2026-04-07, sea ,den\n", "date,from,to"))
    assert fl[0].origin.city == "Seattle"
    assert fl[0].origin.country == "US"


@pytest.mark.parametrize("row,words", [
    ("2026-04-07,SEA,QQQ,", ["row 2", "QQQ"]),
    ("04/07/2026,SEA,DEN,", ["row 2", "date"]),
    ("2026-02-30,SEA,DEN,", ["row 2", "date"]),
    ("2026-04-07,SEA,SEA,", ["row 2", "same"]),
])
def test_bad_rows_name_the_row(tmp_path, row, words):
    with pytest.raises(F.ListError) as e:
        F.load(write(tmp_path, row + "\n"))
    for w in words:
        assert w in str(e.value)


def test_empty_list_and_missing_columns(tmp_path):
    with pytest.raises(F.ListError, match="no flights"):
        F.load(write(tmp_path, ""))
    with pytest.raises(F.ListError, match="columns"):
        F.load(write(tmp_path, "x,y\n", "a,b"))


def test_warns_on_duplicates_and_gaps(tmp_path):
    fl, w = F.load(write(tmp_path, "2026-04-07,SEA,DEN,\n2026-04-07,SEA,DEN,\n2026-04-20,DEN,SEA,\n"))
    assert len(fl) == 3
    assert any("twice" in x for x in w)
    assert any("DEN" in x and "SEA" in x and "gap" in x for x in w)


def test_label_override(tmp_path):
    fl, _ = F.load(write(tmp_path, "2026-04-07,LGW,DEN,\n"), {"LGW": "London"})
    assert fl[0].origin.city == "London"


def test_distance_and_totals(tmp_path):
    fl, _ = F.load(write(tmp_path, "2026-04-07,SEA,DEN,\n2026-04-11,DEN,SEA,\n"))
    n, miles = F.totals(fl)
    assert n == 2
    assert miles == pytest.approx(2 * 1024, abs=15)


def test_every_country_has_a_flag():
    import video
    assert {a.country for a in F.load_airports().values()} <= set(video.flag_boxes())


def test_no_zip_files_inside():
    """Claude refuses to add a skill that has a zip inside it, whatever its file name."""
    import zipfile
    assert [p.name for p in F.ASSETS.iterdir() if zipfile.is_zipfile(p)] == []


def test_mode_defaults_to_flight(tmp_path):
    fl, _ = F.load(write(tmp_path, "2026-04-07,SEA,DEN,\n"))
    assert fl[0].mode == "flight"
    fl, _ = F.load(write(tmp_path, "2026-04-07,SEA,DEN,\n2026-04-08,Denver,Omaha,Drive\n", "date,from,to,mode"))
    assert [f.mode for f in fl] == ["flight", "drive"]
    assert F.counts(fl) == [(1, "flight"), (1, "drive")]


def test_ground_trips_follow_real_routes(tmp_path):
    body = "2026-05-01,Chicago,Detroit,drive\n2026-05-04,DTW,BOS,\n2026-05-08,Boston,\"Washington, DC\",train\n"
    fl, w = F.load(write(tmp_path, body, "date,from,to,mode"))
    drive, flight, train = fl
    assert w == []
    assert drive.miles == pytest.approx(283, rel=0.08)
    assert train.miles == pytest.approx(457, rel=0.08)
    # The drive goes south around Lake Michigan, and each city keeps a single spot.
    assert min(p[2] for p in drive.path) < drive.origin.vec[2]
    assert drive.dest == flight.origin and flight.dest == train.origin
    assert train.path[0] == pytest.approx(train.origin.vec) and train.path[-1] == pytest.approx(train.dest.vec)


@pytest.mark.parametrize("row,words", [
    ("2026-04-07,Chicago,Detroit,boat", ["row 2", "boat", "drive"]),
    ("2026-04-07,Chicago,Detroit,", ["row 2", "airport code"]),
    ("2026-04-07,Portland,Seattle,drive", ["row 2", "Oregon", "Maine"]),
    ("2026-04-07,Chicago,Nowhereville,drive", ["row 2", "Nowhereville"]),
    ("2026-04-07,Honolulu,Hilo,drive", ["row 2", "no road route"]),
    ("2026-04-07,Dublin,London,train", ["row 2", "no rail route"]),
    ("2026-04-07,Denver,denver,drive", ["row 2", "same"]),
    ("2026-04-07,Denver,Moab @ 999 0,drive", ["row 2", "latitude"]),
])
def test_bad_ground_rows_explain(tmp_path, row, words):
    with pytest.raises(F.ListError) as e:
        F.load(write(tmp_path, row + "\n", "date,from,to,mode"))
    for w in words:
        assert w in str(e.value)


@pytest.mark.parametrize("text,country,near", [
    ("Portland, OR", "US", (45.5, -122.7)),
    ("portland, maine", "US", (43.7, -70.3)),
    ("Paris", "FR", (48.9, 2.3)),
    ("Sao Paulo, Brazil", "BR", (-23.6, -46.6)),
    ("Montreal", "CA", (45.5, -73.6)),
    ("Birmingham, UK", "GB", (52.5, -1.9)),
    ("Bluff, US @ 37.28 -109.55", "US", (37.28, -109.55)),
])
def test_city_names(text, country, near):
    import ground
    p = ground.find_city(text)
    assert p.country == country
    assert (p.lat, p.lon) == pytest.approx(near, abs=0.3)
