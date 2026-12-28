"""Put the pieces together: places -> route -> stations along it -> fuel plan -> response."""

import time
from dataclasses import asdict
from math import ceil
from statistics import median
from typing import Any

from django.conf import settings

from .errors import NoPlanError, PlaceError
from .fuel import FuelGapError, Purchase
from .places import Location, resolve
from .reply import Fragment
from .routing import Route, get_route
from .stations import all_stations


def plan_trip(
    start: str, finish: str, start_gallons: float, stop_cost: float, reserve_miles: float
) -> tuple[dict[str, Any], Fragment]:
    """The answer, and the road that belongs in its map."""
    began = time.perf_counter()
    all_stations()  # says so if the data is not loaded; otherwise no place would be found
    origin, destination = resolve(start, "start"), resolve(finish, "finish")
    if (origin.lat, origin.lon) == (destination.lat, destination.lon):
        raise PlaceError("The start and the finish are the same place.", "same_place")
    route, network_seconds = get_route((origin.lat, origin.lon), (destination.lat, destination.lon))
    stops = choose_stops(route, start_gallons, stop_cost, reserve_miles)
    usable_miles = max(0, start_gallons * settings.MILES_PER_GALLON - reserve_miles)
    strict = route.planner(0, reserve_miles).plan(usable_miles)
    habit = route.planner(0, reserve_miles).habit(usable_miles)

    starting_fuel = value_of_starting_fuel(route, start_gallons)
    gallons_burned = route.miles / settings.MILES_PER_GALLON
    total_ms = (time.perf_counter() - began) * 1000
    answer = {
        "summary": summarise(stops, gallons_burned, start_gallons, starting_fuel),
        "start": asdict(origin),
        "finish": asdict(destination),
        "distance_miles": round(route.miles, 1),
        "driving_hours": round(route.hours, 1),
        "fuel": {
            "total_cost": total_cost(stops),
            "gallons_bought": round(sum(stop["gallons"] for stop in stops), 3),
            "gallons_burned": round(gallons_burned, 3),
            "start_gallons": start_gallons,
            "starting_fuel": starting_fuel,
            "total_cost_with_starting_fuel": round(total_cost(stops) + starting_fuel["worth"], 2),
            "lowest_possible": compare(strict),
            "filling_up_when_nearly_empty": habit and compare(habit),
        },
        "fuel_stops": stops,
        "last_leg_miles": round(route.miles - (stops[-1]["mile"] if stops else 0), 1),
        "map": geojson(origin, destination, stops),
        "meta": {
            "routing_calls": int(network_seconds > 0),
            "routing_ms": round(network_seconds * 1000, 1),
            "compute_ms": round(total_ms - network_seconds * 1000, 1),
            "stations_considered": len(route.stations),
            "attribution": "Route: OSRM. Map data: © OpenStreetMap contributors (ODbL).",
        },
    }
    return answer, route.road


def compare(purchases: list[Purchase]) -> dict[str, Any]:
    return {"total_cost": round(sum(bill(p)[1] for p in purchases), 2), "stops": len(purchases)}


