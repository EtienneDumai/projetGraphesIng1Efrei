# Itineraire V2 : Dijkstra classique sur les stations.
# Poids = duree en secondes, pas d'horaires, correspondances gratuites (c'est ce que demande le sujet).
# Avec plusieurs modes (metro + RER...), on ajoute les marches entre stations differentes
# (Chatelet -> Chatelet-Les Halles), sinon le metro et le RER ne seraient pas relies.
from metro.heap import MinHeap
from metro.itinerary import RouteError, build_itinerary


def static_adjacency(net):
    adj = {sid: [] for sid in net.stations}
    for e in net.edges:
        adj[e["from"]].append(e)
    if len(net.modes) > 1:
        for w in net.walks:
            adj[w["from"]].append({"from": w["from"], "to": w["to"], "line": None, "walk": True,
                                   "duration": w["duration"]})
    return adj


def dijkstra_static(adj, source, target=None, trace=None):
    # trace : si c'est une liste, on y ajoute chaque station dans l'ordre ou elle sort du tas
    # priorite = (duree, nb de changements de ligne) : a duree egale on prend
    # le chemin avec le moins de changements
    dist = {source: (0, 0)}
    parent = {source: None}
    visited = set()
    heap = MinHeap()
    heap.push((0, 0), source)

    while len(heap) > 0:
        (d, changes), u = heap.pop()
        if u in visited:
            continue
        visited.add(u)
        if trace is not None:
            e = parent[u]
            trace.append({"id": u, "from": e["from"] if e else None, "line": e["line"] if e else None,
                          "cost": d})
        if u == target:
            break
        line_in = parent[u]["line"] if parent[u] else None
        for e in adj[u]:
            v = e["to"]
            if v in visited:
                continue
            new_changes = changes
            if line_in and e["line"] != line_in:
                new_changes += 1
            new = (d + e["duration"], new_changes)
            if v not in dist or new < dist[v]:
                dist[v] = new
                parent[v] = e
                heap.push(new, v)
    return dist, parent


def filter_adjacency(net, adj, modes):
    # on garde les marches et les aretes des modes choisis
    return {u: [e for e in edges if e.get("walk") or net.line_mode(e["line"]) in modes] for u, edges in adj.items()}


def plan_static(net, origin, destination, when, mode="depart", adj=None, trace=False, modes=None):
    src = net.resolve_station(origin)
    dst = net.resolve_station(destination)
    if src == dst:
        raise RouteError("same_station", "Le départ et l'arrivée sont la même station.", 422)
    if adj is None:
        adj = static_adjacency(net)
    if modes:
        adj = filter_adjacency(net, adj, modes)

    settled = [] if trace else None
    dist, parent = dijkstra_static(adj, src, dst, settled)
    if dst not in dist:
        msg = "Aucun chemin entre %s et %s." % (net.stations[src]["name"], net.stations[dst]["name"])
        if modes:
            msg += " Essayez d'autoriser plus de modes de transport."
        raise RouteError("no_route", msg)

    # on remonte les parents pour avoir le chemin
    path = []
    v = dst
    while parent[v] is not None:
        path.append(parent[v])
        v = parent[v]["from"]
    path.reverse()

    total = dist[dst][0]
    t = when.hour * 3600 + when.minute * 60 + when.second
    if mode == "arrivee":
        t = t - total
    start = t
    hops = []
    for e in path:
        if e.get("walk"):
            hops.append({"kind": "walk", "from_station": e["from"], "to_station": e["to"],
                         "dep": t, "arr": t + e["duration"]})
        else:
            hops.append({"kind": "ride", "from_station": e["from"], "to_station": e["to"], "route": e["line"],
                         "group": e["line"], "headsigns": e["headsigns"], "dep": t, "arr": t + e["duration"]})
        t += e["duration"]

    result = build_itinerary(net, hops, day=when.date(), t_ready=start, version=2, mode=mode,
                             requested=when.isoformat(timespec="seconds"), service_date=when.date(),
                             warnings=[], from_station=src, to_station=dst)
    if trace:
        result["trace"] = {"algorithm": "Dijkstra V2 : un nœud = une station, poids = durée moyenne",
                           "nodes": "station", "settled": settled}
    return result
