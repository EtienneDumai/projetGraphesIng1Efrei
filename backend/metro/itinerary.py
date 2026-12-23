# Transforme le chemin de Dijkstra en JSON pour le front (format dans le README).
# Le chemin arrive sous forme de "sauts" : "ride" = d'un arret au suivant, "walk" = correspondance
# a pied. On recolle les sauts du meme train (V3) ou de la meme ligne (V2) pour faire une etape.
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")


class RouteError(Exception):

    def __init__(self, code, message, status=404):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status

    def to_dict(self):
        return {"error": self.code, "message": self.message}


def check_accessible(net, src, dst):
    # option accessible : il faut au moins un quai accessible au depart et a l'arrivee
    for sid, role in ((src, "de départ"), (dst, "d'arrivée")):
        if not net.is_accessible(sid):
            raise RouteError("not_accessible", "La station %s %s n'a aucun quai accessible en fauteuil roulant."
                             % (role, net.stations[sid]["name"]), 422)


def no_accessible_route(net, src, dst):
    return RouteError("no_route", "Aucun trajet accessible en fauteuil entre %s et %s : les correspondances "
                      "doivent se faire entre des quais accessibles." % (net.stations[src]["name"],
                                                                          net.stations[dst]["name"]))


def iso_at(day, seconds):
    dt = datetime.combine(day, time(0, 0), tzinfo=PARIS) + timedelta(seconds=int(seconds))
    return dt.isoformat(timespec="seconds")


def hhmm(seconds):
    seconds = seconds % 86400
    return "%02d:%02d" % (seconds // 3600, seconds % 3600 // 60)


def minutes(seconds):
    m = round(seconds / 60)
    if m < 1:
        return "moins d'une minute"
    return "%d min" % m


def group_hops(hops):
    groups = []
    for hop in hops:
        last = groups[-1] if groups else None
        if hop["kind"] == "walk":
            if last and last["kind"] == "walk":
                last["hops"].append(hop)
            else:
                groups.append({"kind": "walk", "hops": [hop]})
            continue
        # meme train si meme groupe et au moins un terminus en commun.
        # Le 2e test sert pour la V2 : Brochant -> Guy Moquet c'est la meme ligne 13 mais il
        # faut changer de train a La Fourche
        if last and last["kind"] == "ride" and last["group"] == hop["group"]:
            common = [h for h in last["headsigns"] if h in hop["headsigns"]]
            if common:
                last["headsigns"] = common
                last["hops"].append(hop)
                continue
        groups.append({"kind": "ride", "group": hop["group"], "route": hop["route"],
                       "headsigns": list(hop["headsigns"]), "hops": [hop]})
    return groups


def make_ride(net, group, day, wait):
    hops = group["hops"]
    route = group["route"]
    stops = [dict(net.station_ref(hops[0]["from_station"], route), time=iso_at(day, hops[0]["dep"]))]
    coords = []
    for h in hops:
        stops.append(dict(net.station_ref(h["to_station"], route), time=iso_at(day, h["arr"])))
        segment = net.segment_coords(h["from_station"], h["to_station"], h["route"])
        if coords:
            segment = segment[1:]
        coords += segment
    return {
        "type": "ride",
        "line": net.line_ref(group["route"]),
        "direction": " / ".join(group["headsigns"][:2]),
        "from": net.station_ref(hops[0]["from_station"]),
        "to": net.station_ref(hops[-1]["to_station"]),
        "departure": iso_at(day, hops[0]["dep"]),
        "arrival": iso_at(day, hops[-1]["arr"]),
        "wait": wait,
        "duration": hops[-1]["arr"] - hops[0]["dep"],
        "num_stops": len(hops),
        "stops": stops,
        "coordinates": coords,
    }


def build_itinerary(net, hops, day, t_ready, version, mode, requested, service_date, warnings,
                    from_station, to_station):
    # t_ready = l'heure a laquelle la personne est sur le quai
    steps = []
    clock = t_ready
    prev_ride = None
    walk_time = 0
    walk_from = None

    for group in group_hops(hops):
        if group["kind"] == "walk":
            for h in group["hops"]:
                walk_time += h["arr"] - h["dep"]
                if walk_from is None:
                    # V3 : la marche va de quai a quai ; V2 : de station a station
                    walk_from = h.get("from_station") or net.platforms[h["from"]]["station"]
            clock = group["hops"][-1]["arr"]
            continue

        ride = make_ride(net, group, day, wait=group["hops"][0]["dep"] - clock)
        if prev_ride or walk_from:
            steps.append({
                "type": "transfer",
                "station": prev_ride["to"] if prev_ride else net.station_ref(walk_from),
                "to_station": ride["from"],
                "from_line": prev_ride["line"] if prev_ride else None,
                "to_line": ride["line"],
                "walk": walk_time,
                "wait": ride["wait"],
            })
        steps.append(ride)
        prev_ride = ride
        walk_time = 0
        walk_from = None
        clock = group["hops"][-1]["arr"]

    if walk_from is not None:
        # le trajet finit a pied, ou se fait entierement a pied (Chatelet -> Chatelet - Les Halles)
        steps.append({
            "type": "transfer",
            "station": prev_ride["to"] if prev_ride else net.station_ref(walk_from),
            "to_station": net.station_ref(to_station),
            "from_line": prev_ride["line"] if prev_ride else None,
            "to_line": None,
            "walk": walk_time,
            "wait": 0,
        })
    if not steps:
        raise RouteError("no_route", "Aucun trajet trouvé.")

    rides = [s for s in steps if s["type"] == "ride"]

    t_arr = hops[-1]["arr"]
    result = {
        "version": version,
        "mode": mode,
        "from": net.station_ref(from_station),
        "to": net.station_ref(to_station),
        "requested": requested,
        "service_date": service_date.isoformat(),
        "warnings": warnings,
        "departure": iso_at(day, t_ready),
        "arrival": iso_at(day, t_arr),
        "duration": t_arr - t_ready,
        "transfers": max(len(rides) - 1, 0),
        "waiting": sum(s["wait"] for s in rides),
        "walking": sum(s["walk"] for s in steps if s["type"] == "transfer"),
        "in_vehicle": sum(s["duration"] for s in rides),
        "steps": steps,
    }
    result["description"] = describe(result, t_ready, t_arr)
    return result


def describe(it, t_dep, t_arr):
    # version texte du trajet, demandee pour l'accessibilite (lecteurs d'ecran)
    text = ["Départ de %s à %s, arrivée à %s à %s, soit %s."
            % (it["from"]["name"], hhmm(t_dep), it["to"]["name"], hhmm(t_arr), minutes(it["duration"]))]
    for s in it["steps"]:
        if s["type"] == "ride":
            wait = ""
            if s["wait"] >= 30:
                wait = " après %s d'attente" % minutes(s["wait"])
            plural = "s" if s["num_stops"] > 1 else ""
            text.append("Prendre la ligne %s direction %s%s, de %s à %s (%d arrêt%s)."
                        % (s["line"]["name"], s["direction"], wait, s["from"]["name"], s["to"]["name"],
                           s["num_stops"], plural))
        else:
            walk = " (%s de marche)" % minutes(s["walk"]) if s["walk"] else ""
            if s["station"]["id"] != s["to_station"]["id"]:
                text.append("Rejoindre à pied %s depuis %s%s." % (s["to_station"]["name"], s["station"]["name"], walk))
            else:
                text.append("Correspondance à %s%s." % (s["station"]["name"], walk))
    return " ".join(text)
