# Fuel route API

Give it a start and a finish in the USA. It returns the driving route, where to buy fuel along it for the least
money, how much to buy at each stop, and what that costs.

![The map page: New York to Los Angeles, 7 numbered fuel stops, $703.68](docs/map.png)

```bash
uv sync                         # needs uv: https://docs.astral.sh/uv/ (no account, no API key)
uv run manage.py migrate
uv run manage.py load_data      # about 10 seconds
uv run manage.py runserver
```

- Map: <http://127.0.0.1:8000/?start=New+York,+NY&finish=Los+Angeles,+CA>
- API: <http://127.0.0.1:8000/api/route/?start=New+York,+NY&finish=Los+Angeles,+CA>
- Postman: import `postman_collection.json`, eleven requests with checks. Tests: `uv run pytest`

| Asked for | Answer | Where |
|---|---|---|
| Start and finish in the USA | City names or coordinates, found in a local table | `trips/places.py` |
| A map of the route with the fuel stops | A page (`map_url`) and GeoJSON (`map`) | `trips/templates/map.html`, `trips/planner.py` |
| Cost-effective stops | The cheapest plan in which each stop saves at least $5; the strict minimum is shown beside it | `trips/fuel.py` |
| 500 mile range, 10 miles per gallon | No leg is longer than the fuel in the tank allows | `config/settings.py` |
| Total money spent on fuel | `fuel.total_cost` | `trips/planner.py` |
| The attached price file | 6,597 of its 6,626 US stations are located, once, by `load_data` | `load_data.py` |
| Few calls to a free routing API | One OSRM call for a new route, none for a saved one | `trips/routing.py` |
| Quick | About half a second for a new route, a few milliseconds for a saved one | [Speed](#speed) |
| Latest stable Django | Django 6.1, Python 3.15 (3.12 or newer works) | `pyproject.toml` |

## The API: `GET /api/route/`

| Parameter | Default | Meaning |
|---|---|---|
| `start`, `finish` | required | `Dallas, TX`, `Dallas, Texas`, `Dallas`, or `32.78,-96.80` |
| `start_gallons` | 50 | Fuel in the tank at the start, 0 to 50. Not counted as money spent, but its worth is shown |
| `stop_cost` | 5 | A stop must save at least this many dollars. 0 gives the lowest possible price |

New York to Los Angeles, shortened:

```json
{
  "summary": "7 stops, $703.68 spent on fuel. The 50 gallons in the tank at the start are not in that price; ...",
  "distance_miles": 2793.9,
  "fuel": {"total_cost": 703.68, "gallons_bought": 229.389, "lowest_possible": {"total_cost": 700.57, "stops": 14}},
  "fuel_stops": [
    {"number": 1, "name": "SHEETZ #639", "city": "Youngstown", "state": "OH", "price_per_gallon": 3.059,
     "gallons": 35.284, "cost": 107.93, "mile": 390.6, "range_left_on_arrival": 109.4}
  ],
  "meta": {"routing_calls": 1}
}
```

Errors have one shape, `{"error": {"code": "...", "message": "..."}}`:

- 400: `invalid_input` (with the fields), `place_not_found`, `ambiguous_place` (with the options), `outside_usa`,
  `same_place`
- 422: `fuel_gap` (no station for longer than the tank lasts), `no_route`
- 502: `routing_timeout`, `routing_unavailable`. 503: `no_data`, when no stations are loaded

## How it works

```mermaid
flowchart LR
    places["<b>places.py</b><br/>city names to<br/>coordinates, from<br/>a local table"]
    routing["<b>routing.py</b><br/>the road, by one<br/>call to OSRM"]
    stations["<b>stations.py</b><br/>the stations within<br/>5 miles of it"]
    fuel["<b>fuel.py</b><br/>where to buy,<br/>and how much"]
    places --> routing --> stations --> fuel
    places -- "road saved before: no call" --> fuel
```

`trips/planner.py` runs these steps and builds the answer. A new road is saved on disk together with its stations, and
a finished answer stays in memory for an hour.

**Which stations are on the route.** The price file has no coordinates, so a station is placed at the centre of its
city. About 190 stations between New York and Los Angeles have I-80, the road of that route, in their address. Half of
their city centres are within 2 miles of the route, and 95% within about 5. So a station counts as on the route up to
5 miles away. The distance is reported (`miles_from_route`) but not charged, because most of it is this error and not
real driving.

**Names that fit several places.** The largest is used if it has at least ten times the people of the next one, and
the response says so (Boston: 666,442 against 1,520). Otherwise the request is refused with the list (Springfield:
169,954 against 154,749). A wrong guess plans the wrong trip; a refusal costs one more word.

**The fuel plan** is the true minimum, not a rule of thumb. Each grey dot is a station; each blue line shows how far
the fuel of one stop is burnt:

![Station prices from New York to Los Angeles, and the 7 stops chosen, all among the lowest prices nearby](docs/fuel-plan.svg)

1. Burn the oldest fuel first, and tag each mile with the station whose fuel is burnt on it. Each station is passed
   once, so its miles are one unbroken segment, and the segments come in road order.
2. The tank holds 500 miles, so the fuel burnt at mile *m* was bought between mile *m* − 500 and mile *m*.
3. Every chain of segments that follows rule 2 can be driven: at mile *p*, the fuel in the tank is for miles between
   *p* and *p* + 500, which is never more than a tank. So a plan is such a chain. It costs the price of each
   mile, plus `stop_cost` for each station.
4. Slide a border between two segments so that the cheaper station gets more miles. The cost never rises, and the
   slide ends at a station, at the end of a tank, or when a segment is empty. So only those borders matter.
5. The cheapest chain over those borders is a shortest path. `plan_fuel` finds it by adding the stations one by one,
   in road order. Of several plans at the same total, it returns one with the fewest stops.
   The tests compare it with a brute-force solver on 20,000 random trips.

## Benchmark: what the plan saves

![Fuel cost of five trips: filling up when nearly empty against this API](docs/savings.svg)

On these five trips the plan spends $268 less than filling up when nearly empty, or 10%. Dollars and number of stops, on
the same roads with the same stations, starting with a full tank:

| Trip | Fill up when nearly empty | Fill up at the cheapest in reach | **This API** | Strict minimum (`stop_cost=0`) |
|---|---|---|---|---|
| New York to Los Angeles | $785.64, 5 | $703.13, 11 | **$703.68, 7** | $700.57, 14 |
| Seattle to Miami | $904.95, 6 | $853.74, 11 | **$851.23, 7** | $843.28, 18 |
| Boston to Denver | $509.05, 4 | $456.58, 5 | **$444.62, 5** | $444.19, 8 |
| El Paso to Key West | $517.86, 4 | $460.29, 8 | **$460.20, 4** | $455.10, 9 |
| Dallas to Denver | $93.99, 1 | $80.86, 2 | **$83.61, 1** | $80.86, 2 |

**Why `stop_cost` is 5.** The strict minimum leaves the highway for as little as half a gallon. On these five trips it
makes 51 stops where the default makes 24, and saves $19.34 in total. `uv run scripts/draw_docs.py` repeats this
benchmark and draws both charts.

## Speed

![Time of a new route, a saved route and a repeated question](docs/speed.svg)

Almost all of a new route is the wait for the free routing server, usually 0.3 to 0.5 s. Our own work, as processor
time in milliseconds, median of 12 requests on a laptop:

| | Dallas to Denver | New York to Los Angeles |
|---|---|---|
| New route | 9 | 30 |
| Saved route, new question (another tank, another `stop_cost`) | 3 | 12 |
| Repeated question, from memory (it has an `Age` header) | 0.2 | 0.3 |

`uv run scripts/benchmark.py` times a running server over HTTP. A route is saved for a week, an answer for an hour.
Stop the server before `load_data`: a running one keeps the old stations in memory.

## Assumptions

- **The car starts with a full tank, and that fuel is not money spent on the trip.** So a trip under 500 miles needs no
  stop and costs $0. The response says this, and shows what the fuel burnt is worth: $57.91 for Dallas to Austin.
  With `start_gallons=0` every gallon is bought, and the same trip costs $55.92. That needs a station within 5 miles
  of the start; where there is none (Houston, Boston), the error says how many gallons it takes to reach the first.
- It may arrive empty, at a station or at the finish. Since positions are a few miles off, a real driver wants a
  reserve: lower `VEHICLE_RANGE_MILES` in the settings.
- 487 US stations are in the file several times with different prices and no date. The median is used.
- The 620 Canadian rows are skipped. A route may still cross Canada (Detroit to Buffalo does).

## Limits

- Station positions are city centres. Against GeoNames postal code positions, 99% are within 7 miles and 8 are more
  than 20 miles off.
- The file has no station in California north of Coachella, so Seattle to San Diego returns `fuel_gap`.
- Street addresses are not understood, nor is a ZIP code without its city. Coordinates always work.
- OSRM's public server routes cars, not trucks, allows one request a second and promises nothing. For real traffic, run
  your own and set `OSRM_URL`. The other variables are `DJANGO_ALLOWED_HOSTS`, `DATABASE_PATH` and `DJANGO_DEBUG`.
- On a public address, run it with gunicorn (`uv run gunicorn config.wsgi --threads 4`) behind a proxy such as nginx.
  Without one, a few unfinished requests can hold all its threads.

## Data sources

Places: [Census Gazetteer 2026](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html)
and [USGS GNIS](https://www.usgs.gov/tools/geographic-names-information-system-gnis). Population:
[Census ACS 2020-2024](https://www.census.gov/programs-surveys/acs/data/summary-file.html), table B01003. Outline:
[Census boundary file 2025](https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html).
All are public domain. Routes: [OSRM public server](https://routing.openstreetmap.de/about.html), run by FOSSGIS,
map data © OpenStreetMap contributors, ODbL. [Map tiles](https://operations.osmfoundation.org/policies/tiles/): ©
OpenStreetMap contributors.
`scripts/build_data.py` rebuilds the derived files in `data/`.
