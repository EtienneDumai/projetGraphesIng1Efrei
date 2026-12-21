import { computed, inject, Injectable, signal } from '@angular/core';
import { Subscription } from 'rxjs';

import { AlgoVersion, Itinerary, RouteMode, TransportMode } from '../../models/api.models';
import { nowParisInput } from '../../utils/format';
import { Api } from '../api/api.service';
import { MetroData } from '../metro-data/metro-data.service';
import { FriendlyError, toFriendlyError } from '../api/api-error';

/** Durée visée pour l'animation de Dijkstra, quel que soit le nombre de stations visitées. */
const TRACE_DURATION_MS = 6000;
const TRACE_TICK_MS = 40;

/** Formulaire et résultat de la recherche d'itinéraire (gardés quand on change d'onglet). */
@Injectable({
  providedIn: 'root',
})
export class ItineraryStore {
  private readonly api = inject(Api);
  private readonly data = inject(MetroData);
  private pending?: Subscription;
  private timer: ReturnType<typeof setInterval> | null = null;

  readonly from = signal<string | null>(null);
  readonly to = signal<string | null>(null);
  readonly mode = signal<RouteMode>('depart');
  readonly when = signal<string>(nowParisInput());
  readonly version = signal<AlgoVersion>(3);
  /** Option : montrer Dijkstra en train d'explorer le graphe avant d'afficher le trajet. */
  readonly showTrace = signal(false);
  /** Option : trajet accessible en fauteuil roulant. */
  readonly accessible = signal(false);
  /** Modes décochés pour la recherche (vide = tous les modes autorisés). */
  readonly excludedModes = signal<ReadonlySet<TransportMode>>(new Set());

  readonly result = signal<Itinerary | null>(null);
  readonly loading = signal(false);
  readonly error = signal<FriendlyError | null>(null);

  // ---------- animation de Dijkstra ----------

  /** Nombre de stations de la trace déjà affichées. */
  readonly traceShown = signal(0);
  readonly tracePlaying = signal(false);
  readonly trace = computed(() => this.result()?.trace ?? null);
  readonly traceTotal = computed(() => this.trace()?.settled.length ?? 0);
  /** Vrai tant que l'animation n'est pas finie : la carte montre l'exploration au lieu du trajet. */
  readonly tracing = computed(() => this.traceTotal() > 0 && this.traceShown() < this.traceTotal());
  readonly traceLast = computed(() => {
    const t = this.trace();
    const n = this.traceShown();
    return t && n > 0 ? t.settled[n - 1] : null;
  });

  swap(): void {
    const f = this.from();
    this.from.set(this.to());
    this.to.set(f);
  }

  setNow(): void {
    this.when.set(nowParisInput());
  }

  search(): void {
    const from = this.from();
    const to = this.to();
    if (!from || !to) {
      this.error.set({ code: 'form', message: 'Choisissez une station de départ et d’arrivée.', status: -1 });
      return;
    }
    if (from === to) {
      this.error.set({ code: 'same_station', message: 'Le départ et l’arrivée sont la même station.', status: -1 });
      return;
    }
    this.pending?.unsubscribe();
    this.stopTrace();
    this.loading.set(true);
    this.error.set(null);
    this.pending = this.api
      .route({
        from,
        to,
        mode: this.mode(),
        when: this.when(),
        version: this.version(),
        trace: this.showTrace(),
        modes: this.allowedModes(),
        accessible: this.accessible(),
      })
      .subscribe({
        next: (it) => {
          this.result.set(it);
          this.loading.set(false);
          if (it.trace?.settled.length) this.playTrace();
        },
        error: (err) => {
          this.result.set(null);
          this.error.set(toFriendlyError(err));
          this.loading.set(false);
        },
      });
  }

  /** Modes à envoyer à l'API, ou undefined si rien n'est décoché. */
  private allowedModes(): TransportMode[] | undefined {
    const excluded = this.excludedModes();
    if (!excluded.size) return undefined;
    return this.data.modes().filter((m) => !excluded.has(m));
  }

  clear(): void {
    this.pending?.unsubscribe();
    this.stopTrace();
    this.result.set(null);
    this.error.set(null);
    this.loading.set(false);
  }

  /** Relance l'animation depuis le début. */
  playTrace(): void {
    this.stopTrace();
    this.traceShown.set(0);
    this.tracePlaying.set(true);
    const total = this.traceTotal();
    const perTick = Math.max(1, Math.ceil(total / (TRACE_DURATION_MS / TRACE_TICK_MS)));
    this.timer = setInterval(() => {
      const next = Math.min(total, this.traceShown() + perTick);
      this.traceShown.set(next);
      if (next >= total) this.stopTrace();
    }, TRACE_TICK_MS);
  }

  /** Saute directement au trajet trouvé. */
  skipTrace(): void {
    this.stopTrace();
    this.traceShown.set(this.traceTotal());
  }

  private stopTrace(): void {
    this.tracePlaying.set(false);
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
  }
}
