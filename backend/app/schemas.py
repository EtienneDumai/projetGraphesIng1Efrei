"""Contrat d'API (modèles Pydantic) : c'est ce que Swagger (/docs) montre au front."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class LineRef(BaseModel):
    id: str = Field(examples=["IDFM:C01371"])
    name: str = Field(examples=["1"])
    color: str = Field(examples=["#FFBE00"])
    text_color: str = Field(examples=["#000000"])


class StationRef(BaseModel):
    id: str = Field(examples=["IDFM:71264"])
    name: str = Field(examples=["Châtelet"])
    lat: float
    lon: float


class Station(StationRef):
    lines: list[LineRef]
    wheelchair: int = Field(description="1 accessible, 2 non accessible, 0 inconnu")


class LineFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    properties: LineRef
    geometry: dict = Field(description="MultiLineString GeoJSON [lon, lat]")


class LinesCollection(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[LineFeature]


class StopTime(StationRef):
    time: str = Field(description="ISO 8601, heure de Paris")


class RideStep(BaseModel):
    type: Literal["ride"] = "ride"
    line: LineRef
    direction: str
    from_: StationRef = Field(alias="from")
    to: StationRef
    departure: str
    arrival: str
    wait: int = Field(description="attente sur le quai avant de monter, en secondes")
    duration: int = Field(description="temps à bord, en secondes")
    num_stops: int
    stops: list[StopTime]
    coordinates: list[list[float]] = Field(description="tracé [lon, lat] de l'étape")


class TransferStep(BaseModel):
    type: Literal["transfer"] = "transfer"
    station: StationRef
    to_station: StationRef = Field(description="différente de station si on change de station à pied")
    from_line: LineRef | None
    to_line: LineRef
    walk: int = Field(description="temps de marche minimal (transfers.txt), en secondes ; 0 en V2")
    wait: int = Field(description="attente sur le quai d'arrivée, en secondes")


class Itinerary(BaseModel):
    version: int = Field(description="2 = durées fixes, 3 = horaires réels")
    mode: Literal["depart", "arrivee"]
    from_: StationRef = Field(alias="from")
    to: StationRef
    requested: str
    service_date: str = Field(description="jour du GTFS dont les horaires sont utilisés")
    warnings: list[str]
    departure: str
    arrival: str
    duration: int
    transfers: int
    waiting: int
    walking: int
    in_vehicle: int
    steps: list[RideStep | TransferStep]
    description: str = Field(description="trajet en texte, pour les lecteurs d'écran")


class ApiError(BaseModel):
    error: str = Field(examples=["no_service"])
    message: str


class NextPassage(BaseModel):
    time: str
    realtime: bool
    minutes: int


class DepartureGroup(BaseModel):
    line: LineRef
    direction: str
    next: list[NextPassage]


class Realtime(BaseModel):
    station: StationRef
    source: Literal["realtime", "theoretical"]
    fetched_at: str = Field(description="horodatage de la donnée")
    message: str | None
    departures: list[DepartureGroup]
