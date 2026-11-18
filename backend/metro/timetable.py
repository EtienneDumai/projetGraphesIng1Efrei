"""Horaires théoriques du métro (V3) : calendrier des services et départs par arête pour un jour.

Convention de temps : tout est en secondes depuis minuit du jour de service demandé.
Un trip du jour précédent noté 25:06:00 dans le GTFS passe donc à 25:06 - 24:00 = 01:06 (3960 s).
"""

from __future__ import annotations

import gzip
import json
from datetime import date, timedelta
from pathlib import Path

DAY = 86_400


# --- recherche dichotomique codée à la main -------------------------------------------------

def lower_bound(values: list[int], x: int) -> int:
    """Premier indice i tel que values[i] >= x (len(values) si aucun)."""
    lo, hi = 0, len(values)
    while lo < hi:
        mid = (lo + hi) // 2
        if values[mid] < x:
            lo = mid + 1
        else:
            hi = mid
    return lo


def upper_bound(values: list[int], x: int) -> int:
    """Premier indice i tel que values[i] > x (len(values) si aucun)."""
    lo, hi = 0, len(values)
    while lo < hi:
        mid = (lo + hi) // 2
        if values[mid] <= x:
            lo = mid + 1
        else:
            hi = mid
    return lo


def encode_trip(trip_idx: int, day_offset: int) -> int:
    return trip_idx * 4 + (day_offset + 1)


def decode_trip(ref: int) -> tuple[int, int]:
    trip_idx, off = divmod(ref, 4)
    return trip_idx, off - 1


class EdgeSchedule:
    """Liste D(u, v) des passages d'un quai u au quai suivant v pour un jour donné.

    Deux index pour répondre en O(log n) :
      * trié par départ + minimum suffixe des arrivées  -> « je suis en u à t, quand puis-je être en v ? »
      * trié par arrivée + maximum préfixe des départs  -> « je dois être en v avant T, quand partir de u ? »
    Les deux restent exacts même si deux trains se doublaient (pas d'hypothèse FIFO).
    """

    __slots__ = ("u", "v", "deps", "arrs", "trips", "best_arr", "best_idx",
                 "arr_sorted", "arr_order", "best_dep", "best_dep_idx")

    def __init__(self, u: str, v: str, entries: list[tuple[int, int, int]]):
        self.u, self.v = u, v
        entries.sort()
        self.deps = [e[0] for e in entries]
        self.arrs = [e[1] for e in entries]
        self.trips = [e[2] for e in entries]
        n = len(entries)
        self.best_arr = [0] * n
        self.best_idx = [0] * n
        best, idx = None, -1
        for i in range(n - 1, -1, -1):
            if best is None or self.arrs[i] < best:
                best, idx = self.arrs[i], i
            self.best_arr[i], self.best_idx[i] = best, idx
        order = sorted(range(n), key=lambda i: (self.arrs[i], -self.deps[i]))
        self.arr_order = order
        self.arr_sorted = [self.arrs[i] for i in order]
        self.best_dep = [0] * n
        self.best_dep_idx = [0] * n
        best, idx = None, -1
        for k, i in enumerate(order):
            if best is None or self.deps[i] > best:
                best, idx = self.deps[i], i
            self.best_dep[k], self.best_dep_idx[k] = best, idx

    def next_departure(self, t: int) -> int | None:
        """Indice du passage qui fait arriver le plus tôt en v en partant de u à t ou après."""
        i = lower_bound(self.deps, t)
        return self.best_idx[i] if i < len(self.deps) else None

    def last_departure(self, deadline: int) -> int | None:
        """Indice du passage qui part le plus tard de u en arrivant en v au plus tard à deadline."""
        k = upper_bound(self.arr_sorted, deadline) - 1
        return self.best_dep_idx[k] if k >= 0 else None


