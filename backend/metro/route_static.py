# Itineraire V2 : Dijkstra classique sur les stations.
# Poids = duree en secondes, pas d'horaires, correspondances gratuites (c'est ce que demande le sujet).
# Avec plusieurs modes (metro + RER...), on ajoute les marches entre stations differentes
# (Chatelet -> Chatelet-Les Halles), sinon le metro et le RER ne seraient pas relies.
from metro.heap import MinHeap
from metro.itinerary import RouteError, build_itinerary, check_accessible, no_accessible_route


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


def dijkstra_accessible(net, adj, source, target, trace=None):
    # Option fauteuil : on ne peut monter dans une ligne, ou en descendre, que si le quai de cette
    # ligne est accessible dans la station (net.is_accessible(station, ligne)). Rester dans le train est
    # toujours permis. Le chemin possible depend donc de la ligne sur laquelle on arrive :
    # un sommet = (station, ligne actuelle) au lieu d'une simple station, comme les quais du V3.
    # ligne None = pas encore dans un train (au depart, ou juste apres une marche).
    # renvoie (liste des aretes du chemin, duree totale), ou (None, None) s'il n'y a pas de trajet
    start = (source, None)
    dist = {start: (0, 0)}
    parent = {start: None}  # etat -> (etat precedent, arete prise)
    visited = set()
    traced = set()
    heap = MinHeap()
    heap.push((0, 0), start)

    while len(heap) > 0:
        (d, changes), state = heap.pop()
        if state in visited:
            continue
        visited.add(state)
        u, line_in = state
        if trace is not None and u not in traced:
            traced.add(u)
            e = parent[state][1] if parent[state] else None
            trace.append({"id": u, "from": e["from"] if e else None, "line": e["line"] if e else None,
                          "cost": d})
        if u == target and (line_in is None or net.is_accessible(u, line_in)):  # on peut descendre ici
            path = []
            while parent[state] is not None:
                state, e = parent[state]
                path.append(e)
            path.reverse()
            return path, d

        can_leave = line_in is None or net.is_accessible(u, line_in)  # descendre du train ici ?
        for e in adj[u]:
            if e.get("walk"):
                # marche vers une autre station : il faut pouvoir descendre ici, et que l'autre soit accessible
                if not (can_leave and net.is_accessible(e["to"])):
                    continue
                nxt = (e["to"], None)
                new_changes = changes + (1 if line_in else 0)
            elif e["line"] == line_in:
                nxt = (e["to"], e["line"])  # on reste dans le meme train
                new_changes = changes
            else:
                # on monte dans une autre ligne (ou dans la premiere) : descendre ici, puis monter sur ce quai
                if not (can_leave and net.is_accessible(u, e["line"])):
                    continue
                nxt = (e["to"], e["line"])
                new_changes = changes + (1 if line_in else 0)
            if nxt in visited:
                continue
            new = (d + e["duration"], new_changes)
            if nxt not in dist or new < dist[nxt]:
                dist[nxt] = new
                parent[nxt] = (state, e)
                heap.push(new, nxt)
    return None, None


def filter_adjacency(net, adj, modes):
    # on garde les marches et les aretes des modes choisis
    return {u: [e for e in edges if e.get("walk") or net.line_mode(e["line"]) in modes] for u, edges in adj.items()}


def plan_static(net, origin, destination, when, mode="depart", adj=None, trace=False, modes=None,
                accessible=False):
    src = net.resolve_station(origin)
    dst = net.resolve_station(destination)
    if src == dst:
        raise RouteError("same_station", "Le départ et l'arrivée sont la même station.", 422)
    if adj is None:
        adj = static_adjacency(net)
    if modes:
        adj = filter_adjacency(net, adj, modes)

    settled = [] if trace else None
    if accessible:
        check_accessible(net, src, dst)
        path, total = dijkstra_accessible(net, adj, src, dst, settled)
        if path is None:
            raise no_accessible_route(net, src, dst)
    else:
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
        result["trace"] = {"algorithm": "Dijkstra V2 : un nœud = une station, poids = durée médiane",
                           "nodes": "station", "settled": settled}
    return result
