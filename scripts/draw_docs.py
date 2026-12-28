"""Draw the charts of the README and print its table of costs.

    uv run python scripts/draw_docs.py

It needs the loaded stations, and asks the routing server for the trips that are not saved yet.
"""

import os
import sys
from collections.abc import Callable
from math import log10
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from trips.fuel import Purchase, Station  # noqa: E402
from trips.places import resolve  # noqa: E402
from trips.routing import Route, get_route  # noqa: E402

TRIPS = [
    ("New York, NY", "Los Angeles, CA"),
    ("Seattle, WA", "Miami, FL"),
    ("Boston, MA", "Denver, CO"),
    ("El Paso, TX", "Key West, FL"),
    ("Dallas, TX", "Denver, CO"),
]
TANK, MPG = 500, 10
# Milliseconds, the median of scripts/benchmark.py: the first version, this one.
SPEED = [
    ("Same question again", 0.48, 0.17),
    ("New question, saved route", 5.3, 0.82),
    ("New route", 348, 354),
]
INK, MUTED, GRID, DOT = "#191919", "#666666", "#e6e6e6", "#c4c4c4"
BLUE, ORANGE = "#257de0", "#f47230"


def route_of(start: str, finish: str) -> Route:
    a, b = resolve(start, "start"), resolve(finish, "finish")
    return get_route((a.lat, a.lon), (b.lat, b.lon))[0]


def best(route: Route, stop_cost: float) -> list[Purchase]:
    return route.planner(stop_cost).plan(TANK)


def by_rule(route: Route, choose: Callable[[list[Station]], Station]) -> list[Purchase]:
    """Drive to the station that the rule picks among those in reach, fill up, and repeat."""
    mile, fuel, plan = 0.0, float(TANK), []
    while mile + fuel < route.miles:
        stop = choose([s for s in route.stations if mile < s.mile <= mile + fuel])
        fuel -= stop.mile - mile
        mile = stop.mile
        bought = min(TANK, route.miles - mile) - fuel  # at the last stop, only what is needed
        if bought > 0:
            plan.append(Purchase(stop, bought / MPG))
            fuel += bought
    return plan


def when_nearly_empty(reachable: list[Station]) -> Station:
    return max(reachable, key=lambda s: (s.mile, -s.price))


def cheapest_in_reach(reachable: list[Station]) -> Station:
    return min(reachable, key=lambda s: (s.price, -s.mile))


def cost(plan: list[Purchase]) -> float:
    # Rounded as the API does it, so that the cents agree.
    return sum(round(round(p.gallons, 3) * p.station.price, 2) for p in plan)


def text(x: float, y: float, words: object, size: int = 13, fill: str = MUTED, **more: str) -> str:
    extra = "".join(f' {name.replace("_", "-")}="{value}"' for name, value in more.items())
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}"{extra}>{words}</text>'


def save(name: str, title: str, width: int, height: int, parts: list[str]) -> None:
    (ROOT / "docs" / name).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" '
        f'font-family="system-ui, -apple-system, Segoe UI, sans-serif">\n<title>{title}</title>\n'
        f'<rect width="{width}" height="{height}" rx="8" fill="#ffffff"/>\n'
        + "\n".join(parts)
        + "\n</svg>\n"
    )


def draw_plan(route: Route) -> None:
    """Every station by its mile and price, and the price of the fuel burnt on every mile."""
    left, right, top, bottom = 58, 838, 92, 330
    low, high = 2.75, 4.5

    def x(mile: float) -> float:
        return left + (right - left) * mile / route.miles

    def y(price: float) -> float:
        return bottom - (bottom - top) * (price - low) / (high - low)

    parts = [
        text(20, 32, "Buy where it is cheap, just before it gets dear", 17, INK, font_weight="600"),
        text(20, 54, "New York to Los Angeles: price per gallon of every station on the route"),
        f'<circle cx="566" cy="50" r="4" fill="{DOT}"/>',
        text(576, 54, "station"),
        f'<circle cx="640" cy="50" r="5" fill="{BLUE}"/>',
        text(651, 54, "stop of the plan"),
        f'<path d="M762 50h22" stroke="{BLUE}" stroke-width="2"/>',
        text(790, 54, "its fuel"),
    ]
    for price in (3.0, 3.5, 4.0):
        parts.append(f'<path d="M{left} {y(price):.1f}H{right}" stroke="{GRID}"/>')
        parts.append(text(left - 8, y(price) + 4, f"${price:.2f}", 12, text_anchor="end"))
    for mile in range(0, int(route.miles), 500):
        parts.append(text(x(mile), bottom + 22, f"{mile:,}", 12, text_anchor="middle"))
    parts.append(text(right, bottom + 42, "miles from the start", 12, text_anchor="end"))
    for s in route.stations:
        if low <= s.price <= high:
            parts.append(
                f'<circle cx="{x(s.mile):.1f}" cy="{y(s.price):.1f}" r="2.5" fill="{DOT}"/>'
            )

    burnt = float(TANK)
    parts.append(f'<path d="M{left} {bottom}H{x(burnt):.1f}" stroke="{INK}" stroke-width="2"/>')
    parts.append(text(left + 6, bottom - 8, "the full tank from the start", 12))
    for number, p in enumerate(best(route, 5), start=1):
        height, end = y(p.station.price), burnt + p.gallons * MPG
        at = x(p.station.mile)
        parts.append(
            f'<path d="M{at:.1f} {height:.1f}H{x(end):.1f}" stroke="{BLUE}" stroke-width="2"/>'
            f'<circle cx="{at:.1f}" cy="{height:.1f}" r="9" fill="{BLUE}" stroke="#ffffff" '
            f'stroke-width="2"/>'
            + text(at, height + 4, number, 11, "#ffffff", text_anchor="middle", font_weight="700")
        )
        burnt = end
    save("fuel-plan.svg", "Station prices along the route, and the stops chosen", 860, 388, parts)


