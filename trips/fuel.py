"""Choose where to buy fuel, and how much, at the lowest cost.

Pure Python: no Django, no network, so it can be tested against a brute-force solver.

The idea: split the road into stretches, each driven on one station's fuel. A tank holds 500
miles, so a station's fuel can drive any stretch within the 500 miles after it. The cheapest
way to cover the road with such stretches is a shortest path. README.md has the proof.

The path is worked out from the finish backwards, once for a road. The fuel in the tank at the
start only decides where the first stretch begins, so any amount of it is then a quick lookup.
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


class FuelPlanner:
    """The cheapest plan for one road and one stop cost, whatever the tank holds at the start."""

    def __init__(
        self,
        stations: Iterable[Station],
        trip_miles: float,
        *,
        range_miles: float,
        mpg: float,
        stop_cost: float = 0,
    ):
        self.trip_miles, self.range_miles, self.mpg = trip_miles, range_miles, mpg
        ahead = sorted(
            (s for s in stations if s.mile < trip_miles), key=lambda s: (s.mile, -s.price)
        )
        cheapest_at = {s.mile: s for s in ahead}  # the last one at each mile, so the cheapest
        self.stations = list(cheapest_at.values())
        self.miles = list(cheapest_at)

        # A stretch only needs to end where a station appears or where a full tank runs out.
        borders = {trip_miles, *self.miles, *(m + range_miles for m in self.miles)}
        self.road = road = sorted(mile for mile in borders if mile <= trip_miles)
        # The best plan uses its stations in road order, so adding them from the last one to the
        # first finds the lowest cost of getting from each border to the finish.
        self.lowest = lowest = [inf] * (len(road) - 1) + [0.0]
        self.use = [0] * len(road)  # the station whose fuel is burnt from each border on
        self.ends: dict[int, int] = {}  # where the stretch from a border ends, once asked for
        per_stop = stop_cost + TIE_BREAK
        cheaper: list[int] = []  # stations ahead, each cheaper than all between it and here
        for number in range(len(self.stations) - 1, -1, -1):
            price = self.stations[number].price
            while cheaper and self.stations[cheaper[-1]].price > price:
                cheaper.pop()
            first, end = self.reach(number, self.miles[number])
            # Past a station that is not dearer, no stretch needs to begin with this one's fuel.
            last = min(end, bisect_left(road, self.miles[cheaper[-1]])) if cheaper else end
            cheaper.append(number)
            per_mile = price / mpg
            costs = [
                c + per_mile * m for c, m in zip(lowest[last:end], road[last:end], strict=True)
            ]
            best = min(costs, default=inf)
            for i in range(last - 1, first - 2, -1):
                cost = per_stop + best - per_mile * road[i]
                if cost < lowest[i]:
                    lowest[i], self.use[i] = cost, number
                best = min(best, lowest[i] + per_mile * road[i])

    def reach(self, number: int, mile: float) -> tuple[int, int]:
        """The borders after `mile` that this station's fuel reaches, as a slice of the road."""
        limit = self.miles[number] + self.range_miles + EPSILON
        return bisect_right(self.road, mile), bisect_right(self.road, limit)

    def best_end(self, number: int, mile: float) -> tuple[float, int]:
        """The lowest cost to the finish on this station's fuel first, and where that ends."""
        first, end = self.reach(number, mile)
        per_mile = self.stations[number].price / self.mpg
        costs = [
            cost + per_mile * (border - mile)
            for cost, border in zip(self.lowest[first:end], self.road[first:end], strict=True)
        ]
        cost = min(costs, default=inf)
        return cost, first + costs.index(cost) if costs else first

    def plan(self, start_miles: float) -> list[Purchase]:
        """The purchases that minimise fuel cost + stop_cost * number of stops.

        start_miles is how far the fuel already in the tank goes. The tank may arrive empty.
        """
        if self.trip_miles <= start_miles:
            return []
        # Of the stations passed by then, one that is not cheaper than a later one is no use.
        cost, number, end, price = inf, 0, 0, inf
        for i in range(bisect_right(self.miles, start_miles) - 1, -1, -1):
            if self.miles[i] + self.range_miles <= start_miles:
                break
            if self.stations[i].price < price:
                price = self.stations[i].price
                total, border = self.best_end(i, start_miles)
                if total < cost:
                    cost, number, end = total, i, border
        if cost == inf:
            raise self.gap(start_miles)

        purchases, here = [], start_miles
        while True:
            gallons = (self.road[end] - here) / self.mpg
            purchases.append(Purchase(self.stations[number], gallons))
            here = self.road[end]
            if here == self.trip_miles:
                return purchases
            number = self.use[end]
            if end not in self.ends:
                self.ends[end] = self.best_end(number, here)[1]
            end = self.ends[end]

    def habit(self, start_miles: float) -> list[Purchase] | None:
        """What many drivers do: go on until the tank is nearly empty, then fill it up.

        None if that runs dry. It is only there to compare the plan with.
        """
        mile, fuel = 0.0, start_miles
        purchases: list[Purchase] = []
        while mile + fuel < self.trip_miles:
            last = bisect_right(self.miles, mile + fuel + EPSILON) - 1
            if last < 0 or (purchases and self.miles[last] <= mile):
                return None
            fuel -= self.miles[last] - mile
            mile = self.miles[last]
            bought = min(self.range_miles, self.trip_miles - mile) - fuel  # at the end, only enough
            purchases.append(Purchase(self.stations[last], bought / self.mpg))
            fuel += bought
        return purchases

    def gap(self, reach: float) -> FuelGapError:
        for mile in self.miles:
            if mile > reach:
                return FuelGapError(reach, mile)
            reach = max(reach, mile + self.range_miles)
        return FuelGapError(reach, self.trip_miles)
