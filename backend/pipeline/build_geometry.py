# Vrais traces des lignes, a partir du GeoJSON IDFM "Traces du reseau ferre d'IDF".
#   python -m pipeline.build_geometry --traces data/raw/traces-du-reseau-ferre-idf.geojson
# (sans --traces on a juste des lignes droites)
#
# Le GeoJSON est decoupe en petits morceaux, avec parfois des trous de quelques metres.
# Pour chaque ligne on recolle tout dans un graphe de points, on accroche les stations au
# point le plus proche et on refait un Dijkstra (en metres cette fois) entre deux stations
# voisines. Ca ecrit edges_geometry.json et lines.geojson dans data/.
import argparse
import json
import os
from collections import defaultdict

from metro.geo import distance
from metro.heap import MinHeap

ECART_MAX = 30       # on recolle les morceaux de trace separes de moins de 30 m
STATION_MAX = 250    # distance max entre une station et le trace
DETOUR_MAX = 2.5     # si le trace est 2.5x plus long que la ligne droite, on le refuse
PAS = 40             # on ajoute un point tous les 40 m pour mieux accrocher les stations


class GeoGraph:
    def __init__(self):
        self.points = []
        self.added = []      # True si le point a ete ajoute par nous (on ne l'exporte pas)
        self.neighbors = []
        self.index = {}

    def get_point(self, lon, lat, added=False):
        key = (round(lon, 6), round(lat, 6))
        if key in self.index:
            i = self.index[key]
            if not added:
                self.added[i] = False
            return i
        self.index[key] = len(self.points)
        self.points.append(key)
        self.added.append(added)
        self.neighbors.append([])
        return len(self.points) - 1

    def link(self, a, b):
        if a != b:
            d = distance(*self.points[a], *self.points[b])
            self.neighbors[a].append((b, d))
            self.neighbors[b].append((a, d))

    def add_line(self, coords):
        prev = None
        for c in coords:
            cur = self.get_point(c[0], c[1])
            if prev is not None:
                # on decoupe le segment en morceaux de PAS metres
                lon0, lat0 = self.points[prev]
                lon1, lat1 = self.points[cur]
                n = int(distance(lon0, lat0, lon1, lat1) // PAS)
                last = prev
                for k in range(1, n + 1):
                    f = k / (n + 1)
                    p = self.get_point(lon0 + (lon1 - lon0) * f, lat0 + (lat1 - lat0) * f, added=True)
                    self.link(last, p)
                    last = p
                self.link(last, cur)
            prev = cur

    def close_gaps(self):
        # les bouts libres (1 seul voisin) sont relies au point le plus proche s'il est assez pres.
        # C'est en O(n^2) mais il y a quelques milliers de points par ligne, ca passe
        nb = 0
        ends = [i for i in range(len(self.points)) if len(self.neighbors[i]) == 1]
        for e in ends:
            already = [b for b, _ in self.neighbors[e]]
            best, best_d = None, ECART_MAX
            for j in range(len(self.points)):
                if j != e and j not in already:
                    d = distance(*self.points[e], *self.points[j])
                    if d < best_d:
                        best, best_d = j, d
            if best is not None:
                self.link(e, best)
                nb += 1
        return nb

    def nearest(self, lon, lat):
        best, best_d = None, None
        for i, p in enumerate(self.points):
            d = distance(lon, lat, *p)
            if best_d is None or d < best_d:
                best, best_d = i, d
        return best, best_d

    def shortest_path(self, a, b, max_length):
        # Dijkstra sur les points du trace, on abandonne au dela de max_length metres
        dist = {a: 0}
        prev = {}
        visited = set()
        heap = MinHeap()
        heap.push(0, a)
        while len(heap) > 0:
            d, u = heap.pop()
            if u in visited:
                continue
            visited.add(u)
            if u == b:
                path = [b]
                while path[-1] != a:
                    path.append(prev[path[-1]])
                return path[::-1]
            if d > max_length:
                return None
            for v, w in self.neighbors[u]:
                if v not in visited and (v not in dist or d + w < dist[v]):
                    dist[v] = d + w
                    prev[v] = u
                    heap.push(d + w, v)
        return None


def load_traces(path):
    # idrefligc "C01376" dans le GeoJSON = route_id "IDFM:C01376" dans le GTFS.
    # On charge tous les modes (metro, RER, train, tram...) : seules les lignes de lines.json serviront
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    traces = defaultdict(list)
    for feature in data["features"]:
        props = feature.get("properties") or {}
        geom = feature.get("geometry")
        if not geom or not props.get("idrefligc"):
            continue
        if geom["type"] == "LineString":
            traces["IDFM:" + props["idrefligc"]].append(geom["coordinates"])
        else:
            traces["IDFM:" + props["idrefligc"]].extend(geom["coordinates"])
    return traces


def load_data(data_dir, name):
    with open(os.path.join(data_dir, name), encoding="utf-8") as f:
        return json.load(f)


def station_positions(platforms):
    # position d'une station sur une ligne = moyenne de ses quais de cette ligne
    # (plus precis que le centre de la station pour les grosses stations comme Chatelet)
    quays = defaultdict(list)
    for q in platforms.values():
        for r in q["lines"]:
            quays[(q["station"], r)].append((q["lon"], q["lat"]))

    position = {}
    for key, pts in quays.items():
        lon = sum(p[0] for p in pts) / len(pts)
        lat = sum(p[1] for p in pts) / len(pts)
        position[key] = (lon, lat)
    return position


def build_line_graphs(lines, traces):
    # un graphe de points par ligne, pour les lignes dont on a le trace
    graphs = {}
    for line in lines:
        pieces = traces.get(line["id"])
        if not pieces:
            print("ligne", line["name"], ": pas de trace, segments droits")
            continue
        g = GeoGraph()
        for coords in pieces:
            g.add_line(coords)
        nb = g.close_gaps()
        graphs[line["id"]] = g
        print("ligne", line["name"], ":", len(pieces), "morceaux,", nb, "raccords")
    return graphs


def snap(g, pos):
    # point du trace le plus proche de la station, None s'il est trop loin
    i, d = g.nearest(pos[0], pos[1])
    if d > STATION_MAX:
        return None
    return i


def real_path(g, a, b, pu, pv):
    # coordonnees du trace entre les points a et b, None si on ne trouve pas
    if a is None or b is None or a == b:
        return None
    straight = distance(pu[0], pu[1], pv[0], pv[1])
    path = g.shortest_path(a, b, DETOUR_MAX * straight + 300)
    if path is None:
        return None
    coords = []
    for i in path:
        # on n'exporte pas les points qu'on a ajoutes nous-memes, sauf les deux bouts
        if not g.added[i] or i == a or i == b:
            coords.append(list(g.points[i]))
    return coords


def lines_geojson(lines, edges, geometry):
    features = []
    for line in lines:
        seen = set()
        coordinates = []
        for e in edges:
            if e["line"] != line["id"]:
                continue
            # une seule fois par paire de stations, pas dans les deux sens
            pair = tuple(sorted([e["from"], e["to"]]))
            if pair in seen:
                continue
            seen.add(pair)
            coordinates.append(geometry[e["from"] + "|" + e["to"] + "|" + line["id"]])
        props = {"id": line["id"], "name": line["name"], "mode": line.get("mode", "metro"),
                 "color": line["color"], "text_color": line["text_color"]}
        features.append({"type": "Feature", "properties": props,
                         "geometry": {"type": "MultiLineString", "coordinates": coordinates}})
    return {"type": "FeatureCollection", "features": features}


def build(data_dir, traces_path=None):
    lines = load_data(data_dir, "lines.json")
    stations = {s["id"]: s for s in load_data(data_dir, "stations.json")}
    platforms = load_data(data_dir, "platforms.json")
    edges = load_data(data_dir, "graph.json")["edges"]

    position = station_positions(platforms)
    graphs = {}
    if traces_path:
        graphs = build_line_graphs(lines, load_traces(traces_path))

    snapped = {}   # (station, ligne) -> point du trace, pour ne pas le rechercher a chaque arete
    geometry = {}  # "u|v|ligne" -> coordonnees
    done = {}      # seulement les aretes qui ont un vrai trace
    nb_real = 0
    nb_straight = 0
    for e in edges:
        u, v, r = e["from"], e["to"], e["line"]
        key = u + "|" + v + "|" + r

        # si on a deja fait l'arete dans l'autre sens on la retourne
        if (v, u, r) in done:
            geometry[key] = done[(v, u, r)][::-1]
            nb_real += 1
            continue

        pu = position.get((u, r), (stations[u]["lon"], stations[u]["lat"]))
        pv = position.get((v, r), (stations[v]["lon"], stations[v]["lat"]))
        coords = None
        if r in graphs:
            g = graphs[r]
            if (u, r) not in snapped:
                snapped[(u, r)] = snap(g, pu)
            if (v, r) not in snapped:
                snapped[(v, r)] = snap(g, pv)
            coords = real_path(g, snapped[(u, r)], snapped[(v, r)], pu, pv)

        if coords:
            nb_real += 1
            done[(u, v, r)] = coords
        else:
            nb_straight += 1
            coords = [[round(pu[0], 6), round(pu[1], 6)], [round(pv[0], 6), round(pv[1], 6)]]
        geometry[key] = coords

    with open(os.path.join(data_dir, "edges_geometry.json"), "w", encoding="utf-8") as f:
        json.dump(geometry, f, separators=(",", ":"))
    with open(os.path.join(data_dir, "lines.geojson"), "w", encoding="utf-8") as f:
        json.dump(lines_geojson(lines, edges, geometry), f, ensure_ascii=False, separators=(",", ":"))
    print(nb_real, "aretes avec le vrai trace,", nb_straight, "en ligne droite")
    return {"edges": len(edges), "real": nb_real, "straight": nb_straight}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--traces", default=None, help="GeoJSON des traces du reseau ferre IDFM")
    parser.add_argument("--data", default=os.path.join(os.path.dirname(__file__), "..", "data"))
    args = parser.parse_args()
    build(args.data, args.traces)
