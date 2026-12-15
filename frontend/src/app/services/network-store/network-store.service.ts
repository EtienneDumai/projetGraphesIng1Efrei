import { computed, inject, Injectable, signal } from '@angular/core';

import { Connectivity, Mst } from '../../models/api.models';
import { Api } from '../api/api.service';
import { FriendlyError, toFriendlyError } from '../api/api-error';

/** Connexité du réseau et ACPM, avec l'animation de construction de l'arbre. */
@Injectable({
  providedIn: 'root',
})
export class NetworkStore {
  private readonly api = inject(Api);
  private timer: ReturnType<typeof setInterval> | null = null;

  // Connexité
  readonly connectivity = signal<Connectivity | null>(null);
  readonly connectivityLoading = signal(false);
  readonly connectivityError = signal<FriendlyError | null>(null);

  // ACPM
  readonly mst = signal<Mst | null>(null);
  readonly mstLoading = signal(false);
  readonly mstError = signal<FriendlyError | null>(null);

  /** Nombre d'arêtes de l'arbre affichées (propagation). */
  readonly shown = signal(0);
  readonly playing = signal(false);
  /** Arêtes ajoutées par seconde pendant l'animation. */
  readonly speed = signal(20);

  readonly total = computed(() => this.mst()?.edges.length ?? 0);
  readonly visibleEdges = computed(() => this.mst()?.edges.slice(0, this.shown()) ?? []);
  readonly partialWeight = computed(() =>
    this.visibleEdges().reduce((sum, e) => sum + e.duration, 0),
  );
  readonly lastEdge = computed(() => {
    const edges = this.visibleEdges();
    return edges.length ? edges[edges.length - 1] : null;
  });
  readonly finished = computed(() => this.total() > 0 && this.shown() >= this.total());

  checkConnectivity(): void {
    this.connectivityLoading.set(true);
    this.connectivityError.set(null);
    this.api.connectivity().subscribe({
      next: (c) => {
        this.connectivity.set(c);
        this.connectivityLoading.set(false);
      },
      error: (err) => {
        this.connectivity.set(null);
        this.connectivityError.set(this.explain(err, '/connectivity'));
        this.connectivityLoading.set(false);
      },
    });
  }

  computeMst(animate: boolean): void {
    this.pause();
    this.mstLoading.set(true);
    this.mstError.set(null);
    this.api.mst().subscribe({
      next: (m) => {
        this.mst.set(m);
        this.mstLoading.set(false);
        if (animate) {
          this.shown.set(0);
          this.play();
        } else {
          this.shown.set(m.edges.length);
        }
      },
      error: (err) => {
        this.mst.set(null);
        this.mstError.set(this.explain(err, '/mst'));
        this.mstLoading.set(false);
      },
    });
  }

  play(): void {
    if (!this.mst()) return;
    if (this.finished()) this.shown.set(0);
    this.playing.set(true);
    this.restartTimer();
  }

  pause(): void {
    this.playing.set(false);
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
  }

  toggle(): void {
    if (this.playing()) this.pause();
    else this.play();
  }

  setShown(n: number): void {
    this.shown.set(Math.max(0, Math.min(this.total(), n)));
  }

  step(delta: number): void {
    this.pause();
    this.setShown(this.shown() + delta);
  }

  setSpeed(perSecond: number): void {
    this.speed.set(perSecond);
    if (this.playing()) this.restartTimer();
  }

  clearMst(): void {
    this.pause();
    this.mst.set(null);
    this.shown.set(0);
  }

  private restartTimer(): void {
    if (this.timer) clearInterval(this.timer);
    // au-delà de 50 images/s on ajoute plusieurs arêtes par tick
    const perSecond = this.speed();
    const tick = Math.max(20, 1000 / perSecond);
    const perTick = Math.max(1, Math.round((perSecond * tick) / 1000));
    this.timer = setInterval(() => {
      const next = this.shown() + perTick;
      if (next >= this.total()) {
        this.shown.set(this.total());
        this.pause();
      } else {
        this.shown.set(next);
      }
    }, tick);
  }

  private explain(err: unknown, endpoint: string): FriendlyError {
    const e = toFriendlyError(err);
    if (e.status === 404 && e.code === 'not_found') {
      return {
        ...e,
        code: 'not_implemented',
        message: `L’endpoint ${endpoint} n’est pas encore disponible dans le backend.`,
      };
    }
    return e;
  }
}
