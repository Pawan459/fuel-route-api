"""Draw the outline of the USA that the page shows before the map has loaded.

    uv run python scripts/draw_outline.py > trips/templates/map/usa.txt

An SVG path in Web Mercator, the projection of web maps, where the world is 10,000 units wide.
"""

import json
from itertools import pairwise
from math import hypot, log, pi, radians, tan
from pathlib import Path

RINGS = Path(__file__).resolve().parent.parent / "data" / "usa_outline.json"
TOLERANCE, SMALLEST = 2, 20  # units, and square units of the smallest island that is drawn

Point = tuple[float, float]


def project(lon: float, lat: float) -> Point:
    return (lon + 180) / 360 * 10_000, (0.5 - log(tan(pi / 4 + radians(lat) / 2)) / 2 / pi) * 10_000


def simplify(points: list[Point]) -> list[Point]:
    """Douglas-Peucker: keep the point farthest from the line between the ends, if it is far."""
    (x1, y1), (x2, y2) = points[0], points[-1]
    length = hypot(x2 - x1, y2 - y1) or 1
    off = [abs((x2 - x1) * (y1 - y) - (x1 - x) * (y2 - y1)) / length for x, y in points]
    at = off.index(max(off))
    if off[at] <= TOLERANCE:
        return [points[0], points[-1]]
    return simplify(points[: at + 1])[:-1] + simplify(points[at:])


def main() -> None:
    path = ""
    for ring in json.loads(RINGS.read_text())["rings"]:
        points = [project(lon, lat) for lon, lat in ring]
        area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in pairwise([*points, points[0]]))) / 2
        if area < SMALLEST:
            continue
        half = len(points) // 2
        line = simplify(points[: half + 1])[:-1] + simplify(points[half:])
        corners = [(round(x), round(y)) for x, y in line]
        steps = " ".join(f"{b[0] - a[0]} {b[1] - a[1]}" for a, b in pairwise(corners) if a != b)
        path += f"M{corners[0][0]} {corners[0][1]}l{steps}z".replace(" -", "-")
    print(path, end="")


if __name__ == "__main__":
    main()