def choose_stops(
    route: Route, start_gallons: float, stop_cost: float, reserve_miles: float
) -> list[dict[str, Any]]:
    """The fuel plan as the response shows it, or NoPlanError if the tank would run dry."""
    mpg = settings.MILES_PER_GALLON
    try:
        usable_miles = max(0, start_gallons * mpg - reserve_miles)
        purchases = route.planner(stop_cost, reserve_miles).plan(usable_miles)
    except FuelGapError as gap:
        last = max((s.mile for s in route.stations if s.mile <= gap.mile), default=0)
        needed = ceil((gap.next_mile + reserve_miles) / mpg)
        hint = f" Needed to get there: {needed} gal." if needed <= settings.TANK_GALLONS else ""
        raise NoPlanError(
            f"The tank runs dry at mile {gap.mile:.0f}. The price file has no station on this "
            f"route between mile {last:.0f} and mile {gap.next_mile:.0f}.{hint}",
            "fuel_gap",
            runs_dry_at_mile=round(gap.mile, 1),
            gap_miles=[round(last, 1), round(gap.next_mile, 1)],
            needed_gallons=needed if hint else None,
        ) from gap

    stops: list[dict[str, Any]] = []
    previous_mile, range_left = 0.0, start_gallons * mpg
    for number, purchase in enumerate(purchases, start=1):
        station = purchase.station.info
        mile = purchase.station.mile
        range_left -= mile - previous_mile
        gallons, cost = bill(purchase)
        stops.append(
            {
                "number": number,
                "name": station["name"],
                "address": station["address"],
                "city": station["city"],
                "state": station["state"],
                "lat": station["lat"],
                "lon": station["lon"],
                "price_per_gallon": station["price"],
                "gallons": gallons,
                "cost": cost,
                "mile": round(mile, 1),
                "leg_miles": round(mile - previous_mile, 1),
                "range_left_on_arrival": abs(round(range_left, 1)),  # abs: -0.0 becomes 0.0
                "miles_from_route": round(station["miles_from_route"], 1),
            }
        )
        range_left += purchase.gallons * mpg
        previous_mile = mile
    return stops


def bill(purchase: Purchase) -> tuple[float, float]:
    """Gallons and dollars. Rounded first, multiplied second, so that the printed numbers add up."""
    gallons = round(purchase.gallons, 3)
    return gallons, round(gallons * purchase.station.price, 2)


def value_of_starting_fuel(route: Route, start_gallons: float) -> dict[str, Any]:
    """The fuel in the tank at the start is not bought on the trip, so it is not in total_cost.

    Its worth is shown beside it, at the median price of the stations this trip can use.
    """
    used = round(min(start_gallons, route.miles / settings.MILES_PER_GALLON), 3)
    price = route.median_price
    if price is None:
        price = round(median(s["price"] for town in all_stations()[0] for s in town), 3)
    return {
        "gallons_used": used,
        "price_assumed": price,
        "price_is_median_of": "the stations on this route" if route.stations else "all US stations",
        "worth": round(used * price, 2),
    }


def total_cost(stops: list[dict[str, Any]]) -> float:
    return round(sum(stop["cost"] for stop in stops), 2)


def summarise(
    stops: list[dict[str, Any]], burned: float, start_gallons: float, starting_fuel: dict[str, Any]
) -> str:
    """The plan in plain words. A total of $0 needs an explanation."""
    worth = (
        f"${starting_fuel['worth']:.2f} at ${starting_fuel['price_assumed']:.3f} a gallon, "
        f"the median price of {starting_fuel['price_is_median_of']}"
    )
    if not stops:
        return (
            f"No fuel stop is needed: the trip burns {burned:.1f} gallons and the tank starts with "
            f"{start_gallons:g}. The fuel burnt is worth {worth}."
        )
    count = "1 stop" if len(stops) == 1 else f"{len(stops)} stops"
    text = f"{count}, ${total_cost(stops):.2f} spent on fuel."
    if start_gallons:
        text += (
            f" The {start_gallons:g} gallons in the tank at the start are not in that price; "
            f"they are worth {worth}."
        )
    return text


def geojson(start: Location, finish: Location, stops: list[dict[str, Any]]) -> dict[str, Any]:
    """A FeatureCollection that any map tool can draw. GeoJSON puts longitude first."""

    def feature(kind: str, geometry: str, coordinates: Any, **properties: Any) -> dict[str, Any]:
        return {
            "type": "Feature",
            "geometry": {"type": geometry, "coordinates": coordinates},
            "properties": {"kind": kind, **properties},
        }

    return {
        "type": "FeatureCollection",
        "features": [
            None,  # reply.render() puts the road in
            feature("start", "Point", [start.lon, start.lat], label=start.label),
            feature("finish", "Point", [finish.lon, finish.lat], label=finish.label),
            *(feature("fuel_stop", "Point", [s["lon"], s["lat"]], **s) for s in stops),
        ],
    }
