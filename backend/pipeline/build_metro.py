"""Prétraitement GTFS IDFM -> fichiers compacts du métro, chargés au démarrage de l'API.

Étapes (cf. cahier des charges, « Traitement GTFS ») :
  1. filtrer routes.txt sur le type métro (route_type = 1), puis trips et stop_times ;
  2. regrouper les quais (stop_id) sous leur station commerciale (parent_station) ;
  3. durée d'une arête = écart entre deux arrêts consécutifs d'un même trip + 10 s d'arrêt ;
  4. couvrir toutes les branches : on agrège TOUS les trips, donc chaque terminus (7, 13) est vu ;
  5. charger transfers.txt pour les temps de correspondance (V3) ;
  6. exporter des fichiers compacts dans data/.

Usage (depuis backend/) :
    python -m pipeline.build_metro --gtfs chemin/vers/gtfs --out data
"""

from __future__ import annotations

import argparse
import gzip
import json
import statistics
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from metro.geo import haversine_m
from pipeline.gtfs import iter_rows, parse_time

METRO_ROUTE_TYPE = "1"
DWELL_SECONDS = 10            # temps d'arrêt ajouté aux durées statiques (suggestion du sujet)
WALK_SPEED_MPS = 1.0          # vitesse de marche prudente dans les couloirs
WALK_FIXED_SECONDS = 60       # forfait escaliers / orientation pour une correspondance estimée

DISPLAY_NAMES = {"3B": "3bis", "7B": "7bis"}


def line_sort_key(name: str) -> tuple[int, str]:
    digits = "".join(c for c in name if c.isdigit())
    return (int(digits) if digits else 999, name)


def main_headsigns(counter: Counter) -> list[str]:
    """Terminus desservis par une arête, sans les services partiels marginaux (ex. 7 « Place d'Italie »)."""
    ranked = counter.most_common()
    return [h for h, c in ranked if c >= 0.1 * ranked[0][1]]


def log(msg: str) -> None:
    print(f"[build_metro] {msg}", file=sys.stderr, flush=True)


