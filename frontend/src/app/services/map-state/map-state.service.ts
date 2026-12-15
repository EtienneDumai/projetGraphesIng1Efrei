import { Injectable, signal } from '@angular/core';

<<<<<<< HEAD
import { TransportMode } from '../../models/api.models';

/** Ce que la carte doit afficher par-dessus le plan du réseau. */
export type MapOverlay = 'route' | 'realtime' | 'network';

/** État partagé entre les pages et la carte. */
@Injectable({
  providedIn: 'root',
})
export class MapState {
  readonly overlay = signal<MapOverlay>('route');

  /** Modes masqués sur le plan (vide = tout est affiché). */
  readonly hiddenModes = signal<ReadonlySet<TransportMode>>(new Set());

  /** Station cliquée sur la carte (affiche la fiche station). */
  readonly selectedStation = signal<string | null>(null);

  /** Étape d'itinéraire survolée dans la liste (mise en avant sur la carte). */
  readonly hoveredStep = signal<number | null>(null);

  /** Demande de centrage : on change l'objet à chaque demande pour relancer l'effet. */
  readonly focus = signal<{ stationId: string } | null>(null);

  focusStation(stationId: string): void {
    this.focus.set({ stationId });
=======
import type { Coordinate } from '../../models/map.models';

@Injectable({ providedIn: 'root' })
export class MapState {
  private readonly routeValue = signal<Coordinate[][]>([]);
  readonly route = this.routeValue.asReadonly();

  setRoute(segments: readonly (readonly Coordinate[])[]): void {
    const route = segments
      .filter((segment) => segment.length >= 2)
      .map((segment) => segment.map(([longitude, latitude]): Coordinate => [longitude, latitude]));
    this.routeValue.set(route);
  }

  clearRoute(): void {
    this.routeValue.set([]);
>>>>>>> master
  }
}
