"""Rebuild data/places.csv.gz and data/usa_outline.json from their public-domain sources.

You only need this to refresh the data; both results are committed.

    uv run python scripts/build_data.py
"""

import csv
import gzip
import io
import json
import re
import sys
import tempfile
import urllib.request
import zipfile
from collections import defaultdict
from math import cos, hypot, pi, radians, sqrt
from pathlib import Path

import shapefile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from trips.names import STATE_CODES, STATES, name_key  # noqa: E402

CENSUS = "https://www2.census.gov/geo"
PLACES_URL = f"{CENSUS}/docs/maps-data/data/gazetteer/2026_Gazetteer/2026_Gaz_place_national.zip"
OUTLINE_URL = f"{CENSUS}/tiger/GENZ2025/shp/cb_2025_us_nation_5m.zip"
# American Community Survey 2020-2024, table B01003: the population of every place and county.
POPULATION_URL = (
    f"{CENSUS.removesuffix('/geo')}/programs-surveys/acs/summary_file/2024/table-based-SF/data/"
    "5YRData/acsdt5y2024-b01003.dat"
)
GNIS_URL = (
    "https://prd-tnm.s3.amazonaws.com/StagedProducts/GeographicNames/Topical/"
    "PopulatedPlaces_National_Text.zip"
)

LEGAL_ENDING = re.compile(
    r"\s+(city and borough|city|town|village|borough|CDP|municipality|corporation"
    r"|urban county|metro township)$"
)
# The Census name is not the name people use.
RENAMED = {"Boise City": "Boise", "Urban Honolulu": "Honolulu"}
# The boroughs of New York are not Census places. Each is a county, so the county code gives the
# population. Without them 'Manhattan' would mean Manhattan, Kansas.
BOROUGHS = {
    ("Brooklyn", "Kings", "NY"): "36047",
    ("Manhattan", "New York", "NY"): "36061",
    ("Queens", "Queens", "NY"): "36081",
    ("Bronx", "Bronx", "NY"): "36005",
    ("Staten Island", "Richmond", "NY"): "36085",
}


def fetch(url: str) -> bytes:
    print("downloading", url)
    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


def download(url: str) -> zipfile.ZipFile:
    return zipfile.ZipFile(io.BytesIO(fetch(url)))


def rows(archive: zipfile.ZipFile):
    name = next(n for n in archive.namelist() if n.endswith(".txt"))
    yield from csv.DictReader(
        io.TextIOWrapper(archive.open(name), encoding="utf-8-sig"), delimiter="|"
    )


def miles(a, b) -> float:
    return 69 * hypot(a[0] - b[0], (a[1] - b[1]) * cos(radians(a[0])))


def census_names(raw: str) -> list[str]:
    """'San Buenaventura (Ventura) city' gives both names; 'Athens-Clarke County unified
    government (balance)' gives 'Athens'."""
    merged = "(balance)" in raw or "government" in raw or re.search(r"[-/].* county$", raw, re.I)
    name = raw.replace(" (balance)", "")
    if merged:
        return [LEGAL_ENDING.sub("", re.split(r"[-/,]", name)[0])]
    name = LEGAL_ENDING.sub("", name)
    if match := re.fullmatch(r"(.+?) \((.+)\)", name):
        return [match[1], match[2]]
    return [RENAMED.get(name, name)]


def build_places() -> None:
    lines = fetch(POPULATION_URL).decode().splitlines()[1:]
    population = {code: int(count) for code, count, _ in (line.split("|") for line in lines)}

    census = defaultdict(list)
    for row in rows(download(PLACES_URL)):
        if row["USPS"] in STATE_CODES:
            for name in census_names(row["NAME"]):
                point = float(row["INTPTLAT"]), float(row["INTPTLONG"])
                # How far the middle of the area may be from the town centre. San Francisco has
                # islands 30 miles out at sea, so water counts too.
                area = float(row["ALAND_SQMI"]) + float(row["AWATER_SQMI"])
                reach = 15 + 3 * sqrt(area / pi)
                people = population.get(row["GEOIDFQ"], 0)
                census[name_key(name), row["USPS"]].append((name, point, reach, people))

    gnis = defaultdict(list)
    for row in rows(download(GNIS_URL)):
        state = STATES.get(row["state_name"].lower())
        point = float(row["prim_lat_dec"] or 0), float(row["prim_long_dec"] or 0)
        if not state or not any(point) or "(historical)" in row["feature_name"]:
            continue
        same_name = gnis[name_key(row["feature_name"]), state]
        # GNIS sometimes lists one community twice.
        if all(miles(point, other[2]) > 3 for other in same_name):
            same_name.append((row["feature_name"], row["county_name"], point))

    result = []
    for key, state in sorted(census.keys() | gnis.keys()):
        named = gnis.get((key, state), [])
        if (key, state) not in census:
            for name, county, point in named:
                borough = BOROUGHS.get((name, county, state))
                people = population[f"0500000US{borough}"] if borough else 0
                result.append((name, county, state, *point, int(bool(borough)), people))
            continue
        for name, center, reach, people in census[key, state]:
            # GNIS points at the town centre, Census at the middle of the area, which can be a
            # mountain (Anchorage) or the sea (San Francisco). Take GNIS when it has the same town.
            county, point = "", center
            if named:
                _, near_county, near = min(named, key=lambda n: miles(n[2], center))
                if miles(near, center) < reach:
                    county, point = near_county, near
            place = (name, county, state, *point, 1, people)
            # Some towns have two Census entries at one spot: a former city and the merged one.
            if result and result[-1][:5] == place[:5]:
                result[-1] = max(result[-1], place)
            else:
                result.append(place)

    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(["name", "county", "state", "lat", "lon", "official", "population"])
    for name, county, state, lat, lon, official, people in result:
        writer.writerow([name, county, state, f"{lat:.4f}", f"{lon:.4f}", official, people])
    target = ROOT / "data" / "places.csv.gz"
    target.write_bytes(gzip.compress(text.getvalue().encode(), mtime=0))
    print(f"{target.name}: {len(result)} places, {target.stat().st_size / 1e6:.1f} MB")


def build_outline() -> None:
    with tempfile.TemporaryDirectory() as folder:
        download(OUTLINE_URL).extractall(folder)
        shape = shapefile.Reader(str(next(Path(folder).glob("*.shp")))).shape(0)
    ends = [*shape.parts[1:], len(shape.points)]
    rings = [
        [[round(x, 4), round(y, 4)] for x, y in shape.points[begin:end]]
        for begin, end in zip(shape.parts, ends, strict=True)
    ]
    target = ROOT / "data" / "usa_outline.json"
    target.write_text(json.dumps({"rings": rings}, separators=(",", ":")))
    print(f"{target.name}: {len(rings)} rings, {target.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    build_places()
    build_outline()
