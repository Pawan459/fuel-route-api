"""Geometry on the route line. Everything is vectorised; points are (n, 2) arrays of lat, lon."""

import json
from functools import lru_cache

import numpy as np
from django.conf import settings

EARTH_RADIUS_MILES = 3958.8


def decode_polyline(encoded: str, precision: int = 6) -> np.ndarray:
    """Decode a Google/OSRM polyline.

    Every character carries 5 bits; bit 6 says that the number goes on in the next character.
    """
    chunks = np.frombuffer(encoded.encode("ascii"), dtype=np.uint8).astype(np.int64) - 63
    ends = np.flatnonzero(chunks < 32)
    starts = np.concatenate(([0], ends[:-1] + 1))
    position = np.arange(len(chunks)) - np.repeat(starts, ends - starts + 1)
    values = np.add.reduceat((chunks & 31) << (5 * position), starts)
    deltas = np.where(values & 1, ~(values >> 1), values >> 1)
    return np.cumsum(deltas.reshape(-1, 2), axis=0) / 10**precision


def unit_vectors(points: np.ndarray) -> np.ndarray:
    lat, lon = np.radians(points).T
    return np.column_stack((np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)))


def chord_to_miles(chord: np.ndarray) -> np.ndarray:
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.clip(chord / 2, 0, 1))


def miles_along(points: np.ndarray) -> np.ndarray:
    """Distance from the first point to every point, along the line."""
    chords = np.linalg.norm(np.diff(unit_vectors(points), axis=0), axis=1)
    return np.concatenate(([0.0], np.cumsum(chord_to_miles(chords))))


def resample(points: np.ndarray, step_miles: float) -> tuple[np.ndarray, np.ndarray]:
    """Points at even steps along the line, with the mile of each."""
    miles = miles_along(points)
    even = np.linspace(0, miles[-1], max(2, int(miles[-1] / step_miles) + 1))
    lat, lon = np.interp(even, miles, points[:, 0]), np.interp(even, miles, points[:, 1])
    return np.column_stack((lat, lon)), even


def nearest(points: np.ndarray, line: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For every point, the index of the nearest line vertex and the distance in miles.

    The dot product of two unit vectors is largest when the points are closest.
    """
    a, b = unit_vectors(points), unit_vectors(line)
    index = np.argmax(a @ b.T, axis=1)
    return index, chord_to_miles(np.linalg.norm(a - b[index], axis=1))


def within(points: np.ndarray, line: np.ndarray, miles: np.ndarray, corridor: float):
    """Points within `corridor` miles of a resampled line: (row, vertex index, distance).

    A coarse pass throws out the far points first. It cannot lose a match: if a point is within
    `corridor` of the line, it is within corridor + half a coarse step of a coarse vertex.
    """
    stride = max(1, len(line) // 100)
    coarse_step = miles[1] * stride
    # The last vertex is added so that the end of the line is covered too.
    coarse = np.vstack((line[::stride], line[-1:]))
    rows = np.flatnonzero(nearest(points, coarse)[1] <= corridor + coarse_step / 2 + 0.01)
    if not len(rows):
        return rows, rows, np.empty(0)
    index, distance = nearest(points[rows], line)
    keep = distance <= corridor
    return rows[keep], index[keep], distance[keep]


def simplify(points: np.ndarray, tolerance_miles: float) -> np.ndarray:
    """Douglas-Peucker: drop the vertices that change the drawn line by less than the tolerance."""
    scale = np.array([1.0, np.cos(np.radians(points[:, 0].mean()))]) * 69.0
    flat = points * scale
    keep = np.zeros(len(points), dtype=bool)
    keep[[0, -1]] = True
    todo = [(0, len(points) - 1)]
    while todo:
        first, last = todo.pop()
        if last - first < 2:
            continue
        chord = flat[last] - flat[first]
        offset = flat[first + 1 : last] - flat[first]
        length = np.hypot(*chord)
        if length > 0:
            distance = np.abs(offset[:, 0] * chord[1] - offset[:, 1] * chord[0]) / length
        else:
            distance = np.hypot(offset[:, 0], offset[:, 1])
        worst = int(np.argmax(distance))
        if distance[worst] > tolerance_miles:
            middle = first + 1 + worst
            keep[middle] = True
            todo += [(first, middle), (middle, last)]
    return points[keep]


@lru_cache(maxsize=1)
def _usa_edges() -> tuple[np.ndarray, np.ndarray]:
    rings = json.loads((settings.DATA_DIR / "usa_outline.json").read_text())["rings"]
    lines = [np.array(ring) for ring in rings]
    return np.vstack([r[:-1] for r in lines]), np.vstack([r[1:] for r in lines])


def in_usa(lat: float, lon: float) -> bool:
    """Ray casting: a point is inside if a ray to the east crosses the outline an odd number of
    times."""
    (lon1, lat1), (lon2, lat2) = (edge.T for edge in _usa_edges())
    spans = (lat1 > lat) != (lat2 > lat)
    lon1, lat1, lon2, lat2 = lon1[spans], lat1[spans], lon2[spans], lat2[spans]
    crossing = lon1 + (lat - lat1) / (lat2 - lat1) * (lon2 - lon1)
    return bool(np.count_nonzero(crossing > lon) % 2)
