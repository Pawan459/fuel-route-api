"""The fuel stations, and which of them a route passes."""

from functools import lru_cache
from typing import Any

import numpy as np
from django.conf import settings

from .errors import NoStationsError
from .fuel import Station
from .geo import chord_to_miles, unit_vectors, within
from .models import FuelStation


@lru_cache(maxsize=1)
def all_stations() -> tuple[list[dict[str, Any]], np.ndarray]:
    """The whole table and the unit vector of every station, kept in memory.

    Stop the server before `manage.py load_data`, or it saves these with new routes.
    """
    stations: list[Any] = list(FuelStation.objects.values())
    if not stations:  # an exception is not cached, so the next request looks again
        raise NoStationsError("No fuel stations are loaded. Run: manage.py load_data", "no_data")
    return stations, unit_vectors(np.array([(s["lat"], s["lon"]) for s in stations]))


def stations_along(line: np.ndarray, step_miles: float) -> list[Station]:
    """Stations inside the corridor around a line of unit vectors, `step_miles` apart.

    `info` is the database row and its distance to the route.
    """
    stations, vectors = all_stations()
    corridor = settings.CORRIDOR_MILES
    rows, vertices, offsets = within(vectors, line, step_miles, corridor)
    miles = vertices * step_miles
    # A station near the start can be used before leaving, which matters with an empty tank.
    from_start = chord_to_miles(np.linalg.norm(vectors[rows] - line[0], axis=1))
    miles[from_start <= corridor] = 0
    return [
        Station(mile, stations[row]["price"], {**stations[row], "miles_from_route": offset})
        for row, mile, offset in zip(rows.tolist(), miles.tolist(), offsets.tolist(), strict=True)
    ]
