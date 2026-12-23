# API du projet. Depuis backend/ : uvicorn app.main:app --reload
# puis http://127.0.0.1:8000/docs pour tester
import json
import os
from datetime import datetime

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from metro.connectivity import check_connectivity
from metro.itinerary import RouteError
from metro.mst import minimum_spanning_tree
from metro.network import DATA_DIR, MetroNetwork, StationNotFound
from metro.realtime import RealtimeService
from metro.route_static import plan_static, static_adjacency
from metro.route_timed import plan_timed, to_paris


def load_env_file():
    # lit backend/.env s'il existe (pour le jeton PRIM)
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


load_env_file()

net = MetroNetwork(os.environ.get("METRO_DATA_DIR", DATA_DIR))
static_adj = static_adjacency(net)
realtime_service = RealtimeService(net)

app = FastAPI(title="Métro, Efrei, Dodo")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:4200").split(","),
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.exception_handler(RouteError)
def route_error(request, exc):
    return JSONResponse(status_code=exc.status, content=exc.to_dict())


@app.exception_handler(StationNotFound)
def station_not_found(request, exc):
    return JSONResponse(status_code=404, content={"error": "station_not_found", "message": str(exc)})


@app.get("/stations")
def get_stations():
    result = []
    for sid, s in net.stations.items():
        station = net.station_ref(sid)
        station["lines"] = [net.line_ref(r) for r in s["lines"]]
        station["wheelchair"] = s["wheelchair"]
        station["accessible_lines"] = sorted(net.accessible_lines[sid])
        station["positions"] = net.line_positions(sid)
        result.append(station)
    return result


@app.get("/lines")
def get_lines():
    path = os.path.join(net.data_dir, "lines.geojson")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    # pas de traces reels : on fait des segments droits entre les stations
    features = []
    for route_id in net.lines:
        done = set()
        coords = []
        for e in net.edges:
            pair = tuple(sorted([e["from"], e["to"]]))
            if e["line"] == route_id and pair not in done:
                done.add(pair)
                coords.append(net.segment_coords(e["from"], e["to"], route_id))
        features.append({"type": "Feature", "properties": net.line_ref(route_id),
                         "geometry": {"type": "MultiLineString", "coordinates": coords}})
    return {"type": "FeatureCollection", "features": features}


@app.get("/route")
def get_route(
    from_: str = Query(alias="from"),
    to: str = Query(),
    depart: datetime = None,
    arrivee: datetime = None,
    version: int = Query(3, ge=2, le=3),
    trace: bool = Query(False, description="renvoie aussi l'ordre dans lequel Dijkstra visite les stations"),
    modes: str = Query(None, description="modes autorisés, ex : metro,rer (par défaut : tous)"),
    accessible: bool = Query(False, description="trajet accessible en fauteuil roulant : on ne monte, ne "
                                                "descend et ne change de quai qu'entre quais accessibles"),
):
    try:
        allowed = net.parse_modes(modes)
    except ValueError as e:
        raise RouteError("bad_request", str(e), 422)
    if depart and arrivee:
        raise RouteError("bad_request", "Il faut donner depart ou arrivee, pas les deux.", 422)
    mode = "arrivee" if arrivee else "depart"
    when = arrivee or depart or datetime.now()
    when = to_paris(when)
    if version == 2:
        return plan_static(net, from_, to, when, mode, adj=static_adj, trace=trace, modes=allowed,
                           accessible=accessible)
    return plan_timed(net, from_, to, when, mode, trace=trace, modes=allowed, accessible=accessible)


@app.get("/realtime/{station}")
def get_realtime(station: str):
    return realtime_service.next_departures(station)


@app.get("/connectivity")
def get_connectivity():
    return check_connectivity(net, static_adj)


@app.get("/mst")
def get_mst():
    return minimum_spanning_tree(net)


@app.get("/meta")
def get_meta():
    return net.meta
