"""Geometry on the route line. Everything is vectorised; points are (n, 2) arrays of lat, lon."""

import json
from functools import lru_cache

import numpy as np
from django.conf import settings

EARTH_RADIUS_MILES = 3958.8


def decode_polyline(encoded: str) -> np.ndarray:
    """Decode a Google/OSRM polyline with 5 decimals, which is about a metre.

    Every character carries 5 bits; bit 6 says that the number goes on in the next character.
    """
    chunks = np.frombuffer(encoded.encode("ascii"), dtype=np.uint8).astype(np.int64) - 63
    ends = np.flatnonzero(chunks < 32)
    starts = np.concatenate(([0], ends[:-1] + 1))
    position = np.arange(len(chunks)) - np.repeat(starts, ends - starts + 1)
    values = np.add.reduceat((chunks & 31) << (5 * position), starts)
    deltas = np.where(values & 1, ~(values >> 1), values >> 1)
    return np.cumsum(deltas.reshape(-1, 2), axis=0) / 1e5


def unit_vectors(points: np.ndarray) -> np.ndarray:
    lat, lon = np.radians(points).T
    return np.column_stack((np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)))


def dot(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The dot product of every row of a with the same row of b."""
    return np.einsum("ij,ij->i", a, b)


def length(vectors: np.ndarray) -> np.ndarray:
    """The length of every row. np.linalg.norm gives the same, but takes longer on short rows."""
    return np.sqrt(dot(vectors, vectors))


def chord_to_miles(chord: np.ndarray) -> np.ndarray:
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.clip(chord / 2, 0, 1))


def miles_along(points: np.ndarray) -> np.ndarray:
    """Distance from the first point to every point, along the line."""
    chords = length(np.diff(unit_vectors(points), axis=0))
    return np.concatenate(([0.0], np.cumsum(chord_to_miles(chords))))


def resample(points: np.ndarray, step_miles: float) -> tuple[np.ndarray, np.ndarray]:
    """Points at even steps along the line, with the mile of each."""
    miles = miles_along(points)
    even = np.linspace(0, miles[-1], max(2, int(miles[-1] / step_miles) + 1))
    lat, lon = np.interp(even, miles, points[:, 0]), np.interp(even, miles, points[:, 1])
    return np.column_stack((lat, lon)), even


def nearest(vectors: np.ndarray, line: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For every point, the index of the nearest line vertex and the distance in miles.

    Both arrays are unit vectors. Their dot product is largest when the points are closest.
    In 8 parts, here and in `within`, because the table of all products would take 25 MB.
    """
    index = np.concatenate([np.argmax(v @ line.T, axis=1) for v in np.array_split(vectors, 8)])
    return index, chord_to_miles(length(vectors - line[index]))


def within(vectors: np.ndarray, line: np.ndarray, step_miles: float, corridor: float):
    """Points within `corridor` miles of an evenly spaced line: (row, vertex index, distance).

    Every 20th vertex is enough to rule out the points that are far away. The rest are compared
    with the whole line.
    """
    reach = np.cos((corridor + 20 * step_miles) / EARTH_RADIUS_MILES)
    closest = [(v @ line[::20].T).max(axis=1) for v in np.array_split(vectors, 8)]
    rows = np.flatnonzero(np.concatenate(closest) >= reach)
    vertex, distance = nearest(vectors[rows], line)
    keep = distance <= corridor
    return rows[keep], vertex[keep], distance[keep]


def simplify(points: np.ndarray, tolerance_miles: float) -> np.ndarray:
    """Drop vertices that hardly change the drawn line: in every round, up to every second one.

    Going a -> b -> c instead of a -> c, b is at most sqrt(|abc|^2 - |ac|^2) / 2 off the line a-c.
    With the legs p = b - a and q = c - b, that is sqrt(2 (|p| |q| - p.q)) / 2.
    The small errors of several rounds can add up, so choose a tolerance below what may be seen.
    """
    limit = 2 * (tolerance_miles / EARTH_RADIUS_MILES) ** 2
    line = unit_vectors(points)
    for _ in range(12):
        legs = np.diff(line, axis=0)
        p, q = legs[:-1:2], legs[1::2]
        keep = np.ones(len(line), dtype=bool)
        keep[1:-1:2] = length(p) * length(q) - dot(p, q) > limit
        kept = np.flatnonzero(keep)  # numbers select rows faster than booleans do
        points, line = points[kept], line[kept]
    return points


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
