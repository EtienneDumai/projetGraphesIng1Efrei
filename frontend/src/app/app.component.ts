import { Component, inject } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';

import { MetroMap } from './components/metro-map/metro-map.component';
import { MetroData } from './services/metro-data/metro-data.service';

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
}
