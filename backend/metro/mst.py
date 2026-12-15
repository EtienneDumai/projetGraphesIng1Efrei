# Arbre couvrant de poids minimum avec Kruskal.
from metro.heap import MinHeap


class UnionFind:
    # chaque groupe de stations est un arbre, et sa racine sert de nom au groupe

    def __init__(self, nodes):
        self.parent = {u: u for u in nodes}
        self.size = {u: 1 for u in nodes}

    def find(self, u):
        while self.parent[u] != u:
            u = self.parent[u]
        return u

    def union(self, u, v):
        # renvoie False si u et v sont deja dans le meme groupe
        a = self.find(u)
        b = self.find(v)
        if a == b:
            return False
        # on accroche le plus petit sous le plus grand, pour que les arbres restent peu profonds
        if self.size[a] < self.size[b]:
            a, b = b, a
        self.parent[b] = a
        self.size[a] += self.size[b]
        return True


def kruskal(nodes, edges):
    # renvoie les aretes dans l'ordre ou on les choisit, le front s'en sert pour l'animation
    heap = MinHeap()
    for e in edges:
        heap.push(e["duration"], e)

    groups = UnionFind(nodes)
    tree = []
    while len(heap) > 0 and len(tree) < len(nodes) - 1:
        _, e = heap.pop()
        if groups.union(e["u"], e["v"]):  # sinon l'arete ferait un cycle
            tree.append(e)
    return tree


def minimum_spanning_tree(net):
    tree = kruskal(net.stations, net.undirected_edges())

    total = 0
    edges = []
    for e in tree:
        total += e["duration"]
        edges.append({"u": e["u"], "v": e["v"], "line": e["line"], "duration": e["duration"],
                      "coordinates": net.segment_coords(e["u"], e["v"], e["line"])})

    return {
        "algorithm": "Kruskal",
        "stations": len(net.stations),
        "spanning": len(tree) == len(net.stations) - 1,  # False si le reseau n'est pas connexe
        "total_weight": total,
        "edges": edges,
    }
