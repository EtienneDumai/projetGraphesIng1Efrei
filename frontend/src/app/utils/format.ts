// Petites fonctions d'affichage (heures de Paris, durées, recherche sans accents).

const TIME_FMT = new Intl.DateTimeFormat('fr-FR', {
  timeZone: 'Europe/Paris',
  hour: '2-digit',
  minute: '2-digit',
});

const DATE_FMT = new Intl.DateTimeFormat('fr-FR', {
  timeZone: 'Europe/Paris',
  weekday: 'long',
  day: 'numeric',
  month: 'long',
});

/** "2026-11-25T08:33:05+01:00" -> "08:33" */
export function hhmm(iso: string | null | undefined): string {
  if (!iso) return '';
  return TIME_FMT.format(new Date(iso));
}

/** "2026-11-25" ou ISO complet -> "mercredi 25 novembre" */
export function longDate(iso: string): string {
  const d = iso.length === 10 ? new Date(iso + 'T12:00:00') : new Date(iso);
  return DATE_FMT.format(d);
}

/** 1330 -> "22 min", 4000 -> "1 h 07" */
export function duration(seconds: number): string {
  const m = Math.round(seconds / 60);
  if (m < 1) return '< 1 min';
  if (m < 60) return `${m} min`;
  return `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, '0')}`;
}

/** Durée détaillée pour le poids de l'ACPM : 12345 -> "3 h 25 min 45 s" */
export function longDuration(seconds: number): string {
  const s = Math.round(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  const parts: string[] = [];
  if (h) parts.push(`${h} h`);
  if (h || m) parts.push(`${m} min`);
  parts.push(`${r} s`);
  return parts.join(' ');
}

/** Valeur pour un <input type="datetime-local"> : l'heure actuelle à Paris. */
export function nowParisInput(): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Europe/Paris',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(new Date());
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? '00';
  return `${get('year')}-${get('month')}-${get('day')}T${get('hour')}:${get('minute')}`;
}

/** "20261117" -> "2026-11-17" */
export function gtfsDate(d: string): string {
  return d.length === 8 ? `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6, 8)}` : d;
}

/** Normalise pour la recherche : minuscules, sans accents ni ponctuation. */
export function normalize(s: string): string {
  return s
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();
}
