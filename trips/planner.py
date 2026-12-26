"""Put the pieces together: places -> route -> stations along it -> fuel plan -> response."""

import time
from dataclasses import asdict
from functools import lru_cache
from math import ceil
from statistics import median
from typing import Any

import numpy as np
from django.conf import settings

from .errors import NoPlanError, NoStationsError, PlaceError
from .fuel import FuelGapError, Station, plan_fuel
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
    stations = stations_on_route(route)
    stops = choose_stops(stations, route.miles, start_gallons, stop_cost)
    lowest = choose_stops(stations, route.miles, start_gallons, 0) if stop_cost else stops

    starting_fuel = value_of_starting_fuel(stations, route.miles, start_gallons)
    gallons_burned = route.miles / settings.MILES_PER_GALLON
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
            "lowest_possible": {"total_cost": total_cost(lowest), "stops": len(lowest)},
        },
        "fuel_stops": stops,
        "last_leg_miles": round(route.miles - (stops[-1]["mile"] if stops else 0), 1),
        "map": geojson(route, origin, destination, stops),
        "meta": {
            "routing_calls": int(network_seconds > 0),
            "routing_ms": round(network_seconds * 1000, 1),
            "compute_ms": round(total_ms - network_seconds * 1000, 1),
            "stations_considered": len(stations),
            "attribution": "Route: OSRM. Map data: © OpenStreetMap contributors (ODbL).",
        },
    }


def choose_stops(
    stations: list[Station], trip_miles: float, start_gallons: float, stop_cost: float
) -> list[dict[str, Any]]:
    """The fuel plan as the response shows it, or NoPlanError if the tank would run dry."""
    mpg = settings.MILES_PER_GALLON
    try:
        purchases = plan_fuel(
            stations,
            trip_miles,
            start_miles=start_gallons * mpg,
            range_miles=settings.VEHICLE_RANGE_MILES,
            mpg=mpg,
            stop_cost=stop_cost,
        )
    except FuelGapError as gap:
        last = max((s.mile for s in stations if s.mile <= gap.mile), default=0)
        needed = ceil(gap.next_mile / mpg)
        hint = f" Start with {needed} gallons or more." if needed <= settings.TANK_GALLONS else ""
        raise NoPlanError(
            f"The tank runs dry at mile {gap.mile:.0f}. The price file has no station on this "
            f"route between mile {last:.0f} and mile {gap.next_mile:.0f}.{hint}",
            "fuel_gap",
            runs_dry_at_mile=round(gap.mile, 1),
            gap_miles=[round(last, 1), round(gap.next_mile, 1)],
        ) from gap

    stops: list[dict[str, Any]] = []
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
                "range_left_on_arrival": abs(round(range_left, 1)),  # abs: -0.0 becomes 0.0
                "miles_from_route": round(offset, 1),
            }
        )
        range_left += purchase.gallons * mpg
        previous_mile = mile
    return stops


def value_of_starting_fuel(
    stations: list[Station], trip_miles: float, start_gallons: float
) -> dict[str, Any]:
    """The fuel in the tank at the start is not bought on the trip, so it is not in total_cost.

    Its worth is shown beside it, at the median price of the stations this trip can use.
    """
    used = round(min(start_gallons, trip_miles / settings.MILES_PER_GALLON), 3)
    price = round(median(s.price for s in stations or all_stations()[0]), 3)
    return {
        "gallons_used": used,
        "price_assumed": price,
        "price_is_median_of": "the stations on this route" if stations else "all US stations",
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
            *(feature("fuel_stop", "Point", [s["lon"], s["lat"]], **s) for s in stops),
        ],
    }
