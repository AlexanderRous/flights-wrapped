import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent


def run(*args):
    return subprocess.run([sys.executable, str(ROOT / "scripts/flights_wrapped.py"), *map(str, args)], capture_output=True, text=True)


def test_renders_a_playable_video(tmp_path):
    src, out = tmp_path / "f.csv", tmp_path / "v.mp4"
    src.write_text("date,from,to\n2026-01-01,SEA,NRT\n")
    r = run(src, "-o", out, "--preview", "--shape", "square")
    assert r.returncode == 0, r.stderr
    from video import find_ffmpeg
    info = subprocess.run([find_ffmpeg(), "-i", str(out)], capture_output=True, text=True).stderr
    assert "h264" in info and "yuv420p" in info and "360x360" in info


def test_bad_list_explains_and_writes_nothing(tmp_path):
    src, out = tmp_path / "f.csv", tmp_path / "v.mp4"
    src.write_text("date,from,to\n2026-01-01,SEA,QQQ\n")
    r = run(src, "-o", out)
    assert r.returncode == 1 and "QQQ" in r.stderr and "Traceback" not in r.stderr
    assert not out.exists()


def test_missing_file_is_a_plain_message(tmp_path):
    r = run(tmp_path / "nope.csv")
    assert r.returncode == 1 and "Traceback" not in r.stderr


def test_box_styles_differ(tmp_path):
    src = tmp_path / "f.csv"
    src.write_text("date,from,to\n2026-01-01,SEA,NRT\n")
    images = []
    for box in ("dark", "frosted"):
        out = tmp_path / f"{box}.png"
        r = run(src, "-o", out, "--preview", "--still", "1.6", "--box", box)
        assert r.returncode == 0, r.stderr
        images.append(out.read_bytes())
    assert images[0] != images[1]


def test_colors():
    import pytest
    from video import COLORS, palette
    assert palette("gold") == COLORS["gold"] and palette("Blue") == COLORS["blue"]
    assert palette("#ff3366")[0] == (255, 51, 102)
    assert all(0 <= c <= 255 for part in palette("hotpink") for c in part)
    with pytest.raises(ValueError):
        palette("not a color")


def test_bad_color_is_a_plain_message(tmp_path):
    src = tmp_path / "f.csv"
    src.write_text("date,from,to\n2026-01-01,SEA,NRT\n")
    r = run(src, "--color", "blurple")
    assert r.returncode != 0 and "blurple" in r.stderr and "Traceback" not in r.stderr
