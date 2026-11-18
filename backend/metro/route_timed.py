"""Itinéraire V3 : Dijkstra dépendant du temps sur le graphe horaire (nœud = quai d'une ligne).

On ne minimise pas une somme de poids fixes mais l'HEURE D'ARRIVÉE. En étant sur le quai u à
l'heure t, emprunter l'arête (u, v) fait arriver en v à :

    arr(u, v, t) = min { a(d) : d ∈ D(u, v), d >= t }

où D(u, v) est la liste triée des départs du jour (recherche du prochain départ par dichotomie).
Une correspondance à pied u -> v coûte son temps minimal (transfers.txt) : arr = t + τ(u, v).
Ces fonctions sont croissantes en t (partir plus tard ne fait jamais arriver plus tôt), donc
Dijkstra reste exact : le premier quai d'arrivée sorti du tas donne l'heure d'arrivée optimale.

Bonus « arriver avant » : même algorithme à rebours depuis l'arrivée, sur le graphe inversé, en
MAXIMISANT l'heure de départ. On obtient le départ le plus tardif T*, puis on relance la recherche
à l'endroit depuis T* pour obtenir un trajet propre (arrivée la plus tôt possible à partir de T*).

Requête « partir à t » = 3 passes, toutes en O((V + E) log V) :
  1. au plus tôt depuis t            -> heure d'arrivée optimale A ;
  2. à rebours « arriver avant A »   -> départ le plus tardif T* (même arrivée, on part plus tard) ;
  3. au plus tôt depuis T*           -> le trajet affiché.
Sans les passes 2-3, Dijkstra peut proposer de partir tôt pour attendre ailleurs (ex. marcher
jusqu'à la station voisine pour y attendre le même train) : même arrivée, mais trajet absurde.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from metro.heap import MinHeap
from metro.itinerary import PARIS, RouteError, build_itinerary, hhmm
from metro.network import MetroNetwork
from metro.timetable import DaySchedule

LONG_WAIT = 30 * 60


def earliest_arrival(net: MetroNetwork, day: DaySchedule, sources: list[str], t0: int, targets: set[str]):
    """Dijkstra « au plus tôt ». Label d'un quai = (heure d'arrivée, nb de montées, secondes de marche) :
    l'heure d'arrivée est le critère minimisé ; les deux autres départagent les égalités
    (ex. ne pas marcher jusqu'à la station voisine pour attendre le même train).

    Renvoie (quai cible atteint ou None, labels, parents).
    parent[v] = ("ride", EdgeSchedule, indice du passage) | ("walk", u, durée) | None (source).
    """
    label: dict[str, tuple[int, int, int]] = {}
    parent: dict[str, tuple | None] = {}
    trip_in: dict[str, int | None] = {}     # train dans lequel on est arrivé en v (None = à pied / départ)
    done: set[str] = set()
    heap: MinHeap[str] = MinHeap()

    def relax(v: str, cand: tuple[int, int, int], how: tuple | None, trip: int | None) -> None:
        if v not in done and (v not in label or cand < label[v]):
            label[v], parent[v], trip_in[v] = cand, how, trip
            heap.push(cand, v)

    for q in sources:
        relax(q, (t0, 0, 0), None, None)

    while heap:
        (t, boardings, walked), u = heap.pop()
        if u in done:
            continue
        done.add(u)
        if u in targets:
            return u, label, parent
        for es in day.out_edges.get(u, ()):
            i = es.next_departure(t)                 # dichotomie sur D(u, v)
            if i is None:
                continue                             # plus de départ ce jour-là
            trip = es.trips[i]
            relax(es.v, (es.arrs[i], boardings + (trip != trip_in[u]), walked), ("ride", es, i), trip)
        for v, dur in net.transfers_out.get(u, ()):
            relax(v, (t + dur, boardings, walked + dur), ("walk", u, dur), None)
    return None, label, parent


def latest_departure(net: MetroNetwork, day: DaySchedule, targets: list[str], deadline: int,
                     sources: set[str]) -> tuple[str | None, int | None]:
    """Dijkstra à rebours : pour chaque quai, heure de départ la plus TARDIVE permettant d'atteindre
    l'arrivée avant `deadline`. On utilise le même tas min avec la priorité -heure."""
    latest: dict[str, int] = {}
    done: set[str] = set()
    heap: MinHeap[str] = MinHeap()

    def relax(u: str, t: int) -> None:
        if u not in done and (u not in latest or t > latest[u]):
            latest[u] = t
            heap.push(-t, u)

    for q in targets:
        relax(q, deadline)
    while heap:
        neg_t, v = heap.pop()
        if v in done:
            continue
        done.add(v)
        t = -neg_t
        if v in sources:
            return v, t
        for es in day.in_edges.get(v, ()):
            i = es.last_departure(t)                 # dernier train arrivant en v avant t
            if i is not None:
                relax(es.u, es.deps[i])
        for u, dur in net.transfers_in.get(v, ()):
            relax(u, t - dur)
    return None, None


def _hops(net: MetroNetwork, tt, target: str, label: dict, parent: dict) -> list[dict]:
    hops: list[dict] = []
    v = target
    while parent[v] is not None:
        how = parent[v]
        if how[0] == "ride":
            es, i = how[1], how[2]
            info = tt.trip_info(es.trips[i])
            hops.append({"kind": "ride", "from_station": net.platforms[es.u]["station"],
                         "to_station": net.platforms[es.v]["station"], "from": es.u, "to": es.v,
                         "route": info["route"], "group": es.trips[i], "headsigns": [info["headsign"]],
                         "dep": es.deps[i], "arr": es.arrs[i]})
            v = es.u
        else:
            u, dur = how[1], how[2]
            t_u = label[u][0]
            hops.append({"kind": "walk", "from": u, "to": v, "dep": t_u, "arr": t_u + dur})
            v = u
    hops.reverse()
    return hops


def to_paris(when: datetime) -> datetime:
    """Heure locale de Paris (une heure sans fuseau est supposée déjà à l'heure de Paris)."""
    return when.replace(tzinfo=PARIS) if when.tzinfo is None else when.astimezone(PARIS)


def plan_timed(net: MetroNetwork, origin: str, destination: str, when: datetime, mode: str = "depart") -> dict:
    if mode not in ("depart", "arrivee"):
        raise RouteError("bad_mode", "mode doit valoir 'depart' ou 'arrivee'.", 422)
    src, dst = net.resolve_station(origin), net.resolve_station(destination)
    if src == dst:
        raise RouteError("same_station", "Le départ et l'arrivée sont la même station.", 422)
    when = to_paris(when)
    req_day = when.date()
    t_req = when.hour * 3600 + when.minute * 60 + when.second
    tt = net.timetable
    service_day, warning = tt.resolve_date(req_day)
    warnings = [warning] if warning else []
    day = tt.day(service_day)
    src_q, dst_q = net.stations[src]["platforms"], net.stations[dst]["platforms"]
    src_name, dst_name = net.stations[src]["name"], net.stations[dst]["name"]

    if mode == "depart":
        # 1) heure d'arrivée au plus tôt A en partant à t_req
        target, label, _ = earliest_arrival(net, day, src_q, t_req, set(dst_q))
        if target is None:
            nxt = tt.day(service_day + timedelta(days=1)).first_departure_from(src_q, after=3 * 3600)
            hint = f" Premier métro le lendemain vers {hhmm(nxt)}." if nxt is not None else ""
            raise RouteError("no_service", f"Plus de métro de {src_name} vers {dst_name} après "
                                           f"{hhmm(t_req)} : fin de service.{hint}")
        deadline = label[target][0]
        t_ready = t_req
    else:
        deadline = t_req
        t_ready = None

    # 2) départ le plus tardif T* qui arrive encore avant `deadline` (= « arriver avant »).
    #    En mode départ, cela évite de partir tôt pour attendre ailleurs (ex. marcher jusqu'à la
    #    station voisine pour y attendre le même train) : même arrivée, moins de temps perdu.
    q, t_star = latest_departure(net, day, dst_q, deadline, set(src_q))
    if q is None:
        raise RouteError("no_service", f"Impossible d'arriver à {dst_name} avant {hhmm(t_req)} : "
                                       f"aucun métro ne permet ce trajet à cette heure-là.")
    if t_ready is None:
        t_ready = t_star

    # 3) trajet effectif : arrivée au plus tôt en partant à T* (arrive au plus tard à `deadline`).
    target, label, parent = earliest_arrival(net, day, src_q, t_star, set(dst_q))
    hops = _hops(net, tt, target, label, parent)
    first_dep = next(h["dep"] for h in hops if h["kind"] == "ride")
    if mode == "depart" and first_dep - t_req >= LONG_WAIT:
        warnings.append(f"Pas de métro avant {hhmm(first_dep)} à {src_name}.")
    return build_itinerary(net, hops, day=req_day, t_ready=t_ready, version=3, mode=mode,
                           requested=when.isoformat(timespec="seconds"), service_date=service_day,
                           warnings=warnings, from_station=src, to_station=dst)
