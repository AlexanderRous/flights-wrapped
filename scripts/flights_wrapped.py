#!/usr/bin/env python3
"""Turn a list of flights, drives and train rides into an animated satellite-globe video."""
import argparse
import sys

import flights as F

SHAPES = {"vertical": (1080, 1920), "wide": (1920, 1080), "square": (1080, 1080)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("list", help="CSV file with the columns date,from,to and optionally mode (flight, drive or train; default flight) and airline")
    ap.add_argument("-o", "--out", default="flights.mp4", help="video to write (default: flights.mp4)")
    ap.add_argument("--shape", choices=SHAPES, default="vertical")
    ap.add_argument("--color", default="gold", help="routes and dots: gold (default), blue, white, or any color name or #hex code")
    ap.add_argument("--speed", choices=("slow", "standard", "fast", "extra-fast"), default="standard")
    ap.add_argument("--title", help="title shown with the totals (default: the year)")
    ap.add_argument("--km", action="store_true", help="show kilometers instead of miles")
    ap.add_argument("--label", action="append", default=[], metavar="CODE=NAME", help="rename an airport's or drive's city, e.g. LGW='London'")
    ap.add_argument("--box", choices=("dark", "frosted"), default="dark", help="glass box behind city names")
    ap.add_argument("--check", action="store_true", help="check the list and stop")
    ap.add_argument("--preview", action="store_true", help="fast, small draft")
    ap.add_argument("--still", type=float, metavar="SECONDS", help="save one frame as an image instead of a video")
    ap.add_argument("--workers", type=int, help="processes to use (default: all cores)")
    a = ap.parse_args(argv)

    labels = {}
    for item in a.label:
        code, sep, name = item.partition("=")
        if not sep or not name.strip():
            ap.error(f"--label needs CODE=NAME, got '{item}'")
        labels[code.strip().upper()] = name.strip()
    try:
        fl, warnings = F.load(a.list, labels)
    except (F.ListError, OSError, UnicodeDecodeError) as e:
        print(f"Problem with the flight list:\n{e}", file=sys.stderr)
        return 1
    for w in warnings:
        print(f"Note: {w}", file=sys.stderr)
    _, dist = F.totals(fl)
    print(f"{', '.join(f'{n} {word}' for n, word in F.counts(fl))}, {dist:,.0f} miles, {fl[0].date} to {fl[-1].date}")
    if a.check:
        for f in fl:
            if f.mode == "flight":
                print(f"  {f.date}  {f.origin.code}-{f.dest.code}  {f.origin.city} to {f.dest.city}")
            else:
                print(f"  {f.date}  {f.mode}  {f.origin.code} to {f.dest.code}  ({f.miles:,.0f} miles)")
        return 0

    import timeline
    import video
    try:
        video.palette(a.color)
    except ValueError:
        ap.error(f"--color: '{a.color}' is not a color name or #hex code")
    size, fps = SHAPES[a.shape], 30
    if a.preview:
        size, fps = tuple(s // 3 for s in size), 15
    y0, y1 = fl[0].date.year, fl[-1].date.year
    title = a.title or (str(y0) if y0 == y1 else f"{y0}\u2013{y1}")
    tl = timeline.build(fl, fps, size, a.speed)
    args = (fl, tl, size, title, a.km, a.box, a.color)
    try:
        if a.still is not None:
            out = a.out if not a.out.endswith(".mp4") else a.out[:-4] + ".png"
            video.Renderer(*args).frame(min(max(int(a.still * fps), 0), tl.frames - 1)).save(out)
        else:
            out = a.out
            video.encode(args, out, a.workers)
    except (RuntimeError, OSError) as e:
        print(f"Could not make the video: {e}", file=sys.stderr)
        return 1
    print(f"Saved {out}" + ("" if a.still is not None else f" ({tl.duration:.0f} seconds)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