class DaySchedule:
    """Graphe horaire d'un jour : quais reliés par des EdgeSchedule (trajets) ; les correspondances
    à pied sont portées par le réseau (MetroNetwork.transfers_out / transfers_in)."""

    def __init__(self, tt: "Timetable", day: date):
        self.day = day
        entries: dict[tuple[str, str], list[tuple[int, int, int]]] = {}
        for offset, d in ((-1, day - timedelta(days=1)), (0, day)):
            active = tt.active_services(d)
            for trip_idx, (p_idx, prof_idx, s_idx, t0) in enumerate(tt.trips):
                if s_idx not in active:
                    continue
                stops = tt.patterns[p_idx]["stops"]
                prof = tt.profiles[prof_idx]
                base = t0 + offset * DAY
                ref = encode_trip(trip_idx, offset)
                for i in range(len(stops) - 1):
                    dep = base + prof[2 * i + 1]
                    if dep < 0:                       # trip de la veille déjà passé à minuit
                        continue
                    arr = base + prof[2 * i + 2]
                    entries.setdefault((stops[i], stops[i + 1]), []).append((dep, arr, ref))
        self.out_edges: dict[str, list[EdgeSchedule]] = {}
        self.in_edges: dict[str, list[EdgeSchedule]] = {}
        for (u, v), ent in entries.items():
            es = EdgeSchedule(u, v, ent)
            self.out_edges.setdefault(u, []).append(es)
            self.in_edges.setdefault(v, []).append(es)
        self.n_departures = sum(len(e) for e in entries.values())

    def first_departure_from(self, quays: list[str], after: int = 0) -> int | None:
        best = None
        for q in quays:
            for es in self.out_edges.get(q, []):
                i = lower_bound(es.deps, after)
                if i < len(es.deps) and (best is None or es.deps[i] < best):
                    best = es.deps[i]
        return best


class Timetable:
    def __init__(self, path: Path):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            raw = json.load(fh)
        self.services: list[str] = raw["services"]
        self.patterns: list[dict] = raw["patterns"]
        self.profiles: list[list[int]] = raw["profiles"]
        self.trips: list[list[int]] = raw["trips"]
        self._calendar = []
        for sid in self.services:
            c = raw["calendar"][sid]
            self._calendar.append({
                "days": c["days"],
                "start": _parse_date(c["start"]) if c["start"] else None,
                "end": _parse_date(c["end"]) if c["end"] else None,
                "added": {_parse_date(d) for d in c["added"]},
                "removed": {_parse_date(d) for d in c["removed"]},
            })
        dates = [d for c in self._calendar for d in (c["start"], c["end"], *c["added"]) if d]
        self.feed_start: date = min(dates)
        self.feed_end: date = max(dates)
        self._cache: dict[date, DaySchedule] = {}

    def active_services(self, d: date) -> set[int]:
        active = set()
        for i, c in enumerate(self._calendar):
            if d in c["removed"]:
                continue
            if d in c["added"] or (c["start"] and c["start"] <= d <= c["end"] and c["days"][d.weekday()]):
                active.add(i)
        return active

    def resolve_date(self, d: date) -> tuple[date, str | None]:
        """Jour de service à utiliser pour la date demandée.

        Le GTFS ne couvre que [feed_start, feed_end]. Hors de cette période, on prend le même jour de
        la semaine dans la période couverte et on le signale (warning) au lieu de renvoyer « aucun trajet ».
        """
        if self.feed_start <= d <= self.feed_end:
            return d, None
        for k in range(1, 8):  # à partir de feed_start + 1 pour que la veille (trips après minuit) existe
            cand = self.feed_start + timedelta(days=k)
            if cand.weekday() == d.weekday() and cand <= self.feed_end:
                return cand, (f"La date demandée ({d.isoformat()}) est hors de la période couverte par le GTFS "
                              f"({self.feed_start.isoformat()} – {self.feed_end.isoformat()}) : horaires du "
                              f"{cand.isoformat()} (même jour de la semaine) utilisés.")
        return d, "Date hors de la période couverte par le GTFS."

    def day(self, d: date) -> DaySchedule:
        if d not in self._cache:
            if len(self._cache) >= 4:
                self._cache.pop(next(iter(self._cache)))
            self._cache[d] = DaySchedule(self, d)
        return self._cache[d]

    def trip_info(self, ref: int) -> dict:
        trip_idx, offset = decode_trip(ref)
        p_idx = self.trips[trip_idx][0]
        pat = self.patterns[p_idx]
        return {"trip": trip_idx, "offset": offset, "route": pat["route"], "headsign": pat["headsign"],
                "direction": pat["direction"]}


def _parse_date(s: str) -> date:
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))
