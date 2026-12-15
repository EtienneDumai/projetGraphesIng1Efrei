import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  effect,
  inject,
  input,
  OnInit,
  signal,
  untracked,
} from '@angular/core';
import { Router } from '@angular/router';
import { Subscription, switchMap, timer } from 'rxjs';

import { LineBadge } from '../../components/line-badge/line-badge.component';
import { StationPicker } from '../../components/station-picker/station-picker.component';
import { RealtimeBoard } from '../../models/api.models';
import { Api } from '../../services/api/api.service';
import { FriendlyError, toFriendlyError } from '../../services/api/api-error';
import { MapState } from '../../services/map-state/map-state.service';
import { hhmm } from '../../utils/format';

const REFRESH_MS = 30_000;

/** Prochains passages à une station (temps réel PRIM ou horaires théoriques). */
@Component({
  selector: 'app-realtime',
  imports: [StationPicker, LineBadge],
  templateUrl: './realtime.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { class: 'flex flex-col gap-3.5' },
})
export class Realtime implements OnInit {
  private readonly api = inject(Api);
  private readonly router = inject(Router);
  private readonly mapState = inject(MapState);

  /** Paramètre de route /passages/:id */
  readonly id = input<string | undefined>();

  protected readonly station = signal<string | null>(null);
  protected readonly board = signal<RealtimeBoard | null>(null);
  protected readonly loading = signal(false);
  protected readonly error = signal<FriendlyError | null>(null);
  protected readonly hhmm = hhmm;

  private sub?: Subscription;

  constructor() {
    inject(DestroyRef).onDestroy(() => this.sub?.unsubscribe());

    // l'URL fait foi : /passages/:id
    effect(() => {
      const id = this.id() ?? null;
      untracked(() => {
        this.station.set(id);
        this.watch(id);
      });
    });
  }

  ngOnInit(): void {
    this.mapState.overlay.set('realtime');
  }

  protected pick(id: string | null): void {
    this.router.navigate(id ? ['/passages', id] : ['/passages']);
  }

  protected refresh(): void {
    this.watch(this.station());
  }

  private watch(id: string | null): void {
    this.sub?.unsubscribe();
    this.board.set(null);
    this.error.set(null);
    if (!id) return;
    this.mapState.selectedStation.set(null);
    this.mapState.focusStation(id);
    this.loading.set(true);
    this.sub = timer(0, REFRESH_MS)
      .pipe(switchMap(() => this.api.realtime(id)))
      .subscribe({
        next: (b) => {
          this.board.set(b);
          this.loading.set(false);
        },
        error: (err) => {
          this.error.set(toFriendlyError(err));
          this.loading.set(false);
        },
      });
  }
}
