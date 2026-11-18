"""Prochains passages en temps réel (API PRIM « stop-monitoring », format SIRI Lite).

Règles (cf. cahier des charges) :
  * le jeton PRIM reste côté serveur (variable d'environnement PRIM_API_KEY), jamais envoyé au front ;
  * les réponses sont mises en cache par station (CACHE_TTL secondes) pour ménager le quota ;
  * un compteur journalier coupe les appels avant le quota (PRIM_DAILY_QUOTA, 450 par défaut) ;
  * en cas d'absence de jeton, de quota atteint ou de panne, repli sur l'horaire théorique du GTFS,
    signalé par "source": "theoretical".
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Callable

from metro.itinerary import PARIS, iso_at
from metro.network import MetroNetwork
from metro.timetable import lower_bound

PRIM_URL = "https://prim.iledefrance-mobilites.fr/marketplace/stop-monitoring"
CACHE_TTL = 60            # secondes
STALE_MAX = 10 * 60       # on ressert un cache périmé jusqu'à 10 min si PRIM est en panne
HTTP_TIMEOUT = 5

Fetcher = Callable[[str, str], dict]   # (monitoring_ref, api_key) -> JSON SIRI


def http_fetch(monitoring_ref: str, api_key: str) -> dict:
    url = f"{PRIM_URL}?{urllib.parse.urlencode({'MonitoringRef': monitoring_ref})}"
    req = urllib.request.Request(url, headers={"apikey": api_key, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _value(x) -> str:
    """SIRI Lite enveloppe souvent les textes : {"value": "..."} ou [{"value": "..."}]."""
    if isinstance(x, list):
        x = x[0] if x else None
    if isinstance(x, dict):
        return str(x.get("value", ""))
    return "" if x is None else str(x)


def parse_siri(payload: dict, net: MetroNetwork) -> list[dict]:
    """Extrait (route_id, direction, heure) des passages de MÉTRO d'une réponse stop-monitoring."""
    out = []
    deliveries = payload.get("Siri", {}).get("ServiceDelivery", {}).get("StopMonitoringDelivery", [])
    for delivery in deliveries:
        for visit in delivery.get("MonitoredStopVisit", []):
            mvj = visit.get("MonitoredVehicleJourney", {})
            line_ref = _value(mvj.get("LineRef"))            # ex. "STIF:Line::C01381:"
            code = line_ref.strip(":").split(":")[-1]
            route_id = f"IDFM:{code}"
            if route_id not in net.lines:
                continue                                       # bus, RER... on ne garde que le métro
            call = mvj.get("MonitoredCall", {})
            when = (call.get("ExpectedDepartureTime") or call.get("ExpectedArrivalTime")
                    or call.get("AimedDepartureTime") or call.get("AimedArrivalTime"))
            if not when:
                continue
            direction = (_value(call.get("DestinationDisplay")) or _value(mvj.get("DestinationName"))
                         or _value(mvj.get("DirectionName")))
            out.append({"route": route_id, "direction": direction,
                        "time": datetime.fromisoformat(when.replace("Z", "+00:00")).astimezone(PARIS)})
    return out


