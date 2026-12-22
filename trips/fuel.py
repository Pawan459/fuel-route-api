"""Choose where to buy fuel, and how much, at the lowest cost.

Pure Python: no Django, no network, so it can be tested against a brute-force solver.

The idea: tag every mile of the trip with the station whose fuel is burnt on it, burning the
oldest fuel first. A tank holds 500 miles, so the fuel burnt at mile m was bought in the last
500 miles. A plan is then a chain of segments, each driven on one station's fuel, and the
cheapest chain is a shortest path. README.md has the proof.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from math import inf
from typing import Any

EPSILON = 1e-9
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


@dataclass(slots=True)
class _Option:
    """Burning one station's fuel right now."""

    station: Station
    paid: float  # the least that all fuel burnt so far can cost, if this one is burnt now
    chain: tuple  # (station, the mile where its segment begins, the chain before it)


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
    ahead = sorted((s for s in stations if s.mile < trip_miles), key=lambda s: (s.mile, s.price))
    # A segment can only start or end where a station appears or where its fuel runs out.
    borders = {start_miles, trip_miles}
    borders.update(mile for s in ahead for mile in (s.mile, s.mile + range_miles))

    options: list[_Option] = []
    paid, chain, here, seen = 0.0, (), start_miles, 0
    for mile in sorted(mile for mile in borders if start_miles <= mile <= trip_miles):
        if mile > start_miles:
            options = [o for o in options if o.station.mile + range_miles >= mile - EPSILON]
            if not options:
                raise FuelGapError(here, ahead[seen].mile if seen < len(ahead) else trip_miles)
            cheapest = options[0]
            for option in options:
                option.paid += option.station.price * (mile - here) / mpg
                if option.paid < cheapest.paid:
                    cheapest = option
            paid, chain, here = cheapest.paid, cheapest.chain, mile

        while seen < len(ahead) and ahead[seen].mile <= mile:
            options.append(_Option(ahead[seen], inf, ()))
            seen += 1

        # Every station in range can take over here, for the price of a stop. One that would have
        # to is worth keeping only if it is cheaper than all later ones, because they last longer.
        takeover = paid + max(stop_cost, TIE_BREAK)
        lowest, kept = inf, []
        for option in reversed(options):
            if option.paid > takeover - EPSILON:
                if option.station.price >= lowest:
                    continue
                if option.paid > takeover + EPSILON:
                    option.paid, option.chain = takeover, (option.station, mile, chain)
            lowest = min(lowest, option.station.price)
            kept.append(option)
        options = kept[::-1]

    # Walk the chain backwards and add up the gallons bought at each station.
    gallons: dict[Station, float] = {}
    while chain:
        station, begin, chain = chain
        gallons[station] = gallons.get(station, 0) + (here - begin) / mpg
        here = begin
    return [Purchase(s, gallons[s]) for s in sorted(gallons, key=lambda s: s.mile)]
