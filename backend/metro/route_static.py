"""Itinéraire V2 : Dijkstra sur le graphe statique (nœud = station commerciale).

Poids d'une arête = durée en secondes entre deux stations (médiane GTFS + 10 s d'arrêt).
Comme le demande le sujet en V2 : pas d'horaires, correspondances à 0 s.
Complexité : O((V + E) log V) avec le tas binaire de metro/heap.py.
"""

from __future__ import annotations

from datetime import datetime

from metro.heap import MinHeap
from metro.itinerary import RouteError, build_itinerary
from metro.network import MetroNetwork


def static_adjacency(net: MetroNetwork) -> dict[str, list[dict]]:
    """Liste d'adjacence orientée : station -> arêtes sortantes (une par ligne)."""
    adj: dict[str, list[dict]] = {sid: [] for sid in net.stations}
    for e in net.edges:
        adj[e["from"]].append(e)
    return adj


def dijkstra_static(adj: dict[str, list[dict]], source: str, target: str | None = None):
    """Distances minimales depuis `source`.

    Priorité = (durée, nb de changements de ligne) : à durée égale on préfère le trajet avec
    le moins de changements (critère secondaire). Renvoie (dist, parent) où parent[v] est
    l'arête utilisée pour atteindre v.
    """
    dist: dict[str, tuple[int, int]] = {source: (0, 0)}
    parent: dict[str, dict | None] = {source: None}
    done: set[str] = set()
    heap: MinHeap[str] = MinHeap()
    heap.push((0, 0), source)
    while heap:
        (d, changes), u = heap.pop()
        if u in done:
            continue                      # entrée périmée (on a déjà trouvé mieux)
        done.add(u)
        if u == target:
            break
        line_in = parent[u]["line"] if parent[u] else None
        for e in adj[u]:
            v = e["to"]
            if v in done:
                continue
            cand = (d + e["duration"], changes + (1 if line_in and e["line"] != line_in else 0))
            if v not in dist or cand < dist[v]:
                dist[v] = cand
                parent[v] = e
                heap.push(cand, v)
    return dist, parent


def plan_static(net: MetroNetwork, origin: str, destination: str, when: datetime,
                mode: str = "depart", adj: dict | None = None) -> dict:
    src, dst = net.resolve_station(origin), net.resolve_station(destination)
    if src == dst:
        raise RouteError("same_station", "Le départ et l'arrivée sont la même station.", 422)
    adj = adj or static_adjacency(net)
    dist, parent = dijkstra_static(adj, src, dst)
    if dst not in dist:
        raise RouteError("no_route", f"Aucun chemin entre {net.stations[src]['name']} et "
                                     f"{net.stations[dst]['name']}.")
    path: list[dict] = []
    v = dst
    while parent[v] is not None:
        path.append(parent[v])
        v = parent[v]["from"]
    path.reverse()

    total = dist[dst][0]
    midnight_offset = when.hour * 3600 + when.minute * 60 + when.second
    t0 = midnight_offset if mode == "depart" else midnight_offset - total
    hops, t = [], t0
    for e in path:
        hops.append({"kind": "ride", "from_station": e["from"], "to_station": e["to"], "route": e["line"],
                     "group": e["line"], "headsigns": e["headsigns"], "dep": t, "arr": t + e["duration"]})
        t += e["duration"]
    return build_itinerary(net, hops, day=when.date(), t_ready=t0, version=2, mode=mode,
                           requested=when.isoformat(timespec="seconds"), service_date=when.date(),
                           warnings=[], from_station=src, to_station=dst)
