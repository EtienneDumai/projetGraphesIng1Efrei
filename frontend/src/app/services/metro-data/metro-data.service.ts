import { computed, inject, Injectable, signal } from '@angular/core';
import { forkJoin } from 'rxjs';

import { LineRef, LinesGeoJson, Meta, Station, TransportMode } from '../../models/api.models';
import { normalize } from '../../utils/format';
import { Api } from '../api/api.service';
import { FriendlyError, toFriendlyError } from '../api/api-error';

/** Données statiques du réseau, chargées une seule fois au démarrage. */
@Injectable({
  providedIn: 'root',
})
export class MetroData {
  private readonly api = inject(Api);

  readonly stations = signal<Station[]>([]);
  readonly linesGeo = signal<LinesGeoJson | null>(null);
  readonly meta = signal<Meta | null>(null);
  readonly loading = signal(true);
  readonly error = signal<FriendlyError | null>(null);

  readonly stationById = computed(() => new Map(this.stations().map((s) => [s.id, s])));

  /** Lignes triées dans l'ordre officiel (1, 2, 3, 3bis, 4...). */
  readonly lines = computed<LineRef[]>(() => {
    const geo = this.linesGeo();
    const list = geo ? geo.features.map((f) => f.properties) : [];
    return [...list].sort((a, b) => lineOrder(a.name) - lineOrder(b.name));
  });

  /** Modes de transport présents dans les données, dans l'ordre d'affichage. */
  readonly modes = computed<TransportMode[]>(() => {
    const fromMeta = this.meta()?.modes;
    if (fromMeta?.length) return fromMeta;
    const seen = new Set(this.lines().map((l) => l.mode ?? 'metro'));
    return [...seen];
  });

  readonly lineById = computed(() => new Map(this.lines().map((l) => [l.id, l])));

  private readonly searchIndex = computed(() =>
    this.stations()
      .map((s) => ({ station: s, key: normalize(s.name) }))
      .sort((a, b) => a.key.localeCompare(b.key)),
  );

  constructor() {
    this.load();
  }

  load(): void {
    this.loading.set(true);
    this.error.set(null);
    forkJoin({ stations: this.api.stations(), lines: this.api.lines(), meta: this.api.meta() }).subscribe({
      next: ({ stations, lines, meta }) => {
        this.stations.set(stations);
        this.linesGeo.set(lines);
        this.meta.set(meta);
        this.loading.set(false);
      },
      error: (err) => {
        this.error.set(toFriendlyError(err));
        this.loading.set(false);
      },
    });
  }

  station(id: string | null | undefined): Station | undefined {
    return id ? this.stationById().get(id) : undefined;
  }

  /** Recherche par nom (sans accents), les noms qui commencent par la saisie d'abord. */
  search(query: string, limit = 8): Station[] {
    const q = normalize(query);
    const index = this.searchIndex();
    if (!q) return index.slice(0, limit).map((e) => e.station);
    const starts: Station[] = [];
    const wordStarts: Station[] = [];
    const contains: Station[] = [];
    for (const e of index) {
      if (e.key.startsWith(q)) starts.push(e.station);
      else if (e.key.includes(' ' + q)) wordStarts.push(e.station);
      else if (e.key.includes(q)) contains.push(e.station);
    }
    return [...starts, ...wordStarts, ...contains].slice(0, limit);
  }
}

export function lineOrder(name: string): number {
  const n = parseFloat(name);
  if (Number.isNaN(n)) return 1000;
  return name.endsWith('bis') ? n + 0.5 : n;
}
