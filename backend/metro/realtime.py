# Prochains passages en temps reel via l'API PRIM (stop-monitoring, format SIRI Lite).
# Le jeton est dans PRIM_API_KEY et ne part jamais vers le front. Le quota est petit donc on met
# les reponses en cache et on compte les appels. Si ca ne marche pas pour une raison ou une
# autre, on renvoie les horaires theoriques.
#
# Le parsing suit la doc SIRI Lite de PRIM : il n'a pas pu etre essaye avec un vrai jeton.
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from metro.itinerary import PARIS, iso_at
from metro.timetable import lower_bound

PRIM_URL = "https://prim.iledefrance-mobilites.fr/marketplace/stop-monitoring"
CACHE_SECONDS = 60
OLD_CACHE_SECONDS = 600  # si PRIM est en panne on peut ressortir un cache de moins de 10 min


def call_prim(monitoring_ref, api_key):
    url = PRIM_URL + "?" + urllib.parse.urlencode({"MonitoringRef": monitoring_ref})
    req = urllib.request.Request(url, headers={"apikey": api_key, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_value(x):
    # dans SIRI Lite les textes sont souvent sous la forme {"value": "..."} ou [{"value": "..."}]
    if isinstance(x, list):
        x = x[0] if x else None
    if isinstance(x, dict):
        return str(x.get("value", ""))
    if x is None:
        return ""
    return str(x)


def parse_siri(data, net):
    # renvoie une liste de (ligne, direction, heure), seulement pour le metro
    result = []
    deliveries = data.get("Siri", {}).get("ServiceDelivery", {}).get("StopMonitoringDelivery", [])
    for delivery in deliveries:
        for visit in delivery.get("MonitoredStopVisit", []):
            journey = visit.get("MonitoredVehicleJourney", {})
            # LineRef ressemble a "STIF:Line::C01381:" et la ligne GTFS a "IDFM:C01381"
            code = get_value(journey.get("LineRef")).strip(":").split(":")[-1]
            route_id = "IDFM:" + code
            if route_id not in net.lines:
                continue  # bus, RER...
            call = journey.get("MonitoredCall", {})
            when = (call.get("ExpectedDepartureTime") or call.get("ExpectedArrivalTime")
                    or call.get("AimedDepartureTime") or call.get("AimedArrivalTime"))
            if not when:
                continue
            direction = (get_value(call.get("DestinationDisplay")) or get_value(journey.get("DestinationName"))
                         or get_value(journey.get("DirectionName")))
            t = datetime.fromisoformat(when.replace("Z", "+00:00")).astimezone(PARIS)
            result.append((route_id, direction, t))
    return result


class RealtimeService:
    def __init__(self, net, api_key=None, fetch=call_prim, daily_quota=None, clock=None):
        self.net = net
        self.api_key = api_key if api_key is not None else os.environ.get("PRIM_API_KEY", "")
        self.fetch = fetch  # on peut passer une fausse fonction dans les tests
        self.daily_quota = daily_quota if daily_quota is not None else int(os.environ.get("PRIM_DAILY_QUOTA", 450))
        self.clock = clock if clock else (lambda: datetime.now(PARIS))
        self.cache = {}  # station -> (time.time() de l'appel, heure de la donnee, passages)
        self.calls_day = None
        self.calls = 0

    def use_quota(self, n):
        today = self.clock().date()
        if self.calls_day != today:
            self.calls_day = today
            self.calls = 0
        if self.calls + n > self.daily_quota:
            return False
        self.calls += n
        return True

    def next_departures(self, station, limit=3):
        sid = self.net.resolve_station(station)
        now = self.clock()
        visits, fetched_at, message = self.get_realtime(sid)

        if visits:
            recent = [v for v in visits if v[2] >= now - timedelta(seconds=30)]
            groups = group_departures(self.net, recent, now, limit, realtime=True)
            if groups:
                return {"station": self.net.station_ref(sid), "source": "realtime",
                        "fetched_at": fetched_at.isoformat(timespec="seconds"), "message": message,
                        "departures": groups}
            if not message:
                message = "Aucun passage annoncé en temps réel."

        return {"station": self.net.station_ref(sid), "source": "theoretical",
                "fetched_at": now.isoformat(timespec="seconds"),
                "message": message or "Horaires théoriques (GTFS).",
                "departures": self.theoretical(sid, now, limit)}

    def get_realtime(self, sid):
        if not self.api_key:
            return [], None, "Pas de jeton PRIM configuré : horaires théoriques."

        cached = self.cache.get(sid)
        age = time.time() - cached[0] if cached else None
        if cached and age < CACHE_SECONDS:
            return cached[2], cached[1], None

        refs = self.net.stations[sid]["monitoring_refs"]
        if not self.use_quota(len(refs)):
            if cached and age < OLD_CACHE_SECONDS:
                return cached[2], cached[1], "Quota PRIM atteint : dernières données connues."
            return [], None, "Quota PRIM du jour atteint : horaires théoriques."

        visits = []
        try:
            for ref in refs:
                visits += parse_siri(self.fetch(ref, self.api_key), self.net)
        except (urllib.error.URLError, OSError, ValueError, KeyError):
            if cached and age < OLD_CACHE_SECONDS:
                return cached[2], cached[1], "PRIM injoignable : dernières données connues."
            return [], None, "PRIM injoignable : horaires théoriques."

        fetched_at = self.clock()
        self.cache[sid] = (time.time(), fetched_at, visits)
        return visits, fetched_at, None

    def theoretical(self, sid, now, limit=3):
        tt = self.net.timetable
        service_day, _ = tt.resolve_date(now.date())
        day = tt.day(service_day)
        t = now.hour * 3600 + now.minute * 60 + now.second
        found = []
        for quay in self.net.stations[sid]["platforms"]:
            for edge in day.out_edges.get(quay, []):
                i = lower_bound(edge.deps, t)
                for k in range(i, min(i + limit * 3, len(edge.deps))):
                    info = tt.trip_info(edge.trips[k])
                    when = datetime.fromisoformat(iso_at(now.date(), edge.deps[k]))
                    found.append((info["route"], info["headsign"], when))
        return group_departures(self.net, found, now, limit, realtime=False)


def group_departures(net, departures, now, limit, realtime):
    groups = {}
    for route, direction, t in departures:
        groups.setdefault((route, direction), set()).add(t)

    line_order = list(net.lines)
    result = []
    for (route, direction), times in groups.items():
        nexts = []
        for t in sorted(times)[:limit]:
            mins = int((t - now).total_seconds() // 60)
            nexts.append({"time": t.isoformat(timespec="seconds"), "realtime": realtime, "minutes": max(0, mins)})
        result.append({"line": net.line_ref(route), "direction": direction, "next": nexts})
    result.sort(key=lambda g: (line_order.index(g["line"]["id"]), g["direction"]))
    return result
