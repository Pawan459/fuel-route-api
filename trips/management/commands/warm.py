"""Save the routes between some large cities, so that their first question is quick too."""

from itertools import permutations

from django.core.management.base import BaseCommand

from trips.errors import TripError
from trips.places import resolve
from trips.routing import get_route

CITIES = [
    "New York, NY",
    "Los Angeles, CA",
    "Chicago, IL",
    "Houston, TX",
    "Phoenix, AZ",
    "Philadelphia, PA",
    "Dallas, TX",
    "Denver, CO",
    "Atlanta, GA",
    "Miami, FL",
    "Boston, MA",
    "Seattle, WA",
]


class Command(BaseCommand):
    help = "Save the routes between 12 large US cities. It makes one call a second."

    def handle(self, *args, **options):
        points = {city: resolve(city, "start") for city in CITIES}
        pairs = list(permutations(points, 2))
        calls = 0
        for start, finish in pairs:
            a, b = points[start], points[finish]
            try:
                _, seconds = get_route((a.lat, a.lon), (b.lat, b.lon))
            except TripError as error:
                self.stderr.write(f"{start} to {finish}: {error}")
                continue
            calls += seconds > 0
        self.stdout.write(f"{len(pairs)} routes between {len(points)} cities, {calls} of them new")
