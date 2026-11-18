"""API REST « Métro, Efrei, Dodo ».

Lancer (depuis backend/) :
    uvicorn app.main:app --reload
Documentation Swagger : http://127.0.0.1:8000/docs

Endpoints de ce fichier : /stations, /lines, /route, /realtime/{station}, /meta.
/connectivity et /mst (connexité, Kruskal) sont à brancher ici par Lola.
"""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.schemas import ApiError, Itinerary, LinesCollection, Realtime, Station
from metro.itinerary import RouteError
from metro.network import DEFAULT_DATA_DIR, MetroNetwork, StationNotFound
from metro.realtime import RealtimeService
from metro.route_static import plan_static, static_adjacency
from metro.route_timed import plan_timed, to_paris


def load_env_file(path: Path = Path(__file__).resolve().parents[1] / ".env") -> None:
    """Charge backend/.env (CLE=valeur) sans écraser les variables déjà définies."""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


load_env_file()


@asynccontextmanager
async def lifespan(app: FastAPI):
    net = MetroNetwork(os.environ.get("METRO_DATA_DIR", DEFAULT_DATA_DIR))
    app.state.net = net
    app.state.static_adj = static_adjacency(net)
    app.state.realtime = RealtimeService(net)
    yield


app = FastAPI(title="Métro, Efrei, Dodo", version="1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:4200").split(","),
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.exception_handler(RouteError)
async def route_error_handler(_: Request, exc: RouteError):
    return JSONResponse(status_code=exc.status, content=exc.to_dict())


@app.exception_handler(StationNotFound)
async def station_not_found_handler(_: Request, exc: StationNotFound):
    return JSONResponse(status_code=404, content={"error": "station_not_found", "message": str(exc)})


ERRORS = {404: {"model": ApiError}, 422: {"model": ApiError}}


@app.get("/stations", response_model=list[Station], summary="Stations avec id, nom, lignes, latitude, longitude")
def stations(request: Request):
    net: MetroNetwork = request.app.state.net
    return [{**net.station_ref(sid), "lines": [net.line_ref(r) for r in s["lines"]], "wheelchair": s["wheelchair"]}
            for sid, s in net.stations.items()]


@app.get("/lines", response_model=LinesCollection, summary="Lignes avec couleur officielle et géométrie GeoJSON")
def lines(request: Request):
    net: MetroNetwork = request.app.state.net
    path = net.data_dir / "lines.geojson"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    # Sans tracés réels : segments droits entre stations.
    feats = []
    for rid in net.lines:
        seen, multi = set(), []
        for e in net.edges:
            pair = tuple(sorted((e["from"], e["to"])))
            if e["line"] == rid and pair not in seen:
                seen.add(pair)
                multi.append(net.segment_coords(e["from"], e["to"], rid))
        feats.append({"type": "Feature", "properties": net.line_ref(rid),
                      "geometry": {"type": "MultiLineString", "coordinates": multi}})
    return {"type": "FeatureCollection", "features": feats}


@app.get("/route", response_model=Itinerary, responses=ERRORS,
         summary="Plus court chemin (Dijkstra) entre deux stations")
def route(
    request: Request,
    from_: Annotated[str, Query(alias="from", description="id, id de quai ou nom de station")],
    to: Annotated[str, Query(description="id, id de quai ou nom de station")],
    depart: Annotated[datetime | None, Query(description="ISO 8601, ex. 2026-11-18T08:30")] = None,
    arrivee: Annotated[datetime | None, Query(description="« arriver avant », ISO 8601")] = None,
    version: Annotated[int, Query(ge=2, le=3, description="2 = durées fixes, 3 = horaires réels")] = 3,
):
    net: MetroNetwork = request.app.state.net
    if depart and arrivee:
        raise RouteError("bad_request", "Donner soit depart, soit arrivee, pas les deux.", 422)
    mode = "arrivee" if arrivee else "depart"
    when = to_paris(arrivee or depart or datetime.now().astimezone())
    if version == 2:
        return plan_static(net, from_, to, when, mode, adj=request.app.state.static_adj)
    return plan_timed(net, from_, to, when, mode)


@app.get("/realtime/{station}", response_model=Realtime, responses=ERRORS,
         summary="Prochains passages (PRIM temps réel, repli sur l'horaire théorique)")
def realtime(request: Request, station: str):
    return request.app.state.realtime.next_departures(station)


@app.get("/meta", summary="Période couverte par le GTFS et volumétrie")
def meta(request: Request):
    return request.app.state.net.meta
