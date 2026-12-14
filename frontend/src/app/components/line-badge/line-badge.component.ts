import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { LineRef } from '../../models/api.models';

/** Hauteur et taille du texte. La largeur dépend de la forme (rond, carré ou allongé). */
const SIZES = {
  sm: { box: 'h-5 text-[11px]', round: 'w-5', wide: 'min-w-5 px-1' },
  md: { box: 'h-7 text-sm', round: 'w-7', wide: 'min-w-7 px-1.5' },
  lg: { box: 'h-10 text-xl', round: 'w-10', wide: 'min-w-10 px-2' },
} as const;

/** Noms trop longs pour une pastille. */
const SHORT_NAMES: Record<string, string> = { 'CDG VAL': 'VAL', ORLYVAL: 'OV', FUN: 'F' };

/**
 * Pastille d'une ligne aux couleurs officielles, avec la forme du plan IDFM :
 * rond pour le métro, carré arrondi pour le RER et le Transilien, allongé pour le tram et les navettes.
 */
@Component({
  selector: 'app-line-badge',
  imports: [],
  templateUrl: './line-badge.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: {
    role: 'img',
    '[attr.aria-label]': 'label()',
    '[class]': 'hostClass()',
    '[style.background]': 'line().color',
    '[style.color]': 'line().text_color',
  },
})
export class LineBadge {
  readonly line = input.required<LineRef>();
  readonly size = input<keyof typeof SIZES>('md');

  private readonly name = computed(() => SHORT_NAMES[this.line().name] ?? this.line().name);
  protected readonly bis = computed(() => this.name().endsWith('bis'));
  protected readonly main = computed(() => this.name().replace('bis', ''));

  protected readonly label = computed(() => {
    const l = this.line();
    const kind = { metro: 'Métro', rer: 'RER', train: 'Train', tram: 'Tram', navette: 'Navette', ter: 'TER', bus: 'Bus' }[
      l.mode ?? 'metro'
    ];
    return `${kind} ${l.name}`;
  });

  protected readonly hostClass = computed(() => {
    const size = SIZES[this.size()];
    const mode = this.line().mode ?? 'metro';
    const shape =
      mode === 'metro'
        ? `rounded-full ${size.round}`
        : mode === 'rer' || mode === 'train' || mode === 'ter'
          ? `rounded-[25%] ${size.round}`
          : `rounded-sm ${size.wide}`;
    return `inline-flex flex-none items-center justify-center font-extrabold leading-none tracking-tight tabular-nums ${size.box} ${shape}`;
  });
}
