# Fuel route API

Give it a start and a finish in the USA. It returns the driving route, the cheapest fuel stops along it, and what the
fuel costs. Django 6.1, Python 3.15, one call to a free routing API for a new route and none for a saved one.

**[Live map](https://fuel-route-api.pages.dev/?start=New+York,+NY&finish=Los+Angeles,+CA)** ·
**[Live API](https://fuel-route-api.pages.dev/api/route/?start=New+York,+NY&finish=Los+Angeles,+CA)** ·
**[Video, 2 minutes](https://fuel-route-api.pages.dev/demo.mp4)**

> **The live links are a demo.** They stay online until 28 February 2027. Then the app and its data are removed
> from our servers, and the links stop working. The code here keeps running with one Docker command.

[![The demo: requests, the map, the code and the benchmark](docs/demo.gif)](https://fuel-route-api.pages.dev/demo.mp4)

## What was asked, and where it is

| Asked | Answer | Code |
|---|---|---|
| Start and finish in the USA | City names or coordinates, found in a local table | `trips/places.py` |
| A map of the route with the fuel stops | A page, and GeoJSON for any other map | `trips/templates/map/`, `trips/planner.py` |
| Cost-effective stops | The cheapest plan there is, checked against brute force | `trips/fuel.py` |
| 500 miles range, 10 miles per gallon | No leg is longer than the fuel in the tank allows | `config/settings.py` |
| Total money spent on fuel | `fuel.total_cost` | `trips/planner.py` |
| The given price file | 99.6% of its US stations are placed on the map, once | `trips/management/commands/load_data.py` |
| Few calls to a free routing API | **1** for a new route, **0** for a saved one | `trips/routing.py` |
| Quick | **0.14 ms** repeated, **0.62 ms** for a saved route | [Numbers](#numbers) |
| Latest stable Django | Django 6.1 on Python 3.15 | `pyproject.toml` |

## Run it

```bash
docker compose up --build --wait        # nginx, the app and Redis
```

- Map: <http://127.0.0.1:8000/?start=New+York,+NY&finish=Los+Angeles,+CA>
- API: <http://127.0.0.1:8000/api/route/?start=New+York,+NY&finish=Los+Angeles,+CA>
- Postman: import `postman_collection.json`, 11 requests with 57 checks

<details><summary>Without Docker</summary>

```bash
uv sync                      # needs uv: https://docs.astral.sh/uv/
uv run manage.py migrate
uv run manage.py load_data   # about 10 seconds
uv run manage.py runserver
uv run pytest                # 108 tests
```

</details>

## Numbers

| Median | In Docker on a laptop | On the live site |
|---|---|---|
| Same question again | **0.14 ms** | 30 ms, of which 9 ms is the network alone |
| New question about a saved route | **0.62 ms** for the whole request, 86% under 1 ms | **0.2 ms** to plan it, the rest is distance |
| New route | 354 ms, of which 345 ms is the routing server | **about 100 ms** on the server, of which **30 ms** is the routing server, plus the distance |

| | |
|---|---|
| Money saved against filling up when nearly empty | **$268, or 10%**, on five trips |
| Stations located | 6,597 of 6,626 (**99.6%**) |
| Proof of the lowest price | equal to brute force on **20,000** random trips |
| Checks | 108 tests, 57 Postman checks, in Docker and on the live site |

The live app stands in Frankfurt, near the routing server, so a new route is found over ten times as fast as from the laptop.

![Response times: first version and now](docs/speed.svg)

<details><summary>How this was measured</summary>

- **In Docker:** over HTTP on a laptop (Apple M5 Pro), five long trips, one request after another, the first version and this
  one in turns: 6,000 new questions and 12,000 repeats each. Only blocks with the laptop at least 70% idle before and after
  count, 60 of 310.
- **Live:** 15 new routes, 30 new questions, 30 repeats, from another continent.
- **On your machine:** `uv run scripts/benchmark.py 127.0.0.1:8000`

</details>

![Fuel cost of five trips: filling up when nearly empty against this API](docs/savings.svg)

## The page

![The page: the answer, the route with its 7 stops, and the drive mile by mile](docs/map.png)

- **The drive, mile by mile:** press play, drag or use the arrow keys. Map, tank, prices and dollars move together.
- **What if:** fuel at the start, what a stop must save, and miles to keep in the tank. The plan follows the slider.
- **No waiting for the map:** the page draws the route on its own outline of the USA first (about 25 KB in all); the street map slides in
  below it, and nothing is lost when it does not come.
- Light and dark, a layout of its own for phones, keyboard and reduced motion.

## How it works

```mermaid
flowchart TD
    q([question]) --> nginx{{"nginx<br/>finished answers"}}
    nginx -- "0.14 ms" --> a([answer])
    nginx -- new question --> app{{"Django<br/>last 100 routes in memory"}}
    app -- "0.62 ms" --> a
    app -- "not in memory" --> redis[("Redis<br/>all saved routes")]
    redis -- "never seen" --> osrm["OSRM<br/>one call"]
```

**The cheapest plan** is a shortest path. The road is split into stretches, each driven on one station's fuel, bought at
most 500 miles earlier. Each grey dot is a station, each blue line shows how far the fuel of one stop is burnt:

![Station prices from New York to Los Angeles, and the 7 stops chosen, all among the lowest prices nearby](docs/fuel-plan.svg)

**Why it is quick**

- The search runs from the finish backwards, once for a road, and is saved with it. Whatever is in the tank, a plan is
  then a lookup: 0.03 ms instead of 1.2 ms from New York to Los Angeles.
- The line of the road is nearly all of an answer. It is compressed once, and each answer is put together around it.
- Places are found in a local table, so the only outside call is the route itself.
- Equal questions at the same moment share one routing call. If Redis is down, the API still answers.

`docker compose exec app .venv/bin/python manage.py warm` saves the 132 routes between 12 large cities ahead of time.

<details><summary>Proof that the plan is the lowest price</summary>

1. Burn the oldest fuel first, and tag each mile with the station whose fuel is burnt on it. Each station is passed
   once, so its miles are one unbroken segment, and the segments come in road order.
2. The tank holds 500 miles, so the fuel burnt at mile *m* was bought between mile *m* − 500 and mile *m*.
3. Every chain of segments that follows rule 2 can be driven: at mile *p*, the fuel in the tank is for miles between
   *p* and *p* + 500, which is never more than a tank. So a plan is such a chain. It costs the price of each
   mile, plus `stop_cost` for each station.
4. Slide a border between two segments so that the cheaper station gets more miles. The cost never rises, and the
   slide ends at a station, at the end of a tank, or when a segment is empty. So only those borders matter.
5. The cheapest chain over those borders is a shortest path. `trips/fuel.py` finds it by adding the stations one by
   one, from the last to the first. Of several plans at the same total, it returns one with the fewest stops.

</details>

### The live site

```mermaid
flowchart LR
    v([visitor]) --> edge["Cloudflare Pages<br/>finished answers, near the visitor"]
    edge -- "only new questions" --> render["Render, Frankfurt<br/>the same Docker image"]
    render -- "only new routes, 30 ms" --> osrm["OSRM"]
```

Both plans are free. Render sleeps when idle, so a route that nobody asked for before can take up to a minute.

## Where things are

```text
config/                 settings, addresses, compression, a cache that can do without Redis
trips/                  the app, in the order of a request:
  views.py                the question: parameters and their checks
  places.py, names.py     city names to coordinates
  routing.py, geo.py      the road, by one call, and its geometry
  stations.py             the stations within 5 miles of it
  fuel.py                 where to buy, and how much: pure Python, no Django
  planner.py              puts the answer together
  reply.py                writes and compresses it
  templates/map/          the page: page.html, page.css, js/ (drive, chart, map, stops, answer, question)
  management/commands/    load_data, warm
tests/                  108 tests, one file for each part
scripts/                benchmark, charts of this page, source data
data/                   prices, places and the outline of the USA
compose.yaml, nginx.conf, Dockerfile      everything in Docker
edge/, render.yaml                        the live site
```

## The API: `GET /api/route/`

| Parameter | Default | Meaning |
|---|---|---|
| `start`, `finish` | required | `Dallas, TX`, `Dallas, Texas`, `Dallas`, or `32.78,-96.80` |
| `start_gallons` | 50 | Fuel in the tank at the start, 0 to 50 |
| `stop_cost` | 5 | A stop must save at least this many dollars. 0 gives the lowest possible price |
| `reserve_miles` | 0 | Miles that always stay in the tank, 0 to 200 |

```json
{
  "summary": "7 stops, $703.68 spent on fuel. ...",
  "distance_miles": 2793.9,
  "fuel": {"total_cost": 703.68, "gallons_bought": 229.389, "lowest_possible": {"total_cost": 700.57, "stops": 14},
           "filling_up_when_nearly_empty": {"total_cost": 785.64, "stops": 5}},
  "fuel_stops": [{"number": 1, "name": "SHEETZ #639", "city": "Youngstown", "state": "OH", "price_per_gallon": 3.059,
                  "gallons": 35.284, "cost": 107.93, "mile": 390.6, "range_left_on_arrival": 109.4}],
  "map": {"type": "FeatureCollection", "features": ["the route, both ends and the stops as GeoJSON"]},
  "meta": {"routing_calls": 1}
}
```

Errors are `{"error": {"code": "...", "message": "..."}}`: 400 for a place that is unknown, unclear (with the options) or
outside the USA, 422 for a trip without enough stations (with the mile where the tank runs dry) or without a road, 502
when the routing server fails.

## Decisions

- **The tank is full at the start, and that fuel is not money spent.** So a trip under 500 miles costs $0; the answer says
  so and shows what the fuel is worth. `start_gallons=0` buys every gallon.
- **A stop must save $5.** On the five trips above, the strict minimum makes 51 stops instead of 24 to save $19.34 in total. Every
  answer shows both.
- **A station stands at the centre of its city**, because the price file has no coordinates. So it counts as on the route up to
  5 miles away. 99% are within 7 miles of the postal position.
- **An unclear name is refused, not guessed**, unless one place has ten times the people of the next: Boston works,
  Springfield gets a list.
- **Repeated rows** (487 stations) use the median price. The 620 Canadian rows are skipped.

## Limits

- The file has no station in California north of Coachella, so Seattle to San Diego returns `fuel_gap`.
- The free OSRM server routes cars, not trucks, and allows one new route a second. For real traffic, run your own and
  set `OSRM_URL`.
- A `stop_cost` other than 0 and 5, or a reserve, needs a search of its own: up to 1 ms more on a coast to coast trip.
- After loading new prices, run `docker compose down -v`: saved answers last a week.

Places: US Census and USGS (public domain), rebuilt by `scripts/build_data.py`. Routes: [OSRM public
server](https://routing.openstreetmap.de/about.html), map data © OpenStreetMap contributors, ODbL.
