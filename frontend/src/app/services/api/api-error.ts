import { HttpErrorResponse } from '@angular/common/http';

const MESSAGES: Record<string, string> = {
  station_not_found: 'Station introuvable.',
  same_station: 'Le départ et l’arrivée sont la même station.',
  no_route: 'Aucun trajet en métro trouvé.',
  no_service: 'Plus de métro à cette heure-là.',
  not_accessible: 'Station non accessible en fauteuil roulant.',
  bad_request: 'Requête invalide.',
};

export interface FriendlyError {
  code: string;
  message: string;
  status: number;
}

/** Transforme une erreur HTTP en message lisible pour l'utilisateur. */
export function toFriendlyError(err: unknown): FriendlyError {
  if (err instanceof HttpErrorResponse) {
    const body = err.error;
    if (body && typeof body === 'object' && 'error' in body) {
      const code = String(body.error);
      const message = typeof body.message === 'string' ? body.message : MESSAGES[code] ?? code;
      return { code, message, status: err.status };
    }
    if (err.status === 0) {
      return {
        code: 'network',
        message: 'Impossible de joindre le serveur. Le backend est-il démarré ?',
        status: 0,
      };
    }
    if (err.status === 404) {
      return { code: 'not_found', message: 'Ressource introuvable sur le serveur.', status: 404 };
    }
    if (err.status === 422) {
      return { code: 'bad_request', message: 'Paramètres invalides.', status: 422 };
    }
    return { code: 'http', message: `Erreur serveur (${err.status}).`, status: err.status };
  }
  return { code: 'unknown', message: 'Erreur inattendue.', status: -1 };
}
