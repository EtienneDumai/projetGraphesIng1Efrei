# Pretraitement du GTFS : on garde les modes demandes (le metro par defaut) et on ecrit des json.
# A lancer depuis backend/ :
#   python -m pipeline.build_metro --gtfs data/raw/gtfs                                  # metro seul -> data/
#   python -m pipeline.build_metro --gtfs data/raw/gtfs --modes rail --out data/idf      # + RER, Transilien, tram...
# (quasiment tout le temps passe a lire stop_times.txt)
import argparse
import gzip
import json
import os
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone

from metro.geo import distance
from pipeline.gtfs import read_csv, time_to_seconds

TEMPS_ARRET = 10       # le sujet conseille de compter 10 s par arret
VITESSE_MARCHE = 1.0   # m/s, pour estimer une correspondance qui manque dans transfers.txt
NOMS_LIGNES = {"3B": "3bis", "7B": "7bis"}
JOURS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

# modes dans l'ordre d'affichage. "navette" = CDG VAL, Orlyval, funiculaire, cable C1
MODES = ["metro", "rer", "train", "tram", "navette", "ter", "bus"]
GROUPES = {
    "rail": ["metro", "rer", "train", "tram", "navette"],
    "all": MODES,
}


def parse_modes(text):
    # "metro,rer" ou "rail" ou "all"
    modes = set()
    for m in text.split(","):
        m = m.strip().lower()
        if m in GROUPES:
            modes.update(GROUPES[m])
        elif m in MODES:
            modes.add(m)
        elif m:
            raise SystemExit("mode inconnu : %s (possibles : %s, ou %s)" % (m, ", ".join(MODES), ", ".join(GROUPES)))
    return [m for m in MODES if m in modes]


def route_mode(r):
    # route_type GTFS : 0 tram, 1 metro, 2 train, 3 bus, 6 cable, 7 funiculaire
    t = r["route_type"].strip()
    name = r["route_short_name"].strip()
    if t == "1":
        return "metro"
    if t == "2":
        if name in ("A", "B", "C", "D", "E"):
            return "rer"
        return "ter" if name == "TER" else "train"
    if t == "0":
        return "tram" if name.startswith("T") else "navette"
    if t == "3":
        return "bus"
    return "navette"


def line_order(name, mode="metro"):
    # pour trier 1, 2, 3, 3bis, 4 ... 14 et pas 1, 10, 11 ..., le metro avant le RER etc.
    num = "".join(c for c in name if c.isdigit())
    return (MODES.index(mode) if mode in MODES else len(MODES), int(num) if num else 999, name)


def load_lines(gtfs, modes=("metro",)):
    lines = {}
    for r in read_csv(gtfs, "routes.txt"):
        mode = route_mode(r)
        if mode not in modes:
            continue
        name = r["route_short_name"] or r["route_long_name"]
        lines[r["route_id"]] = {
            "id": r["route_id"],
            "name": NOMS_LIGNES.get(name, name) if mode == "metro" else name,
            "mode": mode,
            "color": "#" + (r["route_color"] or "888888").upper(),
            "text_color": "#" + (r["route_text_color"] or "FFFFFF").upper(),
        }
    return lines


def load_trips(gtfs, lines):
    trips = {}
    for r in read_csv(gtfs, "trips.txt"):
        if r["route_id"] in lines:
            trips[r["trip_id"]] = {
                "route": r["route_id"],
                "service": r["service_id"],
                "direction": r.get("direction_id", ""),
                "headsign": r.get("trip_headsign", "").strip(),
            }
    return trips


def load_stop_times(gtfs, trips):
    # on lit tout le fichier mais on garde seulement les trips des lignes choisies
    stop_times = defaultdict(list)
    n = 0
    for r in read_csv(gtfs, "stop_times.txt"):
        n += 1
        if n % 2000000 == 0:
            print("  stop_times :", n, "lignes lues")
        if r["trip_id"] in trips:
            stop_times[r["trip_id"]].append((
                int(r["stop_sequence"]),
                r["stop_id"],
                time_to_seconds(r["arrival_time"]),
                time_to_seconds(r["departure_time"]),
            ))
    for tid in stop_times:
        stop_times[tid].sort()
    print("stop_times :", n, "lignes lues,", sum(len(s) for s in stop_times.values()), "gardees")
    return stop_times


