"""Contrôles sur les vraies données (ignorés si backend/data/ n'a pas été généré).

Le test le plus important compare notre Dijkstra dépendant du temps à un algorithme écrit
indépendamment (Connection Scan Algorithm) sur des requêtes aléatoires : ils doivent trouver
exactement la même heure d'arrivée.
"""

import random
from datetime import date

import pytest

from metro.route_timed import earliest_arrival

DAY = date.fromisoformat  # alias lisible


def test_sixteen_metro_lines(real_net):
    names = {l["name"] for l in real_net.lines.values()}
    assert {"1", "2", "3", "3bis", "4", "5", "6", "7", "7bis", "8", "9", "10", "11", "12", "13", "14"} <= names


def test_every_station_has_an_edge(real_net):
    """Parade du risque « branchements mal gérés » : aucune station orpheline."""
    touched = {e["from"] for e in real_net.edges} | {e["to"] for e in real_net.edges}
    orphans = [real_net.stations[s]["name"] for s in real_net.stations if s not in touched]
    assert orphans == []


@pytest.mark.parametrize("line, fork, branches", [
    ("7", "Maison Blanche", {"Le Kremlin-Bicêtre", "Porte d'Italie"}),
    ("13", "La Fourche", {"Brochant", "Guy Môquet"}),
])
def test_branches(real_net, line, fork, branches):
    rid = next(r for r, l in real_net.lines.items() if l["name"] == line)
    fork_id = real_net.resolve_station(fork)
    out = {real_net.stations[e["to"]]["name"] for e in real_net.edges if e["line"] == rid and e["from"] == fork_id}
    assert branches <= out


def test_durations_are_plausible(real_net):
    for e in real_net.edges:
        assert 30 <= e["duration"] <= 400, e


def connection_scan(net, day, sources, t0, targets):
    """Référence indépendante : parcours des connexions triées par heure de départ."""
    conns = sorted((es.deps[i], es.arrs[i], es.u, es.v, es.trips[i])
                   for edges in day.out_edges.values() for es in edges for i in range(len(es.deps)))
    INF = float("inf")
    ea = {q: t0 for q in sources}
    boarded = set()

    def improve(q, t):
        stack = [(q, t)]
        while stack:
            x, tx = stack.pop()
            if tx < ea.get(x, INF):
                ea[x] = tx
                stack.extend((y, tx + d) for y, d in net.transfers_out.get(x, ()))

    for q in list(sources):
        for y, d in net.transfers_out.get(q, ()):
            improve(y, t0 + d)
    for dep, arr, u, v, trip in conns:
        if dep < t0:
            continue
        if trip in boarded or ea.get(u, INF) <= dep:
            boarded.add(trip)
            if arr < ea.get(v, INF):
                improve(v, arr)
    return min((ea.get(q, INF) for q in targets), default=INF)


def test_dijkstra_matches_connection_scan(real_net):
    tt = real_net.timetable
    day = tt.day(tt.feed_start + (tt.feed_end - tt.feed_start) // 2)
    rng = random.Random(42)
    ids = sorted(real_net.stations)
    for _ in range(25):
        a, b = rng.sample(ids, 2)
        t0 = rng.randrange(5 * 3600, 24 * 3600)
        src, dst = real_net.stations[a]["platforms"], set(real_net.stations[b]["platforms"])
        target, label, _ = earliest_arrival(real_net, day, src, t0, dst)
        ours = label[target][0] if target else float("inf")
        assert ours == connection_scan(real_net, day, src, t0, dst), (a, b, t0)
