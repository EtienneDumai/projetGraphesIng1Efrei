import { Component, computed, inject } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';

import { MetroMap } from './components/metro-map/metro-map.component';
import { MetroData } from './services/metro-data/metro-data.service';
import { gtfsDate, longDate } from './utils/format';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, MetroMap],
  templateUrl: './app.component.html',
  host: { class: 'block md:h-dvh' },
})
export class App {
  protected readonly data = inject(MetroData);

  protected readonly tabs = [
    { path: '/itineraire', label: 'Itinéraire' },
    { path: '/passages', label: 'Passages' },
    { path: '/reseau', label: 'Réseau' },
  ];

  protected readonly source = computed(() => {
    const m = this.data.meta();
    if (!m) return null;
    return `GTFS IDFM, du ${longDate(gtfsDate(m.feed_start))} au ${longDate(gtfsDate(m.feed_end))}`;
  });
}
