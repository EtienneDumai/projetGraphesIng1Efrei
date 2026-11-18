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
        self.edges = self.load("graph.json")["edges"]  # aretes orientees station -> station

        self.transfers_out = {}
        self.transfers_in = {}
        for t in self.load("transfers.json"):
            self.transfers_out.setdefault(t["from"], []).append((t["to"], t["duration"]))
            self.transfers_in.setdefault(t["to"], []).append((t["from"], t["duration"]))

        # traces reels des aretes, optionnel (sinon on trace des segments droits)
        self.edge_geometry = {}
        if os.path.exists(os.path.join(self.data_dir, "edges_geometry.json")):
            self.edge_geometry = self.load("edges_geometry.json")

        self.timetable = Timetable(os.path.join(self.data_dir, "timetable.json.gz"))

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

    def station_ref(self, sid):
        s = self.stations[sid]
        return {"id": sid, "name": s["name"], "lat": s["lat"], "lon": s["lon"]}

    def line_ref(self, route_id):
        l = self.lines[route_id]
        return {"id": route_id, "name": l["name"], "color": l["color"], "text_color": l["text_color"]}

    def undirected_edges(self):
        # pour Lola (connexite + Kruskal) : on oublie le sens, et si les deux sens n'ont pas
        # la meme duree on garde la plus petite
        best = {}
        for e in self.edges:
            a, b = sorted([e["from"], e["to"]])
            key = (a, b, e["line"])
            if key not in best or e["duration"] < best[key]:
                best[key] = e["duration"]
        return [{"u": a, "v": b, "line": line, "duration": d} for (a, b, line), d in sorted(best.items())]

    def segment_coords(self, u, v, route_id):
        # coordonnees [lon, lat] du trace, ligne droite si on ne l'a pas
        coords = self.edge_geometry.get(u + "|" + v + "|" + route_id)
        if coords:
            return coords
        coords = self.edge_geometry.get(v + "|" + u + "|" + route_id)
        if coords:
            return coords[::-1]
        a, b = self.stations[u], self.stations[v]
        return [[a["lon"], a["lat"]], [b["lon"], b["lat"]]]
