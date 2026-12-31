# Flights Wrapped

Turn a year of flights into an animated satellite-globe video.

Give Claude screenshots from any airline app, emails or a pasted list. It reads
the flights and renders an MP4: a plane flies each route in order, city names
and flags pop up as you land, and the finale shows your total flights and miles.

Drives and train rides work too. They follow real roads and railroads, with a car
or a train in place of the plane.

Without Claude, write the list yourself and run one command.

## How to use

**Claude app:**

1. Download flights-wrapped.zip
2. In Claude, open Customize → Skills.
3. Click +, then Create skill → Upload a skill. In newer versions it may be under Plugins → Add instead.
4. Choose flights-wrapped.zip and make sure the skill is turned on.
5. Start a new chat, add travel data in any form and say "make my travel video".

**Claude Code**

```bash
git clone https://github.com/AlexanderRous/flights-wrapped ~/.claude/skills/flights-wrapped
```

## Without an LLM

You need Python 3.10 or newer.

```bash
pip install numpy pillow imageio-ffmpeg
```

Save your trips as `flights.csv` in this folder, with three-letter airport codes.
`airline` is optional.

```csv
date,from,to,airline
2026-01-09,BOS,LHR,
2026-01-16,LHR,BOS,
```

Then run:

```bash
python3 scripts/flights_wrapped.py flights.csv -o flights.mp4
```

Trips on the same day play in the order you list them.

To add drives or train rides, include a `mode` column. An empty mode means flight.
Drives and trains take city names, with the state or country where needed.

```csv
date,from,to,mode
2026-05-01,Chicago,Detroit,drive
2026-05-04,DTW,BOS,
2026-05-08,Boston,"Washington, DC",train
```

For a town that is not in the city list, add its position: `"Moab, US @ 38.57 -109.55"`.

| Option | Effect |
|---|---|
| `--shape vertical\|wide\|square` | 1080x1920 (default), 1920x1080 or 1080x1080 |
| `--color gold\|blue\|white` | routes and dots; also takes any color name or `#hex` code |
| `--speed slow\|standard\|fast\|extra-fast` | pace of the flights |
| `--title "Our 2026"` | replaces the year shown with the totals |
| `--km` | kilometers instead of miles |
| `--box dark\|frosted` | glass box behind city names (default: dark) |
| `--label LGW="London"` | renames a city; can be repeated |

## Good to know

- Rendering happens on your machine and needs no internet or API key.
- Flight mileage is the shortest distance between airports, not the exact path flown.
- Drive and train mileage is measured along the mapped route, so it is approximate.
  Routes use major roads and railroads, and may differ from the way you went.
- The first run unpacks the satellite image into your temp folder (about 500 MB).
- `*.mp4`, `/flights*.csv` and `/private/` are ignored by git, to keep your
  travel history out of commits.

## Credits

- Satellite image: NASA Earth Observatory, Blue Marble Next Generation (public domain)
- Roads, railroads and cities: [Natural Earth](https://www.naturalearthdata.com) (public domain)
- Airports: [airportsdata](https://github.com/mborsetti/airportsdata) (MIT)
- Font: Helvetica where installed (Macs), otherwise the bundled TeX Gyre Heros
  (GUST Font License)
- Flags: Noto Color Emoji (SIL Open Font License)

Code is under the MIT license.
