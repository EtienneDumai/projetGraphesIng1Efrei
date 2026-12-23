# Itineraire V3 : Dijkstra dependant du temps, les noeuds sont les quais.
#
# La difference avec un Dijkstra normal : on ne somme pas des poids, on garde l'heure a laquelle
# on arrive sur chaque quai. Pour une arete u -> v, si je suis en u a l'heure t, j'arrive en v
# a l'heure d'arrivee du prochain train apres t (dichotomie dans timetable.py).
# Une correspondance a pied coute le temps de transfers.txt.
#
# Ca marche parce que partir plus tard ne fait jamais arriver plus tot. Donc le premier quai
# d'arrivee qui sort du tas a forcement la meilleure heure.
#
# "Arriver avant" = la meme chose a l'envers, en cherchant le depart le plus tard possible.
from datetime import timedelta

from metro.heap import MinHeap
from metro.itinerary import PARIS, RouteError, build_itinerary, check_accessible, hhmm, no_accessible_route


def transfer_allowed(net, u, v, accessible):
    # option fauteuil : une correspondance (changer de quai a pied) seulement entre deux quais accessibles.
    # Rester dans le train ne pose pas de probleme, meme a un quai non accessible.
    if not accessible:
        return True
    return net.platform_accessible(u) and net.platform_accessible(v)


def earliest_arrival(net, day, sources, t0, targets, trace=None, modes=None, accessible=False):
    # label d'un quai = (heure d'arrivee, nb de trains pris, temps de marche)
    # c'est l'heure qu'on minimise, le reste sert juste en cas d'egalite.
    # renvoie (quai d'arrivee trouve ou None, labels, parents)
    label = {}
    parent = {}
    train = {}  # le train dans lequel on est arrive sur le quai (None = a pied ou depart)
    visited = set()
    heap = MinHeap()

    for q in sources:
        label[q] = (t0, 0, 0)
        parent[q] = None
        train[q] = None
        heap.push(label[q], q)

    while len(heap) > 0:
        (t, nb_trains, walked), u = heap.pop()
        if u in visited:
            continue
        visited.add(u)
        if trace is not None:
            trace.append((u, parent[u], t))
        if u in targets:
            return u, label, parent

        # prendre un train vers le quai suivant
        for edge in day.out_edges.get(u, []):
            if modes and edge.mode not in modes:
                continue
            i = edge.next_departure(t)
            if i is None:
                continue  # plus de train aujourd'hui
            trip = edge.trips[i]
            n = nb_trains if trip == train[u] else nb_trains + 1
            new = (edge.arrs[i], n, walked)
            v = edge.v
            if v not in visited and (v not in label or new < label[v]):
                label[v] = new
                parent[v] = ("ride", edge, i)
                train[v] = trip
                heap.push(new, v)

        # correspondance a pied vers un autre quai
        for v, duration in net.transfers_out.get(u, []):
            if not transfer_allowed(net, u, v, accessible):
                continue
            new = (t + duration, nb_trains, walked + duration)
            if v not in visited and (v not in label or new < label[v]):
                label[v] = new
                parent[v] = ("walk", u, duration)
                train[v] = None
                heap.push(new, v)

    return None, label, parent


def latest_departure(net, day, targets, deadline, sources, modes=None, accessible=False):
    # Dijkstra a l'envers depuis l'arrivee. On veut l'heure de depart la plus tardive, et notre
    # tas sort le minimum : on y range donc -heure
    latest = {}
    visited = set()
    heap = MinHeap()
    for q in targets:
        latest[q] = deadline
        heap.push(-deadline, q)

    while len(heap) > 0:
        neg_t, v = heap.pop()
        if v in visited:
            continue
        visited.add(v)
        t = -neg_t
        if v in sources:
            return v, t

        for edge in day.in_edges.get(v, []):
            if modes and edge.mode not in modes:
                continue
            i = edge.last_departure(t)  # dernier train qui arrive en v avant t
            if i is None:
                continue
            u = edge.u
            if u not in visited and (u not in latest or edge.deps[i] > latest[u]):
                latest[u] = edge.deps[i]
                heap.push(-edge.deps[i], u)

        for u, duration in net.transfers_in.get(v, []):
            if not transfer_allowed(net, u, v, accessible):
                continue
            if u not in visited and (u not in latest or t - duration > latest[u]):
                latest[u] = t - duration
                heap.push(-(t - duration), u)

    return None, None


def path_to_hops(net, target, label, parent):
    tt = net.timetable
    hops = []
    v = target
    while parent[v] is not None:
        if parent[v][0] == "ride":
            _, edge, i = parent[v]
            info = tt.trip_info(edge.trips[i])
            hops.append({"kind": "ride",
                         "from_station": net.platforms[edge.u]["station"],
                         "to_station": net.platforms[edge.v]["station"],
                         "from": edge.u, "to": edge.v,
                         "route": info["route"], "group": edge.trips[i], "headsigns": [info["headsign"]],
                         "dep": edge.deps[i], "arr": edge.arrs[i]})
            v = edge.u
        else:
            _, u, duration = parent[v]
            hops.append({"kind": "walk", "from": u, "to": v, "dep": label[u][0], "arr": label[u][0] + duration})
            v = u
    hops.reverse()
    return hops


def to_paris(when):
    # une date sans fuseau est consideree comme deja a l'heure de Paris
    if when.tzinfo is None:
        return when.replace(tzinfo=PARIS)
    return when.astimezone(PARIS)


