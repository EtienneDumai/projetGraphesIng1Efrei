"""Mise en forme d'un chemin (suite de « sauts ») en itinéraire JSON pour le front.

Un saut (hop) est soit un trajet entre deux arrêts consécutifs (kind="ride"), soit une
correspondance à pied entre deux quais (kind="walk"). Les trajets consécutifs du même train
(V3) ou de la même ligne (V2) sont regroupés en une étape « ride ».

Format de réponse (contrat GET /route) :
{
  "version": 3, "mode": "depart" | "arrivee",
  "from": {id, name, lat, lon}, "to": {...},
  "requested": ISO, "service_date": "AAAA-MM-JJ", "warnings": [...],
  "departure": ISO, "arrival": ISO, "duration": s,
  "transfers": n, "waiting": s, "walking": s, "in_vehicle": s,
  "steps": [
    {"type": "ride", "line": {id, name, color, text_color}, "direction": str,
     "from": station, "to": station, "departure": ISO, "arrival": ISO,
     "wait": s, "duration": s, "num_stops": n,
     "stops": [{id, name, lat, lon, time}], "coordinates": [[lon, lat], ...]},
    {"type": "transfer", "station": station, "to_station": station,
     "from_line": line, "to_line": line, "walk": s, "wait": s}
  ],
  "description": "texte lisible par un lecteur d'écran"
}
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")


class RouteError(Exception):
    """Erreur métier renvoyée telle quelle au front (code + message lisible)."""

    def __init__(self, code: str, message: str, status: int = 404):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status

    def to_dict(self) -> dict:
        return {"error": self.code, "message": self.message}


def iso_at(day: date, seconds: int) -> str:
    """Secondes depuis minuit de `day` -> date ISO 8601 avec fuseau Europe/Paris."""
    dt = datetime.combine(day, time(0, 0), tzinfo=PARIS) + timedelta(seconds=int(seconds))
    return dt.isoformat(timespec="seconds")


def hhmm(seconds: int) -> str:
    seconds %= 86_400
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}"


def minutes(seconds: int) -> str:
    m = round(seconds / 60)
    return "moins d'une minute" if m < 1 else f"{m} min"


def build_itinerary(net, hops: list[dict], *, day: date, t_ready: int, version: int, mode: str,
                    requested: str, service_date: date, warnings: list[str],
                    from_station: str, to_station: str) -> dict:
    """Assemble la réponse. `t_ready` = instant où le voyageur est sur le quai de départ."""
    steps: list[dict] = []
    clock = t_ready          # heure à laquelle le voyageur est prêt à monter
    pending_walk: list[dict] = []
    current: dict | None = None

    def close_ride() -> None:
        nonlocal current
        if current is not None:
            steps.append(_finish_ride(net, current, day))
            current = None

    for hop in hops:
        if hop["kind"] == "walk":
            close_ride()
            pending_walk.append(hop)
            clock = hop["arr"]
            continue
        # Même véhicule = même groupe (trip en V3, ligne en V2) ET au moins un terminus commun :
        # en V2, passer d'une branche à l'autre de la 13 à La Fourche impose de changer de train.
        common = [h for h in current["headsigns"] if h in hop["headsigns"]] if current else []
        same_vehicle = current is not None and current["group"] == hop["group"] and bool(common)
        if not same_vehicle:
            close_ride()
            if steps or pending_walk:
                _add_transfer(net, steps, pending_walk, hop)
            pending_walk = []
            current = {"route": hop["route"], "group": hop["group"], "headsigns": list(hop["headsigns"]),
                       "wait": hop["dep"] - clock, "dep": hop["dep"], "hops": []}
        else:
            # On ne garde que les terminus compatibles avec toute l'étape (branches des lignes 7 et 13).
            current["headsigns"] = common
        current["hops"].append(hop)
        clock = hop["arr"]
    close_ride()

    rides = [s for s in steps if s["type"] == "ride"]
    if not rides:
        raise RouteError("no_route", "Aucun trajet en métro trouvé.")
    # Attente au premier quai : en mode « départ », on la compte depuis l'heure demandée.
    t_dep = t_ready
    t_arr = hops[-1]["arr"]
    for i, s in enumerate(steps):
        if s["type"] == "transfer":       # l'attente sur le quai suivant est affichée avec la correspondance
            s["wait"] = steps[i + 1]["wait"]
    walking = sum(s["walk"] for s in steps if s["type"] == "transfer")
    in_vehicle = sum(s["duration"] for s in rides)
    result = {
        "version": version,
        "mode": mode,
        "from": net.station_ref(from_station),
        "to": net.station_ref(to_station),
        "requested": requested,
        "service_date": service_date.isoformat(),
        "warnings": warnings,
        "departure": iso_at(day, t_dep),
        "arrival": iso_at(day, t_arr),
        "duration": t_arr - t_dep,
        "transfers": len(rides) - 1,
        "waiting": sum(s["wait"] for s in rides),
        "walking": walking,
        "in_vehicle": in_vehicle,
        "steps": steps,
    }
    result["description"] = describe(result, t_dep, t_arr)
    return result


def _add_transfer(net, steps: list[dict], walks: list[dict], next_hop: dict) -> None:
    prev_ride = next((s for s in reversed(steps) if s["type"] == "ride"), None)
    at = prev_ride["to"]["id"] if prev_ride else net.platforms[walks[0]["from"]]["station"]
    steps.append({
        "type": "transfer",
        "station": net.station_ref(at),
        "to_station": net.station_ref(next_hop["from_station"]),
        "from_line": prev_ride["line"] if prev_ride else None,
        "to_line": net.line_ref(next_hop["route"]),
        "walk": sum(w["arr"] - w["dep"] for w in walks),
        "wait": 0,
    })


def _finish_ride(net, cur: dict, day: date) -> dict:
    hops = cur["hops"]
    stops = [_stop(net, hops[0]["from_station"], day, hops[0]["dep"])]
    coords: list[list[float]] = []
    for h in hops:
        stops.append(_stop(net, h["to_station"], day, h["arr"]))
        seg = net.segment_coords(h["from_station"], h["to_station"], h["route"])
        coords.extend(seg if not coords else seg[1:])
    return {
        "type": "ride",
        "line": net.line_ref(cur["route"]),
        "direction": " / ".join(cur["headsigns"][:2]),
        "from": net.station_ref(hops[0]["from_station"]),
        "to": net.station_ref(hops[-1]["to_station"]),
        "departure": iso_at(day, hops[0]["dep"]),
        "arrival": iso_at(day, hops[-1]["arr"]),
        "wait": cur["wait"],
        "duration": hops[-1]["arr"] - hops[0]["dep"],
        "num_stops": len(hops),
        "stops": stops,
        "coordinates": coords,
    }


def _stop(net, sid: str, day: date, t: int) -> dict:
    return {**net.station_ref(sid), "time": iso_at(day, t)}


def describe(it: dict, t_dep: int, t_arr: int) -> str:
    """Description textuelle du trajet (accessibilité : lecteurs d'écran)."""
    parts = [f"Départ de {it['from']['name']} à {hhmm(t_dep)}, arrivée à {it['to']['name']} "
             f"à {hhmm(t_arr)}, soit {minutes(it['duration'])}."]
    for s in it["steps"]:
        if s["type"] == "ride":
            wait = f" après {minutes(s['wait'])} d'attente" if s["wait"] >= 30 else ""
            parts.append(f"Prendre la ligne {s['line']['name']} direction {s['direction']}{wait}, "
                         f"de {s['from']['name']} à {s['to']['name']} ({s['num_stops']} arrêt"
                         f"{'s' if s['num_stops'] > 1 else ''}).")
        else:
            walk = f" ({minutes(s['walk'])} de marche)" if s["walk"] else ""
            if s["station"]["id"] != s["to_station"]["id"]:
                parts.append(f"Rejoindre à pied {s['to_station']['name']} depuis {s['station']['name']}{walk}.")
            else:
                parts.append(f"Correspondance à {s['station']['name']}{walk}.")
    return " ".join(parts)
