"""The planner against a brute-force solver that shares no idea with it."""

import random
from math import inf

import pytest

from trips.fuel import FuelGapError, FuelPlanner, Station


def brute_force(stations, trip, start, tank, stop_cost):
    """Lowest cost by trying every whole number of units at every stop, mile by mile.

    One unit of fuel drives one mile. Returns inf if the trip cannot be made.
    """
    prices = {}
    for s in stations:
        prices.setdefault(s.mile, []).append(s.price)
    cost = {start: 0.0}  # units in the tank -> cheapest way to be here with them
    for mile in range(trip):
        for price in prices.get(mile, []):
            for fuel, paid in list(cost.items()):
                for units in range(1, tank - fuel + 1):
                    total = paid + stop_cost + units * price
                    if total < cost.get(fuel + units, inf):
                        cost[fuel + units] = total
        cost = {fuel - 1: paid for fuel, paid in cost.items() if fuel >= 1}
    return min(cost.values(), default=inf)


def drive(purchases, trip, start, tank, stop_cost):
    """Follow the plan, check the tank at every stop, and return what it costs."""
    fuel, mile, paid = start, 0, 0.0
    for purchase in purchases:
        fuel -= purchase.station.mile - mile
        mile = purchase.station.mile
        assert fuel >= -1e-6, "ran dry on the way to a stop"
        fuel += purchase.gallons
        assert fuel <= tank + 1e-6, "bought more than the tank holds"
        paid += purchase.gallons * purchase.station.price + stop_cost
    assert fuel >= trip - mile - 1e-6, "ran dry before the finish"
    return paid


def test_matches_brute_force_on_random_trips():
    rng = random.Random(4)
    solved = impossible = 0
    for _ in range(20_000):
        tank = rng.randint(2, 12)
        trip = rng.randint(1, 40)
        start = rng.randint(0, tank)
        stop_cost = rng.choice([0, 0, 0.5, 2, 7])
        stations = [
            Station(rng.randint(0, trip), rng.choice([1, 2, 2.5, 3, 4, 4.25]), info=i)
            for i in range(rng.randint(0, 14))
        ]
        expected = brute_force(stations, trip, start, tank, stop_cost)
        planner = FuelPlanner(stations, trip, range_miles=tank, mpg=1, stop_cost=stop_cost)
        if expected == inf:
            with pytest.raises(FuelGapError):
                planner.plan(start)
            impossible += 1
        else:
            plan = planner.plan(start)
            assert drive(plan, trip, start, tank, stop_cost) == pytest.approx(expected)
            if stop_cost == 0:
                # Many plans can share the lowest price. A tiny stop cost counts the stops of the
                # one with the fewest.
                fewest = (brute_force(stations, trip, start, tank, 1e-4) - expected) / 1e-4
                assert len(plan) == round(fewest)
            solved += 1
    # Make sure that the random cases cover both outcomes well.
    assert solved > 5000 and impossible > 5000


def plan(stations, trip, start=500, stop_cost=0):
    road = [Station(*s) for s in stations]
    planner = FuelPlanner(road, trip, range_miles=500, mpg=10, stop_cost=stop_cost)
    return [(p.station.mile, round(p.gallons, 6)) for p in planner.plan(start)]


def test_buys_only_enough_to_reach_a_cheaper_station():
    assert plan([(400, 4.0), (700, 3.0)], 1000) == [(400, 20), (700, 30)]


def test_fills_up_before_dearer_stations():
    assert plan([(400, 3.0), (700, 4.0)], 1000) == [(400, 40), (700, 10)]


def test_buys_ahead_past_a_dear_station():
    # The cheapest fuel is at mile 100, but the tank only has room for 10 gallons there.
    assert plan([(100, 2.0), (550, 5.0), (590, 3.0)], 1000) == [(100, 10), (590, 40)]


def test_stations_exactly_one_tank_apart():
    assert plan([(500, 3.0), (1000, 4.0)], 1500) == [(500, 50), (1000, 50)]


def test_equal_prices_do_not_add_a_stop():
    assert plan([(100, 3.0), (300, 3.0), (450, 3.0)], 900) == [(450, 40)]


def test_equal_totals_with_a_stop_cost_take_the_fewest_stops():
    # A full tank at 10 cents less saves exactly the $5 that one more stop costs.
    stations = [(320, 3.099), (630, 2.999), (720, 3.099)]
    assert plan(stations, 1200, stop_cost=5) == [(320, 22), (720, 48)]


def test_same_mile_uses_the_cheaper_price():
    assert plan([(300, 3.5), (300, 3.0), (300, 3.2)], 600) == [(300, 10)]


def test_stop_cost_removes_a_stop_that_saves_little():
    stations = [(400, 3.00), (450, 2.99)]
    assert plan(stations, 700) == [(450, 20)]
    stations = [(400, 3.00), (600, 2.99)]
    assert plan(stations, 700) == [(400, 10), (600, 10)]
    assert plan(stations, 700, stop_cost=5) == [(400, 20)]


def test_gap_reports_where_the_tank_runs_dry():
    with pytest.raises(FuelGapError) as error:
        plan([(200, 3.0), (900, 3.0)], 1200)
    assert (error.value.mile, error.value.next_mile) == (700, 900)


def test_empty_tank_needs_a_station_at_the_start():
    assert plan([(0, 3.0)], 300, start=0) == [(0, 30)]
    with pytest.raises(FuelGapError):
        plan([(1, 3.0)], 300, start=0)


def test_the_habit_drives_on_until_nearly_empty_and_never_runs_dry():
    def habit(stations, trip, start=500):
        planner = FuelPlanner([Station(*s) for s in stations], trip, range_miles=500, mpg=10)
        plan = planner.habit(start)
        return plan and [(p.station.mile, round(p.gallons, 6)) for p in plan]

    assert habit([(400, 3.0), (480, 4.0), (900, 3.0)], 1200) == [(480, 48), (900, 22)]
    assert habit([(100, 3.0)], 400) == []
    assert habit([(0, 3.0), (300, 3.0)], 600, start=0) == [(0, 50), (300, 10)]
    assert habit([(200, 3.0)], 1200) is None
    assert habit([(200, 3.0)], 600, start=100) is None
