"""The only file that talks to the routing server.

To use another provider, write a function with the same signature as fetch_route.
"""

import gc
import threading
import time
from dataclasses import dataclass, field
from statistics import median

import httpx
import numpy as np
from django.conf import settings
from django.core.cache import cache

from .errors import NoPlanError, RoutingUnavailableError
from .fuel import FuelPlanner, Station
from .geo import decode_polyline, resample, simplify, unit_vectors
from .reply import Fragment
from .stations import stations_along

METERS_PER_MILE = 1609.344
SAMPLE_MILES = 0.5  # spacing of the points that stations are matched against
DRAWING_TOLERANCE_MILES = 0.01  # keeps the drawn line within about 30 m of the road
MAX_SNAP_MILES = 10  # farther than this from any road is not a usable start

# One shared client keeps the connection open, which saves a TLS handshake per call.
# httpx closes it after 5 idle seconds unless told otherwise.
client = httpx.Client(
    timeout=settings.OSRM_TIMEOUT_SECONDS,
    headers={"User-Agent": settings.OSRM_USER_AGENT},
    limits=httpx.Limits(keepalive_expiry=60),
)


# The public server allows one call a second. Who would have to wait longer than this is refused.
CALL_SPACING_SECONDS = 1
MAX_WAIT_SECONDS = 5
turns = threading.Lock()
next_turn = 0.0


@dataclass
class Route:
    """A road, with everything about it that does not depend on the question."""

    miles: float
    hours: float
    road: Fragment  # the line and the price of every station on it, as GeoJSON
    stations: list[Station]  # the ones it passes
    median_price: float | None
    planners: dict[tuple[float, float], FuelPlanner] = field(default_factory=dict)

    def planner(self, stop_cost: float, reserve_miles: float = 0) -> FuelPlanner:
        """A reserve is a smaller tank: what is never burnt might as well not be there."""
        if planner := self.planners.get((stop_cost, reserve_miles)):
            return planner
        return FuelPlanner(
            self.stations,
            self.miles,
            range_miles=settings.VEHICLE_RANGE_MILES - reserve_miles,
            mpg=settings.MILES_PER_GALLON,
            stop_cost=stop_cost,
        )


# The routes used last, ready to be planned on. Reading one from the cache takes about 1 ms.
MEMORY_ROUTES = 100
memory: dict[str, Route] = {}


def get_route(start: tuple[float, float], finish: tuple[float, float]) -> tuple[Route, float]:
    """The route and the seconds spent on the network, which is 0 if the route was saved."""
    places = ":".join(f"{value:.4f}" for value in (*start, *finish))  # 4 decimals: about 10 m
    # Raise the version when Route or FuelPlanner changes: saved ones have the old shape.
    key = f"route:v8:{settings.CORRIDOR_MILES}:{places}"
    route, seconds = memory.pop(key, None), 0.0
    if route is None:
        route = cache.get(key)
        # Python's garbage collector may skip what is in memory now. Looking through all the saved
        # routes made one request in a thousand wait for 19 ms.
        gc.freeze()
    if route is None:
        began = time.perf_counter()
        try:
            payload = fetch_route(start, finish)
            seconds = time.perf_counter() - began
            route = build_route(payload)
        except (AttributeError, LookupError, TypeError, ValueError) as exc:
            message = "The routing server gave a bad answer. Try again shortly."
            raise RoutingUnavailableError(message, "routing_unavailable") from exc
        cache.set(key, route)
    memory[key] = route  # now the last one in the dict, so the first is the one to forget
    if len(memory) > MEMORY_ROUTES:
        memory.pop(next(iter(memory)), None)
    return route, seconds


def wait_for_turn() -> None:
    global next_turn
    with turns:
        now = time.monotonic()
        wait = max(0.0, next_turn - now)
        if wait > MAX_WAIT_SECONDS:
            message = "Too many new routes at once. Try again in a few seconds."
            raise RoutingUnavailableError(message, "routing_busy")
        next_turn = now + wait + CALL_SPACING_SECONDS
    time.sleep(wait)


def fetch_route(start: tuple[float, float], finish: tuple[float, float]) -> dict:
    """One OSRM call. https://project-osrm.org/docs/v5.24.0/api/#route-service"""
    (lat1, lon1), (lat2, lon2) = start, finish
    url = f"{settings.OSRM_URL}/route/v1/driving/{lon1:.6f},{lat1:.6f};{lon2:.6f},{lat2:.6f}"
    # "polyline" has 5 decimals. With "polyline6" the answer is 40% larger and takes 0.15 s longer.
    params = {"overview": "full", "geometries": "polyline", "generate_hints": "false"}
    wait_for_turn()
    try:
        response = client.get(url, params=params)
        payload = response.json()
    except httpx.TimeoutException as exc:
        message = "The routing server took too long to answer. Try again shortly."
        raise RoutingUnavailableError(message, "routing_timeout") from exc
    except httpx.HTTPError as exc:
        message = "The routing server cannot be reached. Try again shortly."
        raise RoutingUnavailableError(message, "routing_unavailable") from exc

    code = payload.get("code")
    if code in ("NoRoute", "NoSegment"):
        raise NoPlanError("There is no road between these two places.", "no_route")
    if response.status_code != 200 or code != "Ok":
        message = f"The routing server refused the request (HTTP {response.status_code})."
        raise RoutingUnavailableError(message, "routing_unavailable")
    if max(point["distance"] for point in payload["waypoints"]) > MAX_SNAP_MILES * METERS_PER_MILE:
        raise NoPlanError("One of the places is too far from any road.", "no_route")
    return payload


def build_route(payload: dict) -> Route:
    best = payload["routes"][0]
    miles = best["distance"] / METERS_PER_MILE
    points = decode_polyline(best["geometry"])
    samples, _ = resample(points, SAMPLE_MILES)
    # Our sum of straight pieces is about 0.2% short of OSRM's length, so OSRM's is divided.
    step_miles = miles / (len(samples) - 1)
    line = np.round(simplify(points, DRAWING_TOLERANCE_MILES)[:, ::-1], 4)  # about 10 m
    stations = stations_along(unit_vectors(samples), step_miles)
    road = {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": line.tolist()},
        "properties": {
            "kind": "route",
            "station_prices": [[round(s.mile, 1), s.price] for s in stations],  # mile, dollars
        },
    }
    prices = [s.price for s in stations]
    route = Route(
        miles=miles,
        hours=best["duration"] / 3600,
        road=Fragment(road),
        stations=stations,
        median_price=round(median(prices), 3) if prices else None,
    )
    # Every answer needs these two: the default plan and the strict minimum beside it.
    route.planners = {(cost, 0): route.planner(cost) for cost in (settings.DEFAULT_STOP_COST, 0)}
    return route
