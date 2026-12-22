# Fuel route API

Give it a start and a finish in the USA. It returns the driving route, where to buy fuel along it
for the least money, how much to buy at each stop, and what that costs.

- Django 6.1, Django REST Framework, Python 3.15 (3.12 or newer works)
- One routing call for a new route, none for a route it has seen before
- The fuel plan is the true optimum, not a rule of thumb. The proof is below, and the tests compare
  it with a brute-force solver on 20,000 random trips

## Run it

You need [uv](https://docs.astral.sh/uv/). No account and no API key.

```bash
uv sync
uv run manage.py migrate
uv run manage.py load_data      # about 8 seconds
uv run manage.py runserver
```

- Map: <http://127.0.0.1:8000/?start=New+York,+NY&finish=Los+Angeles,+CA>
- API: <http://127.0.0.1:8000/api/route/?start=New+York,+NY&finish=Los+Angeles,+CA>
- Postman: import `postman_collection.json`. It has eleven requests, each with its own checks.

Or with Docker:

```bash
docker build -t fuel-route-api .
docker run -p 8000:8000 -e DJANGO_SECRET_KEY=change-me fuel-route-api
```

Checks: `uv run pytest`, `uv run ruff check`, `uv run mypy`.

## The API

`GET /api/route/`

| Parameter | Default | Meaning |
|---|---|---|
| `start`, `finish` | required | `Dallas, TX`, `Dallas, Texas`, `Dallas`, or `32.78,-96.80` |
| `start_gallons` | 50 | Fuel in the tank at the start, 0 to 50. It is not counted as money spent, but its worth is shown |
| `stop_cost` | 5 | A stop must save at least this many dollars. 0 gives the lowest possible price |

The answer, shortened:

```json
{
  "map_url": "http://127.0.0.1:8000/?start=New+York%2C+NY&finish=Los+Angeles%2C+CA&start_gallons=50.0&stop_cost=5",
  "summary": "7 stops, $703.68 spent on fuel. The 50 gallons in the tank at the start are not in that price; they are worth $173.45 at $3.469 a gallon, the median price of the stations on this route.",
  "distance_miles": 2793.9,
  "fuel": {
    "total_cost": 703.68,
    "gallons_bought": 229.389,
    "gallons_burned": 279.39,
    "starting_fuel": {"gallons_used": 50.0, "price_assumed": 3.469, "worth": 173.45},
    "total_cost_with_starting_fuel": 877.13,
    "lowest_possible": {"total_cost": 700.57, "stops": 14}
  },
  "fuel_stops": [
    {
      "number": 1, "name": "SHEETZ #639", "city": "Youngstown", "state": "OH",
      "price_per_gallon": 3.059, "gallons": 35.284, "cost": 107.93,
      "mile": 390.6, "leg_miles": 390.6, "range_left_on_arrival": 109.4
    }
  ],
  "map": {"type": "FeatureCollection", "features": ["the route, both ends and every stop"]},
  "meta": {"routing_calls": 1, "routing_ms": 878.0, "compute_ms": 77.3}
}
```

`map` is GeoJSON, so any map tool can draw it. `map_url` opens the same trip on a page.

Errors have one shape: `{"error": {"code": "...", "message": "..."}}`.

| Status | Codes |
|---|---|
| 400 | `invalid_input`, `place_not_found`, `ambiguous_place` (with the options), `outside_usa`, `same_place` |
| 422 | `fuel_gap` (no station for longer than the tank lasts), `no_route` |
| 502 | `routing_timeout`, `routing_unavailable` |

## How it works

```
places.py    "Dallas, TX" -> coordinates, from a local table
routing.py   coordinates -> route, one OSRM call, cached on disk
geo.py       stations within 5 miles of the route, and the mile of each
fuel.py      stations + distance -> where to buy and how much
planner.py   runs the four steps and builds the response
```

Around it, `config/reply_memory.py` answers a repeated question without doing any of this.

**One call.** Free geocoders are slow and limited, so places are looked up in a table in this
repository, and the 6,597 stations are located once, when the data is loaded. The only thing
left to ask the network is the route itself.

**Names that fit several places.** "Boston" is a town in six states. The largest is used if it has
at least ten times the people of the next one, and the response says so: `start.note` names the
choice and `start.alternatives` lists the others. Boston (666,442 people against 1,520) and Denver
pass. Springfield (169,954 against 154,749) and Portland (641,165 in Oregon, 68,854 in Maine: 9.3
times) do not, so they are refused with the list. Ten is a judgement: a wrong guess plans the wrong
trip, and a refusal costs one more word. Of the 339 names that belong to a city of 100,000 people or
more, 265 work without a state. The ratio is `DOMINANT_RATIO` in the settings.

**Which stations are on the route.** The price file has no coordinates, so a station is placed at
the centre of its city. Many of them are really at a highway exit outside it. On the New York to
Los Angeles route, 193 stations have I-80 in their address; their city centres are a median of
1.9 miles from the route, and 95% are within 5.1. So the corridor is 5 miles. The same numbers are
why the detour is reported (`miles_from_route`) but not charged: most of it is this error, not
real driving.

**The fuel plan.** Tag each mile with the station whose fuel is burnt on it, oldest fuel first.

1. *No plan can break this rule:* the tank holds 500 miles, so the fuel burnt at mile *m* was
   bought between mile *m* − 500 and mile *m*.
2. *Every tagging that follows the rule can be driven:* fuel in the tank at mile *p* is for miles
   after *p* and was bought at or before *p*, so by the rule it is for miles up to *p* + 500. That
   never exceeds the tank.
3. So a plan is the same thing as a tagging, and its cost is the price of each mile plus
   `stop_cost` for each station used.
4. *Each station needs only one unbroken segment.* If two stations take turns, give the miles in
   between to the cheaper one. The rule still holds and the cost does not rise.
5. *Few borders between segments matter.* Slide a border so that the cheaper of the two stations
   gets more miles. The cost never rises, and the slide ends at a station, at the end of a tank,
   or when a segment is empty, which saves a stop.
6. The cheapest chain of segments over those borders is a shortest path. That is `plan_fuel` in
   `trips/fuel.py`. Of several plans at the same price, it returns one with the fewest stops.

**Why `stop_cost` is 5.** The aim is mostly the lowest cost, so price leads,
but the strict minimum sends the driver off the highway for as little as half a gallon: over ten trips
it makes 79 stops where this default makes 37, and it saves $29 in total. Both plans can be checked,
because every response shows the strict minimum in `lowest_possible`, and `stop_cost=0` returns it.

| Trip, full tank at the start | Default | Strict minimum |
|---|---|---|
| New York to Los Angeles | $703.68, 7 stops | $700.57, 14 stops |
| Seattle to Miami | $851.23, 7 stops | $843.28, 18 stops |
| Boston to Denver | $444.62, 5 stops | $444.19, 8 stops |
| Dallas to Denver | $83.61, 1 stop | $80.86, 2 stops |

## Speed

Measured over HTTP with `scripts/benchmark.py`, on five trips of 637 to 3,324 miles. The server was
gunicorn (2 workers, 4 threads) in a container limited to 3 CPUs, on a laptop busy with other work:

| | requests | p50 | p95 |
|---|---|---|---|
| New route | 10 | 360 ms | 625 ms |
| of which the routing call | 10 | 331 ms | 522 ms |
| of which our own work | 10 | 29 ms | 103 ms |
| Known route, new question (another tank, another `stop_cost`) | 300 | 9 ms | 20 ms |
| Repeated question | 3,000 | 0.4 ms | 1.6 ms |

A repeated question takes less than a microsecond of our own time (0.74 µs). The rest of its 0.4 ms is
the web server and the network stack. What makes the difference:

- **Finished replies stay in memory** (`config/reply_memory.py`), already compressed. They are found
  before Django starts to work. A reply from memory has an `Age` header with its age in seconds.
  Only a reply without a routing call is kept, so `routing_calls: 1` is never repeated.
- **The routing call is as small as it can be.** Five decimals instead of six save 0.15 s from coast to
  coast. The connection stays open for a minute, which saves a handshake of 0.4 s.
- **The plan needs one pass.** `plan_fuel` walks along the route once, and drops every station that a later
  and cheaper one replaces. That leaves about four to compare at a time.
- **The geometry works on whole arrays.** Simplifying a line of 35,000 points went from 250 ms to 15,
  by splitting all its pieces at once.
- **Nothing is left for the first visitor.** Each worker loads the code and the stations when it starts.

After `load_data`, restart the server. A browser can still show a repeated trip from its own cache for
up to an hour (`Cache-Control: max-age=3600`).

## Assumptions

- **The car starts with a full tank, and that fuel is not money spent on the trip.** The range is
  500 miles and the question is where to fuel up along the route, so the range is what the car
  has when it leaves. A trip under 500 miles then needs no stop and costs $0. The response says this in
  `summary` and shows what the fuel burnt is worth: Dallas to Austin burns 19.5 gallons, worth $57.91
  at the median price on the route. To count it the other way, send `start_gallons=0`: every
  gallon is bought, and the same trip costs $55.92. The default is `default=settings.TANK_GALLONS` in
  `trips/views.py`.
- It may arrive empty, at a station or at the finish. To keep a reserve, lower
  `VEHICLE_RANGE_MILES` in the settings.
- 487 US stations are in the file several times with different prices and no date. The median is
  used: it is a price from the file, and one odd row cannot move it.
- The 620 Canadian rows are skipped. A route may still cross Canada (Detroit to Buffalo does).

## Limits

- Station positions are city centres. 6,597 of 6,626 US stations (99.6%) are located. In 56 cases
  the state has several places with that name, and the one nearest to the other stations of the
  same rack is taken. The other 29 are left out; `load_data` lists them. Compared with GeoNames
  postal code positions, 99% of the stations are within 7 miles and 8 are more than 20 miles off.
- The price file has no station in California north of Coachella, so a trip like Seattle to San Diego
  returns `fuel_gap`. That is the data, not the planner.
- Street addresses and ZIP codes are not understood. Coordinates always work.
- The route is for a car. OSRM's public server has no truck profile.
- The public OSRM server allows one request per second and gives no guarantees. For real traffic,
  run your own and set `OSRM_URL`.

## Data sources

| What | Source | Licence |
|---|---|---|
| Place names and positions | [Census Gazetteer 2026](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html), [USGS GNIS](https://www.usgs.gov/tools/geographic-names-information-system-gnis) | US government work, public domain |
| Population | [Census ACS 2020-2024](https://www.census.gov/programs-surveys/acs/data/summary-file.html), table B01003 | US government work, public domain |
| US outline | [Census cartographic boundary file 2025](https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html) | US government work, public domain |
| Routes | [OSRM public server](https://routing.openstreetmap.de/about.html), run by FOSSGIS | Map data © OpenStreetMap contributors, ODbL |
| Map tiles | [OpenStreetMap](https://operations.osmfoundation.org/policies/tiles/) | © OpenStreetMap contributors |

`scripts/build_data.py` rebuilds the two derived files in `data/` from these sources.
