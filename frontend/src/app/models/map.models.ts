export type Coordinate = [number, number];

export interface StationLine {
  id: string;
  name: string;
  color: string;
  mode?: string;
}

export interface StationPosition {
  line: string;
  lon: number;
  lat: number;
}

export interface Station {
  id: string;
  name: string;
  lon: number;
  lat: number;
  lines: StationLine[];
  positions?: StationPosition[];
}

export interface MstEdge {
  u: string;
  v: string;
  line: string;
  duration: number;
  coordinates?: Coordinate[];
}

export interface MstResult {
  total_weight: number;
  edges: MstEdge[];
}
