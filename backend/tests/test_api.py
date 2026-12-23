# tests des endpoints sur le petit reseau de test

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client(mini_data):
    mp = pytest.MonkeyPatch()
    mp.setenv("METRO_DATA_DIR", str(mini_data))
    mp.setenv("PRIM_API_KEY", "")
    from app.main import app
    with TestClient(app) as c:
        yield c
    mp.undo()


def test_stations(client):
    r = client.get("/stations")
    assert r.status_code == 200
    beta = next(s for s in r.json() if s["name"] == "Bêta")
    assert {"id", "name", "lines", "lat", "lon"} <= beta.keys()
    assert [l["name"] for l in beta["lines"]] == ["1", "2"]


def test_lines_geojson(client):
    r = client.get("/lines")
    assert r.status_code == 200
    feats = r.json()["features"]
    assert {f["properties"]["name"] for f in feats} == {"1", "2"}
    assert feats[0]["geometry"]["type"] == "MultiLineString"
    assert feats[0]["properties"]["color"].startswith("#")


def test_route_v3(client):
    r = client.get("/route", params={"from": "P:A", "to": "Phi", "depart": "2024-03-04T07:55"})
    assert r.status_code == 200
    j = r.json()
    assert j["version"] == 3 and j["arrival"].startswith("2024-03-04T08:16")
    assert [s["type"] for s in j["steps"]] == ["ride", "transfer", "ride"]
    assert j["steps"][0]["from"]["name"] == "Alpha"
    assert len(j["steps"][0]["coordinates"]) >= 2


def test_route_arrive_by(client):
    r = client.get("/route", params={"from": "Alpha", "to": "Phi", "arrivee": "2024-03-04T08:30"})
    assert r.status_code == 200 and r.json()["mode"] == "arrivee"


def test_route_v2(client):
    r = client.get("/route", params={"from": "Alpha", "to": "Phi", "depart": "2024-03-04T08:00", "version": 2})
    assert r.status_code == 200 and r.json()["duration"] == 320


def test_route_errors(client):
    assert client.get("/route", params={"from": "Nowhere", "to": "Phi"}).json()["error"] == "station_not_found"
    r = client.get("/route", params={"from": "Alpha", "to": "Alpha"})
    assert r.status_code == 422 and r.json()["error"] == "same_station"
    r = client.get("/route", params={"from": "Epsilon", "to": "Phi", "depart": "2024-03-04T23:00"})
    assert r.status_code == 404 and r.json()["error"] == "no_service"


def test_realtime_fallback(client):
    r = client.get("/realtime/P:A")
    assert r.status_code == 200 and r.json()["source"] == "theoretical"


def test_connectivity(client):
    j = client.get("/connectivity").json()
    assert j["connected"] is True and j["num_components"] == 1 and j["stations"] == 7
    assert len(j["components"][0]) == 7


def test_mst(client):
    j = client.get("/mst").json()
    assert len(j["edges"]) == 6
    assert j["total_weight"] == sum(e["duration"] for e in j["edges"])
    assert {"u", "v", "line", "duration"} <= j["edges"][0].keys()
    assert all(len(e["coordinates"]) >= 2 for e in j["edges"])