def no_more_departures(net, service_day, src, dst, t_req):
    # erreur "fin de service", avec l'heure du premier depart du lendemain si on la trouve
    metro_only = net.modes == ["metro"]
    tomorrow = net.timetable.day(service_day + timedelta(days=1))
    first = tomorrow.first_departure_from(net.stations[src]["platforms"], after=3 * 3600)
    msg = "%s de %s vers %s après %s : fin de service." % (
        "Plus de métro" if metro_only else "Plus aucun départ",
        net.stations[src]["name"], net.stations[dst]["name"], hhmm(t_req))
    if first is not None:
        msg += " %s le lendemain vers %s." % ("Premier métro" if metro_only else "Premier départ", hhmm(first))
    return RouteError("no_service", msg)


def plan_timed(net, origin, destination, when, mode="depart", trace=False, modes=None, accessible=False):
    if mode not in ("depart", "arrivee"):
        raise RouteError("bad_mode", "mode doit valoir depart ou arrivee.", 422)
    src = net.resolve_station(origin)
    dst = net.resolve_station(destination)
    if src == dst:
        raise RouteError("same_station", "Le départ et l'arrivée sont la même station.", 422)
    if accessible:
        check_accessible(net, src, dst)

    when = to_paris(when)
    t_req = when.hour * 3600 + when.minute * 60 + when.second
    tt = net.timetable
    service_day, warning = tt.resolve_date(when.date())
    warnings = [warning] if warning else []
    day = tt.day(service_day)
    src_quays = net.stations[src]["platforms"]
    dst_quays = net.stations[dst]["platforms"]
    if accessible:  # on ne monte et ne descend qu'a un quai accessible
        src_quays = [q for q in src_quays if net.platform_accessible(q)]
        dst_quays = [q for q in dst_quays if net.platform_accessible(q)]
    src_name = net.stations[src]["name"]
    dst_name = net.stations[dst]["name"]
    metro_only = net.modes == ["metro"]  # sinon on ne parle pas de "metro" dans les messages

    if mode == "depart":
        # 1) on cherche la meilleure heure d'arrivee en partant a t_req
        target, label, _ = earliest_arrival(net, day, src_quays, t_req, set(dst_quays), modes=modes,
                                            accessible=accessible)
        # pas de trajet accessible, alors qu'il y en a un sans l'option : c'est l'accessibilite qui bloque
        if target is None and accessible and earliest_arrival(net, day, src_quays, t_req, set(dst_quays),
                                                              modes=modes)[0] is not None:
            raise no_accessible_route(net, src, dst)
        if target is None and modes:
            raise RouteError("no_route", "Aucun trajet de %s vers %s avec les modes de transport choisis."
                             % (src_name, dst_name))
        if target is None:
            raise no_more_departures(net, service_day, src, dst, t_req)
        deadline = label[target][0]
    else:
        deadline = t_req

    # 2) on cherche le depart le plus tard possible qui arrive quand meme a deadline.
    # Sans cette etape, une recherche a 4h depuis Chatelet proposait de marcher jusqu'a
    # Hotel de Ville pour y attendre le premier train de la 11... qui passe a Chatelet juste avant.
    # Meme heure d'arrivee donc Dijkstra trouvait ca tres bien.
    q, t_start = latest_departure(net, day, dst_quays, deadline, set(src_quays), modes=modes,
                                  accessible=accessible)
    if q is None and accessible and latest_departure(net, day, dst_quays, deadline, set(src_quays),
                                                     modes=modes)[0] is not None:
        raise no_accessible_route(net, src, dst)
    if q is None:
        raise RouteError("no_service", "Impossible d'arriver à %s avant %s : %s ne permet ce trajet."
                         % (dst_name, hhmm(t_req), "aucun métro" if metro_only else "aucun transport"))

    # 3) le vrai trajet : au plus tot en partant a t_start
    settled = [] if trace else None
    target, label, parent = earliest_arrival(net, day, src_quays, t_start, set(dst_quays), settled, modes,
                                             accessible)
    hops = path_to_hops(net, target, label, parent)

    t_ready = t_req if mode == "depart" else t_start
    departures = [h["dep"] for h in hops if h["kind"] == "ride"]  # vide si le trajet se fait a pied
    if mode == "depart" and departures and departures[0] - t_req >= 30 * 60:
        pas_de = "Pas de métro" if metro_only else "Pas de départ"
        warnings.append("%s avant %s à %s." % (pas_de, hhmm(departures[0]), src_name))

    result = build_itinerary(net, hops, day=when.date(), t_ready=t_ready, version=3, mode=mode,
                             requested=when.isoformat(timespec="seconds"), service_date=service_day,
                             warnings=warnings, from_station=src, to_station=dst)
    if trace:
        result["trace"] = {"algorithm": "Dijkstra V3 : un nœud = un quai, poids = heure d'arrivée",
                           "nodes": "quai", "settled": trace_to_stations(net, settled, t_start)}
    return result


def trace_to_stations(net, settled, t_start):
    # le Dijkstra V3 travaille sur les quais ; pour la carte on garde le 1er quai atteint de chaque station
    tt = net.timetable
    seen = set()
    result = []
    for q, par, t in settled:
        sid = net.platforms[q]["station"]
        if sid in seen:
            continue
        seen.add(sid)
        came_from, line = None, None
        if par and par[0] == "ride":
            _, edge, i = par
            came_from = net.platforms[edge.u]["station"]
            line = tt.trip_info(edge.trips[i])["route"]
        elif par:
            came_from = net.platforms[par[1]]["station"]
        if came_from == sid:
            came_from = None
        result.append({"id": sid, "from": came_from, "line": line, "cost": t - t_start})
    return result
