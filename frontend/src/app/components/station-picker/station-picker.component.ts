import {
  ChangeDetectionStrategy,
  Component,
  computed,
  ElementRef,
  inject,
  input,
  linkedSignal,
  model,
  signal,
  viewChild,
} from '@angular/core';

import { Station } from '../../models/api.models';
import { MetroData } from '../../services/metro-data/metro-data.service';
import { LineBadge } from '../line-badge/line-badge.component';

let nextId = 0;

/** Champ de saisie d'une station avec suggestions (clavier + souris). */
@Component({
  selector: 'app-station-picker',
  imports: [LineBadge],
  templateUrl: './station-picker.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { class: 'relative block', '(focusout)': 'onFocusOut($event)' },
})
export class StationPicker {
  private readonly data = inject(MetroData);
  private readonly host = inject(ElementRef<HTMLElement>);

  readonly label = input.required<string>();
  readonly placeholder = input('Rechercher une station');
  readonly dotColor = input<string | null>(null);
  /** Id de la station choisie. */
  readonly value = model<string | null>(null);

  protected readonly uid = `station-picker-${nextId++}`;
  protected readonly inputEl = viewChild.required<ElementRef<HTMLInputElement>>('field');

  protected readonly selected = computed(() => this.data.station(this.value()));

  /** Texte affiché : le nom de la station choisie, ou la saisie en cours. */
  protected readonly text = linkedSignal(() => this.selected()?.name ?? '');
  protected readonly open = signal(false);
  protected readonly active = signal(0);

  protected readonly suggestions = computed<Station[]>(() => {
    const t = this.text();
    const sel = this.selected();
    // si le champ affiche la station choisie, on propose toute la liste
    return this.data.search(sel && t === sel.name ? '' : t, 8);
  });

  protected readonly showList = computed(() => this.open() && this.suggestions().length > 0);

  protected onInput(value: string): void {
    this.text.set(value);
    this.open.set(true);
    this.active.set(0);
    if (!value) this.value.set(null);
  }

  protected onKeydown(ev: KeyboardEvent): void {
    const list = this.suggestions();
    switch (ev.key) {
      case 'ArrowDown':
        ev.preventDefault();
        this.open.set(true);
        this.active.set(Math.min(list.length - 1, this.active() + 1));
        break;
      case 'ArrowUp':
        ev.preventDefault();
        this.active.set(Math.max(0, this.active() - 1));
        break;
      case 'Enter':
        if (this.open() && list[this.active()]) {
          ev.preventDefault();
          this.choose(list[this.active()]);
        }
        break;
      case 'Escape':
        if (this.open()) {
          ev.preventDefault();
          this.close();
        }
        break;
    }
  }

  protected choose(s: Station): void {
    this.value.set(s.id);
    this.text.set(s.name);
    this.open.set(false);
  }

  protected clear(): void {
    this.value.set(null);
    this.text.set('');
    this.inputEl().nativeElement.focus();
    this.open.set(true);
  }

  protected onFocus(): void {
    this.inputEl().nativeElement.select();
    this.open.set(true);
  }

  protected onFocusOut(ev: FocusEvent): void {
    const next = ev.relatedTarget as Node | null;
    if (next && this.host.nativeElement.contains(next)) return;
    this.close();
  }

  private close(): void {
    this.open.set(false);
    // saisie non validée : on revient à la station choisie
    this.text.set(this.selected()?.name ?? '');
  }
}
