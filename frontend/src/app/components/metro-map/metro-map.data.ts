import type {
  Coordinate,
  MstEdge,
  Station,
} from '../../models/map.models';

export interface MapFeature<P> {
  type: 'Feature';
  id: string;
  properties: P;
  geometry: {
    type: 'Point' | 'LineString';
    coordinates: Coordinate | Coordinate[];
  };
}

export interface MapFeatureCollection<P> {
  type: 'FeatureCollection';
  features: MapFeature<P>[];
}

export interface StationProperties {
  stationId: string;
  name: string;
  line: string;
  lineName: string;
  color: string;
}

export interface MstProperties {
  order: number;
  line: string;
  duration: number;
}

export function toStationCollection(stations: Station[]): MapFeatureCollection<StationProperties> {
  const features: MapFeature<StationProperties>[] = [];

  for (const station of stations) {
    const positions = station.positions?.length
      ? station.positions
      : [{ line: station.lines[0]?.id ?? '', lon: station.lon, lat: station.lat }];

    for (const position of positions) {
      if (!Number.isFinite(position.lon) || !Number.isFinite(position.lat)) continue;
      const line = station.lines.find((candidate) => candidate.id === position.line);
      features.push({
        type: 'Feature',
        id: `${station.id}-${position.line}`,
        properties: {
          stationId: station.id,
          name: station.name,
          line: position.line,
          lineName: line?.name ?? '',
          color: line?.mode === 'metro' ? line.color : '#9ca3af',
        },
        geometry: { type: 'Point', coordinates: [position.lon, position.lat] },
      });
    }
  }

  return { type: 'FeatureCollection', features };
}

export function toRouteCollection(
  segments: readonly (readonly Coordinate[])[],
): MapFeatureCollection<Record<string, never>> {
  const features: MapFeature<Record<string, never>>[] = segments
    .filter((segment) => segment.length >= 2)
    .map((coordinates, index) => ({
      type: 'Feature',
      id: `route-${index}`,
      properties: {},
      geometry: { type: 'LineString', coordinates: [...coordinates] },
    }));

  return { type: 'FeatureCollection', features };
}

export function toMstCollection(
  edges: MstEdge[],
  stations: Station[],
): MapFeatureCollection<MstProperties> {
  const stationById = new Map(stations.map((station) => [station.id, station]));
  const features: MapFeature<MstProperties>[] = [];

  edges.forEach((edge, order) => {
    const coordinates = edge.coordinates?.length
      ? edge.coordinates
      : fallbackCoordinates(edge, stationById);
    if (coordinates.length < 2) return;

    features.push({
      type: 'Feature',
      id: `${edge.u}-${edge.v}-${edge.line}`,
      properties: { order, line: edge.line, duration: edge.duration },
      geometry: { type: 'LineString', coordinates },
    });
  });

  return { type: 'FeatureCollection', features };
}

function fallbackCoordinates(edge: MstEdge, stations: Map<string, Station>): Coordinate[] {
  const from = stations.get(edge.u);
  const to = stations.get(edge.v);
  if (!from || !to) return [];

  const fromPosition = from.positions?.find((position) => position.line === edge.line);
  const toPosition = to.positions?.find((position) => position.line === edge.line);
  return [
    [fromPosition?.lon ?? from.lon, fromPosition?.lat ?? from.lat],
    [toPosition?.lon ?? to.lon, toPosition?.lat ?? to.lat],
  ];
}
