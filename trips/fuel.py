"""Choose where to buy fuel, and how much, at the lowest cost.

Pure Python: no Django, no network, so it can be tested against a brute-force solver.

The idea: tag every mile of the trip with the station whose fuel is burnt on it, burning the
oldest fuel first. A tank holds 500 miles, so the fuel burnt at mile m was bought in the last
500 miles. A plan is then a chain of segments, each driven on one station's fuel, and the
cheapest chain is a shortest path. README.md has the proof.
"""

from bisect import bisect_left
from collections.abc import Iterable
from dataclasses import dataclass
from math import inf
from typing import Any

EPSILON = 1e-9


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

    # Two stations at the same mile: only the cheaper one can matter.
    station_at: dict[float, Station] = {}
    for station in stations:
        known = station_at.get(station.mile)
        if station.mile < trip_miles and (known is None or station.price < known.price):
            station_at[station.mile] = station

    # A segment can only start or end where a station appears or where its fuel runs out.
    points = {start_miles, trip_miles, *station_at}
    points |= {mile + range_miles for mile in station_at if mile + range_miles < trip_miles}
    miles = sorted(points)

    # cost[m]: cheapest way to have bought all the fuel burnt up to mile m.
    cost: dict[float, float] = {start_miles: 0.0}
    came_from: dict[float, tuple[float, Station]] = {}
    for i, end in enumerate(miles):
        if end <= start_miles:
            continue
        cheapest: Station | None = None
        best = inf
        for begin in miles[bisect_left(miles, end - range_miles - EPSILON) : i]:
            here = station_at.get(begin)
            if here and (cheapest is None or here.price < cheapest.price):
                cheapest = here
            if cheapest is None or begin not in cost:
                continue
            total = cost[begin] + stop_cost + cheapest.price * (end - begin) / mpg
            if total < best - EPSILON:
                best = cost[end] = total
                came_from[end] = (begin, cheapest)

    if trip_miles not in cost:
        reached = max(cost)
        raise FuelGapError(reached, min((m for m in station_at if m > reached), default=trip_miles))

    # Walk the chain backwards and add up the gallons bought at each station.
    gallons: dict[Station, float] = {}
    mile = trip_miles
    while mile > start_miles:
        begin, station = came_from[mile]
        gallons[station] = gallons.get(station, 0) + (mile - begin) / mpg
        mile = begin
    return [Purchase(s, gallons[s]) for s in sorted(gallons, key=lambda s: s.mile)]
