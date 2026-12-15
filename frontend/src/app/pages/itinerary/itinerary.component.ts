import { ChangeDetectionStrategy, Component, computed, inject, OnInit } from '@angular/core';

import { ItineraryResult } from '../../components/itinerary-result/itinerary-result.component';
import { ModeFilter } from '../../components/mode-filter/mode-filter.component';
import { StationPicker } from '../../components/station-picker/station-picker.component';
import { AlgoVersion, RouteMode } from '../../models/api.models';
import { ItineraryStore } from '../../services/itinerary-store/itinerary-store.service';
import { MapState } from '../../services/map-state/map-state.service';
import { MetroData } from '../../services/metro-data/metro-data.service';
import { duration, gtfsDate, longDate } from '../../utils/format';

/** Recherche du plus court chemin entre deux stations (Dijkstra V2 / V3). */
@Component({
  selector: 'app-itinerary',
  imports: [StationPicker, ItineraryResult, ModeFilter],
  templateUrl: './itinerary.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { class: 'flex flex-col gap-3.5' },
})
export class Itinerary implements OnInit {
  protected readonly store = inject(ItineraryStore);
  private readonly mapState = inject(MapState);
  protected readonly data = inject(MetroData);

  protected readonly modes: { value: RouteMode; label: string }[] = [
    { value: 'depart', label: 'Partir à' },
    { value: 'arrivee', label: 'Arriver avant' },
  ];

  protected readonly duration = duration;

  /** Dernière station fixée par Dijkstra pendant l'animation. */
  protected readonly lastSettled = computed(() => {
    const n = this.store.traceLast();
    if (!n) return null;
    return { name: this.data.station(n.id)?.name ?? n.id, cost: n.cost };
  });

  protected readonly feed = computed(() => {
    const m = this.data.meta();
    if (!m) return null;
    return { start: longDate(gtfsDate(m.feed_start)), end: longDate(gtfsDate(m.feed_end)) };
  });

  ngOnInit(): void {
    this.mapState.overlay.set('route');
  }

  protected setMode(m: RouteMode): void {
    this.store.mode.set(m);
  }

  protected setVersion(v: AlgoVersion): void {
    this.store.version.set(v);
  }

  protected submit(ev: Event): void {
    ev.preventDefault();
    this.store.search();
  }
}
