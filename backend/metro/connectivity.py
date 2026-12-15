# Connexite du reseau, avec un parcours en largeur (BFS).
#
# Le graphe non oriente donne les composantes connexes. Mais la 10 et la 7bis ont des troncons
# a sens unique, donc on regarde aussi si le graphe oriente est fortement connexe.
from collections import deque


def bfs(adj, start):
    # renvoie les sommets atteints depuis start, dans l'ordre de visite
    visited = {start}
    order = [start]
    queue = deque([start])
    while queue:
        u = queue.popleft()
        for v in adj[u]:
            if v not in visited:
                visited.add(v)
                order.append(v)
                queue.append(v)
    return order


def undirected_adjacency(nodes, edges):
    adj = {u: [] for u in nodes}
    for e in edges:
        adj[e["u"]].append(e["v"])
        adj[e["v"]].append(e["u"])
    return adj


def connected_components(adj):
    # on relance un BFS tant qu'il reste une station pas encore visitee
    visited = set()
    components = []
    for s in adj:
        if s not in visited:
            component = bfs(adj, s)
            visited.update(component)
            components.append(component)
    components.sort(key=len, reverse=True)  # la plus grande en premier
    return components


def reverse_graph(adj):
    reverse = {u: [] for u in adj}
    for u in adj:
        for v in adj[u]:
            reverse[v].append(u)
    return reverse


def is_strongly_connected(adj):
    # si s peut aller partout et que tout le monde peut aller en s, alors on peut toujours
    # faire u -> s -> v. Le 2e test, c'est un BFS sur le graphe retourne
    s = list(adj)[0]
    from_s = bfs(adj, s)
    to_s = bfs(reverse_graph(adj), s)
    return len(from_s) == len(adj) and len(to_s) == len(adj)


def check_connectivity(net, static_adj):
    components = connected_components(undirected_adjacency(net.stations, net.undirected_edges()))

    # static_adj contient les aretes completes, ici on veut juste les voisins
    successors = {}
    for u in static_adj:
        successors[u] = [e["to"] for e in static_adj[u]]

    order = []
    for component in components:
        order += component

    return {
        "algorithm": "BFS",
        "connected": len(components) == 1,
        "strongly_connected": is_strongly_connected(successors),
        "stations": len(net.stations),
        "num_components": len(components),
        "components": components,
        "order": order,
    }
