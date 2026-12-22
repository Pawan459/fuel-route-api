import httpx
import pytest

from trips import routing
from trips.models import FuelStation

pytestmark = pytest.mark.usefixtures("places")


def get(client, **params):
    return client.get("/api/route/", params)


@pytest.fixture
def upstream(monkeypatch):
    """Let the real client code run, but answer in place of the server."""

    def use(handler):
        transport = httpx.MockTransport(handler)
        monkeypatch.setattr(routing, "client", httpx.Client(transport=transport))

    return use


def test_plan_adds_up(client, stations, osrm):
    response = get(client, start="Westtown, CO", finish="Easttown, KS", start_gallons=20)
    body = response.json()
    assert response.status_code == 200
    # 20 gallons reach mile 200: past station 1 ($3.50), as far as station 2 ($3.00).
    # Station 4 is the cheapest in the file, but it is not on the route.
    assert [stop["name"] for stop in body["fuel_stops"]] == ["Station 2"]
    fuel = body["fuel"]
    assert fuel["gallons_bought"] == pytest.approx(fuel["gallons_burned"] - 20, abs=0.01)
    assert fuel["total_cost"] == pytest.approx(sum(s["cost"] for s in body["fuel_stops"]))
    for stop in body["fuel_stops"]:
        assert stop["cost"] == round(stop["gallons"] * stop["price_per_gallon"], 2)
    legs = [stop["leg_miles"] for stop in body["fuel_stops"]] + [body["last_leg_miles"]]
    assert max(legs) <= 500
    assert sum(legs) == pytest.approx(body["distance_miles"], abs=0.2)


def test_map_is_geojson_with_route_ends_and_stops(client, stations, osrm):
    body = get(client, start="Westtown, CO", finish="Easttown, KS", start_gallons=20).json()
    features = body["map"]["features"]
    kinds = [feature["properties"]["kind"] for feature in features]
    assert kinds == ["route", "start", "finish", "fuel_stop"]
    assert features[0]["geometry"]["coordinates"][0] == [-104.0, 39.0]  # longitude first
    page = client.get(body["map_url"])
    assert page.status_code == 200
    # OpenStreetMap refuses tile requests that carry no Referer.
    assert page.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_one_routing_call_then_none(client, stations, osrm):
    first = get(client, start="Westtown, CO", finish="Easttown, KS").json()
    second = get(client, start="Westtown, CO", finish="Easttown, KS", start_gallons=20).json()
    assert len(osrm) == 1
    assert [first["meta"]["routing_calls"], second["meta"]["routing_calls"]] == [1, 0]


def test_short_trip_buys_nothing(client, stations, osrm):
    body = get(client, start="Neartown, KS", finish="Easttown, KS").json()
    assert body["fuel_stops"] == []
    assert body["fuel"]["total_cost"] == 0


def test_two_points_on_the_same_spot(client, stations, osrm):
    body = get(client, start="39,-100", finish="39,-100.00001").json()
    assert body["distance_miles"] == 0
    assert body["fuel_stops"] == []


def test_fuel_gap_is_explained(client, stations, osrm):
    response = get(client, start="Westtown, CO", finish="Easttown, KS", start_gallons=1)
    error = response.json()["error"]
    assert response.status_code == 422
    assert error["code"] == "fuel_gap"
    assert error["runs_dry_at_mile"] == 10
    assert error["gap_miles"] == [0, pytest.approx(53.7, abs=0.3)]


@pytest.mark.parametrize(
    ("params", "code", "field"),
    [
        ({"start": "Westtown, CO"}, "invalid_input", None),
        ({"start": "", "finish": "Easttown, KS"}, "invalid_input", None),
        (
            {"start": "Westtown, CO", "finish": "Easttown, KS", "start_gallons": 51},
            "invalid_input",
            None,
        ),
        (
            {"start": "Westtown, CO", "finish": "Easttown, KS", "stop_cost": "nan"},
            "invalid_input",
            None,
        ),
        ({"start": "Westtown, CO", "finish": "westtown, colorado"}, "same_place", None),
        ({"start": "Westtown, CO", "finish": "Springfield"}, "ambiguous_place", "finish"),
        ({"start": "Paris, France", "finish": "Easttown, KS"}, "outside_usa", "start"),
    ],
)
def test_bad_input_never_reaches_the_routing_server(client, stations, osrm, params, code, field):
    response = get(client, **params)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == code
    assert response.json()["error"].get("field") == field
    assert osrm == []


def test_no_stations_loaded(client, osrm):
    response = get(client, start="Westtown, CO", finish="Easttown, KS")
    assert response.status_code == 503
    # Loading the data is enough; no restart is needed.
    FuelStation.objects.create(
        opis_id=1, name="A", address="", city="", state="KS", price=3, lat=39, lon=-100
    )
    response = get(client, start="Westtown, CO", finish="Easttown, KS")
    assert response.status_code == 200


def raise_timeout(request):
    raise httpx.ReadTimeout("slow", request=request)


def raise_connection(request):
    raise httpx.ConnectError("down", request=request)


@pytest.mark.parametrize(
    ("handler", "status", "code"),
    [
        (raise_timeout, 502, "routing_timeout"),
        (raise_connection, 502, "routing_unavailable"),
        (lambda r: httpx.Response(200, text="<html>"), 502, "routing_unavailable"),
        (lambda r: httpx.Response(429, json={"message": "slow down"}), 502, "routing_unavailable"),
        (lambda r: httpx.Response(200, json=["?"]), 502, "routing_unavailable"),
        (lambda r: httpx.Response(400, json={"code": "NoRoute"}), 422, "no_route"),
        (
            lambda r: httpx.Response(
                200, json={"code": "Ok", "waypoints": [{"distance": 10}, {"distance": 90000}]}
            ),
            422,
            "no_route",
        ),
    ],
)
def test_routing_server_problems(client, stations, upstream, handler, status, code):
    upstream(handler)
    response = get(client, start="Westtown, CO", finish="Honolulu, HI")
    assert response.status_code == status
    assert response.json()["error"]["code"] == code


def test_request_to_osrm(client, stations, upstream):
    seen = []

    def handler(request):
        seen.append(request.url)
        return httpx.Response(400, json={"code": "NoRoute"})

    upstream(handler)
    get(client, start="Westtown, CO", finish="Easttown, KS")
    assert seen[0].path == "/route/v1/driving/-104.000000,39.000000;-95.000000,39.000000"