class RealtimeService:
    def __init__(self, net: MetroNetwork, api_key: str | None = None, fetch: Fetcher = http_fetch,
                 daily_quota: int | None = None, clock: Callable[[], datetime] | None = None):
        self.net = net
        self.api_key = api_key if api_key is not None else os.environ.get("PRIM_API_KEY", "")
        self.fetch = fetch
        self.daily_quota = daily_quota if daily_quota is not None else int(os.environ.get("PRIM_DAILY_QUOTA", 450))
        self.clock = clock or (lambda: datetime.now(PARIS))
        self._cache: dict[str, tuple[float, datetime, list[dict]]] = {}
        self._calls_day: date | None = None
        self._calls = 0
        self._lock = threading.Lock()

    # --- quota ---------------------------------------------------------------------------

    def _take_quota(self, n: int) -> bool:
        with self._lock:
            today = self.clock().date()
            if self._calls_day != today:
                self._calls_day, self._calls = today, 0
            if self._calls + n > self.daily_quota:
                return False
            self._calls += n
            return True

    @property
    def calls_today(self) -> int:
        return self._calls

    # --- API publique --------------------------------------------------------------------

    def next_departures(self, station: str, limit: int = 3) -> dict:
        sid = self.net.resolve_station(station)
        now = self.clock()
        visits, fetched_at, message = self._realtime(sid)
        if visits:
            groups = _group(self.net, [(v["route"], v["direction"], v["time"]) for v in visits if v["time"] >= now - timedelta(seconds=30)],
                            now, limit, realtime=True)
            if groups:
                return {"station": self.net.station_ref(sid), "source": "realtime",
                        "fetched_at": fetched_at.isoformat(timespec="seconds"), "message": message,
                        "departures": groups}
            message = message or "Aucun passage temps réel annoncé pour le métro."
        return {"station": self.net.station_ref(sid), "source": "theoretical",
                "fetched_at": now.isoformat(timespec="seconds"),
                "message": message or "Horaires théoriques (GTFS).",
                "departures": self.theoretical(sid, now, limit)}

    def _realtime(self, sid: str) -> tuple[list[dict], datetime | None, str | None]:
        if not self.api_key:
            return [], None, "Temps réel indisponible (pas de jeton PRIM configuré) : horaires théoriques."
        cached = self._cache.get(sid)
        age = time.monotonic() - cached[0] if cached else None
        if cached and age < CACHE_TTL:
            return cached[2], cached[1], None
        refs = self.net.stations[sid]["monitoring_refs"]
        if not self._take_quota(len(refs)):
            if cached and age < STALE_MAX:
                return cached[2], cached[1], "Quota PRIM atteint : dernières données connues."
            return [], None, "Quota PRIM du jour atteint : horaires théoriques."
        visits: list[dict] = []
        try:
            for ref in refs:
                visits.extend(parse_siri(self.fetch(ref, self.api_key), self.net))
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError):
            if cached and age < STALE_MAX:
                return cached[2], cached[1], "PRIM injoignable : dernières données connues."
            return [], None, "PRIM injoignable : horaires théoriques."
        fetched = self.clock()
        self._cache[sid] = (time.monotonic(), fetched, visits)
        return visits, fetched, None

    def theoretical(self, sid: str, now: datetime, limit: int = 3) -> list[dict]:
        """Prochains départs théoriques depuis les quais de la station (horaires GTFS)."""
        tt = self.net.timetable
        service_day, _ = tt.resolve_date(now.date())
        day = tt.day(service_day)
        t_now = now.hour * 3600 + now.minute * 60 + now.second
        found = []
        for q in self.net.stations[sid]["platforms"]:
            for es in day.out_edges.get(q, ()):
                i = lower_bound(es.deps, t_now)
                for k in range(i, min(i + limit * 3, len(es.deps))):
                    info = tt.trip_info(es.trips[k])
                    t = datetime.fromisoformat(iso_at(now.date(), es.deps[k]))
                    found.append((info["route"], info["headsign"], t))
        return _group(self.net, found, now, limit, realtime=False)


def _group(net: MetroNetwork, items: list[tuple[str, str, datetime]], now: datetime, limit: int,
           realtime: bool) -> list[dict]:
    by: dict[tuple[str, str], set[datetime]] = defaultdict(set)
    for route, direction, t in items:
        by[(route, direction)].add(t)
    out = []
    for (route, direction), times in by.items():
        nxt = sorted(times)[:limit]
        out.append({"line": net.line_ref(route), "direction": direction,
                    "next": [{"time": t.isoformat(timespec="seconds"), "realtime": realtime,
                              "minutes": max(0, int((t - now).total_seconds() // 60))} for t in nxt]})
    order = {r: i for i, r in enumerate(net.lines)}
    out.sort(key=lambda g: (order[g["line"]["id"]], g["direction"]))
    return out
