import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import {
  AfterViewInit,
  Component,
  DestroyRef,
  ElementRef,
  OnDestroy,
  ViewChild,
  effect,
  inject,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import {
  LngLatBounds,
  Map as MapLibre,
  NavigationControl,
  Popup,
  setWorkerUrl,
  type FilterSpecification,
  type GeoJSONSource,
  type GeoJSONSourceSpecification,
  type Map as MapLibreMap,
  type MapLayerMouseEvent,
} from 'maplibre-gl';
import { forkJoin, finalize } from 'rxjs';

import type { Coordinate, MstResult, Station } from '../../models/map.models';
import { MapState } from '../../services/map-state/map-state.service';
import { toMstCollection, toRouteCollection, toStationCollection } from './metro-map.data';

interface LineCollection {
  type: 'FeatureCollection';
  features: unknown[];
}

const LIGHT_MAP_STYLE = 'https://tiles.openfreemap.org/styles/positron';
const DARK_MAP_STYLE = 'https://tiles.openfreemap.org/styles/dark';
const API = '/api';
const EMPTY_COLLECTION = { type: 'FeatureCollection', features: [] } as const;

@Component({
  selector: 'app-metro-map',
  standalone: true,
  templateUrl: './metro-map.component.html',
  host: { class: 'block h-full w-full' },
})
export class MetroMap implements AfterViewInit, OnDestroy {
  @ViewChild('mapElement', { static: true }) private mapElement!: ElementRef<HTMLDivElement>;

  private readonly http = inject(HttpClient);
  private readonly destroyRef = inject(DestroyRef);
  private readonly mapState = inject(MapState);
  private map: MapLibreMap | null = null;
  private stations: Station[] = [];
  private lines: LineCollection | null = null;
  private animationTimer: ReturnType<typeof setInterval> | null = null;
  private readonly speeds = [1, 3, 7];
  private speedIndex = 1;
  private colorSchemeQuery: MediaQueryList | null = null;
  private darkMode = false;
  private stationEventsRegistered = false;

  private readonly onColorSchemeChange = (event: MediaQueryListEvent): void => {
    this.darkMode = event.matches;
    this.map?.setStyle(this.currentMapStyle(), { diff: true });
  };

  protected readonly mapReady = signal(false);
  protected readonly dataLoading = signal(true);
  protected readonly dataError = signal<string | null>(null);
  protected readonly mapError = signal<string | null>(null);
  protected readonly supports3d = signal(false);
  protected readonly threeDimensional = signal(false);
  protected readonly mstLoading = signal(false);
  protected readonly mstError = signal<string | null>(null);
  protected readonly mst = signal<MstResult | null>(null);
  protected readonly mstProgress = signal(0);
  protected readonly playing = signal(false);
  protected readonly speed = signal(this.speeds[this.speedIndex]);

  constructor() {
    effect(() => {
      if (!this.mapReady()) return;
      this.setSourceData('journey-route', toRouteCollection(this.mapState.route()));
    });
  }

  ngAfterViewInit(): void {
    setWorkerUrl('/assets/maplibre-gl/maplibre-gl-worker.mjs');
    this.colorSchemeQuery = window.matchMedia('(prefers-color-scheme: dark)');
    this.darkMode = this.colorSchemeQuery.matches;
    this.colorSchemeQuery.addEventListener('change', this.onColorSchemeChange);

    try {
      const map = new MapLibre({
        container: this.mapElement.nativeElement,
        style: this.currentMapStyle(),
        center: [2.35, 48.86],
        zoom: 10,
        minZoom: 7,
        maxPitch: 55,
      });
      this.map = map;
      map.addControl(new NavigationControl({ visualizePitch: true }), 'top-right');
      map.on('load', () => this.onMapLoaded());
      map.on('style.load', () => this.onMapStyleLoaded());
      map.on('error', () => {
        if (!this.mapReady()) this.mapError.set('Le fond cartographique ne peut pas être chargé.');
      });
    } catch {
      this.mapError.set('WebGL est nécessaire pour afficher la carte.');
    }

    this.loadNetwork();
  }

  ngOnDestroy(): void {
    this.stopAnimation();
    this.colorSchemeQuery?.removeEventListener('change', this.onColorSchemeChange);
    this.map?.remove();
    this.map = null;
  }

  protected retryNetwork(): void {
    this.loadNetwork();
  }

  protected recenter(): void {
    this.fitStations();
  }

  protected toggle3d(): void {
    if (!this.mapReady() || !this.supports3d()) return;
    const enabled = !this.threeDimensional();
    this.threeDimensional.set(enabled);
    this.map?.setLayoutProperty('buildings-3d', 'visibility', enabled ? 'visible' : 'none');
    this.map?.easeTo({ pitch: enabled ? 45 : 0, duration: 450 });
  }

  protected loadMst(): void {
    if (!this.mapReady() || this.dataLoading() || this.mst() || this.mstLoading()) return;
    this.mstError.set(null);
    this.mstLoading.set(true);

    this.http
      .get<MstResult>(`${API}/mst`)
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.mstLoading.set(false)),
      )
      .subscribe({
        next: (result) => {
          if (!result || !Array.isArray(result.edges) || typeof result.total_weight !== 'number') {
            this.mstError.set('La réponse de l’API ACPM ne respecte pas le format attendu.');
            return;
          }
          const collection = toMstCollection(result.edges, this.stations);
          if (collection.features.length < result.edges.length) {
            this.mstError.set(
              `Certaines arêtes ACPM ne peuvent pas être dessinées (${collection.features.length} sur ${result.edges.length}).`,
            );
            return;
          }
          if (collection.features.length === 0) {
            this.mstError.set('L’API ACPM n’a renvoyé aucune arête exploitable.');
            return;
          }
          this.mst.set(result);
          this.mstProgress.set(0);
          this.setSourceData('mst-edges', collection);
          this.setNetworkMuted(true);
          this.applyMstProgress();
        },
        error: (error: HttpErrorResponse) => {
          this.mstError.set(
            error.status === 404
              ? 'L’endpoint ACPM /mst n’est pas encore disponible dans l’API.'
              : 'Impossible de charger l’ACPM. Réessaie plus tard.',
          );
        },
      });
  }

  protected togglePlayback(): void {
    if (!this.mst()) return;
    if (this.playing()) {
      this.stopAnimation();
      return;
    }
    if (this.mstProgress() >= this.edgeCount()) this.seekMst(0);
    this.playing.set(true);
    this.startAnimation();
  }

  protected nextEdge(): void {
    if (this.mstProgress() < this.edgeCount()) {
      this.mstProgress.update((progress) => progress + 1);
      this.applyMstProgress();
    }
  }

  protected resetMst(): void {
    this.stopAnimation();
    this.seekMst(0);
  }

  protected exitMst(): void {
    this.stopAnimation();
    this.setSourceData('mst-edges', EMPTY_COLLECTION);
    this.mst.set(null);
    this.mstProgress.set(0);
    this.mstError.set(null);
    this.setNetworkMuted(false);
  }

  protected onSliderInput(event: Event): void {
    this.seekMst(Number((event.target as HTMLInputElement).value));
  }

  protected cycleSpeed(): void {
    this.speedIndex = (this.speedIndex + 1) % this.speeds.length;
    this.speed.set(this.speeds[this.speedIndex]);
    if (this.playing()) this.startAnimation();
  }

  protected edgeCount(): number {
    return this.mst()?.edges.length ?? 0;
  }

  protected completedWeight(): number {
    const edges = this.mst()?.edges ?? [];
    return edges
      .slice(0, this.mstProgress())
      .reduce((weight, edge) => weight + edge.duration, 0);
  }

  protected formatWeight(seconds: number): string {
    const minutes = Math.round(seconds / 60);
    if (minutes < 60) return `${minutes} min`;
    return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
  }

  private onMapLoaded(): void {
    if (!this.map) return;
    this.addMapSourcesAndLayers();
    this.registerStationEvents();
    this.mapReady.set(true);
    this.mapError.set(null);
    this.applyNetworkData();
  }

  private onMapStyleLoaded(): void {
    if (!this.mapReady()) return;
    this.addMapSourcesAndLayers();
    this.registerStationEvents();
    this.refreshMapData();
  }

  private loadNetwork(): void {
    this.dataLoading.set(true);
    this.dataError.set(null);

    forkJoin({
      lines: this.http.get<LineCollection>(`${API}/lines`),
      stations: this.http.get<Station[]>(`${API}/stations`),
    })
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.dataLoading.set(false)),
      )
      .subscribe({
        next: ({ lines, stations }) => {
          if (lines?.type !== 'FeatureCollection' || !Array.isArray(lines.features)) {
            this.dataError.set('Le format des lignes reçu depuis l’API est invalide.');
            return;
          }
          if (!Array.isArray(stations)) {
            this.dataError.set('Le format des stations reçu depuis l’API est invalide.');
            return;
          }
          this.lines = lines;
          this.stations = stations;
          this.applyNetworkData();
        },
        error: () => this.dataError.set('Impossible de charger les lignes et les stations.'),
      });
  }

  private addMapSourcesAndLayers(): void {
    if (!this.map) return;
    this.addBuildingsLayer();
    const beforeLabels = this.firstLabelLayer();
    const empty = EMPTY_COLLECTION as unknown as GeoJSONSourceSpecification['data'];

    if (!this.map.getSource('metro-lines')) {
      this.map.addSource('metro-lines', { type: 'geojson', data: empty });
    }
    if (!this.map.getSource('metro-stations')) {
      this.map.addSource('metro-stations', { type: 'geojson', data: empty });
    }
    if (!this.map.getSource('journey-route')) {
      this.map.addSource('journey-route', { type: 'geojson', data: empty });
    }
    if (!this.map.getSource('mst-edges')) {
      this.map.addSource('mst-edges', { type: 'geojson', data: empty });
    }

    if (!this.map.getLayer('metro-lines')) {
      this.map.addLayer(
        {
          id: 'metro-lines',
          type: 'line',
          source: 'metro-lines',
          layout: { 'line-cap': 'round', 'line-join': 'round' },
          paint: {
            'line-color': [
              'case',
              ['==', ['get', 'mode'], 'metro'],
              ['coalesce', ['get', 'color'], '#233c8f'],
              '#9ca3af',
            ],
            'line-width': ['interpolate', ['linear'], ['zoom'], 8, 2, 12, 4, 16, 6],
            'line-opacity': 0.9,
          },
        },
        beforeLabels,
      );
    }
    if (!this.map.getLayer('mst-lines')) {
      this.map.addLayer(
        {
          id: 'mst-lines',
          type: 'line',
          source: 'mst-edges',
          filter: ['<', ['get', 'order'], 0] as FilterSpecification,
          layout: { 'line-cap': 'round', 'line-join': 'round' },
          paint: { 'line-color': '#1e8e3e', 'line-width': 5, 'line-opacity': 0.9 },
        },
        beforeLabels,
      );
    }
    if (!this.map.getLayer('mst-active-edge')) {
      this.map.addLayer(
        {
          id: 'mst-active-edge',
          type: 'line',
          source: 'mst-edges',
          filter: ['==', ['get', 'order'], -1] as FilterSpecification,
          layout: { 'line-cap': 'round', 'line-join': 'round' },
          paint: { 'line-color': '#c5221f', 'line-width': 8 },
        },
        beforeLabels,
      );
    }
    if (!this.map.getLayer('journey-route-casing')) {
      this.map.addLayer(
        {
          id: 'journey-route-casing',
          type: 'line',
          source: 'journey-route',
          layout: { 'line-cap': 'round', 'line-join': 'round' },
          paint: { 'line-color': '#ffffff', 'line-width': 9, 'line-opacity': 0.95 },
        },
        beforeLabels,
      );
    }
    if (!this.map.getLayer('journey-route')) {
      this.map.addLayer(
        {
          id: 'journey-route',
          type: 'line',
          source: 'journey-route',
          layout: { 'line-cap': 'round', 'line-join': 'round' },
          paint: { 'line-color': '#233c8f', 'line-width': 5, 'line-opacity': 0.98 },
        },
        beforeLabels,
      );
    }
    if (!this.map.getLayer('metro-stations')) {
      this.map.addLayer(
        {
          id: 'metro-stations',
          type: 'circle',
          source: 'metro-stations',
          paint: {
            'circle-radius': ['interpolate', ['linear'], ['zoom'], 7, 2, 12, 4, 15, 6],
            'circle-color': ['get', 'color'],
            'circle-stroke-color': '#ffffff',
            'circle-stroke-width': 1.5,
          },
        },
        beforeLabels,
      );
    }
  }

  private registerStationEvents(): void {
    if (!this.map || this.stationEventsRegistered) return;
    this.map.on('click', 'metro-stations', (event) => this.showStation(event));
    this.map.on('mouseenter', 'metro-stations', () => {
      if (this.map) this.map.getCanvas().style.cursor = 'pointer';
    });
    this.map.on('mouseleave', 'metro-stations', () => {
      if (this.map) this.map.getCanvas().style.cursor = '';
    });
    this.stationEventsRegistered = true;
  }

  private addBuildingsLayer(): void {
    if (!this.map) return;
    if (!this.map.getSource('openmaptiles')) {
      this.supports3d.set(false);
      if (this.threeDimensional()) {
        this.threeDimensional.set(false);
        this.map.easeTo({ pitch: 0, duration: 450 });
      }
      return;
    }
    const beforeLabels = this.firstLabelLayer();
    if (!this.map.getLayer('buildings-3d')) {
      this.map.addLayer(
        {
          id: 'buildings-3d',
          type: 'fill-extrusion',
          source: 'openmaptiles',
          'source-layer': 'building',
          minzoom: 15,
          filter: ['has', 'render_height'],
          layout: { visibility: this.threeDimensional() ? 'visible' : 'none' },
          paint: {
            'fill-extrusion-color': this.darkMode ? '#4b5059' : '#c9c9c4',
            'fill-extrusion-height': ['get', 'render_height'],
            'fill-extrusion-base': ['coalesce', ['get', 'render_min_height'], 0],
            'fill-extrusion-opacity': 0.72,
          },
        },
        beforeLabels,
      );
    }
    this.map.setPaintProperty(
      'buildings-3d',
      'fill-extrusion-color',
      this.darkMode ? '#4b5059' : '#c9c9c4',
    );
    this.map.setLayoutProperty(
      'buildings-3d',
      'visibility',
      this.threeDimensional() ? 'visible' : 'none',
    );
    this.supports3d.set(true);
  }

  private firstLabelLayer(): string | undefined {
    return this.map
      ?.getStyle()
      .layers?.find((layer) => layer.type === 'symbol' && 'text-field' in (layer.layout ?? {}))?.id;
  }

  private applyNetworkData(recenter = true): void {
    if (!this.mapReady() || !this.lines) return;
    this.setSourceData('metro-lines', this.lines);
    this.setSourceData('metro-stations', toStationCollection(this.stations));
    if (recenter) this.fitStations();
  }

  private refreshMapData(): void {
    this.applyNetworkData(false);
    this.setSourceData('journey-route', toRouteCollection(this.mapState.route()));
    const result = this.mst();
    this.setSourceData(
      'mst-edges',
      result ? toMstCollection(result.edges, this.stations) : EMPTY_COLLECTION,
    );
    this.applyMstProgress();
    this.setNetworkMuted(result !== null);
  }

  private setSourceData(sourceId: string, collection: unknown): void {
    const source = this.map?.getSource(sourceId) as GeoJSONSource | undefined;
    source?.setData(collection as GeoJSONSourceSpecification['data']);
  }

  private fitStations(): void {
    if (!this.map || this.stations.length === 0) return;
    const coordinates = this.stations
      .map((station) => [station.lon, station.lat] as Coordinate)
      .filter(([lon, lat]) => Number.isFinite(lon) && Number.isFinite(lat));
    if (coordinates.length === 0) return;

    const bounds = coordinates.reduce(
      (current, coordinate) => current.extend(coordinate),
      new LngLatBounds(coordinates[0], coordinates[0]),
    );
    this.map.fitBounds(bounds, { padding: 48, maxZoom: 11, duration: 0 });
  }

  private showStation(event: MapLayerMouseEvent): void {
    const feature = event.features?.[0];
    const name = feature?.properties?.['name'];
    if (typeof name !== 'string' || !this.map) return;

    const lineName = feature?.properties?.['lineName'];
    const content = document.createElement('div');
    const title = document.createElement('strong');
    title.textContent = name;
    content.append(title);
    if (typeof lineName === 'string' && lineName) {
      const line = document.createElement('div');
      line.textContent = `Ligne ${lineName}`;
      content.append(line);
    }
    new Popup({ closeButton: true, closeOnClick: true })
      .setLngLat(event.lngLat)
      .setDOMContent(content)
      .addTo(this.map);
  }

  private seekMst(progress: number): void {
    const limited = Math.max(0, Math.min(this.edgeCount(), Math.floor(progress)));
    this.mstProgress.set(limited);
    this.applyMstProgress();
  }

  private applyMstProgress(): void {
    if (!this.map?.getLayer('mst-lines')) return;
    const progress = this.mstProgress();
    this.map.setFilter('mst-lines', ['<', ['get', 'order'], progress]);
    this.map.setFilter('mst-active-edge', ['==', ['get', 'order'], progress - 1]);
  }

  private setNetworkMuted(muted: boolean): void {
    if (!this.map?.getLayer('metro-lines') || !this.map.getLayer('metro-stations')) return;
    this.map.setPaintProperty(
      'metro-lines',
      'line-color',
      muted
        ? '#b7bdc5'
        : [
            'case',
            ['==', ['get', 'mode'], 'metro'],
            ['coalesce', ['get', 'color'], '#233c8f'],
            '#9ca3af',
          ],
    );
    this.map.setPaintProperty('metro-lines', 'line-opacity', muted ? 0.68 : 0.9);
    this.map.setPaintProperty('metro-stations', 'circle-color', muted ? '#b7bdc5' : ['get', 'color']);
    this.map.setPaintProperty('metro-stations', 'circle-opacity', muted ? 0.68 : 1);
  }

  private currentMapStyle(): string {
    return this.darkMode ? DARK_MAP_STYLE : LIGHT_MAP_STYLE;
  }

  private startAnimation(): void {
    this.stopTimer();
    this.animationTimer = setInterval(() => {
      if (this.mstProgress() >= this.edgeCount()) {
        this.stopAnimation();
        return;
      }
      this.mstProgress.update((progress) => progress + 1);
      this.applyMstProgress();
      if (this.mstProgress() >= this.edgeCount()) this.stopAnimation();
    }, 1000 / this.speed());
  }

  private stopTimer(): void {
    if (this.animationTimer !== null) {
      clearInterval(this.animationTimer);
      this.animationTimer = null;
    }
  }

  private stopAnimation(): void {
    this.stopTimer();
    this.playing.set(false);
  }
}
