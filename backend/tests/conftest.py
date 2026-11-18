from __future__ import annotations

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
def mini_data(tmp_path_factory) -> Path:
    """Mini-réseau construit par le vrai pipeline :

        ligne 1 :  Alpha - Bêta - Gamma -< Delta Nord / Delta Sud   (branche façon ligne 7)
        ligne 2 :  Epsilon - Bêta - Phi                             (correspondance à Bêta, 120 s)
        bus 91  :  Alpha - Phi                                      (doit être filtré)
    """
    out = tmp_path_factory.mktemp("mini_data")
    build(MINI_GTFS, out)
    return out


@pytest.fixture(scope="session")
def mini_net(mini_data) -> MetroNetwork:
    return MetroNetwork(mini_data)


@pytest.fixture(scope="session")
def real_net() -> MetroNetwork:
    if not (REAL_DATA / "graph.json").exists():
        pytest.skip("données réelles absentes : lancer pipeline.build_metro d'abord")
    return MetroNetwork(REAL_DATA)
