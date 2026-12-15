import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';
import { Router } from '@angular/router';

import { ItineraryStore } from '../../services/itinerary-store/itinerary-store.service';
import { MapState } from '../../services/map-state/map-state.service';
import { MetroData } from '../../services/metro-data/metro-data.service';
import { LineBadge } from '../line-badge/line-badge.component';

/** Fiche d'une station cliquée sur la carte. */
@Component({
  selector: 'app-station-card',
  imports: [LineBadge],
  templateUrl: './station-card.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class StationCard {
  private readonly data = inject(MetroData);
  private readonly state = inject(MapState);
  private readonly itinerary = inject(ItineraryStore);
  private readonly router = inject(Router);

  readonly stationId = input.required<string>();
  protected readonly station = computed(() => this.data.station(this.stationId()));

  protected setFrom(): void {
    this.itinerary.from.set(this.stationId());
    this.afterPick();
  }

  protected setTo(): void {
    this.itinerary.to.set(this.stationId());
    this.afterPick();
  }

  protected showDepartures(): void {
    this.router.navigate(['/passages', this.stationId()]);
    this.close();
  }

  protected close(): void {
    this.state.selectedStation.set(null);
  }

  private afterPick(): void {
    this.close();
    this.router.navigate(['/itineraire']);
    if (this.itinerary.from() && this.itinerary.to() && this.itinerary.from() !== this.itinerary.to()) {
      this.itinerary.search();
    }
  }
}
