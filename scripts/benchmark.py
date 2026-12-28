"""Time the running server over HTTP.

    uv run python scripts/benchmark.py 127.0.0.1:8000

New routes go to a free public server, so there are only ten, one per second.
"""

import gzip
import http.client
import json
import random
import sys
import time
from urllib.parse import urlencode

TRIPS = [  # start as coordinates, so that a small random shift makes the route a new one
    (40.713, -74.006, "Los Angeles, CA"),
    (47.606, -122.332, "Miami, FL"),
    (41.878, -87.630, "Houston, TX"),
    (32.777, -96.797, "Denver, CO"),
    (33.749, -84.388, "Washington, DC"),
]


def report(name: str, values: list[float]) -> None:
    values = sorted(values)
    p50, p99 = (values[round(q * (len(values) - 1))] for q in (0.5, 0.99))
    under = sum(value < 1 for value in values) / len(values)
    print(
        f"{name:<32} n={len(values):<5} p50 {p50:7.3f} ms   p99 {p99:7.3f} ms   {under:4.0%} < 1 ms"
    )


def main(address: str) -> None:
    connection = http.client.HTTPConnection(address, timeout=30)

    def ask(params: dict) -> tuple[float, dict, bytes]:
        began = time.perf_counter()
        url = "/api/route/?" + urlencode(params)
        connection.request("GET", url, headers={"Accept-Encoding": "gzip"})
        response = connection.getresponse()
        body = response.read()
        elapsed = (time.perf_counter() - began) * 1000
        body = gzip.decompress(body)
        assert response.status == 200, body
        return elapsed, dict(response.getheaders()), body

    new, routing, known, repeated, trips = [], [], [], [], []
    for lat, lon, finish in TRIPS * 2:
        shift = random.uniform(-0.02, 0.02)
        trips.append({"start": f"{lat + shift:.4f},{lon:.4f}", "finish": finish})
        time.sleep(1)
        elapsed, _, body = ask(trips[-1])
        meta = json.loads(body)["meta"]
        assert meta["routing_calls"] == 1
        new.append(elapsed)
        routing.append(meta["routing_ms"])
    for step in range(200):  # amounts of fuel that nobody asked about before
        for trip in trips:
            elapsed, headers, body = ask({**trip, "start_gallons": 25 + step / 8 + shift})
            assert "Age" not in headers and headers.get("X-Cache") != "HIT"
            assert json.loads(body)["meta"]["routing_calls"] == 0
            known.append(elapsed)
    for number in range(501):
        for trip in trips:
            elapsed, headers, _ = ask({**trip, "start_gallons": 25 + shift})
            if number == 0:  # it may have been pushed out by the 2,000 questions above
                continue
            assert "Age" in headers or headers.get("X-Cache") == "HIT"
            repeated.append(elapsed)

    report("New route", new)
    report("  of which the routing call", routing)
    report("  of which our own work", [a - b for a, b in zip(new, routing, strict=True)])
    report("Known route, new question", known)
    report("Repeated question", repeated)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1:8000")
