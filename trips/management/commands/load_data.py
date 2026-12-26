"""Fill the database: places first, then the fuel stations located by city and state."""

import csv
import gzip
from collections import defaultdict
from itertools import batched
from math import cos, hypot, radians
from statistics import median, median_low

from django.conf import settings
from django.core.cache import cache
from django.core.management.base import BaseCommand
from django.db import transaction

from trips.models import FuelStation, Place
from trips.names import STATE_CODES, name_key
from trips.places import find_places


class Command(BaseCommand):
    help = "Load data/places.csv.gz and data/fuel_prices.csv into the database."

    @transaction.atomic
    def handle(self, *args, **options):
        self.load_places()
        self.load_stations()
        cache.clear()  # a saved route remembers the stations it passes

    def load_places(self):
        Place.objects.all().delete()
        with gzip.open(settings.DATA_DIR / "places.csv.gz", "rt", encoding="utf-8") as file:
            places = (
                Place(
                    key=name_key(row["name"]),
                    name=row["name"],
                    county=row["county"],
                    state=row["state"],
                    lat=float(row["lat"]),
                    lon=float(row["lon"]),
                    official=row["official"] == "1",
                    population=int(row["population"]),
                )
                for row in csv.DictReader(file)
            )
            for batch in batched(places, 5000):  # bulk_create would first make a list of them all
                Place.objects.bulk_create(batch)
        self.stdout.write(f"Places: {Place.objects.count()}")

    def load_stations(self):
        with open(settings.DATA_DIR / "fuel_prices.csv", encoding="utf-8-sig") as file:
            rows = [{k: v.strip() for k, v in row.items()} for row in csv.DictReader(file)]
        by_id = defaultdict(list)
        for row in rows:
            if row["State"] in STATE_CODES:
                by_id[int(row["OPIS Truckstop ID"])].append(row)

        # Pass 1: the city name is unique in its state. Pass 2: it is not, so take the one
        # nearest to the other stations that buy from the same rack (wholesale terminal).
        located, unclear, unknown = {}, {}, []
        for opis_id, same in by_id.items():
            city, state = same[0]["City"], same[0]["State"]
            places = find_places(city, state)
            if len(places) == 1:
                located[opis_id] = (places[0].lat, places[0].lon)
            elif places:
                unclear[opis_id] = places
            else:
                unknown.append(f"{city}, {state}")

        racks = defaultdict(list)
        for opis_id, point in located.items():
            racks[by_id[opis_id][0]["Rack ID"]].append(point)
        by_rack = 0
        for opis_id, places in unclear.items():
            points = racks.get(by_id[opis_id][0]["Rack ID"])
            if not points:
                unknown.append(f"{places[0]} (several)")
                continue
            lat, lon = (median(values) for values in zip(*points, strict=True))
            best = min(places, key=lambda p: hypot(p.lat - lat, (p.lon - lon) * cos(radians(lat))))
            located[opis_id] = (best.lat, best.lon)
            by_rack += 1

        FuelStation.objects.all().delete()
        FuelStation.objects.bulk_create(
            FuelStation(
                opis_id=opis_id,
                name=same[0]["Truckstop Name"],
                address=same[0]["Address"],
                city=same[0]["City"],
                state=same[0]["State"],
                # The file lists 487 stations several times with different prices and no date.
                # The median is a price from the file that one odd row cannot move.
                price=median_low(float(row["Retail Price"]) for row in same),
                lat=located[opis_id][0],
                lon=located[opis_id][1],
            )
            for opis_id, same in by_id.items()
            if opis_id in located
        )
        us_rows = sum(len(same) for same in by_id.values())
        self.stdout.write(
            f"Rows: {len(rows)}, of which {len(rows) - us_rows} are Canadian and skipped\n"
            f"US stations: {len(by_id)} after merging {us_rows - len(by_id)} repeated rows\n"
            f"Located by city: {len(located)} ({len(located) / len(by_id):.1%}), "
            f"of which {by_rack} had a city name used twice in the state\n"
            f"Not located: {len(unknown)}: {'; '.join(sorted(set(unknown)))}"
        )
