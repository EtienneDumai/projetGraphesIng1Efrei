// Types des réponses de l'API FastAPI (backend/app/main.py).
// Les durées sont en secondes, les dates en ISO 8601 avec fuseau (Europe/Paris).

/** Mode de transport d'une ligne (navette = CDG VAL, Orlyval, funiculaire, câble). */
export type TransportMode = 'metro' | 'rer' | 'train' | 'tram' | 'navette' | 'ter' | 'bus';

export interface LineRef {
  id: string;
  name: string;
  mode: TransportMode;
  color: string;
  text_color: string;
}

export interface StationRef {
  id: string;
  name: string;
  lat: number;
  lon: number;
}

/** GTFS wheelchair_boarding : 0 = inconnu, 1 = accessible, 2 = non accessible */
export type WheelchairInfo = 0 | 1 | 2;

/** Où dessiner la station sur le tracé d'une de ses lignes. */
export interface LinePosition {
  line: string;
  lon: number;
  lat: number;
}

export interface Station extends StationRef {
  lines: LineRef[];
  wheelchair: WheelchairInfo;
  /** Lignes dont le quai est accessible en fauteuil dans cette station (ids de lignes). */
  accessible_lines: string[];
  positions: LinePosition[];
}

export interface LineFeature {
  type: 'Feature';
  properties: LineRef;
  geometry: { type: 'MultiLineString'; coordinates: [number, number][][] };
}

export interface LinesGeoJson {
  type: 'FeatureCollection';
  features: LineFeature[];
}

export interface Meta {
  source: string;
  generated_at: string;
  feed_start: string; // AAAAMMJJ
  feed_end: string;
  dwell_seconds: number;
  /** Modes présents dans les données (absent = métro seul). */
  modes?: TransportMode[];
  counts: Record<string, number>;
}

export type RouteMode = 'depart' | 'arrivee';
export type AlgoVersion = 2 | 3;

export interface StopTime extends StationRef {
  time: string;
}

export interface RideStep {
  type: 'ride';
  line: LineRef;
  direction: string;
  from: StationRef;
  to: StationRef;
  departure: string;
  arrival: string;
  wait: number;
  duration: number;
  num_stops: number;
  stops: StopTime[];
  coordinates: [number, number][]; // [lon, lat]
}

export interface TransferStep {
  type: 'transfer';
  station: StationRef;
  to_station: StationRef;
  from_line: LineRef | null;
  to_line: LineRef | null; // null quand le trajet finit à pied
  walk: number;
  wait: number;
}

export type Step = RideStep | TransferStep;

export interface Itinerary {
  version: AlgoVersion;
  mode: RouteMode;
  from: StationRef;
  to: StationRef;
  requested: string;
  service_date: string;
  warnings: string[];
  departure: string;
  arrival: string;
  duration: number;
  transfers: number;
  waiting: number;
  walking: number;
  in_vehicle: number;
  steps: Step[];
  description: string;
  /** Présent seulement si on a demandé trace=true. */
  trace?: DijkstraTrace;
}

/** Une station qui sort du tas de Dijkstra (dans l'ordre). */
export interface SettledNode {
  id: string;
  /** Station d'où on vient (arête de l'arbre des plus courts chemins). */
  from: string | null;
  line: string | null;
  /** Coût depuis le départ, en secondes. */
  cost: number;
}

export interface DijkstraTrace {
  algorithm: string;
  nodes: 'station' | 'quai';
  settled: SettledNode[];
}

export interface RouteQuery {
  from: string;
  to: string;
  mode: RouteMode;
  /** "AAAA-MM-JJTHH:mm", heure de Paris */
  when: string;
  version: AlgoVersion;
  /** Demande l'ordre d'exploration de Dijkstra. */
  trace: boolean;
  /** Modes autorisés ; absent = tous. */
  modes?: TransportMode[];
  /** Trajet en fauteuil : on ne monte, ne descend et ne change qu'à des quais accessibles. */
  accessible?: boolean;
}

export interface NextPassage {
  time: string;
  realtime: boolean;
  minutes: number;
}

export interface DepartureGroup {
  line: LineRef;
  direction: string;
  next: NextPassage[];
}

export interface RealtimeBoard {
  station: StationRef;
  source: 'realtime' | 'theoretical';
  fetched_at: string;
  message: string | null;
  departures: DepartureGroup[];
}

/** Réponse d'erreur de l'API : {"error": "...", "message": "..."} */
export interface ApiErrorBody {
  error: string;
  message: string;
}

// --- Connexité et ACPM (endpoints /connectivity et /mst) ---

export interface Connectivity {
  connected: boolean;
  /** Composantes connexes : listes d'ids de stations. */
  components: string[][];
  numComponents: number;
  stationCount: number;
  /** Ordre de visite du parcours en largeur. */
  order: string[];
}

export interface MstEdge {
  u: string;
  v: string;
  line: string | null;
  duration: number;
  /** Tracé réel [lon, lat] de u à v. */
  coordinates: [number, number][];
}

export interface Mst {
  algorithm: string;
  edges: MstEdge[];
  totalWeight: number;
}
