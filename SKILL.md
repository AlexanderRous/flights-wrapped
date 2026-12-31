---
name: flights-wrapped
description: Make an animated satellite-globe video of someone's travel history, one trip at a time, from airline app screenshots, confirmation emails, pasted lists or a CSV. Handles flights, and drives and train rides along real routes. Use whenever the user shares past flights, road trips, train rides or other trips and wants a flight map, travel recap, year-in-travel or "flights this year" video or animation, even if they only say "map my flights" or "make my flight video".
---

# Flights Wrapped

Read the user's trips from whatever they give you, write a small CSV, and run
the bundled script to make an MP4.

## 1. Read the flights

Look at every source: screenshots, emails, PDFs, text. Any airline is fine. For
each flight take the date, origin and destination, plus the airline if shown.

- **Never guess a flight.** If a row is cut off or unreadable, look for it in
  another source. If it is still unclear, ask about that row.
- **Drop private details.** Confirmation codes, names, ticket and loyalty numbers
  must not go in the CSV or your reply.
- **Missing year:** use a year heading if there is one. Otherwise find the year
  whose weekdays match ("Fri, May 8" is 2026). Check with code. Ask if more
  than one recent year fits.
- **Order:** apps often list newest first. Write oldest first. For flights on the
  same day, order them so connections chain (SEA-DEN, then DEN-BNA).
- **Rough dates are fine.** Order matters more than exact dates. If the user says
  roughly when they flew ("first week of June") and it fits between their other
  flights, pick a date in that window, say which one you used, and go on. Ask
  only if the timing conflicts with another flight or leaves the order unclear.
- **Overlaps:** screenshots often repeat rows. The same date and route is one flight.
- **Listed twice in a single source:** nobody flies A to B twice in a row. This is
  usually a rebooked or changed flight, so keep one and tell the user.
- **Count check:** if the app shows a total ("31 FLIGHTS"), compare it with your
  list and explain any difference.
- **City names only:** pick the airport if the source makes it certain. Ask for
  cities with several airports.
- **Connections:** list each leg separately.
- Leave out cancelled flights and flights after today, and say so.

**Flights are the default.** If nothing says how the user traveled, it is a
flight. Do not ask. Use `drive` or `train` only when the user or the source says
so ("drove to Detroit", an Amtrak ticket). Everything above applies to those too.
Buses count as drives. Other ways to travel, such as ships, are not supported:
leave them out and say so.

## 2. Write the CSV

    date,from,to,mode,airline
    2026-04-17,SEA,DEN,,United
    2026-04-17,DEN,BNA,,United
    2026-04-20,Nashville,"Atlanta, GA",drive,
    2026-04-24,"Washington, DC",New York,train,

Dates are YYYY-MM-DD. `mode` is `flight`, `drive` or `train`; empty means flight,
and the column can be left out if every trip is a flight. `airline` may be empty.

- **Flights** use three-letter IATA airport codes.
- **Drives and trains** use city names. Add the state or country when the name is
  shared ("Portland, OR"), and put quotes around names with a comma. Airport codes
  work too. If a town is not in the city list, add its position:
  `"Moab, US @ 38.57 -109.55"`.

## 3. Check it

    python3 scripts/flights_wrapped.py flights.csv --check

Run this from the skill's folder, or use full paths. If NumPy or Pillow is
missing: `pip install numpy pillow`. If ffmpeg is missing:
`pip install imageio-ffmpeg`.

Fix any errors. Show the user the final list. A "gap" note means they arrived in
one city and left from another, often because a flight on another airline is
missing. Mention it, but do not add a flight yourself.

Drives and trains follow real roads and railroads. Check that each city is the
one the user meant and that the miles look right. If no route is found, the places
or the mode are probably wrong, or a ferry was involved, so ask the user.

## 4. Ask two questions

Always ask both before rendering, in one message together with anything still
unclear about the flights. Use a multiple-choice question tool if you have one.
Skip a question only if the user has already answered it.

1. **What color should the routes be?** Gold (default), Blue, White, or Other
   (they type any color).
2. **What speed?** Standard (default), Slow, Fast, Extra fast.

Wait for the answers. If the user says to choose for them, use the defaults. Turn
an "other" color into a name or `#hex` code. Very dark colors are hard to see on
the globe, so suggest a brighter shade.

## 5. Make the video

    python3 scripts/flights_wrapped.py flights.csv --color gold --speed standard -o flights-2026.mp4

A full-size video takes a few minutes, so run it in the background if commands
have a time limit, and wait for "Saved". Use `--preview` for a quick draft.

| Option | Effect |
|---|---|
| `--shape vertical\|wide\|square` | vertical (default) suits phones |
| `--color gold\|blue\|white` | routes and dots; also takes any color name or `#hex` code |
| `--speed slow\|standard\|fast\|extra-fast` | pace of the flights |
| `--title "Our 2026"` | replaces the year shown with the totals |
| `--km` | kilometers instead of miles |
| `--box dark\|frosted` | glass box behind city names (default: dark) |
| `--label LGW="London"` | renames a city; can be repeated |
| `--still 12` | saves the frame at 12 seconds as a PNG |

Save one still from the middle and one from the end, and look at them. Then give
the user the MP4, with the number of flights, drives and trains, the mileage and anything
you left out.