def build_stations(gtfs, stop_times, trips):
    # dans le GTFS chaque quai a son stop_id, la station c'est le parent_station
    all_stops = {r["stop_id"]: r for r in read_csv(gtfs, "stops.txt")}

    quay_lines = defaultdict(set)
    for tid, stops in stop_times.items():
        for _, quay, _, _ in stops:
            quay_lines[quay].add(trips[tid]["route"])

    station_of = {}
    platforms = {}
    stations = {}
    for quay in sorted(quay_lines):
        q = all_stops[quay]
        parent = q.get("parent_station", "").strip()
        sid = parent if parent in all_stops else quay
        station_of[quay] = sid
        platforms[quay] = {
            "station": sid,
            "lines": sorted(quay_lines[quay]),
            "name": q["stop_name"],
            "lat": round(float(q["stop_lat"]), 6),
            "lon": round(float(q["stop_lon"]), 6),
            "wheelchair": int(q.get("wheelchair_boarding") or 0),
        }
        if sid not in stations:
            s = all_stops[sid]
            stations[sid] = {
                "id": sid,
                "name": s["stop_name"],
                "lat": round(float(s["stop_lat"]), 6),
                "lon": round(float(s["stop_lon"]), 6),
                "lines": set(),
                "platforms": [],
                "wheelchair": int(s.get("wheelchair_boarding") or 0),
                "monitoring_refs": set(),
            }
        stations[sid]["lines"].update(quay_lines[quay])
        stations[sid]["platforms"].append(quay)

    # wheelchair_boarding dans le GTFS : 1 = accessible, 2 = non accessible, 0 = pas renseigne
    # si la station ne dit rien on regarde ses quais
    for st in stations.values():
        if st["wheelchair"] == 0:
            values = set(platforms[q]["wheelchair"] for q in st["platforms"])
            if values == {1}:
                st["wheelchair"] = 1
            elif 2 in values:
                st["wheelchair"] = 2

    # identifiants pour l'API temps reel PRIM (zone d'arret si dispo, sinon un par quai)
    for r in read_csv(gtfs, "object_codes_extension.txt", required=False):
        if (r["object_type"] == "stop_point" and r["object_system"] == "netex_monomodal_stopplace"
                and r["object_id"] in platforms):
            code = r["object_code"].split(":")[-1]
            stations[station_of[r["object_id"]]]["monitoring_refs"].add("STIF:StopArea:SP:" + code + ":")
    for st in stations.values():
        if not st["monitoring_refs"]:
            for q in st["platforms"]:
                st["monitoring_refs"].add("STIF:StopPoint:Q:" + q.split(":")[-1] + ":")

    return stations, platforms, station_of


def main_headsigns(counter):
    # on enleve les terminus rares, sinon la 7 affichait "direction La Courneuve / Place d'Italie"
    # (5 trains sur 1000 qui s'arretent a Place d'Italie). On garde un terminus s'il a au moins 10 %
    # des trains du terminus principal : les vraies branches (Villejuif / Ivry, Asnieres / Saint-Denis)
    # sont bien au-dessus
    ranked = counter.most_common()
    return [h for h, c in ranked if c >= 0.1 * ranked[0][1]]


