import { Routes } from '@angular/router';

import { Itinerary } from './pages/itinerary/itinerary.component';
import { Network } from './pages/network/network.component';
import { Realtime } from './pages/realtime/realtime.component';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'itineraire' },
  { path: 'itineraire', component: Itinerary, title: 'Itinéraire · Métro, Efrei, Dodo' },
  { path: 'passages', component: Realtime, title: 'Prochains passages · Métro, Efrei, Dodo' },
  { path: 'passages/:id', component: Realtime, title: 'Prochains passages · Métro, Efrei, Dodo' },
  { path: 'reseau', component: Network, title: 'Réseau · Métro, Efrei, Dodo' },
  { path: '**', redirectTo: 'itineraire' },
];
