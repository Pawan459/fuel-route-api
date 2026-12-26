"""Choose where to buy fuel, and how much, at the lowest cost.

Pure Python: no Django, no network, so it can be tested against a brute-force solver.

The idea: split the road into stretches, each driven on one station's fuel. A tank holds 500
miles, so a station's fuel can drive any stretch within the 500 miles after it. The cheapest
way to cover the road with such stretches is a shortest path. README.md has the proof.
"""

from bisect import bisect_left, bisect_right
from collections.abc import Iterable
from dataclasses import dataclass
from math import inf
from typing import Any

EPSILON = 1e-9  # miles: a station exactly one tank away is in reach, whatever the rounding
TIE_BREAK = 1e-6  # dollars per stop: of two plans at the same price, the one with fewer stops wins


@dataclass(frozen=True)
class Station:
    mile: float  # distance from the start, along the route
    price: float  # dollars per gallon
    info: Any = None  # whatever the caller wants back


@dataclass(frozen=True)
class Purchase:
    station: Station
    gallons: float


class FuelGapError(Exception):
    """The vehicle runs dry before it reaches the next station."""

    def __init__(self, mile: float, next_mile: float):
        self.mile = mile  # as far as the vehicle can get
        self.next_mile = next_mile  # the next station, or the finish
        super().__init__(f"No fuel between mile {mile:.0f} and mile {next_mile:.0f}")


def plan_fuel(
    stations: Iterable[Station],
    trip_miles: float,
    *,
    start_miles: float,
    range_miles: float,
    mpg: float,
    stop_cost: float = 0,
) -> list[Purchase]:
    """Return the purchases that minimise fuel cost + stop_cost * number of stops.

    start_miles is how far the fuel already in the tank goes. The tank may arrive empty.
    """
    if trip_miles <= start_miles:
        return []
    ahead = sorted((s for s in stations if s.mile < trip_miles), key=lambda s: (s.mile, -s.price))
    cheapest_at = {s.mile: s for s in ahead}  # the last one at each mile, so the cheapest

    # A stretch only needs to begin or end where a station appears or where a full tank runs out.
    borders = {start_miles, trip_miles, *cheapest_at, *(m + range_miles for m in cheapest_at)}
    road = sorted(mile for mile in borders if start_miles <= mile <= trip_miles)

    # The best plan uses its stations in road order, so adding them one by one finds it.
    lowest = [0.0] + [inf] * (len(road) - 1)  # the lowest cost of getting to each border
    last_stretch: dict[int, tuple[int, Station]] = {}  # border -> where it began, whose fuel
    for station in cheapest_at.values():
        first = bisect_left(road, station.mile)
        end = bisect_right(road, station.mile + range_miles + EPSILON)
        price_per_mile = station.price / mpg
        cost, begin = inf, first  # of getting to border `i` with this station's fuel in use
        for i in range(first, end - 1):
            stop_here = lowest[i] + stop_cost + TIE_BREAK
            if stop_here < cost:
                cost, begin = stop_here, i
            cost += price_per_mile * (road[i + 1] - road[i])
            if cost < lowest[i + 1]:
                lowest[i + 1], last_stretch[i + 1] = cost, (begin, station)

    if lowest[-1] == inf:
        dry = max(mile for mile, cost in zip(road, lowest, strict=True) if cost < inf)
        raise FuelGapError(dry, min((m for m in cheapest_at if m > dry), default=trip_miles))

    # Walk back from the finish, one stretch at a time.
    purchases, here = [], len(road) - 1
    while here > 0:
        begin, station = last_stretch[here]
        purchases.append(Purchase(station, (road[here] - road[begin]) / mpg))
        here = begin
    return purchases[::-1]
