"""Chargement des fichiers produits par pipeline/build_metro.py (et build_geometry.py).

Un seul objet MetroNetwork est créé au démarrage de l'API et partagé par toutes les requêtes.
"""

from __future__ import annotations

import json
import unicodedata
from functools import cached_property
from pathlib import Path

from metro.timetable import Timetable

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def normalize_name(name: str) -> str:
    """'Châtelet' -> 'chatelet' ; sert à retrouver une station par son nom."""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return " ".join("".join(c if c.isalnum() else " " for c in s).split())


class StationNotFound(LookupError):
    pass


class MetroNetwork:
    def __init__(self, data_dir: Path | str = DEFAULT_DATA_DIR):
        self.data_dir = Path(data_dir)
        self.meta: dict = self._load("meta.json")
        self.lines: dict[str, dict] = {l["id"]: l for l in self._load("lines.json")}
        self.stations: dict[str, dict] = {s["id"]: s for s in self._load("stations.json")}
        self.platforms: dict[str, dict] = self._load("platforms.json")
        graph = self._load("graph.json")
        self.edges: list[dict] = graph["edges"]  # arêtes orientées station -> station, par ligne

        self.transfers_out: dict[str, list[tuple[str, int]]] = {}
        self.transfers_in: dict[str, list[tuple[str, int]]] = {}
        for t in self._load("transfers.json"):
            self.transfers_out.setdefault(t["from"], []).append((t["to"], t["duration"]))
            self.transfers_in.setdefault(t["to"], []).append((t["from"], t["duration"]))

        geom_path = self.data_dir / "edges_geometry.json"
        self.edge_geometry: dict[str, list[list[float]]] = (
            json.loads(geom_path.read_text(encoding="utf-8")) if geom_path.exists() else {})

        self._by_name = {normalize_name(s["name"]): sid for sid, s in self.stations.items()}

    def _load(self, name: str):
        with open(self.data_dir / name, encoding="utf-8") as fh:
            return json.load(fh)

    @cached_property
    def timetable(self) -> Timetable:
        """Chargé à la première requête V3 (≈ 1 s), pas au démarrage."""
        return Timetable(self.data_dir / "timetable.json.gz")

    # --- recherche de stations -------------------------------------------------------------

    def resolve_station(self, ref: str) -> str:
        """Accepte un id de station, un id de quai ou un nom (casse et accents ignorés)."""
        if ref in self.stations:
            return ref
        if ref in self.platforms:
            return self.platforms[ref]["station"]
        key = normalize_name(ref)
        sid = self._by_name.get(key)
        if sid is not None:
            return sid
        # Repli : nom partiel sans ambiguïté (« Porte Maillot » -> « Neuilly - Porte Maillot »).
        matches = [s for name, s in self._by_name.items() if key and key in name]
        if len(matches) == 1:
            return matches[0]
        if matches:
            names = ", ".join(sorted(self.stations[s]["name"] for s in matches)[:5])
            raise StationNotFound(f"Station ambiguë : {ref!r} ({names}…)")
        raise StationNotFound(f"Station inconnue : {ref!r}")

    def station_ref(self, sid: str) -> dict:
        s = self.stations[sid]
        return {"id": sid, "name": s["name"], "lat": s["lat"], "lon": s["lon"]}

    def line_ref(self, route_id: str) -> dict:
        l = self.lines[route_id]
        return {"id": route_id, "name": l["name"], "color": l["color"], "text_color": l["text_color"]}

    # --- vues du graphe statique ----------------------------------------------------------

    def undirected_edges(self) -> list[dict]:
        """Graphe non orienté pour la connexité et l'ACPM : une arête par paire de stations
        (et par ligne), de poids min des deux sens."""
        best: dict[tuple[str, str, str], int] = {}
        for e in self.edges:
            a, b = sorted((e["from"], e["to"]))
            key = (a, b, e["line"])
            best[key] = min(best.get(key, e["duration"]), e["duration"])
        return [{"u": a, "v": b, "line": l, "duration": d} for (a, b, l), d in sorted(best.items())]

    def segment_coords(self, u_station: str, v_station: str, route_id: str) -> list[list[float]]:
        """Tracé [lon, lat] d'une arête : géométrie réelle si disponible, sinon segment droit."""
        coords = self.edge_geometry.get(f"{u_station}|{v_station}|{route_id}")
        if coords is None:
            rev = self.edge_geometry.get(f"{v_station}|{u_station}|{route_id}")
            coords = list(reversed(rev)) if rev else None
        if coords is None:
            a, b = self.stations[u_station], self.stations[v_station]
            coords = [[a["lon"], a["lat"]], [b["lon"], b["lat"]]]
        return coords
