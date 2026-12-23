# tests de l'option accessible=true (bonus du sujet : accessibilite en fauteuil roulant)
#
# L'accessibilite est donnee quai par quai dans le GTFS. Petit reseau de test :
#   - Beta (correspondance entre les lignes 1 et 2) : quai de la ligne 1 accessible, quai de la ligne 2 non
#   - Delta Sud : aucun quai accessible
#   - toutes les autres stations sont accessibles

import pytest
from fastapi.testclient import TestClient

from metro.itinerary import RouteError
from metro.route_static import plan_static
from metro.route_timed import plan_timed
from tests.test_routing import at

PLANS = [plan_static, plan_timed]


def test_accessible_lines(mini_net):
    beta = mini_net.resolve_station("Bêta")
    assert mini_net.is_accessible(beta)  # au moins un quai accessible
    assert [mini_net.lines[r]["name"] for r in mini_net.accessible_lines[beta]] == ["1"]
    assert not mini_net.is_accessible(mini_net.resolve_station("Delta Sud"))


@pytest.mark.parametrize("plan", PLANS)
def test_ride_through_without_getting_off(mini_net, plan):
    # Alpha -> Gamma passe par Beta sans descendre du train
    j = plan(mini_net, "Alpha", "Gamma", at(7, 55), accessible=True)
    assert [s["type"] for s in j["steps"]] == ["ride"]
    assert j["duration"] == plan(mini_net, "Alpha", "Gamma", at(7, 55))["duration"]


@pytest.mark.parametrize("plan", PLANS)
def test_get_off_only_at_an_accessible_platform(mini_net, plan):
    # a Beta, on peut descendre de la ligne 1 (quai accessible) mais pas de la ligne 2
    assert plan(mini_net, "Alpha", "Bêta", at(7, 55), accessible=True)["duration"] > 0
    with pytest.raises(RouteError) as err:
        plan(mini_net, "Epsilon", "Bêta", at(7, 55), accessible=True)
    assert err.value.code == "no_route"


@pytest.mark.parametrize("plan", PLANS)
def test_no_transfer_to_a_non_accessible_platform(mini_net, plan):
    # Alpha -> Phi oblige a passer du quai de la 1 au quai de la 2 a Beta, qui n'est pas accessible
    assert plan(mini_net, "Alpha", "Phi", at(7, 55))["transfers"] == 1
    with pytest.raises(RouteError) as err:
        plan(mini_net, "Alpha", "Phi", at(7, 55), accessible=True)
    assert err.value.code == "no_route" and "accessible" in err.value.message


@pytest.mark.parametrize("plan", PLANS)
def test_departure_and_arrival_must_be_accessible(mini_net, plan):
    for a, b in [("Delta Sud", "Alpha"), ("Alpha", "Delta Sud")]:
        with pytest.raises(RouteError) as err:
            plan(mini_net, a, b, at(7, 55), accessible=True)
        assert err.value.code == "not_accessible"


def test_real_metro_line_14(real_net):
    # Chatelet n'est pas accessible pour les lignes 1, 4, 7 et 11, mais son quai de la 14 l'est
    for plan in PLANS:
        for a, b in [("Olympiades", "Saint-Denis - Pleyel"), ("Olympiades", "Châtelet")]:
            j = plan(real_net, a, b, at(10, 0), accessible=True)
            assert [s["line"]["name"] for s in j["steps"] if s["type"] == "ride"] == ["14"]
        with pytest.raises(RouteError):  # il faudrait changer de ligne a un quai non accessible
            plan(real_net, "Montreuil - Hôpital", "Olympiades", at(10, 0), accessible=True)


@pytest.fixture(scope="module")
def client(mini_data):
    mp = pytest.MonkeyPatch()
    mp.setenv("METRO_DATA_DIR", str(mini_data))
    mp.setenv("PRIM_API_KEY", "")
    from app.main import app
    with TestClient(app) as c:
        yield c
    mp.undo()


def test_api_accessible(client):
    params = {"from": "Alpha", "to": "Phi", "depart": "2024-03-04T07:55", "accessible": "true"}
    r = client.get("/route", params=params)
    assert r.status_code == 404 and r.json()["error"] == "no_route"
    r = client.get("/route", params={**params, "to": "Delta Sud"})
    assert r.status_code == 422 and r.json()["error"] == "not_accessible"
    r = client.get("/route", params={**params, "to": "Gamma"})
    assert r.status_code == 200
    beta = next(s for s in client.get("/stations").json() if s["name"] == "Bêta")
    assert len(beta["accessible_lines"]) == 1
