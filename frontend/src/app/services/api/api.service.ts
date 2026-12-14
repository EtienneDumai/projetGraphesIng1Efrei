import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable, InjectionToken } from '@angular/core';
import { map, Observable } from 'rxjs';

import {
  Connectivity,
  Itinerary,
  LinesGeoJson,
  Meta,
  Mst,
  MstEdge,
  RealtimeBoard,
  RouteQuery,
  Station,
} from '../../models/api.models';

/** Préfixe des appels : "/api", relayé vers FastAPI par nginx (Docker) ou le proxy de ng serve. */
export const API_BASE_URL = new InjectionToken<string>('API_BASE_URL', {
  providedIn: 'root',
  factory: () => '/api',
});

@Injectable({
  providedIn: 'root',
})
export class Api {
  private readonly http = inject(HttpClient);
  private readonly base = inject(API_BASE_URL);

  stations(): Observable<Station[]> {
    return this.http.get<Station[]>(`${this.base}/stations`);
  }

  lines(): Observable<LinesGeoJson> {
    return this.http.get<LinesGeoJson>(`${this.base}/lines`);
  }

  meta(): Observable<Meta> {
    return this.http.get<Meta>(`${this.base}/meta`);
  }

  route(q: RouteQuery): Observable<Itinerary> {
    let params = new HttpParams()
      .set('from', q.from)
      .set('to', q.to)
      .set('version', q.version);
    if (q.modes?.length) {
      params = params.set('modes', q.modes.join(','));
    }
    if (q.trace) {
      params = params.set('trace', 'true');
    }
    if (q.when) {
      params = params.set(q.mode, q.when);
    }
    return this.http.get<Itinerary>(`${this.base}/route`, { params });
  }

  realtime(station: string): Observable<RealtimeBoard> {
    return this.http.get<RealtimeBoard>(`${this.base}/realtime/${encodeURIComponent(station)}`);
  }

  connectivity(): Observable<Connectivity> {
    return this.http.get<unknown>(`${this.base}/connectivity`).pipe(map(normalizeConnectivity));
  }

  mst(): Observable<Mst> {
    return this.http.get<unknown>(`${this.base}/mst`).pipe(map(normalizeMst));
  }
}

// /connectivity et /mst ne sont pas encore écrits côté backend : on accepte plusieurs
// formes de réponse raisonnables pour ne pas dépendre d'un nom de champ précis.

type Json = Record<string, unknown>;

function asArray(x: unknown): unknown[] {
  return Array.isArray(x) ? x : [];
}

function num(...xs: unknown[]): number | null {
  for (const x of xs) {
    if (typeof x === 'number' && Number.isFinite(x)) return x;
  }
  return null;
}

export function normalizeConnectivity(raw: unknown): Connectivity {
  const r = (raw ?? {}) as Json;
  const components = asArray(r['components'])
    .filter(Array.isArray)
    .map((c) => (c as unknown[]).map(String));
  const numComponents =
    num(r['num_components'], r['components_count'], r['nb_components'], r['components']) ??
    (components.length || (r['connected'] ? 1 : 0));
  const connected =
    typeof r['connected'] === 'boolean'
      ? r['connected']
      : typeof r['is_connected'] === 'boolean'
        ? r['is_connected']
        : numComponents === 1;
  return {
    connected,
    components,
    numComponents,
    stationCount: num(r['stations'], r['num_stations'], r['nb_stations'], r['total']),
    order: asArray(r['order'] ?? r['visited'] ?? r['visit_order']).map(String),
  };
}

export function normalizeMst(raw: unknown): Mst {
  const r = (raw ?? {}) as Json;
  const edges: MstEdge[] = asArray(r['edges'] ?? r['tree']).map((e) => {
    const o = (e ?? {}) as Json;
    return {
      u: String(o['u'] ?? o['from'] ?? o['source'] ?? ''),
      v: String(o['v'] ?? o['to'] ?? o['target'] ?? ''),
      line: o['line'] != null ? String(o['line']) : null,
      duration: num(o['duration'], o['weight'], o['w']) ?? 0,
    };
  });
  return {
    algorithm: typeof r['algorithm'] === 'string' ? r['algorithm'] : 'Kruskal',
    edges,
    totalWeight:
      num(r['total_weight'], r['total'], r['weight']) ??
      edges.reduce((sum, e) => sum + e.duration, 0),
  };
}
