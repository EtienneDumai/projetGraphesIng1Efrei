"""Temps réel PRIM : parsing SIRI Lite, cache, quota et repli sur l'horaire théorique (sans réseau)."""

import urllib.error
from datetime import datetime

from metro.itinerary import PARIS
from metro.realtime import RealtimeService

NOW = datetime(2024, 3, 4, 8, 0, tzinfo=PARIS)


def siri(*visits):
    return {"Siri": {"ServiceDelivery": {"StopMonitoringDelivery": [{"MonitoredStopVisit": [
        {"MonitoredVehicleJourney": {
            "LineRef": {"value": f"STIF:Line::{line}:"},
            "DestinationName": [{"value": dest}],
            "MonitoredCall": {"ExpectedDepartureTime": when}}}
        for line, dest, when in visits]}]}}}


class FakePrim:
    def __init__(self, payload=None, error=None):
        self.payload, self.error, self.calls = payload, error, []

    def __call__(self, ref, key):
        self.calls.append((ref, key))
        if self.error:
            raise self.error
        return self.payload


def service(net, fetch, key="secret", quota=100):
    return RealtimeService(net, api_key=key, fetch=fetch, daily_quota=quota, clock=lambda: NOW)


def test_realtime_parsed_and_filtered_to_metro(mini_net):
    fake = FakePrim(siri(("M2", "Phi", "2024-03-04T07:03:00Z"),          # 08:03 Paris
                         ("M2", "Phi", "2024-03-04T07:13:00Z"),
                         ("BUS", "Phi", "2024-03-04T07:01:00Z")))       # bus : ignoré
    r = service(mini_net, fake).next_departures("Bêta")
    assert r["source"] == "realtime"
    assert fake.calls == [("STIF:StopArea:SP:900:", "secret")]          # une requête par zone d'arrêt
    [group] = r["departures"]
    assert group["line"]["name"] == "2" and group["direction"] == "Phi"
    assert [n["minutes"] for n in group["next"]] == [3, 13]
    assert all(n["realtime"] for n in group["next"])


def test_cache_avoids_second_call(mini_net):
    fake = FakePrim(siri(("M2", "Phi", "2024-03-04T07:03:00Z")))
    svc = service(mini_net, fake)
    svc.next_departures("Bêta")
    svc.next_departures("Bêta")
    assert len(fake.calls) == 1


def test_no_token_falls_back_to_timetable(mini_net):
    fake = FakePrim(siri())
    r = service(mini_net, fake, key="").next_departures("Alpha")
    assert fake.calls == []
    assert r["source"] == "theoretical" and "jeton" in r["message"]
    group = r["departures"][0]
    assert group["direction"] == "Delta Nord"
    assert group["next"][0]["time"].startswith("2024-03-04T08:00")
    assert group["next"][0]["realtime"] is False


def test_outage_falls_back_to_timetable(mini_net):
    fake = FakePrim(error=urllib.error.URLError("down"))
    r = service(mini_net, fake).next_departures("Alpha")
    assert r["source"] == "theoretical" and "injoignable" in r["message"]


def test_daily_quota(mini_net):
    fake = FakePrim(siri(("M1", "Delta Nord", "2024-03-04T07:10:00Z")))
    svc = service(mini_net, fake, quota=1)
    assert svc.next_departures("Alpha")["source"] == "realtime"
    svc._cache.clear()
    r = svc.next_departures("Alpha")
    assert r["source"] == "theoretical" and "Quota" in r["message"]
    assert len(fake.calls) == 1