def build_timetable_and_edges(stop_times, trips, stations, station_of):
    # Stocker les 830 000 horaires du metro tels quels ferait un gros fichier.
    # Or la plupart des trains d'une ligne font exactement le meme trajet avec les memes
    # temps, seule l'heure de depart change. Donc on stocke :
    #   motif  = la liste des arrets
    #   profil = les temps par rapport au depart
    #   trip   = (motif, profil, service, heure de depart)
    # et ca tient en 160 Ko une fois compresse
    patterns, pattern_ids = [], {}
    profiles, profile_ids = [], {}
    services, service_ids = [], {}
    compact_trips = []
    durations = defaultdict(list)
    headsigns = defaultdict(Counter)

    for tid, stops in stop_times.items():
        trip = trips[tid]
        headsign = trip["headsign"]
        # pour le RER et le Transilien, trip_headsign est un code de mission ("JUJU", "ECCO") :
        # on affiche plutot le terminus
        if not headsign or (headsign.isalpha() and headsign.isupper() and len(headsign) <= 6):
            headsign = stations[station_of[stops[-1][1]]]["name"]

        key = (trip["route"], trip["direction"], headsign, tuple(s[1] for s in stops))
        if key not in pattern_ids:
            pattern_ids[key] = len(patterns)
            patterns.append({"route": trip["route"], "direction": trip["direction"],
                             "headsign": headsign, "stops": [s[1] for s in stops]})

        start = stops[0][3]
        offsets = []
        for _, _, arr, dep in stops:
            offsets.append(arr - start)
            offsets.append(dep - start)
        offsets = tuple(offsets)
        if offsets not in profile_ids:
            profile_ids[offsets] = len(profiles)
            profiles.append(list(offsets))

        if trip["service"] not in service_ids:
            service_ids[trip["service"]] = len(services)
            services.append(trip["service"])

        compact_trips.append([pattern_ids[key], profile_ids[offsets], service_ids[trip["service"]], start])

        for a, b in zip(stops, stops[1:]):
            u = station_of[a[1]]
            v = station_of[b[1]]
            if u != v:
                durations[(u, v, trip["route"])].append(b[2] - a[3])
                headsigns[(u, v, trip["route"])][headsign] += 1

    edges = []
    for (u, v, route) in sorted(durations):
        d = durations[(u, v, route)]
        edges.append({
            "from": u,
            "to": v,
            "line": route,
            "duration": int(round(statistics.median(d))) + TEMPS_ARRET,
            "trips": len(d),
            "headsigns": main_headsigns(headsigns[(u, v, route)]),
        })

    timetable = {"services": services, "patterns": patterns, "profiles": profiles, "trips": compact_trips}
    return timetable, edges


def build_transfers(gtfs, stations, platforms):
    transfers = {}
    for r in read_csv(gtfs, "transfers.txt", required=False):
        a, b = r["from_stop_id"], r["to_stop_id"]
        if a == b or a not in platforms or b not in platforms:
            continue
        if r["transfer_type"].strip() == "3" or not r["min_transfer_time"].strip():
            continue  # type 3 = correspondance impossible
        t = int(r["min_transfer_time"])
        if (a, b) not in transfers or t < transfers[(a, b)]["duration"]:
            transfers[(a, b)] = {"from": a, "to": b, "duration": t, "source": "gtfs"}
    nb_gtfs = len(transfers)

    # si deux quais d'une meme station n'ont pas de correspondance on l'estime a la marche.
    # Avec le GTFS IDFM ca n'arrive jamais pour le metro mais je prefere avoir un filet
    for st in stations.values():
        for a in st["platforms"]:
            for b in st["platforms"]:
                if a != b and (a, b) not in transfers:
                    pa, pb = platforms[a], platforms[b]
                    d = distance(pa["lon"], pa["lat"], pb["lon"], pb["lat"])
                    transfers[(a, b)] = {"from": a, "to": b, "duration": int(60 + d / VITESSE_MARCHE),
                                         "source": "estimated"}
    print(len(transfers), "correspondances dont", nb_gtfs, "venant de transfers.txt")
    return sorted(transfers.values(), key=lambda t: (t["from"], t["to"]))


def build_walks(transfers, platforms):
    # correspondances a pied entre deux stations differentes (ex : Chatelet metro -> Chatelet-Les Halles RER),
    # au niveau station pour le Dijkstra V2 qui ne connait pas les quais. On garde la plus courte.
    best = {}
    for t in transfers:
        u, v = platforms[t["from"]]["station"], platforms[t["to"]]["station"]
        if u != v and ((u, v) not in best or t["duration"] < best[(u, v)]):
            best[(u, v)] = t["duration"]
    return [{"from": u, "to": v, "duration": d} for (u, v), d in sorted(best.items())]