def build(gtfs_dir: Path, out_dir: Path) -> dict:
    t_start = time.time()
    gtfs_dir, out_dir = Path(gtfs_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Lignes de métro -------------------------------------------------------------
    lines: dict[str, dict] = {}
    for r in iter_rows(gtfs_dir, "routes.txt"):
        if r["route_type"].strip() != METRO_ROUTE_TYPE:
            continue
        short = r["route_short_name"].strip() or r["route_long_name"].strip()
        lines[r["route_id"]] = {
            "id": r["route_id"],
            "name": DISPLAY_NAMES.get(short, short),
            "color": "#" + (r.get("route_color") or "888888").upper(),
            "text_color": "#" + (r.get("route_text_color") or "FFFFFF").upper(),
        }
    if not lines:
        raise SystemExit("Aucune ligne de métro (route_type=1) dans routes.txt")
    log(f"{len(lines)} lignes de métro : {', '.join(sorted((l['name'] for l in lines.values()), key=line_sort_key))}")

    trips: dict[str, tuple[str, str, str, str]] = {}  # trip_id -> (route_id, service_id, direction_id, headsign)
    for r in iter_rows(gtfs_dir, "trips.txt"):
        if r["route_id"] in lines:
            trips[r["trip_id"]] = (r["route_id"], r["service_id"], r.get("direction_id", ""),
                                   r.get("trip_headsign", "").strip())
    log(f"{len(trips)} trips de métro")

    # stop_times : lecture en flux, on ne garde que les trips de métro.
    stop_times: dict[str, list[tuple[int, str, int, int]]] = defaultdict(list)
    n_rows = 0
    for r in iter_rows(gtfs_dir, "stop_times.txt"):
        n_rows += 1
        tid = r["trip_id"]
        if tid in trips:
            stop_times[tid].append((int(r["stop_sequence"]), r["stop_id"],
                                    parse_time(r["arrival_time"]), parse_time(r["departure_time"])))
        if n_rows % 2_000_000 == 0:
            log(f"  stop_times : {n_rows:,} lignes lues")
    log(f"stop_times : {n_rows:,} lignes lues, {sum(map(len, stop_times.values())):,} gardées (métro)")

    # 2. Quais et stations commerciales ---------------------------------------------------
    used_quays = {stop for sts in stop_times.values() for _, stop, _, _ in sts}
    all_stops: dict[str, dict] = {}
    for r in iter_rows(gtfs_dir, "stops.txt"):
        all_stops[r["stop_id"]] = r

    def station_of(quay: str) -> str:
        parent = all_stops[quay].get("parent_station", "").strip()
        return parent if parent and parent in all_stops else quay

    quay_lines: dict[str, set[str]] = defaultdict(set)
    for tid, sts in stop_times.items():
        for _, stop, _, _ in sts:
            quay_lines[stop].add(trips[tid][0])

    platforms: dict[str, dict] = {}
    stations: dict[str, dict] = {}
    for quay in sorted(used_quays):
        q = all_stops[quay]
        sid = station_of(quay)
        s = all_stops[sid]
        platforms[quay] = {
            "station": sid,
            "lines": sorted(quay_lines[quay]),
            "name": q["stop_name"],
            "lat": round(float(q["stop_lat"]), 6),
            "lon": round(float(q["stop_lon"]), 6),
            "wheelchair": int(q.get("wheelchair_boarding") or 0),
        }
        st = stations.setdefault(sid, {
            "id": sid,
            "name": s["stop_name"],
            "lat": round(float(s["stop_lat"]), 6),
            "lon": round(float(s["stop_lon"]), 6),
            "lines": set(),
            "platforms": [],
            "wheelchair": int(s.get("wheelchair_boarding") or 0),
            "monitoring_refs": set(),
        })
        st["lines"].update(quay_lines[quay])
        st["platforms"].append(quay)
    # wheelchair : 1 = accessible, 2 = non accessible, 0 = inconnu. Si la station ne dit rien,
    # on la considère accessible seulement si tous ses quais le sont.
    for st in stations.values():
        if st["wheelchair"] == 0:
            vals = {platforms[q]["wheelchair"] for q in st["platforms"]}
            st["wheelchair"] = 1 if vals == {1} else (2 if 2 in vals else 0)
    log(f"{len(platforms)} quais regroupés en {len(stations)} stations")

    # Références PRIM (temps réel) : zone d'arrêt monomodale si l'extension IDFM est fournie,
    # sinon on retombera sur une requête par quai.
    for r in iter_rows(gtfs_dir, "object_codes_extension.txt", required=False):
        if (r["object_type"] == "stop_point" and r["object_system"] == "netex_monomodal_stopplace"
                and r["object_id"] in platforms):
            code = r["object_code"].rsplit(":", 1)[-1]
            stations[platforms[r["object_id"]]["station"]]["monitoring_refs"].add(f"STIF:StopArea:SP:{code}:")
    for st in stations.values():
        if not st["monitoring_refs"]:
            st["monitoring_refs"] = {f"STIF:StopPoint:Q:{q.split(':')[-1]}:" for q in st["platforms"]}

    # 3-4. Motifs de desserte, profils de temps, durées statiques ------------------------
    patterns: list[dict] = []
    pattern_index: dict[tuple, int] = {}
    profiles: list[list[int]] = []
    profile_index: dict[tuple, int] = {}
    services: list[str] = []
    service_index: dict[str, int] = {}
    compact_trips: list[list[int]] = []
    durations: dict[tuple[str, str, str], list[int]] = defaultdict(list)    # (station u, station v, route)
    headsigns: dict[tuple[str, str, str], Counter] = defaultdict(Counter)

    for tid, sts in stop_times.items():
        sts.sort()
        route_id, service_id, direction, headsign = trips[tid]
        if not headsign:
            headsign = all_stops[station_of(sts[-1][1])]["stop_name"]
        stops = tuple(stop for _, stop, _, _ in sts)
        pkey = (route_id, direction, headsign, stops)
        if pkey not in pattern_index:
            pattern_index[pkey] = len(patterns)
            patterns.append({"route": route_id, "direction": direction, "headsign": headsign,
                             "stops": list(stops)})
        t0 = sts[0][3]
        offsets = tuple(x for _, _, arr, dep in sts for x in (arr - t0, dep - t0))
        if offsets not in profile_index:
            profile_index[offsets] = len(profiles)
            profiles.append(list(offsets))
        if service_id not in service_index:
            service_index[service_id] = len(services)
            services.append(service_id)
        compact_trips.append([pattern_index[pkey], profile_index[offsets], service_index[service_id], t0])

        for (_, u, _, dep_u), (_, v, arr_v, _) in zip(sts, sts[1:]):
            su, sv = station_of(u), station_of(v)
            if su == sv:
                continue
            durations[(su, sv, route_id)].append(arr_v - dep_u)
            headsigns[(su, sv, route_id)][headsign] += 1

    edges = []
    for (su, sv, route_id), ds in sorted(durations.items()):
        edges.append({
            "from": su, "to": sv, "line": route_id,
            "duration": int(round(statistics.median(ds))) + DWELL_SECONDS,
            "trips": len(ds),
            "headsigns": main_headsigns(headsigns[(su, sv, route_id)]),
        })
    log(f"{len(patterns)} motifs, {len(profiles)} profils, {len(compact_trips)} trips, {len(edges)} arêtes orientées")

    # 5. Correspondances ---------------------------------------------------------------
    transfers: dict[tuple[str, str], dict] = {}
    for r in iter_rows(gtfs_dir, "transfers.txt", required=False):
        a, b = r["from_stop_id"], r["to_stop_id"]
        if a == b or a not in platforms or b not in platforms:
            continue
        if r.get("transfer_type", "").strip() == "3":   # correspondance impossible
            continue
        t = r.get("min_transfer_time", "").strip()
        if not t:
            continue
        prev = transfers.get((a, b))
        if prev is None or int(t) < prev["duration"]:
            transfers[(a, b)] = {"from": a, "to": b, "duration": int(t), "source": "gtfs"}
    n_gtfs = len(transfers)
    # Paires de quais d'une même station absentes de transfers.txt : temps estimé à la marche.
    for st in stations.values():
        for a in st["platforms"]:
            for b in st["platforms"]:
                if a != b and (a, b) not in transfers:
                    pa, pb = platforms[a], platforms[b]
                    dist = haversine_m(pa["lon"], pa["lat"], pb["lon"], pb["lat"])
                    transfers[(a, b)] = {"from": a, "to": b,
                                         "duration": int(WALK_FIXED_SECONDS + dist / WALK_SPEED_MPS),
                                         "source": "estimated"}
    log(f"{len(transfers)} correspondances entre quais de métro ({n_gtfs} issues de transfers.txt)")

    # Calendrier des services utilisés --------------------------------------------------
    used_services = set(services)
    calendar: dict[str, dict] = {sid: {"days": [0] * 7, "start": None, "end": None, "added": [], "removed": []}
                                 for sid in services}
    day_cols = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    for r in iter_rows(gtfs_dir, "calendar.txt", required=False):
        if r["service_id"] in used_services:
            c = calendar[r["service_id"]]
            c["days"] = [int(r[d]) for d in day_cols]
            c["start"], c["end"] = r["start_date"], r["end_date"]
    for r in iter_rows(gtfs_dir, "calendar_dates.txt", required=False):
        if r["service_id"] in used_services:
            key = "added" if r["exception_type"].strip() == "1" else "removed"
            calendar[r["service_id"]][key].append(r["date"])
    all_dates = [d for c in calendar.values() for d in (c["start"], c["end"], *c["added"]) if d]
    feed_start, feed_end = min(all_dates), max(all_dates)

    # 6. Export ----------------------------------------------------------------------------
    line_station_count = Counter(l for st in stations.values() for l in st["lines"])
    lines_out = sorted(lines.values(), key=lambda l: line_sort_key(l["name"]))
    for l in lines_out:
        l["stations"] = line_station_count[l["id"]]

    stations_out = []
    for st in sorted(stations.values(), key=lambda s: s["name"]):
        stations_out.append({**st,
                             "lines": sorted(st["lines"], key=lambda r: line_sort_key(lines[r]["name"])),
                             "platforms": sorted(st["platforms"]),
                             "monitoring_refs": sorted(st["monitoring_refs"])})

    meta = {
        "source": f"GTFS IDFM (période {feed_start} – {feed_end})",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "feed_start": feed_start,
        "feed_end": feed_end,
        "dwell_seconds": DWELL_SECONDS,
        "counts": {"lines": len(lines), "stations": len(stations), "platforms": len(platforms),
                   "edges": len(edges), "transfers": len(transfers), "trips": len(compact_trips)},
    }

    def dump(name: str, obj) -> None:
        with open(out_dir / name, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False, separators=(",", ":"))

    dump("meta.json", meta)
    dump("lines.json", lines_out)
    dump("stations.json", stations_out)
    dump("platforms.json", platforms)
    dump("graph.json", {"nodes": [s["id"] for s in stations_out], "edges": edges})
    dump("transfers.json", sorted(transfers.values(), key=lambda t: (t["from"], t["to"])))
    timetable = {"services": services, "calendar": calendar, "patterns": patterns,
                 "profiles": profiles, "trips": compact_trips}
    with gzip.open(out_dir / "timetable.json.gz", "wt", encoding="utf-8", compresslevel=9) as fh:
        json.dump(timetable, fh, ensure_ascii=False, separators=(",", ":"))

    log(f"export terminé dans {out_dir} en {time.time() - t_start:.0f} s")
    return meta


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gtfs", required=True, type=Path, help="dossier contenant les .txt du GTFS IDFM")
    ap.add_argument("--out", default=Path(__file__).resolve().parents[1] / "data", type=Path)
    args = ap.parse_args(argv)
    meta = build(args.gtfs, args.out)
    print(json.dumps(meta, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
