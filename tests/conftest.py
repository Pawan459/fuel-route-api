import numpy as np
import pytest

from trips import planner, routing
from trips.models import FuelStation, Place
from trips.names import name_key


def encode_polyline(points, precision=6):
    """The slow, obvious encoder. It checks the vectorised decoder and builds fake routes."""
    out, previous = [], (0, 0)
    for point in points:
        current = tuple(round(value * 10**precision) for value in point)
        for now, before in zip(current, previous, strict=True):
            number = (now - before) << 1
            number = ~number if number < 0 else number
            while number >= 32:
                out.append(chr((32 | (number & 31)) + 63))
                number >>= 5
            out.append(chr(number + 63))
        previous = current
    return "".join(out)


def straight_road(start, finish):
    """What OSRM would answer if every road were straight."""
    points = np.linspace(start, finish, 400)
    miles = routing.resample(points, 1)[1][-1]
    return {
        "code": "Ok",
        "routes": [
            {
                "distance": miles * routing.METERS_PER_MILE,
                "duration": miles * 60,
                "geometry": encode_polyline(points),
            }
        ],
        "waypoints": [{"distance": 5}, {"distance": 5}],
    }


@pytest.fixture(autouse=True)
def clean_caches(settings):
    settings.CACHES = {
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    }
    routing.cache.clear()
    planner.all_stations.cache_clear()


@pytest.fixture
def places(db):
    """Towns on one line of latitude in Kansas and Colorado, plus some names that are tricky."""
    rows = [
        ("Westtown", "", "CO", 39.0, -104.0, True),
        ("Easttown", "", "KS", 39.0, -95.0, True),
        ("Neartown", "", "KS", 39.0, -97.0, True),
        ("Springfield", "Sangamon", "IL", 39.8, -89.6, True),
        ("Springfield", "Greene", "MO", 37.2, -93.3, True),
        ("Dallas", "Dallas", "TX", 32.78, -96.8, True),
        ("Dallas", "", "AL", 32.0, -87.0, False),
        ("Saint Louis", "", "MO", 38.63, -90.2, True),
        ("Midway", "Baker", "GA", 31.0, -84.0, False),
        ("Midway", "Hall", "GA", 34.0, -84.0, False),
        ("New York", "", "NY", 40.71, -74.0, True),
        ("Fort Washington", "", "PA", 40.1, -75.2, True),
        ("Honolulu", "", "HI", 21.3, -157.85, True),
    ]
    Place.objects.bulk_create(
        Place(key=name_key(n), name=n, county=c, state=s, lat=lat, lon=lon, official=o)
        for n, c, s, lat, lon, o in rows
    )


@pytest.fixture
def stations(db):
    """Along the same line: about 485 miles from Westtown to Easttown."""

    def station(opis_id, lat, lon, price):
        return FuelStation(
            opis_id=opis_id,
            name=f"Station {opis_id}",
            address="I-70",
            city="Town",
            state="KS",
            price=price,
            lat=lat,
            lon=lon,
        )

    FuelStation.objects.bulk_create(
        [
            station(1, 39.00, -103.0, 3.50),
            station(2, 39.02, -101.0, 3.00),
            station(3, 39.00, -98.0, 3.25),
            station(4, 39.50, -100.0, 1.00),  # cheap, but 35 miles off the road
        ]
    )


@pytest.fixture
def osrm(monkeypatch):
    """Replace the network call. The list records every call."""
    calls = []

    def fake(start, finish):
        calls.append((start, finish))
        return straight_road(start, finish)

    monkeypatch.setattr(routing, "fetch_route", fake)
    return calls
