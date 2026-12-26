"""The fuel stations, and which of them a route passes."""

from collections import defaultdict
from functools import lru_cache
from typing import Any

import numpy as np
from django.conf import settings

from .errors import NoStationsError
from .fuel import Station
from .geo import chord_to_miles, unit_vectors, within
from .models import FuelStation


@lru_cache(maxsize=1)
def all_stations() -> tuple[list[list[Any]], np.ndarray]:
    """The stations of every town and the unit vector of every town, kept in memory.

    Stations have the position of their town, so matching towns halves the work.
    Stop the server before `manage.py load_data`, or it saves these with new routes.
    """
    towns = defaultdict(list)
    for station in FuelStation.objects.values():
        towns[station["lat"], station["lon"]].append(station)
    if not towns:  # an exception is not cached, so the next request looks again
        raise NoStationsError("No fuel stations are loaded. Run: manage.py load_data", "no_data")
    return list(towns.values()), unit_vectors(np.array(list(towns)))


def stations_along(line: np.ndarray, step_miles: float) -> list[Station]:
    """Stations inside the corridor around a line of unit vectors, `step_miles` apart.

    `info` is the database row and its distance to the route.
    """
    towns, vectors = all_stations()
    corridor = settings.CORRIDOR_MILES
    rows, vertices, offsets = within(vectors, line, step_miles, corridor)
    miles = vertices * step_miles
    # A station near the start can be used before leaving, which matters with an empty tank.
    from_start = chord_to_miles(np.linalg.norm(vectors[rows] - line[0], axis=1))
    miles[from_start <= corridor] = 0
    return [
        Station(mile, station["price"], {**station, "miles_from_route": offset})
        for row, mile, offset in zip(rows.tolist(), miles.tolist(), offsets.tolist(), strict=True)
        for station in towns[row]
    ]
