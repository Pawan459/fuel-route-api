"""Time the running server over HTTP and split our work from the routing call.

    uv run python scripts/benchmark.py http://127.0.0.1:8000

Uncached requests go to a free public server, so there are only ten, one per second.
"""

import random
import sys
import time

import httpx

TRIPS = [  # start as coordinates, so that a small random shift makes the route uncached
    (40.713, -74.006, "Los Angeles, CA"),
    (47.606, -122.332, "Miami, FL"),
    (41.878, -87.630, "Houston, TX"),
    (32.777, -96.797, "Denver, CO"),
    (33.749, -84.388, "Washington, DC"),
]


def report(name: str, values: list[float]) -> None:
    values = sorted(values)
    p50, p95 = (values[round(q * (len(values) - 1))] for q in (0.5, 0.95))
    print(f"{name:<32} n={len(values):<4} p50 {p50:7.1f} ms   p95 {p95:7.1f} ms")


def main(base: str) -> None:
    uncached, routing, compute, cached = [], [], [], []
    with httpx.Client(base_url=base, timeout=30) as client:

        def ask(params: dict) -> tuple[float, dict]:
            began = time.perf_counter()
            response = client.get("/api/route/", params=params)
            elapsed = (time.perf_counter() - began) * 1000
            response.raise_for_status()
            return elapsed, response.json()["meta"]

        ask({"start": "Dallas, TX", "finish": "Austin, TX"})  # loads the stations into memory
        requests = []
        for lat, lon, finish in TRIPS * 2:
            shift = random.uniform(-0.02, 0.02)
            requests.append({"start": f"{lat + shift:.4f},{lon:.4f}", "finish": finish})
            time.sleep(1)
            elapsed, meta = ask(requests[-1])
            assert meta["routing_calls"] == 1
            uncached.append(elapsed)
            routing.append(meta["routing_ms"])
            compute.append(elapsed - meta["routing_ms"])
        for _ in range(30):
            for params in requests:
                elapsed, meta = ask(params)
                assert meta["routing_calls"] == 0
                cached.append(elapsed)

    report("Uncached, total", uncached)
    report("  of which the routing call", routing)
    report("  of which our own work", compute)
    report("Cached, total", cached)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000")
