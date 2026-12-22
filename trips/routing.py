"""The only file that talks to the routing server.

To use another provider, write a function with the same signature as fetch_route.
"""

import time
from dataclasses import dataclass

import httpx
import numpy as np
from django.conf import settings
from django.core.cache import cache

from .errors import NoPlanError, RoutingUnavailableError
from .geo import decode_polyline, resample, simplify

METERS_PER_MILE = 1609.344
SAMPLE_MILES = 0.5  # spacing of the points that stations are matched against
DRAWING_TOLERANCE_MILES = 0.02  # about 30 m, invisible on the map
MAX_SNAP_MILES = 10  # farther than this from any road is not a usable start

# One shared client keeps the connection open, which saves a TLS handshake per call.
client = httpx.Client(
    timeout=settings.OSRM_TIMEOUT_SECONDS, headers={"User-Agent": settings.OSRM_USER_AGENT}
)


@dataclass(frozen=True)
class Route:
    miles: float
    hours: float
    line: np.ndarray  # for drawing
    samples: np.ndarray  # evenly spaced, for matching stations
    sample_miles: np.ndarray


def get_route(start: tuple[float, float], finish: tuple[float, float]) -> tuple[Route, float]:
    """The route and the seconds spent on the network, which is 0 if the route was cached."""
    # 4 decimals is about 10 m.
    key = "route:v1:" + ":".join(f"{value:.4f}" for value in (*start, *finish))
    route = cache.get(key)
    if route is not None:
        return route, 0.0
    began = time.perf_counter()
    payload = fetch_route(start, finish)
    seconds = time.perf_counter() - began
    route = build_route(payload)
    cache.set(key, route)
    return route, seconds


def fetch_route(start: tuple[float, float], finish: tuple[float, float]) -> dict:
    """One OSRM call. https://project-osrm.org/docs/v5.24.0/api/#route-service"""
    (lat1, lon1), (lat2, lon2) = start, finish
    url = f"{settings.OSRM_URL}/route/v1/driving/{lon1:.6f},{lat1:.6f};{lon2:.6f},{lat2:.6f}"
    params = {"overview": "full", "geometries": "polyline6", "generate_hints": "false"}
    try:
        response = client.get(url, params=params)
        payload = response.json()
    except httpx.TimeoutException as exc:
        message = "The routing server took too long to answer. Try again shortly."
        raise RoutingUnavailableError(message, "routing_timeout") from exc
    except (httpx.HTTPError, ValueError) as exc:
        message = "The routing server cannot be reached or gave a bad answer. Try again shortly."
        raise RoutingUnavailableError(message, "routing_unavailable") from exc

    code = payload.get("code") if isinstance(payload, dict) else None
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
    samples, sample_miles = resample(points, SAMPLE_MILES)
    if sample_miles[-1] > 0:
        # Our sum of straight pieces is about 0.2% short of OSRM's length. Use OSRM's.
        sample_miles = sample_miles * (miles / sample_miles[-1])
    line = simplify(points, DRAWING_TOLERANCE_MILES)
    return Route(miles, best["duration"] / 3600, line, samples, sample_miles)
