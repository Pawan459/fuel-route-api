import gzip

from django.core.cache import cache
from django.core.management import call_command

from trips.models import FuelStation, Place

PLACES = """name,county,state,lat,lon,official,population
Big Cabin,Craig,OK,36.5382,-95.2222,1,233
Tulsa,Tulsa,OK,36.1557,-95.9929,1,412629
Midway,Far,OK,33.9000,-97.0000,0,0
Midway,Near,OK,36.4000,-95.4000,0,0
"""
PRICES = """OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price
7,WOODSHED,"I-44, EXIT 283",Big Cabin,OK,307,3.10
7,WOODSHED OF BIG CABIN,"I-44, EXIT 283",Big Cabin   ,OK,307,3.00
7,WOODSHED,"I-44, EXIT 283",Big Cabin,OK,307,9.99
8,TULSA STOP,I-44,Tulsa,OK,307,3.20
9,MIDWAY STOP,US-69,Midway,OK,307,3.30
10,GHOST STOP,US-1,Atlantis,OK,307,3.40
11,CANADIAN STOP,HWY 2,Nanton,AB,50,4.60
"""


def test_load_data(db, settings, tmp_path, capsys):
    (tmp_path / "places.csv.gz").write_bytes(gzip.compress(PLACES.encode()))
    (tmp_path / "fuel_prices.csv").write_text(PRICES)
    settings.DATA_DIR = tmp_path
    call_command("load_data")
    cache.set("route", "with the old stations")
    call_command("load_data")  # running it again changes nothing

    assert cache.get("route") is None
    assert Place.objects.count() == 4
    stations = {station.opis_id: station for station in FuelStation.objects.all()}
    assert sorted(stations) == [7, 8, 9]
    assert stations[7].price == 3.10  # the median of three
    assert stations[9].lat == 36.4  # the Midway near the others on rack 307
    out = capsys.readouterr().out
    assert "1 are Canadian" in out and "Atlantis, OK" in out