def draw_costs(rows: list[tuple[str, float, float]]) -> None:
    """Two bars for each trip: the usual habit, and this plan."""
    left, right, top, step = 210, 760, 92, 62
    scale = (right - left) / 1000
    height = top + step * len(rows) + 34
    parts = [
        text(20, 32, "What the plan saves", 17, INK, font_weight="600"),
        text(20, 54, "Dollars spent on fuel, starting with a full tank"),
        f'<rect x="470" y="44" width="12" height="12" rx="2" fill="{ORANGE}"/>',
        text(488, 54, "fill up when nearly empty"),
        f'<rect x="668" y="44" width="12" height="12" rx="2" fill="{BLUE}"/>',
        text(686, 54, "this API"),
    ]
    for dollars in (0, 250, 500, 750, 1000):
        at = left + dollars * scale
        parts.append(f'<path d="M{at:.1f} {top - 14}V{height - 34}" stroke="{GRID}"/>')
        parts.append(text(at, height - 14, f"${dollars:,}", 12, text_anchor="middle"))
    for i, (name, habit, plan) in enumerate(rows):
        y = top + step * i
        parts.append(text(left - 12, y + 24, name, 13, INK, text_anchor="end"))
        for value, colour, bar in ((habit, ORANGE, y), (plan, BLUE, y + 20)):
            end = left + value * scale
            parts.append(
                f'<path d="M{left} {bar}H{end - 4:.1f}q4 0 4 4v10q0 4 -4 4H{left}z" '
                f'fill="{colour}"/>' + text(end + 8, bar + 14, f"${value:.0f}", 13, INK)
            )
    save("savings.svg", "Fuel cost of each trip, two ways of choosing stops", 860, height, parts)


def draw_speed() -> None:
    """Two dots for each question on a scale where every step is ten times the one before."""
    left, right, top, step = 210, 820, 104, 48
    bottom = top + step * len(SPEED)

    def x(ms: float) -> float:
        return left + (right - left) * (log10(ms) + 1) / 4

    parts = [
        text(20, 32, "Below a millisecond once a route is saved", 17, INK, font_weight="600"),
        text(20, 54, "Median milliseconds over HTTP, five trips. Each step is ten times the last."),
        f'<circle cx="590" cy="50" r="6" fill="{DOT}"/>',
        text(602, 54, "first version"),
        f'<circle cx="706" cy="50" r="6" fill="{BLUE}"/>',
        text(718, 54, "now"),
    ]
    for ms in (0.1, 1, 10, 100, 1000):
        ink, width = (INK, 1.5) if ms == 1 else (GRID, 1)
        parts.append(
            f'<path d="M{x(ms):.1f} {top - 14}V{bottom}" stroke="{ink}" stroke-width="{width}"/>'
        )
        label = f"{ms:,} ms"
        parts.append(text(x(ms), bottom + 20, label, 12, text_anchor="middle"))
    for i, (name, before, now) in enumerate(SPEED):
        y = top + 14 + step * i
        parts.append(text(left - 14, y + 4, name, 13, INK, text_anchor="end"))
        if before / now > 1.2:
            parts.append(
                f'<path d="M{x(now):.1f} {y}H{x(before):.1f}" stroke="{DOT}" stroke-width="2"/>'
                f'<circle cx="{x(before):.1f}" cy="{y}" r="6" fill="{DOT}"/>'
            )
            parts.append(text(x(before) + 12, y + 4, f"{before:g}", 13))
        parts.append(f'<circle cx="{x(now):.1f}" cy="{y}" r="7" fill="{BLUE}"/>')
        anchor = {"text_anchor": "end", "font_weight": "600"}
        parts.append(text(x(now) - 13, y + 4, f"{now:g}", 13, INK, **anchor))
    save("speed.svg", "Response times, first version and now", 860, bottom + 36, parts)


def main() -> None:
    (ROOT / "docs").mkdir(exist_ok=True)
    bars = []
    print("| Trip | Fill up when nearly empty | Cheapest in reach, fill up | Default | Minimum |")
    print("|---|---|---|---|---|")
    for start, finish in TRIPS:
        route = route_of(start, finish)
        plans = [
            by_rule(route, when_nearly_empty),
            by_rule(route, cheapest_in_reach),
            best(route, 5),
            best(route, 0),
        ]
        name = f"{start.split(',')[0]} to {finish.split(',')[0]}"
        print(f"| {name} |", " | ".join(f"${cost(p):.2f}, {len(p)}" for p in plans), "|")
        bars.append((name, cost(plans[0]), cost(plans[2])))
    draw_costs(bars)
    draw_speed()
    draw_plan(route_of(*TRIPS[0]))


if __name__ == "__main__":
    main()
