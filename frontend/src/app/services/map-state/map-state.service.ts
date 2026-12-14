import { Injectable, signal } from '@angular/core';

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
  }
}
