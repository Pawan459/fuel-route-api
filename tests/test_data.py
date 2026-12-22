"""The committed place table, checked on cities whose sources disagree about where they are."""

import csv
import gzip

import numpy as np
import pytest
from django.conf import settings

from trips.geo import miles_along


@pytest.fixture(scope="module")
def official():
    with gzip.open(settings.DATA_DIR / "places.csv.gz", "rt", encoding="utf-8") as file:
        rows = [row for row in csv.DictReader(file) if row["official"] == "1"]
    towns = {}
    for row in rows:
        towns.setdefault((row["name"], row["state"]), []).append(
            (float(row["lat"]), float(row["lon"]))
        )
    return towns


@pytest.mark.parametrize(
    ("name", "state", "downtown"),
    [
        ("San Francisco", "CA", (37.779, -122.419)),  # the Census middle is in the Pacific
        ("Anchorage", "AK", (61.218, -149.900)),  # the Census middle is in the mountains
        ("Nashville", "TN", (36.163, -86.781)),  # 'Nashville-Davidson metropolitan government'
        ("Louisville", "KY", (38.253, -85.759)),  # two Census entries
        ("Boise", "ID", (43.615, -116.202)),  # 'Boise City city'
        ("Honolulu", "HI", (21.307, -157.858)),  # 'Urban Honolulu'
        ("Brooklyn", "NY", (40.650, -73.950)),  # not a Census place
    ],
)
def test_city_is_unique_and_downtown(official, name, state, downtown):
    (found,) = official[name, state]
    assert miles_along(np.array([found, downtown]))[-1] < 5
