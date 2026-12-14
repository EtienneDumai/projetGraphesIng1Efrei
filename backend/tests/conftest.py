import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from metro.network import MetroNetwork  # noqa: E402
from pipeline.build_metro import build  # noqa: E402

MINI_GTFS = Path(__file__).parent / "fixtures" / "mini_gtfs"
REAL_DATA = BACKEND / "data"


@pytest.fixture(scope="session")
def mini_data(tmp_path_factory):
    # petit reseau de test construit avec le vrai pipeline :
    #   ligne 1 : Alpha - Beta - Gamma puis Delta Nord ou Delta Sud (branche comme la 7)
    #   ligne 2 : Epsilon - Beta - Phi (correspondance a Beta en 120 s)
    #   bus 91  : Alpha - Phi (doit etre ignore)
    out = tmp_path_factory.mktemp("mini_data")
    build(str(MINI_GTFS), str(out))
    return out


@pytest.fixture(scope="session")
def mini_net(mini_data):
    return MetroNetwork(mini_data)


@pytest.fixture(scope="session")
def real_net():
    if not (REAL_DATA / "graph.json").exists():
        pytest.skip("pas de donnees reelles dans data/")
    return MetroNetwork(REAL_DATA)
