# Itineraire V2 : Dijkstra classique sur les stations.
# Poids = duree en secondes, pas d'horaires, correspondances gratuites (c'est ce que demande le sujet)
from metro.heap import MinHeap
from metro.itinerary import RouteError, build_itinerary


def static_adjacency(net):
    adj = {sid: [] for sid in net.stations}
    for e in net.edges:
        adj[e["from"]].append(e)
    return adj


def dijkstra_static(adj, source, target=None):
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


def plan_static(net, origin, destination, when, mode="depart", adj=None):
    src = net.resolve_station(origin)
    dst = net.resolve_station(destination)
    if src == dst:
        raise RouteError("same_station", "Le départ et l'arrivée sont la même station.", 422)
    if adj is None:
        adj = static_adjacency(net)

    dist, parent = dijkstra_static(adj, src, dst)
    if dst not in dist:
        raise RouteError("no_route", "Aucun chemin entre %s et %s."
                         % (net.stations[src]["name"], net.stations[dst]["name"]))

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
        hops.append({"kind": "ride", "from_station": e["from"], "to_station": e["to"], "route": e["line"],
                     "group": e["line"], "headsigns": e["headsigns"], "dep": t, "arr": t + e["duration"]})
        t += e["duration"]

    return build_itinerary(net, hops, day=when.date(), t_ready=start, version=2, mode=mode,
                           requested=when.isoformat(timespec="seconds"), service_date=when.date(),
                           warnings=[], from_station=src, to_station=dst)
