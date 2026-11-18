"""Pipeline GTFS sur le mini-réseau : filtrage métro, regroupement en stations, durées, branches."""

import json

S = {"A": "P:A", "B": "P:B", "C": "P:C", "D1": "P:D1", "D2": "P:D2", "E": "P:E", "F": "P:F"}


def edge(net, u, v, line):
    return next((e for e in net.edges if e["from"] == S[u] and e["to"] == S[v] and e["line"] == line), None)


def test_only_metro_lines_are_kept(mini_net):
    assert set(mini_net.lines) == {"IDFM:M1", "IDFM:M2"}
    assert "b:A" not in mini_net.platforms and "b:F" not in mini_net.platforms
    # le bus Alpha -> Phi ne doit pas créer d'arête
    assert edge(mini_net, "A", "F", "IDFM:BUS") is None


def test_platforms_grouped_under_parent_station(mini_net):
    assert len(mini_net.stations) == 7
    beta = mini_net.stations["P:B"]
    assert beta["name"] == "Bêta"
    assert sorted(beta["platforms"]) == ["q:B1", "q:B2"]
    assert beta["lines"] == ["IDFM:M1", "IDFM:M2"]


def test_static_duration_is_gap_plus_dwell(mini_net):
    assert edge(mini_net, "A", "B", "IDFM:M1")["duration"] == 120 + 10
    assert edge(mini_net, "B", "F", "IDFM:M2")["duration"] == 180 + 10


def test_both_branches_are_covered(mini_net):
    assert edge(mini_net, "C", "D1", "IDFM:M1") is not None
    assert edge(mini_net, "C", "D2", "IDFM:M1") is not None
    assert edge(mini_net, "C", "D2", "IDFM:M1")["headsigns"] == ["Delta Sud"]


def test_every_station_has_an_edge(mini_net):
    touched = {e["from"] for e in mini_net.edges} | {e["to"] for e in mini_net.edges}
    assert touched == set(mini_net.stations)


def test_transfers_are_metro_only(mini_net):
    assert ("q:B2", 120) in mini_net.transfers_out["q:B1"]
    assert "b:A" not in mini_net.transfers_out


def test_monitoring_refs(mini_net):
    assert mini_net.stations["P:B"]["monitoring_refs"] == ["STIF:StopArea:SP:900:"]
    assert mini_net.stations["P:A"]["monitoring_refs"] == ["STIF:StopPoint:Q:A1:"]


def test_wheelchair_flags(mini_net):
    assert mini_net.stations["P:A"]["wheelchair"] == 1
    assert mini_net.stations["P:D2"]["wheelchair"] == 2
    # station sans info : accessible seulement si tous les quais le sont (q:B2 ne l'est pas)
    assert mini_net.stations["P:B"]["wheelchair"] == 2


def test_meta(mini_data):
    meta = json.loads((mini_data / "meta.json").read_text())
    assert meta["feed_start"] == "20240301" and meta["feed_end"] == "20240331"
    assert meta["counts"]["lines"] == 2


def test_undirected_view_for_connectivity_and_mst(mini_net):
    und = mini_net.undirected_edges()
    pairs = {(e["u"], e["v"]) for e in und}
    assert ("P:A", "P:B") in pairs and ("P:B", "P:A") not in pairs
    ab = next(e for e in und if (e["u"], e["v"]) == ("P:A", "P:B"))
    assert ab["duration"] == 130
