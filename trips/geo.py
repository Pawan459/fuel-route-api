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


def nearest(vectors: np.ndarray, line: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For every point, the index of the nearest line vertex and the distance in miles.

    Both arrays are unit vectors. Their dot product is largest when the points are closest.
    """
    index = np.argmax(vectors @ line.T, axis=1)
    return index, chord_to_miles(np.linalg.norm(vectors - line[index], axis=1))


def within(vectors: np.ndarray, line: np.ndarray, step_miles: float, corridor: float):
    """Points within `corridor` miles of an evenly spaced line: (row, vertex index, distance).

    Both arrays are unit vectors. The line is cut into about 100 chunks. A point is compared with
    one vertex of every chunk first, then with all the vertices of the chunks near it. That cannot
    lose a match: no vertex is farther from the first one of its chunk than the chunk is long.
    """
    size = len(line) // 100 + 1
    reach = corridor + size * step_miles
    near = vectors @ line[::size].T >= np.cos(reach / EARTH_RADIUS_MILES)
    rows, chunks = np.divmod(np.flatnonzero(near), near.shape[1])  # np.nonzero is slower
    if not len(rows):
        return rows, rows, np.empty(0)
    vertices = (chunks[:, None] * size + np.arange(size)).clip(max=len(line) - 1)
    closeness = np.einsum("ik,ijk->ij", vectors[rows], line[vertices])
    pairs, best = np.arange(len(rows)), np.argmax(closeness, axis=1)
    vertex, closeness = vertices[pairs, best], closeness[pairs, best]

    # A point can be near several chunks: put its closest vertex first and keep only that one.
    order = np.lexsort((vertex, -closeness, rows))
    rows, first = np.unique(rows[order], return_index=True)
    vertex = vertex[order][first]
    distance = chord_to_miles(np.linalg.norm(vectors[rows] - line[vertex], axis=1))
    keep = distance <= corridor
    return rows[keep], vertex[keep], distance[keep]


def simplify(points: np.ndarray, tolerance_miles: float) -> np.ndarray:
    """Douglas-Peucker: drop the vertices that change the drawn line by less than the tolerance.

    Every round splits all open pieces of the line at once, instead of one piece at a time.
    """
    flat = points * (np.array([1.0, np.cos(np.radians(points[:, 0].mean()))]) * 69.0)
    keep = np.zeros(len(points), dtype=bool)
    keep[[0, -1]] = True
    first, last = np.array([0]), np.array([len(points) - 1])
    while (long := last - first > 1).any():
        first, last = first[long], last[long]
        inside = last - first - 1  # how many vertices lie between the two ends of each piece
        starts = np.cumsum(inside) - inside
        piece = np.repeat(np.arange(len(inside)), inside)
        vertex = np.arange(len(piece)) + (first + 1 - starts)[piece]

        chord = flat[last] - flat[first]
        length = np.hypot(*chord.T)
        loop = length == 0  # it ends where it starts, so there is no chord to measure from
        chord[~loop] /= length[~loop, None]
        x, y = (flat[vertex] - flat[first][piece]).T
        distance = np.abs(x * chord[piece, 1] - y * chord[piece, 0])
        if loop.any():
            distance = np.where(loop[piece], np.hypot(x, y), distance)

        worst = np.maximum.reduceat(distance, starts)
        candidates = np.flatnonzero(distance == worst[piece])
        middle = vertex[candidates[np.searchsorted(candidates, starts)]]
        split = worst > tolerance_miles
        first, middle, last = first[split], middle[split], last[split]
        keep[middle] = True
        first, last = np.concatenate((first, middle)), np.concatenate((middle, last))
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
