import { ChangeDetectionStrategy, Component, computed, inject, input, signal } from '@angular/core';

import { Itinerary, RideStep } from '../../models/api.models';
import { MapState } from '../../services/map-state/map-state.service';
import { duration, hhmm, longDate } from '../../utils/format';
import { LineBadge } from '../line-badge/line-badge.component';

/** Feuille de route : résumé du trajet puis les étapes, façon plan de ligne. */
@Component({
  selector: 'app-itinerary-result',
  imports: [LineBadge],
  templateUrl: './itinerary-result.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { class: 'block' },
})
export class ItineraryResult {
  private readonly mapState = inject(MapState);

  readonly itinerary = input.required<Itinerary>();

  protected readonly hhmm = hhmm;
  protected readonly duration = duration;

  /** Étapes dont la liste des arrêts est dépliée. */
  protected readonly expanded = signal<ReadonlySet<number>>(new Set());

  protected readonly rides = computed(() =>
    this.itinerary().steps.filter((s): s is RideStep => s.type === 'ride'),
  );
  protected readonly serviceDay = computed(() => longDate(this.itinerary().service_date));

  protected toggle(i: number): void {
    const next = new Set(this.expanded());
    if (next.has(i)) next.delete(i);
    else next.add(i);
    this.expanded.set(next);
  }

  protected hover(i: number | null): void {
    this.mapState.hoveredStep.set(i);
  }

  protected focus(stationId: string): void {
    this.mapState.focusStation(stationId);
  }
}
