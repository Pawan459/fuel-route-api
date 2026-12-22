"""Put the pieces together: places -> route -> stations along it -> fuel plan -> response."""

import time
from dataclasses import asdict
from functools import lru_cache
from statistics import median
from typing import Any

import numpy as np
from django.conf import settings

from .errors import NoPlanError, NoStationsError, PlaceError
from .fuel import FuelGapError, Purchase, Station, plan_fuel
from .geo import chord_to_miles, unit_vectors, within
from .models import FuelStation
from .places import Location, resolve
from .routing import Route, get_route


@lru_cache(maxsize=1)
def all_stations() -> tuple[list[FuelStation], np.ndarray]:
    """The whole table and the unit vector of every station, kept in memory.

    Restart the server after `manage.py load_data`.
    """
    stations = list(FuelStation.objects.all())
    if not stations:  # an exception is not cached, so the next request looks again
        raise NoStationsError("No fuel stations are loaded. Run: manage.py load_data", "no_data")
    return stations, unit_vectors(np.array([(s.lat, s.lon) for s in stations]))


def stations_on_route(route: Route) -> list[Station]:
    """Stations inside the corridor. `info` is the database row and its distance to the route."""
    stations, vectors = all_stations()
    corridor = settings.CORRIDOR_MILES
    rows, vertices, offsets = within(vectors, route.vectors, route.step_miles, corridor)
    miles = vertices * route.step_miles
    # A station near the start can be used before leaving, which matters with an empty tank.
    from_start = chord_to_miles(np.linalg.norm(vectors[rows] - route.vectors[0], axis=1))
    miles[from_start <= corridor] = 0
    return [
        Station(mile, stations[row].price, (stations[row], offset))
        for row, mile, offset in zip(rows.tolist(), miles.tolist(), offsets.tolist(), strict=True)
    ]


def plan_trip(start: str, finish: str, start_gallons: float, stop_cost: float) -> dict[str, Any]:
    began = time.perf_counter()
    origin, destination = resolve(start, "start"), resolve(finish, "finish")
    if (origin.lat, origin.lon) == (destination.lat, destination.lon):
        raise PlaceError("The start and the finish are the same place.", "same_place")

    route, network_seconds = get_route((origin.lat, origin.lon), (destination.lat, destination.lon))
    candidates = stations_on_route(route)

    def solve(cost_per_stop: float) -> list[Purchase]:
        return plan_fuel(
            candidates,
            route.miles,
            start_miles=start_gallons * settings.MILES_PER_GALLON,
            range_miles=settings.VEHICLE_RANGE_MILES,
            mpg=settings.MILES_PER_GALLON,
            stop_cost=cost_per_stop,
        )

    try:
        purchases = solve(stop_cost)
        cheapest = solve(0) if stop_cost else purchases
    except FuelGapError as gap:
        last = max((s.mile for s in candidates if s.mile <= gap.mile), default=0)
        raise NoPlanError(
            f"The tank runs dry at mile {gap.mile:.0f}. The price file has no station on this "
            f"route between mile {last:.0f} and mile {gap.next_mile:.0f}.",
            "fuel_gap",
            runs_dry_at_mile=round(gap.mile, 1),
            gap_miles=[round(last, 1), round(gap.next_mile, 1)],
        ) from gap

    stops = describe_stops(purchases, start_gallons)
    lowest = describe_stops(cheapest, start_gallons)
    # The fuel in the tank at the start is not bought on the trip, so it is not in total_cost.
    # Its worth is shown beside it, at the median price of the stations this trip can use.
    gallons_burned = route.miles / settings.MILES_PER_GALLON
    from_tank = round(min(start_gallons, gallons_burned), 3)
    typical_price = round(median(s.price for s in candidates or all_stations()[0]), 3)
    starting_fuel: dict[str, Any] = {
        "gallons_used": from_tank,
        "price_assumed": typical_price,
        "price_is_median_of": "the stations on this route" if candidates else "all US stations",
        "worth": round(from_tank * typical_price, 2),
    }
    total_ms = (time.perf_counter() - began) * 1000
    return {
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
            "stop_cost_used": stop_cost,
            "lowest_possible": {"total_cost": total_cost(lowest), "stops": len(lowest)},
        },
        "fuel_stops": stops,
        "last_leg_miles": round(route.miles - (stops[-1]["mile"] if stops else 0), 1),
        "map": geojson(route, origin, destination, stops),
        "meta": {
            "routing_calls": int(network_seconds > 0),
            "routing_ms": round(network_seconds * 1000, 1),
            "compute_ms": round(total_ms - network_seconds * 1000, 1),
            "stations_considered": len(candidates),
            "attribution": "Route: OSRM. Map data: © OpenStreetMap contributors (ODbL).",
        },
    }


def describe_stops(purchases: list[Purchase], start_gallons: float) -> list[dict[str, Any]]:
    stops: list[dict[str, Any]] = []
    mpg = settings.MILES_PER_GALLON
    previous_mile, range_left = 0.0, start_gallons * mpg
    for number, purchase in enumerate(purchases, start=1):
        station, offset = purchase.station.info
        mile = purchase.station.mile
        range_left -= mile - previous_mile
        # Round first, multiply second, so that the printed numbers add up to the cent.
        gallons = round(purchase.gallons, 3)
        stops.append(
            {
                "number": number,
                "name": station.name,
                "address": station.address,
                "city": station.city,
                "state": station.state,
                "lat": station.lat,
                "lon": station.lon,
                "price_per_gallon": station.price,
                "gallons": gallons,
                "cost": round(gallons * station.price, 2),
                "mile": round(mile, 1),
                "leg_miles": round(mile - previous_mile, 1),
                "range_left_on_arrival": abs(round(range_left, 1)),
                "miles_from_route": round(offset, 1),
            }
        )
        range_left += purchase.gallons * mpg
        previous_mile = mile
    return stops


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


def geojson(
    route: Route, start: Location, finish: Location, stops: list[dict[str, Any]]
) -> dict[str, Any]:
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
            feature("route", "LineString", route.line),
            feature("start", "Point", [start.lon, start.lat], label=start.label),
            feature("finish", "Point", [finish.lon, finish.lat], label=finish.label),
            *(
                feature(
                    "fuel_stop",
                    "Point",
                    [stop["lon"], stop["lat"]],
                    number=stop["number"],
                    name=stop["name"],
                    price_per_gallon=stop["price_per_gallon"],
                    gallons=stop["gallons"],
                    cost=stop["cost"],
                )
                for stop in stops
            ),
        ],
    }
