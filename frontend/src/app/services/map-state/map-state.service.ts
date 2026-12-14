import { Injectable, signal } from '@angular/core';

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
  }
}