def build_calendar(gtfs, services):
    calendar = {}
    for sid in services:
        calendar[sid] = {"days": [0] * 7, "start": None, "end": None, "added": [], "removed": []}
    for r in read_csv(gtfs, "calendar.txt", required=False):
        if r["service_id"] in calendar:
            c = calendar[r["service_id"]]
            c["days"] = [int(r[j]) for j in JOURS]
            c["start"] = r["start_date"]
            c["end"] = r["end_date"]
    for r in read_csv(gtfs, "calendar_dates.txt", required=False):
        if r["service_id"] in calendar:
            if r["exception_type"].strip() == "1":
                calendar[r["service_id"]]["added"].append(r["date"])
            else:
                calendar[r["service_id"]]["removed"].append(r["date"])
    return calendar


def save_json(folder, name, data):
    with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))


def build(gtfs, out, modes=("metro",)):
    os.makedirs(out, exist_ok=True)

    lines = load_lines(gtfs, modes)
    if not lines:
        raise SystemExit("aucune ligne pour les modes %s dans routes.txt" % ", ".join(modes))
    print(len(lines), "lignes :", dict(Counter(l["mode"] for l in lines.values())))

    trips = load_trips(gtfs, lines)
    print(len(trips), "trips")
    stop_times = load_stop_times(gtfs, trips)

    stations, platforms, station_of = build_stations(gtfs, stop_times, trips)
    print(len(platforms), "quais dans", len(stations), "stations")

    timetable, edges = build_timetable_and_edges(stop_times, trips, stations, station_of)
    print(len(edges), "aretes,", len(timetable["trips"]), "trips")

    transfers = build_transfers(gtfs, stations, platforms)
    walks = build_walks(transfers, platforms)
    calendar = build_calendar(gtfs, timetable["services"])
    timetable = {"services": timetable["services"], "calendar": calendar, "patterns": timetable["patterns"],
                 "profiles": timetable["profiles"], "trips": timetable["trips"]}

    dates = []
    for c in calendar.values():
        dates += [d for d in [c["start"], c["end"]] + c["added"] if d]
    feed_start, feed_end = min(dates), max(dates)

    # export
    nb_stations = Counter(l for st in stations.values() for l in st["lines"])
    # une ligne sans aucun trip dans la periode du GTFS ne sert a rien
    lines_list = sorted((l for l in lines.values() if nb_stations[l["id"]]),
                        key=lambda l: line_order(l["name"], l["mode"]))
    for l in lines_list:
        l["stations"] = nb_stations[l["id"]]

    stations_list = []
    for st in sorted(stations.values(), key=lambda s: s["name"]):
        st["lines"] = sorted(st["lines"], key=lambda r: line_order(lines[r]["name"], lines[r]["mode"]))
        st["platforms"] = sorted(st["platforms"])
        st["monitoring_refs"] = sorted(st["monitoring_refs"])
        stations_list.append(st)

    meta = {
        "source": "GTFS IDFM " + feed_start + "-" + feed_end,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "feed_start": feed_start,
        "feed_end": feed_end,
        "dwell_seconds": TEMPS_ARRET,
        "modes": list(modes),
        "counts": {"lines": len(lines_list), "stations": len(stations), "platforms": len(platforms),
                   "edges": len(edges), "walks": len(walks), "transfers": len(transfers),
                   "trips": len(timetable["trips"])},
    }

    save_json(out, "meta.json", meta)
    save_json(out, "lines.json", lines_list)
    save_json(out, "stations.json", stations_list)
    save_json(out, "platforms.json", platforms)
    save_json(out, "graph.json", {"nodes": [s["id"] for s in stations_list], "edges": edges, "walks": walks})
    save_json(out, "transfers.json", transfers)
    with gzip.open(os.path.join(out, "timetable.json.gz"), "wt", encoding="utf-8", compresslevel=9) as f:
        json.dump(timetable, f, ensure_ascii=False, separators=(",", ":"))
    print("fichiers ecrits dans", out)
    return meta


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--gtfs", required=True, help="dossier avec les .txt du GTFS")
    parser.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "data"))
    parser.add_argument("--modes", default="metro",
                        help="modes a garder, separes par des virgules : " + ", ".join(MODES)
                        + " ; ou 'rail' (metro, RER, train, tram, navettes) ; ou 'all'")
    args = parser.parse_args()
    print(json.dumps(build(args.gtfs, args.out, parse_modes(args.modes)), indent=2))
