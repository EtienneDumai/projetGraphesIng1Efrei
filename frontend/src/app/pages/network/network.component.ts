import { ChangeDetectionStrategy, Component, computed, inject, OnInit } from '@angular/core';

import { LineBadge } from '../../components/line-badge/line-badge.component';
import { MapState } from '../../services/map-state/map-state.service';
import { MetroData } from '../../services/metro-data/metro-data.service';
import { NetworkStore } from '../../services/network-store/network-store.service';
import { COMPONENT_COLORS } from '../../utils/colors';
import { duration, longDuration } from '../../utils/format';

/** Connexité du réseau et arbre couvrant de poids minimal. */
@Component({
  selector: 'app-network',
  imports: [LineBadge],
  templateUrl: './network.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { class: 'flex flex-col gap-3.5' },
})
export class Network implements OnInit {
  protected readonly store = inject(NetworkStore);
  protected readonly data = inject(MetroData);
  private readonly mapState = inject(MapState);

  protected readonly longDuration = longDuration;
  protected readonly duration = duration;
  protected readonly speeds = [5, 20, 60, 200];

  protected readonly stationCount = computed(() => this.data.stations().length);
  protected readonly edgeCount = computed(() => this.data.meta()?.counts['edges'] ?? null);

  /** Composantes triées par taille, avec leur couleur sur la carte. */
  protected readonly components = computed(() => {
    const c = this.store.connectivity();
    if (!c) return [];
    return [...c.components]
      .sort((a, b) => b.length - a.length)
      .map((ids, i) => ({
        color: COMPONENT_COLORS[i % COMPONENT_COLORS.length],
        size: ids.length,
        sample: ids
          .slice(0, 4)
          .map((id) => this.data.station(id)?.name ?? id)
          .join(', '),
      }));
  });

  protected readonly last = computed(() => {
    const e = this.store.lastEdge();
    if (!e) return null;
    return {
      a: this.data.station(e.u)?.name ?? e.u,
      b: this.data.station(e.v)?.name ?? e.v,
      line: e.line ? this.data.lineById().get(e.line) : undefined,
      duration: e.duration,
    };
  });

  ngOnInit(): void {
    this.mapState.overlay.set('network');
    this.mapState.selectedStation.set(null);
  }

  protected onSlider(value: string): void {
    this.store.pause();
    this.store.setShown(Number(value));
  }
}
