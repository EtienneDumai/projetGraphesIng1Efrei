"""Tracés réels des lignes : rattache la géométrie IDFM à chaque arête du graphe.

Source : « Tracés du réseau ferré d'Île-de-France » (IDFM, GeoJSON). Les tracés sont découpés à
chaque station et embranchement, avec parfois de petits trous ou des doublons. Pour chaque ligne :
  1. on assemble ses LineString en un graphe géométrique (sommets = points, arêtes = segments),
     en recollant les extrémités distantes de moins de GAP_M mètres ;
  2. pour chaque arête station -> station du métro, on accroche les deux stations au point le plus
     proche du tracé de la ligne, puis on prend le plus court chemin (en mètres) entre les deux ;
  3. si le tracé est absent ou incohérent (détour trop grand), on garde un segment droit.

Sorties dans data/ :
  * edges_geometry.json : {"station_u|station_v|route_id": [[lon, lat], ...]}
  * lines.geojson       : une Feature MultiLineString par ligne, avec couleurs officielles.

Usage (depuis backend/) :
    python -m pipeline.build_geometry --traces chemin/traces-du-reseau-ferre-idf.geojson
    python -m pipeline.build_geometry            # sans tracés : segments droits uniquement
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

from metro.geo import haversine_m
from metro.heap import MinHeap

GAP_M = 30.0          # trous tolérés entre deux morceaux de tracé
SNAP_MAX_M = 250.0    # distance max station <-> tracé
DETOUR_MAX = 2.5      # longueur tracé / distance à vol d'oiseau au-delà de laquelle on refuse
DENSIFY_M = 40.0      # pas des points intermédiaires ajoutés pour mieux accrocher les stations


def log(msg: str) -> None:
    print(f"[build_geometry] {msg}", file=sys.stderr, flush=True)


class GeoGraph:
    """Graphe géométrique d'une ligne : points (lon, lat) reliés par des segments pondérés en mètres."""

    def __init__(self) -> None:
        self.points: list[tuple[float, float]] = []
        self.synthetic: list[bool] = []          # point ajouté par densification (non exporté)
        self.adj: list[list[tuple[int, float]]] = []
        self._index: dict[tuple[float, float], int] = {}

    def node(self, lon: float, lat: float, synthetic: bool = False) -> int:
        key = (round(lon, 6), round(lat, 6))
        if key in self._index:
            if not synthetic:
                self.synthetic[self._index[key]] = False
            return self._index[key]
        self._index[key] = len(self.points)
        self.points.append(key)
        self.synthetic.append(synthetic)
        self.adj.append([])
        return self._index[key]

    def link(self, a: int, b: int) -> None:
        if a == b:
            return
        d = haversine_m(*self.points[a], *self.points[b])
        self.adj[a].append((b, d))
        self.adj[b].append((a, d))

    def add_linestring(self, coords: list[list[float]]) -> None:
        prev = None
        for lon, lat, *_ in coords:
            cur = self.node(lon, lat)
            if prev is not None:
                (lo0, la0), (lo1, la1) = self.points[prev], self.points[cur]
                n = int(haversine_m(lo0, la0, lo1, la1) // DENSIFY_M)
                last = prev
                for k in range(1, n + 1):
                    f = k / (n + 1)
                    mid = self.node(lo0 + (lo1 - lo0) * f, la0 + (la1 - la0) * f, synthetic=True)
                    self.link(last, mid)
                    last = mid
                self.link(last, cur)
            prev = cur

    def close_gaps(self) -> int:
        """Relie chaque extrémité libre (degré 1) au point non voisin le plus proche à moins de GAP_M."""
        ends = [i for i, a in enumerate(self.adj) if len(a) == 1]
        added = 0
        for e in ends:
            neighbours = {b for b, _ in self.adj[e]}
            best, best_d = None, GAP_M
            for j, p in enumerate(self.points):
                if j == e or j in neighbours:
                    continue
                d = haversine_m(*self.points[e], *p)
                if d < best_d:
                    best, best_d = j, d
            if best is not None:
                self.link(e, best)
                added += 1
        return added

    def nearest(self, lon: float, lat: float) -> tuple[int | None, float]:
        best, best_d = None, math.inf
        for i, p in enumerate(self.points):
            d = haversine_m(lon, lat, *p)
            if d < best_d:
                best, best_d = i, d
        return best, best_d

    def shortest_path(self, a: int, b: int, limit_m: float) -> tuple[list[int], float] | None:
        """Dijkstra en mètres sur le tracé, coupé au-delà de limit_m."""
        dist = {a: 0.0}
        prev: dict[int, int] = {}
        heap: MinHeap[int] = MinHeap()
        heap.push(0.0, a)
        done = set()
        while heap:
            d, u = heap.pop()
            if u in done:
                continue
            done.add(u)
            if u == b:
                path = [b]
                while path[-1] != a:
                    path.append(prev[path[-1]])
                return path[::-1], d
            if d > limit_m:
                return None
            for v, w in self.adj[u]:
                nd = d + w
                if v not in done and nd < dist.get(v, math.inf):
                    dist[v], prev[v] = nd, u
                    heap.push(nd, v)
        return None


def load_traces(path: Path) -> dict[str, list[list[list[float]]]]:
    """route_id GTFS -> liste de LineString. Jointure via idrefligc (ex. 'C01376' -> 'IDFM:C01376')."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    by_route: dict[str, list] = defaultdict(list)
    for f in data["features"]:
        p = f.get("properties") or {}
        if str(p.get("mode", "")).upper() != "METRO" or not f.get("geometry"):
            continue
        g = f["geometry"]
        parts = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]
        by_route[f"IDFM:{p['idrefligc']}"].extend(parts)
    return by_route


def build(data_dir: Path, traces: Path | None) -> dict:
    data_dir = Path(data_dir)
    lines = json.loads((data_dir / "lines.json").read_text(encoding="utf-8"))
    stations = {s["id"]: s for s in json.loads((data_dir / "stations.json").read_text(encoding="utf-8"))}
    platforms = json.loads((data_dir / "platforms.json").read_text(encoding="utf-8"))
    edges = json.loads((data_dir / "graph.json").read_text(encoding="utf-8"))["edges"]
    by_route = load_traces(traces) if traces else {}

    # Position d'une station SUR une ligne = moyenne de ses quais de cette ligne (plus proche du tracé
    # que le centre de la station, utile dans les grands pôles comme Châtelet).
    pos: dict[tuple[str, str], tuple[float, float]] = {}
    acc: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    for q in platforms.values():
        for r in q["lines"]:
            acc[(q["station"], r)].append((q["lon"], q["lat"]))
    for k, pts in acc.items():
        pos[k] = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))

    graphs: dict[str, GeoGraph] = {}
    for l in lines:
        if by_route.get(l["id"]):
            g = GeoGraph()
            for ls in by_route[l["id"]]:
                g.add_linestring(ls)
            gaps = g.close_gaps()
            graphs[l["id"]] = g
            log(f"ligne {l['name']} : {len(by_route[l['id']])} tronçons, {gaps} raccords")
        elif traces:
            log(f"ligne {l['name']} : absente des tracés, segments droits")

    snap_cache: dict[tuple[str, str], int | None] = {}
    out: dict[str, list[list[float]]] = {}
    real = straight = 0
    undirected_done: dict[tuple[str, str, str], list[list[float]]] = {}
    for e in edges:
        u, v, r = e["from"], e["to"], e["line"]
        pu = pos.get((u, r), (stations[u]["lon"], stations[u]["lat"]))
        pv = pos.get((v, r), (stations[v]["lon"], stations[v]["lat"]))
        key = f"{u}|{v}|{r}"
        rev = undirected_done.get((v, u, r))
        if rev is not None:
            out[key] = rev[::-1]
            real += 1
            continue
        coords = None
        g = graphs.get(r)
        if g is not None:
            for s, p in ((u, pu), (v, pv)):
                if (s, r) not in snap_cache:
                    i, d = g.nearest(*p)
                    snap_cache[(s, r)] = i if d <= SNAP_MAX_M else None
            a, b = snap_cache[(u, r)], snap_cache[(v, r)]
            direct = haversine_m(*pu, *pv)
            if a is not None and b is not None and a != b:
                res = g.shortest_path(a, b, limit_m=DETOUR_MAX * direct + 300)
                if res is not None:
                    path, _ = res
                    coords = [list(g.points[i]) for k, i in enumerate(path)
                              if not g.synthetic[i] or k in (0, len(path) - 1)]
        if coords is None:
            coords = [[round(pu[0], 6), round(pu[1], 6)], [round(pv[0], 6), round(pv[1], 6)]]
            straight += 1
        else:
            real += 1
            undirected_done[(u, v, r)] = coords
        out[key] = coords

    features = []
    for l in lines:
        seen, multi = set(), []
        for e in edges:
            if e["line"] != l["id"]:
                continue
            pair = tuple(sorted((e["from"], e["to"])))
            if pair not in seen:
                seen.add(pair)
                multi.append(out[f"{e['from']}|{e['to']}|{l['id']}"])
        features.append({"type": "Feature",
                         "properties": {k: l[k] for k in ("id", "name", "color", "text_color")},
                         "geometry": {"type": "MultiLineString", "coordinates": multi}})

    with open(data_dir / "edges_geometry.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, separators=(",", ":"))
    with open(data_dir / "lines.geojson", "w", encoding="utf-8") as fh:
        json.dump({"type": "FeatureCollection", "features": features}, fh, ensure_ascii=False,
                  separators=(",", ":"))
    stats = {"edges": len(edges), "real": real, "straight": straight}
    log(f"{real} arêtes avec tracé réel, {straight} en segment droit")
    return stats


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--traces", type=Path, default=None, help="GeoJSON « Tracés du réseau ferré d'IDF »")
    ap.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[1] / "data")
    args = ap.parse_args(argv)
    print(json.dumps(build(args.data, args.traces), indent=2))


if __name__ == "__main__":
    main()
