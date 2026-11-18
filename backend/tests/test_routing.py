"""Dijkstra V2 (statique) et V3 (dépendant du temps) sur le mini-réseau.

Rappel des horaires (semaine) :
  ligne 1 : T1a Alpha 08:00 Bêta 08:02 Gamma 08:05 Delta Nord 08:08
            T1b Alpha 08:10 Bêta 08:12 Gamma 08:15 Delta Sud  08:19
            T1c Alpha 08:20 Bêta 08:22 Gamma 08:25 Delta Nord 08:28
            T1n Alpha 24:30 ... Delta Nord 24:38 (après minuit)
  ligne 2 : Epsilon 08:00/08:10/08:20 -> Bêta +3 min -> Phi +6 min
  correspondance Bêta ligne 1 -> ligne 2 : 120 s
  lundi 11/03/2024 : service semaine supprimé, service week-end (T1w Alpha 10:00) ajouté
"""

from datetime import datetime, timedelta, timezone

import pytest

from metro.heap import MinHeap
from metro.itinerary import RouteError
from metro.route_static import plan_static
from metro.route_timed import plan_timed
from metro.timetable import lower_bound, upper_bound

MONDAY = datetime(2024, 3, 4)


def at(h, m, day=MONDAY):
    return day + timedelta(hours=h, minutes=m)


def hm(iso):
    return iso[11:16]


# --- structures codées à la main ---------------------------------------------------------------

def test_min_heap_sorts():
    h = MinHeap()
    for x in [5, 1, 4, 1, 9, 2, 6]:
        h.push(x, str(x))
    assert [h.pop()[0] for _ in range(7)] == [1, 1, 2, 4, 5, 6, 9]


def test_binary_search():
    a = [10, 20, 20, 30]
    assert lower_bound(a, 20) == 1 and upper_bound(a, 20) == 3
    assert lower_bound(a, 31) == 4 and upper_bound(a, 5) == 0


# --- V2 ---------------------------------------------------------------------------------------

def test_static_route_with_zero_cost_transfer(mini_net):
    r = plan_static(mini_net, "Alpha", "Phi", at(8, 0))
    assert r["duration"] == 130 + 190
    rides = [s for s in r["steps"] if s["type"] == "ride"]
    assert [s["line"]["name"] for s in rides] == ["1", "2"]
    transfer = next(s for s in r["steps"] if s["type"] == "transfer")
    assert transfer["walk"] == 0 and transfer["station"]["name"] == "Bêta"


def test_static_graph_is_directed(mini_net):
    # aucun train ne part de Delta Sud : on ne peut pas en partir
    with pytest.raises(RouteError) as exc:
        plan_static(mini_net, "Delta Sud", "Alpha", at(8, 0))
    assert exc.value.code == "no_route"


def test_static_arrive_by(mini_net):
    r = plan_static(mini_net, "Alpha", "Phi", at(9, 0), mode="arrivee")
    assert hm(r["arrival"]) == "09:00" and r["duration"] == 320


# --- V3 ---------------------------------------------------------------------------------------

def test_waits_for_next_departure(mini_net):
    r = plan_timed(mini_net, "Alpha", "Delta Nord", at(8, 1))
    # T1b part à 08:10 mais va à Delta Sud : il faut attendre T1c (08:20)
    assert hm(r["departure"]) == "08:01"
    assert hm(r["arrival"]) == "08:28"
    assert r["steps"][0]["wait"] == 19 * 60
    assert r["steps"][0]["direction"] == "Delta Nord"


def test_transfer_time_is_respected(mini_net):
    r = plan_timed(mini_net, "Alpha", "Phi", at(7, 55))
    # Bêta 08:02 + 120 s = 08:04 : la correspondance de 08:03 est ratée, on prend celle de 08:13
    assert hm(r["arrival"]) == "08:16"
    transfer = next(s for s in r["steps"] if s["type"] == "transfer")
    assert transfer["walk"] == 120
    assert transfer["wait"] == 9 * 60
    assert r["transfers"] == 1 and r["walking"] == 120


