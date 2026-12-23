# tests de la connexite et de Kruskal

import random

import pytest

from metro.connectivity import check_connectivity, connected_components, is_strongly_connected, undirected_adjacency
from metro.heap import MinHeap
from metro.mst import UnionFind, kruskal, minimum_spanning_tree
from metro.network import MetroNetwork
from metro.route_static import static_adjacency
from tests.conftest import REAL_DATA


def edge(u, v, w):
    return {"u": u, "v": v, "line": "x", "duration": w}


@pytest.fixture(scope="module")
def idf_net():
    if not (REAL_DATA / "idf" / "graph.json").exists():
        pytest.skip("pas de donnees multimodales dans data/idf/")
    return MetroNetwork(REAL_DATA / "idf")


def prim_weight(nodes, edges):
    # autre algo pour verifier : Prim, sans Union-Find. Suppose le graphe connexe
    adj = {u: [] for u in nodes}
    for e in edges:
        adj[e["u"]].append((e["duration"], e["v"]))
        adj[e["v"]].append((e["duration"], e["u"]))
    heap = MinHeap()
    heap.push(0, next(iter(nodes)))
    seen, total = set(), 0
    while len(heap) > 0:
        w, u = heap.pop()
        if u in seen:
            continue
        seen.add(u)
        total += w
        for weight, v in adj[u]:
            if v not in seen:
                heap.push(weight, v)
    assert len(seen) == len(nodes)
    return total


def test_components_of_a_split_graph():
    comps = connected_components(undirected_adjacency("abcdef", [edge("e", "f", 1), edge("a", "b", 1), edge("b", "c", 1)]))
    assert [set(c) for c in comps] == [{"a", "b", "c"}, {"e", "f"}, {"d"}]


def test_strong_connectivity_depends_on_direction():
    assert is_strongly_connected({"a": ["b"], "b": ["c"], "c": ["a"]})
    assert not is_strongly_connected({"a": ["b"], "b": ["c"], "c": []})  # c est un cul-de-sac
    assert not is_strongly_connected({"a": ["b"], "b": ["a"], "c": ["a"]})  # personne ne va en c


def test_union_find():
    sets = UnionFind("abcd")
    assert sets.union("a", "b") and sets.union("c", "d") and sets.union("a", "d")
    assert not sets.union("b", "c")
    assert len({sets.find(x) for x in "abcd"}) == 1


def test_kruskal_order_and_weight():
    # l'arete a-c ferme le triangle abc : elle est refusee alors qu'elle coute moins cher que c-d
    edges = [edge("c", "d", 9), edge("a", "c", 3), edge("a", "b", 1), edge("b", "c", 2)]
    tree = kruskal("abcd", edges)
    assert [(e["u"], e["v"]) for e in tree] == [("a", "b"), ("b", "c"), ("c", "d")]


def test_union_find_compresses_paths():
    sets = UnionFind("abcd")
    # petit graphe de test : une chaine d -> c -> b -> a
    sets.parent.update({"b": "a", "c": "b", "d": "c"})
    assert sets.find("d") == "a"
    assert all(sets.parent[x] == "a" for x in "bcd")  # tout le chemin pointe sur la racine


def test_kruskal_returns_rejected_edges():
    edges = [edge("c", "d", 9), edge("a", "c", 3), edge("a", "b", 1), edge("b", "c", 2)]
    rejected = []
    kruskal("abcd", edges, rejected)
    assert [(e["u"], e["v"]) for e in rejected] == [("a", "c")]


def test_kruskal_gives_a_forest_when_split():
    tree = kruskal("abcd", [edge("a", "b", 1), edge("c", "d", 2)])
    assert len(tree) == 2


def test_kruskal_matches_prim_on_random_graphs():
    rng = random.Random(7)
    for _ in range(50):
        nodes = list(range(30))
        edges = [edge(i, rng.randrange(i), rng.randint(1, 20)) for i in nodes[1:]]
        edges += [edge(*rng.sample(nodes, 2), rng.randint(1, 20)) for _ in range(60)]
        assert sum(e["duration"] for e in kruskal(nodes, edges)) == prim_weight(nodes, edges)


def test_mini_network_is_connected_but_not_strongly(mini_net):
    c = check_connectivity(mini_net, static_adjacency(mini_net))
    assert c["connected"] and c["num_components"] == 1
    assert not c["strongly_connected"]  # aucun train ne part de Delta Sud


@pytest.mark.parametrize("name", ["real_net", "idf_net"])
def test_real_networks(name, request):
    net = request.getfixturevalue(name)
    c = check_connectivity(net, static_adjacency(net))
    assert c["connected"] and c["strongly_connected"]
    assert sorted(c["order"]) == sorted(net.stations)

    mst = minimum_spanning_tree(net)
    weights = [e["duration"] for e in mst["edges"]]
    assert mst["spanning"] and len(weights) == len(net.stations) - 1
    assert weights == sorted(weights)
    # n - 1 aretes et connexe : c'est bien un arbre couvrant
    assert len(connected_components(undirected_adjacency(net.stations, mst["edges"]))) == 1
    assert mst["total_weight"] == prim_weight(net.stations, net.undirected_edges())


def test_walks_link_the_funicular(idf_net):
    # sans les correspondances a pied, le funiculaire de Montmartre est isole
    rides = [e for e in idf_net.undirected_edges() if e["line"]]
    assert [len(c) for c in connected_components(undirected_adjacency(idf_net.stations, rides))] == [967, 2]
