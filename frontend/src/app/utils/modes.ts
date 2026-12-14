import { TransportMode } from '../models/api.models';

/** Noms affichés des modes de transport, dans l'ordre d'affichage. */
export const MODE_LABELS: Record<TransportMode, string> = {
  metro: 'Métro',
  rer: 'RER',
  train: 'Transilien',
  tram: 'Tram',
  navette: 'Navettes',
  ter: 'TER',
  bus: 'Bus',
};

export const MODE_ORDER = Object.keys(MODE_LABELS) as TransportMode[];