def test_branch_direction(mini_net):
    r = plan_timed(mini_net, "Alpha", "Delta Sud", at(8, 5))
    assert hm(r["arrival"]) == "08:19"
    assert r["steps"][0]["direction"] == "Delta Sud"
    assert [s["name"] for s in r["steps"][0]["stops"]] == ["Alpha", "Bêta", "Gamma", "Delta Sud"]


def test_after_midnight_trip_belongs_to_previous_service_day(mini_net):
    tuesday = MONDAY + timedelta(days=1)
    r = plan_timed(mini_net, "Alpha", "Delta Nord", at(0, 20, tuesday))
    assert r["departure"].startswith("2024-03-05T00:20")
    assert r["arrival"].startswith("2024-03-05T00:38")


def test_holiday_uses_calendar_dates(mini_net):
    holiday = datetime(2024, 3, 11)
    r = plan_timed(mini_net, "Alpha", "Delta Nord", at(8, 0, holiday))
    assert hm(r["arrival"]) == "10:08"                    # seul le trip du week-end circule
    assert any("Pas de métro avant 10:00" in w for w in r["warnings"])


def test_date_outside_feed_is_mapped_to_same_weekday(mini_net):
    wednesday_2026 = datetime(2026, 11, 18)
    r = plan_timed(mini_net, "Alpha", "Delta Nord", at(8, 1, wednesday_2026))
    assert r["service_date"] == "2024-03-06"              # un mercredi couvert par le GTFS
    assert r["warnings"] and r["arrival"].startswith("2026-11-18T08:28")


def test_end_of_service_message(mini_net):
    with pytest.raises(RouteError) as exc:
        plan_timed(mini_net, "Epsilon", "Phi", at(23, 0))
    assert exc.value.code == "no_service"
    assert "fin de service" in exc.value.message
    assert "08:00" in exc.value.message                   # premier métro du lendemain


def test_arrive_by_gives_latest_departure(mini_net):
    r = plan_timed(mini_net, "Alpha", "Phi", at(8, 20), mode="arrivee")
    # arriver avant 08:20 : seule la combinaison T1a (08:00) + T2b (08:16) convient
    assert hm(r["departure"]) == "08:00" and hm(r["arrival"]) == "08:16"
    r = plan_timed(mini_net, "Alpha", "Phi", at(8, 30), mode="arrivee")
    assert hm(r["departure"]) == "08:10" and hm(r["arrival"]) == "08:26"


def test_arrive_by_impossible(mini_net):
    with pytest.raises(RouteError) as exc:
        plan_timed(mini_net, "Alpha", "Phi", at(8, 10), mode="arrivee")
    assert exc.value.code == "no_service"


def test_leaving_later_never_arrives_earlier(mini_net):
    arrivals = [plan_timed(mini_net, "Alpha", "Phi", at(7, 50) + timedelta(minutes=k))["arrival"]
                for k in range(0, 21)]                     # départs de 07:50 à 08:10
    assert arrivals == sorted(arrivals)
    assert hm(arrivals[0]) == "08:16" and hm(arrivals[-1]) == "08:26"


def test_timezone_aware_input_is_converted(mini_net):
    utc = datetime(2024, 3, 4, 7, 1, tzinfo=timezone.utc)   # = 08:01 à Paris (UTC+1 en mars)
    r = plan_timed(mini_net, "Alpha", "Delta Nord", utc)
    assert hm(r["departure"]) == "08:01"


def test_same_station_is_rejected(mini_net):
    with pytest.raises(RouteError) as exc:
        plan_timed(mini_net, "Alpha", "P:A", at(8, 0))
    assert exc.value.code == "same_station"


def test_description_for_screen_readers(mini_net):
    r = plan_timed(mini_net, "Alpha", "Phi", at(7, 55))
    assert "ligne 1 direction Delta Nord" in r["description"]
    assert "Correspondance à Bêta" in r["description"]
