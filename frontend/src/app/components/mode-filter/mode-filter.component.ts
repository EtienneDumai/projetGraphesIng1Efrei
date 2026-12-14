import { ChangeDetectionStrategy, Component, computed, inject, input, model } from '@angular/core';

import { TransportMode } from '../../models/api.models';
import { MetroData } from '../../services/metro-data/metro-data.service';
import { MODE_LABELS } from '../../utils/modes';

/**
 * Cases à cocher des modes de transport (tout est coché par défaut).
 * On stocke les modes décochés : un ensemble vide veut dire « tous les modes ».
 */
@Component({
  selector: 'app-mode-filter',
  imports: [],
  templateUrl: './mode-filter.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { class: 'block' },
})
export class ModeFilter {
  private readonly data = inject(MetroData);

  /** Modes décochés. */
  readonly excluded = model<ReadonlySet<TransportMode>>(new Set());
  /** "wrap" : pastilles sur plusieurs lignes ; "list" : une case par ligne (menu de la carte). */
  readonly layout = input<'wrap' | 'list'>('wrap');

  protected readonly options = computed(() => {
    const excluded = this.excluded();
    const lines = this.data.lines();
    const modes = this.data.modes();
    const checkedCount = modes.filter((m) => !excluded.has(m)).length;
    return modes.map((mode) => {
      const ofMode = lines.filter((l) => (l.mode ?? 'metro') === mode);
      const checked = !excluded.has(mode);
      return {
        mode,
        label: MODE_LABELS[mode],
        count: ofMode.length,
        // quelques couleurs de lignes pour reconnaître le mode
        colors: ofMode.slice(0, 4).map((l) => l.color),
        checked,
        // on ne peut pas tout décocher
        locked: checked && checkedCount === 1,
      };
    });
  });

  protected toggle(mode: TransportMode, checked: boolean): void {
    const next = new Set(this.excluded());
    if (checked) next.delete(mode);
    else next.add(mode);
    this.excluded.set(next);
  }

  protected all(): void {
    this.excluded.set(new Set());
  }
}
