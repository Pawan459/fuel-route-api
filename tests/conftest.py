import numpy as np
import pytest
from django.core.cache import caches

from trips import places as place_search
from trips import routing
from trips import stations as station_table
from trips.models import FuelStation, Place
from trips.names import name_key


def encode_polyline(points):
    """The slow, obvious encoder. It checks the vectorised decoder and builds fake routes."""
    out, previous = [], (0, 0)
    for point in points:
        current = tuple(round(value * 1e5) for value in point)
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
    """What OSRM would answer if every road were straight, and a little longer than its line."""
    points = np.linspace(start, finish, 400)
    miles = routing.resample(points, 1)[1][-1] * 1.01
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
        name: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": name}
        for name in ("default", "replies")
    }
    for cache in caches.all():
        cache.clear()
    station_table.all_stations.cache_clear()
    place_search._resolve.cache_clear()


@pytest.fixture
def places(db):
    """Towns on one line of latitude in Kansas and Colorado, plus some names that are tricky.

    The last value is the population; 0 means that the town is not a Census place.
    """
    rows = [
        ("Westtown", "", "CO", 39.0, -104.0, 900),
        ("Easttown", "", "KS", 39.0, -95.0, 900),
        ("Neartown", "", "KS", 39.0, -97.0, 900),
        ("Springfield", "Sangamon", "IL", 39.8, -89.6, 113_330),
        ("Springfield", "Greene", "MO", 37.2, -93.3, 169_954),
        ("Dallas", "Dallas", "TX", 32.78, -96.8, 1_300_000),
        ("Dallas", "", "AL", 32.0, -87.0, 0),
        ("Saint Louis", "", "MO", 38.63, -90.2, 288_512),
        ("Midway", "Baker", "GA", 31.0, -84.0, 0),
        ("Midway", "Hall", "GA", 34.0, -84.0, 0),
        ("New York", "", "NY", 40.71, -74.0, 8_500_000),
        ("Fort Washington", "", "PA", 40.1, -75.2, 5_000),
        ("North Platte", "", "NE", 41.1, -100.8, 23_000),
        ("Honolulu", "", "HI", 21.3, -157.85, 345_000),
        ("Boston", "Suffolk", "MA", 42.36, -71.06, 666_442),
        ("Boston", "Thomas", "GA", 30.79, -83.79, 1_520),
        ("Boston", "Wayne", "IN", 39.74, -84.85, 246),
        ("Maine", "Marathon", "WI", 44.9, -89.6, 0),
        ("Tenfold", "", "OH", 40.0, -83.0, 50_000),
        ("Tenfold", "", "KY", 37.0, -85.0, 5_000),
        ("Almost", "", "OH", 40.0, -83.0, 49_999),
        ("Almost", "", "KY", 37.0, -85.0, 5_000),
    ]
    Place.objects.bulk_create(
        Place(
            key=name_key(n),
            name=n,
            county=c,
            state=s,
            lat=lat,
            lon=lon,
            official=p > 0,
            population=p,
        )
        for n, c, s, lat, lon, p in rows
    )


@pytest.fixture
def stations(db):
    """Along the same line: about 488 miles from Westtown to Easttown."""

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
            station(1, 39.00, -103.0, 3.60),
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
