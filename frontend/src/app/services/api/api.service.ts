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
    if (q.accessible) {
      params = params.set('accessible', 'true');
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
    return this.http.get<ConnectivityResponse>(`${this.base}/connectivity`).pipe(
      map((c) => ({
        connected: c.connected,
        components: c.components,
        numComponents: c.num_components,
        stationCount: c.stations,
        order: c.order,
      })),
    );
  }

  mst(): Observable<Mst> {
    return this.http.get<MstResponse>(`${this.base}/mst`).pipe(
      map((m) => ({
        algorithm: m.algorithm,
        edges: m.edges,
        totalWeight: m.total_weight,
      })),
    );
  }
}

// Réponses du backend, avec ses noms de champs

interface ConnectivityResponse {
  connected: boolean;
  components: string[][];
  num_components: number;
  stations: number;
  order: string[];
}

interface MstResponse {
  algorithm: string;
  edges: MstEdge[];
  total_weight: number;
}
