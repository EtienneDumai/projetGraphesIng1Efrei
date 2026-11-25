# Horaires du metro pour la V3.
# Toutes les heures sont en secondes depuis minuit du jour demande. Un train de la veille
# note 25:06:00 dans le GTFS devient 25:06 - 24:00 = 01:06 = 3960 s.
import gzip
import json
from datetime import date, timedelta

UN_JOUR = 86400


def lower_bound(values, x):
    # dichotomie : premier i tel que values[i] >= x (meme chose que bisect_left)
    lo, hi = 0, len(values)
    while lo < hi:
        mid = (lo + hi) // 2
        if values[mid] < x:
            lo = mid + 1
        else:
            hi = mid
    return lo


def upper_bound(values, x):
    # pareil mais avec > (bisect_right)
    lo, hi = 0, len(values)
    while lo < hi:
        mid = (lo + hi) // 2
        if values[mid] <= x:
            lo = mid + 1
        else:
            hi = mid
    return lo


def parse_date(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


class EdgeSchedule:
    # tous les passages d'un quai u vers le quai suivant v sur une journee

    def __init__(self, u, v, passages, mode="metro"):
        self.u = u
        self.v = v
        self.mode = mode  # pour filtrer les modes de transport (metro, rer, tram...)
        passages.sort()
        self.deps = [p[0] for p in passages]
        self.arrs = [p[1] for p in passages]
        self.trips = [p[2] for p in passages]
        n = len(passages)

        # best_idx[i] = le passage qui arrive le plus tot parmi ceux qui partent apres deps[i].
        # En theorie c'est toujours i puisque deux metros ne se doublent pas, mais je prefere
        # ne pas compter dessus
        self.best_idx = [0] * n
        best = None
        for i in range(n - 1, -1, -1):
            if best is None or self.arrs[i] < self.arrs[best]:
                best = i
            self.best_idx[i] = best

        # pour "arriver avant" : les passages tries par heure d'arrivee
        order = sorted(range(n), key=lambda i: (self.arrs[i], -self.deps[i]))
        self.arr_sorted = [self.arrs[i] for i in order]
        # latest_idx[k] = le passage qui part le plus tard parmi les k+1 premieres arrivees
        self.latest_idx = [0] * n
        best = None
        for k, i in enumerate(order):
            if best is None or self.deps[i] > self.deps[best]:
                best = i
            self.latest_idx[k] = best

    def next_departure(self, t):
        """Je suis en u a l'heure t : quel passage me fait arriver le plus tot en v ?"""
        i = lower_bound(self.deps, t)
        if i == len(self.deps):
            return None
        return self.best_idx[i]

    def last_departure(self, deadline):
        """Je dois etre en v avant deadline : quel passage part le plus tard de u ?"""
        k = upper_bound(self.arr_sorted, deadline) - 1
        if k < 0:
            return None
        return self.latest_idx[k]


class DaySchedule:
    # le graphe horaire d'une journee

    def __init__(self, timetable, day):
        self.day = day
        passages = {}
        # trips du jour + trips de la veille qui roulent encore apres minuit
        # (sinon une recherche a 0h20 ne verrait pas le metro de 0h30, qui est note 24:30 la veille)
        for offset, d in [(-1, day - timedelta(days=1)), (0, day)]:
            active = timetable.active_services(d)
            for trip_idx, (pattern_idx, profile_idx, service_idx, start) in enumerate(timetable.trips):
                if service_idx not in active:
                    continue
                stops = timetable.patterns[pattern_idx]["stops"]
                mode = timetable.route_mode.get(timetable.patterns[pattern_idx]["route"], "metro")
                profile = timetable.profiles[profile_idx]
                base = start + offset * UN_JOUR
                for i in range(len(stops) - 1):
                    dep = base + profile[2 * i + 1]
                    if dep < 0:
                        continue  # trip de la veille deja passe avant minuit
                    arr = base + profile[2 * i + 2]
                    # une arete par mode : le RER et le Transilien peuvent partager des voies
                    key = (stops[i], stops[i + 1], mode)
                    if key not in passages:
                        passages[key] = []
                    passages[key].append((dep, arr, (trip_idx, offset)))

        self.out_edges = {}
        self.in_edges = {}
        for (u, v, mode), p in passages.items():
            edge = EdgeSchedule(u, v, p, mode)
            self.out_edges.setdefault(u, []).append(edge)
            self.in_edges.setdefault(v, []).append(edge)

    def first_departure_from(self, quays, after=0):
        best = None
        for q in quays:
            for edge in self.out_edges.get(q, []):
                i = lower_bound(edge.deps, after)
                if i < len(edge.deps) and (best is None or edge.deps[i] < best):
                    best = edge.deps[i]
        return best


class Timetable:
    def __init__(self, path):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            data = json.load(f)
        self.services = data["services"]
        self.patterns = data["patterns"]
        self.profiles = data["profiles"]
        self.trips = data["trips"]

        self.calendar = []
        for sid in self.services:
            c = data["calendar"][sid]
            self.calendar.append({
                "days": c["days"],
                "start": parse_date(c["start"]) if c["start"] else None,
                "end": parse_date(c["end"]) if c["end"] else None,
                "added": set(parse_date(d) for d in c["added"]),
                "removed": set(parse_date(d) for d in c["removed"]),
            })

        dates = []
        for c in self.calendar:
            dates += [d for d in [c["start"], c["end"]] + list(c["added"]) if d]
        self.feed_start = min(dates)
        self.feed_end = max(dates)
        self.cache = {}
        # route_id -> mode, rempli par MetroNetwork (sinon tout est considere comme du metro)
        self.route_mode = {}

    def active_services(self, d):
        active = set()
        for i, c in enumerate(self.calendar):
            if d in c["removed"]:
                continue
            if d in c["added"]:
                active.add(i)
            elif c["start"] and c["start"] <= d <= c["end"] and c["days"][d.weekday()]:
                active.add(i)
        return active

    def resolve_date(self, d):
        # Le GTFS ne couvre qu'un mois. Si on demande une date en dehors (ex: le GTFS 2024
        # du prof interroge en 2026), on prend le meme jour de la semaine dans la periode
        # couverte plutot que de repondre "aucun trajet", et on le dit dans les warnings
        if self.feed_start <= d <= self.feed_end:
            return d, None
        # on commence a feed_start + 1 pour avoir aussi la veille (trips apres minuit)
        for k in range(1, 8):
            other = self.feed_start + timedelta(days=k)
            if other.weekday() == d.weekday() and other <= self.feed_end:
                warning = ("La date demandée (%s) est hors de la période du GTFS (%s au %s) : "
                           "on utilise les horaires du %s (même jour de la semaine)."
                           % (d, self.feed_start, self.feed_end, other))
                return other, warning
        return d, "Date hors de la période du GTFS."

    def day(self, d):
        # construire une journee prend 0.1 s, on garde les 4 dernieres en cache
        if d not in self.cache:
            if len(self.cache) >= 4:
                del self.cache[next(iter(self.cache))]
            self.cache[d] = DaySchedule(self, d)
        return self.cache[d]

    def trip_info(self, ref):
        trip_idx, offset = ref
        pattern = self.patterns[self.trips[trip_idx][0]]
        return {"route": pattern["route"], "headsign": pattern["headsign"], "direction": pattern["direction"]}
