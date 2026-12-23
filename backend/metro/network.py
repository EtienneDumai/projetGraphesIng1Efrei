# charge les json de data/ generes par les scripts de pipeline/
import json
import os
import unicodedata

from metro.timetable import Timetable

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def normalize_name(name):
    # "Châtelet" -> "chatelet", pour chercher une station par son nom
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = "".join(c if c.isalnum() else " " for c in s)
    return " ".join(s.split())


class StationNotFound(Exception):
    pass


class MetroNetwork:
    def __init__(self, data_dir=DATA_DIR):
        self.data_dir = str(data_dir)
        self.meta = self.load("meta.json")
        self.lines = {l["id"]: l for l in self.load("lines.json")}
        self.stations = {s["id"]: s for s in self.load("stations.json")}
        self.platforms = self.load("platforms.json")
        graph = self.load("graph.json")
        self.edges = graph["edges"]  # aretes orientees station -> station
        # correspondances a pied entre deux stations differentes (seulement dans les donnees multimodales)
        self.walks = graph.get("walks", [])
        self.modes = self.meta.get("modes", ["metro"])

        self.transfers_out = {}
        self.transfers_in = {}
        for t in self.load("transfers.json"):
            self.transfers_out.setdefault(t["from"], []).append((t["to"], t["duration"]))
            self.transfers_in.setdefault(t["to"], []).append((t["from"], t["duration"]))

        # traces reels des aretes, optionnel (sinon on trace des segments droits)
        self.edge_geometry = {}
        if os.path.exists(os.path.join(self.data_dir, "edges_geometry.json")):
            self.edge_geometry = self.load("edges_geometry.json")

        # position d'une station sur le trace de chaque ligne (= bout des aretes dessinees),
        # pour que les points de la carte tombent pile sur les lignes
        self.line_position = {}
        for key, coords in self.edge_geometry.items():
            u, v, r = key.split("|")
            self.line_position.setdefault((u, r), coords[0])
            self.line_position.setdefault((v, r), coords[-1])

        self.timetable = Timetable(os.path.join(self.data_dir, "timetable.json.gz"))
        self.timetable.route_mode = {r: self.line_mode(r) for r in self.lines}

        # accessibilite fauteuil, quai par quai (wheelchair_boarding du GTFS) : une station
        # « non accessible » peut avoir un quai accessible, comme la 14 a Chatelet.
        # accessible_lines[station] = lignes qu'on peut prendre (ou quitter) en fauteuil dans cette station
        self.accessible_lines = {sid: set() for sid in self.stations}
        for q, p in self.platforms.items():
            if p.get("wheelchair") == 1 and p["station"] in self.accessible_lines:
                self.accessible_lines[p["station"]].update(p.get("lines", []))

        self.by_name = {}
        for sid, s in self.stations.items():
            self.by_name[normalize_name(s["name"])] = sid

    def load(self, name):
        with open(os.path.join(self.data_dir, name), encoding="utf-8") as f:
            return json.load(f)

    def resolve_station(self, ref):
        # le front envoie l'id, mais pouvoir taper le nom c'est bien pratique pour tester dans /docs
        if ref in self.stations:
            return ref
        if ref in self.platforms:
            return self.platforms[ref]["station"]
        key = normalize_name(ref)
        if key in self.by_name:
            return self.by_name[key]
        # nom partiel, ex "Porte Maillot" -> "Neuilly - Porte Maillot"
        found = [sid for name, sid in self.by_name.items() if key and key in name]
        if len(found) == 1:
            return found[0]
        if found:
            names = sorted(self.stations[sid]["name"] for sid in found)[:5]
            raise StationNotFound("Station ambiguë : %s (%s...)" % (ref, ", ".join(names)))
        raise StationNotFound("Station inconnue : %s" % ref)

    def line_positions(self, sid):
        # [{line, lon, lat}] : ou dessiner la station sur chacune de ses lignes
        s = self.stations[sid]
        result = []
        for r in s["lines"]:
            lon, lat = self.line_position.get((sid, r), (s["lon"], s["lat"]))
            result.append({"line": r, "lon": lon, "lat": lat})
        return result

    def position(self, sid, route_id=None):
        # (lon, lat) sur le trace de la ligne, ou moyenne des lignes si on n'en donne pas
        s = self.stations[sid]
        if route_id and (sid, route_id) in self.line_position:
            return tuple(self.line_position[(sid, route_id)])
        pts = [self.line_position[(sid, r)] for r in s["lines"] if (sid, r) in self.line_position]
        if not pts:
            return s["lon"], s["lat"]
        return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)

    def station_ref(self, sid, route_id=None):
        lon, lat = self.position(sid, route_id)
        return {"id": sid, "name": self.stations[sid]["name"], "lat": round(lat, 6), "lon": round(lon, 6)}

    def platform_accessible(self, q):
        # GTFS wheelchair_boarding : 1 = accessible en fauteuil, 0 = inconnu, 2 = non accessible.
        # Inconnu compte comme non accessible : on ne promet pas un trajet qu'on ne sait pas faire.
        return self.platforms[q].get("wheelchair") == 1

    def is_accessible(self, sid, route_id=None):
        # sans ligne : la station a-t-elle au moins un quai accessible ?
        # avec une ligne : peut-on prendre ou quitter cette ligne en fauteuil dans cette station ?
        if route_id is None:
            return len(self.accessible_lines[sid]) > 0
        return route_id in self.accessible_lines[sid]

    def line_mode(self, route_id):
        return self.lines[route_id].get("mode", "metro")

    def parse_modes(self, text):
        # "metro,rer" -> {"metro", "rer"} ; None ou "" = tous les modes du reseau
        if not text:
            return None
        modes = set(m.strip() for m in text.split(",") if m.strip())
        unknown = modes - set(self.modes)
        if unknown:
            raise ValueError("Mode inconnu : %s (modes disponibles : %s)."
                             % (", ".join(sorted(unknown)), ", ".join(self.modes)))
        return None if modes >= set(self.modes) else modes

    def line_ref(self, route_id):
        l = self.lines[route_id]
        return {"id": route_id, "name": l["name"], "mode": l.get("mode", "metro"), "color": l["color"],
                "text_color": l["text_color"]}

    def undirected_edges(self):
        # pour la connexite et Kruskal : on oublie le sens, et si les deux sens n'ont pas
        # la meme duree on garde la plus petite
        edges = list(self.edges)
        if len(self.modes) > 1:
            # avec plusieurs modes il faut aussi les marches, comme dans le Dijkstra V2.
            # Sans elles le funiculaire de Montmartre n'est relie a rien
            for w in self.walks:
                edges.append({"from": w["from"], "to": w["to"], "line": "", "duration": w["duration"]})

        best = {}
        for e in edges:
            a, b = sorted([e["from"], e["to"]])
            key = (a, b, e["line"])
            if key not in best or e["duration"] < best[key]:
                best[key] = e["duration"]

        result = []
        for key in sorted(best):
            a, b, line = key
            if line == "":
                line = None  # une marche n'a pas de ligne
            result.append({"u": a, "v": b, "line": line, "duration": best[key]})
        return result

    def segment_coords(self, u, v, route_id):
        # coordonnees [lon, lat] du trace, ligne droite si on ne l'a pas (ou si route_id = None : marche)
        if route_id:
            coords = self.edge_geometry.get(u + "|" + v + "|" + route_id)
            if coords:
                return coords
            coords = self.edge_geometry.get(v + "|" + u + "|" + route_id)
            if coords:
                return coords[::-1]
        a, b = self.stations[u], self.stations[v]
        return [[a["lon"], a["lat"]], [b["lon"], b["lat"]]]
