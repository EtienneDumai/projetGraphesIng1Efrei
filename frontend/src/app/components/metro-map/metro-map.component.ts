<<<<<<< HEAD
import {
  afterNextRender,
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  effect,
  ElementRef,
  inject,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { asArray } from 'ol/color';
import { defaults as defaultControls, ScaleLine } from 'ol/control';
import { boundingExtent, Extent } from 'ol/extent';
import Feature, { FeatureLike } from 'ol/Feature';
import { LineString, MultiLineString, Point, Polygon } from 'ol/geom';
import TileLayer from 'ol/layer/Tile';
import VectorLayer from 'ol/layer/Vector';
import OlMap from 'ol/Map';
import MapBrowserEvent from 'ol/MapBrowserEvent';
import Overlay from 'ol/Overlay';
import { fromLonLat } from 'ol/proj';
import VectorSource from 'ol/source/Vector';
import OSM, { ATTRIBUTION } from 'ol/source/OSM';
import { Circle as CircleStyle, Fill, Stroke, Style, Text } from 'ol/style';
import View from 'ol/View';

import { Itinerary, LineRef, MstEdge, SettledNode, Station, TransportMode } from '../../models/api.models';
import { ItineraryStore } from '../../services/itinerary-store/itinerary-store.service';
import { MapState } from '../../services/map-state/map-state.service';
import { MetroData } from '../../services/metro-data/metro-data.service';
import { NetworkStore } from '../../services/network-store/network-store.service';
import { COMPONENT_COLORS } from '../../utils/colors';
import { LineBadge } from '../line-badge/line-badge.component';
import { ModeFilter } from '../mode-filter/mode-filter.component';
import { StationCard } from '../station-card/station-card.component';

const PARIS = fromLonLat([2.3522, 48.8566]);
const INK = '#1b1b1f';
const BRAND = '#233c8f';
const GREY = '#9aa3b2';
const MST_LAST = '#ff3d00';
const EXPLORE = '#f59e0b';
/** Épaisseur des lignes sur le plan : le RER ressort, le tram et les navettes sont plus fins. */
const LINE_WIDTH: Record<string, number> = { metro: 4, rer: 5, train: 3.5, ter: 3, tram: 3, navette: 3, bus: 2 };

type LonLat = [number, number];
type StationMode = 'normal' | 'mst' | 'components';

interface Tip {
  name: string;
  lines: LineRef[];
  x: number;
  y: number;
}

/** Plan du métro sur fond OpenStreetMap (OpenLayers), avec l'itinéraire, l'ACPM ou la connexité par-dessus. */
@Component({
  selector: 'app-metro-map',
  imports: [StationCard, LineBadge, ModeFilter],
  templateUrl: './metro-map.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { class: 'relative block h-full min-h-80' },
})
export class MetroMap {
  private readonly data = inject(MetroData);
  private readonly state = inject(MapState);
  private readonly itinerary = inject(ItineraryStore);
  private readonly network = inject(NetworkStore);

  private readonly container = viewChild.required<ElementRef<HTMLDivElement>>('map');
  private readonly pulseEl = viewChild.required<ElementRef<HTMLDivElement>>('pulse');

  protected readonly selectedStation = this.state.selectedStation;
  protected readonly overlay = this.state.overlay;
  protected readonly mstShown = this.network.shown;
  protected readonly mstTotal = this.network.total;
  protected readonly tip = signal<Tip | null>(null);
  protected readonly modes = this.data.modes;
  protected readonly hiddenModes = this.state.hiddenModes;
  /** Menu « Modes affichés » ouvert. */
  protected readonly filterOpen = signal(false);

  private map?: OlMap;
  private pulse?: Overlay;
  private readonly mapReady = signal(false);
  /** On ne recadre sur tout le réseau qu'au premier dessin, pas à chaque changement de filtre. */
  private framed = false;

  // sources et couches, de bas en haut
  private readonly lineSource = new VectorSource();
  private readonly overlaySource = new VectorSource();
  private readonly stationSource = new VectorSource();
  private readonly highlightSource = new VectorSource();
  private readonly pinSource = new VectorSource();

  private readonly lineLayer = new VectorLayer({
    source: this.lineSource,
    zIndex: 1,
    style: (f) => this.lineStyle(f),
  });
  private readonly overlayLayer = new VectorLayer({
    source: this.overlaySource,
    zIndex: 2,
    style: (f) => this.overlayStyle(f),
  });
  private readonly stationLayer = new VectorLayer({
    source: this.stationSource,
    zIndex: 3,
    style: (f, res) => this.stationStyle(f, res),
  });
  private readonly highlightLayer = new VectorLayer({
    source: this.highlightSource,
    zIndex: 4,
    style: (f) => this.highlightStyle(f),
  });
  private readonly pinLayer = new VectorLayer({
    source: this.pinSource,
    zIndex: 5,
    style: (f) => this.pinStyle(f),
  });

  // état de dessin lu par les fonctions de style
  private greyLines = false;
  private stationOpacity = 1;
  private stationMode: StationMode = 'normal';
  private hoveredStep: number | null = null;
  private readonly mstStations = new Set<string>();
  private componentColor = new Map<string, string>();
  private componentFallback = GREY;
  private readonly styleCache = new Map<string, Style | Style[]>();

  // dessin incrémental de l'ACPM
  private mstDrawn = 0;
  private mstRef: unknown = null;
  private mstLast: Feature[] = [];

  // dessin incrémental de l'exploration de Dijkstra
  private traceDrawn = 0;
  private traceRef: unknown = null;
  private traceFrontier: Feature[] = [];

  constructor() {
    afterNextRender(() => this.init());
    inject(DestroyRef).onDestroy(() => {
      this.map?.setTarget(undefined);
      this.map?.dispose();
    });

    // fond : lignes + stations, selon les modes affichés
    effect(() => {
      const geo = this.data.linesGeo();
      const stations = this.data.stations();
      const hidden = this.state.hiddenModes();
      if (!this.mapReady() || !geo) return;
      untracked(() => this.drawBase(stations, hidden));
    });

    // surcouche selon l'onglet
    effect(() => {
      const overlay = this.state.overlay();
      const it = this.itinerary.result();
      const mst = this.network.mst();
      const shown = this.network.shown();
      const conn = this.network.connectivity();
      const tracing = this.itinerary.tracing();
      const traceShown = this.itinerary.traceShown();
      if (!this.mapReady() || !this.data.linesGeo()) return;
      untracked(() => {
        if (overlay === 'route' && it && tracing) this.drawTrace(it, traceShown);
        else if (overlay === 'route') this.drawItinerary(it);
        else if (overlay === 'network' && mst) this.drawMst(mst, mst.edges, shown);
        else if (overlay === 'network' && conn) this.drawConnectivity(conn.components, conn.connected);
        else this.resetOverlay(1);
      });
    });

    effect(() => {
      const idx = this.state.hoveredStep();
      untracked(() => {
        this.hoveredStep = idx;
        this.overlayLayer.changed();
      });
    });

    effect(() => {
      const id = this.state.selectedStation();
      if (!this.mapReady() || !this.data.linesGeo()) return;
      untracked(() => this.drawSelection(id));
    });

    effect(() => {
      const f = this.state.focus();
      const s = f && this.data.station(f.stationId);
      if (!this.mapReady() || !s) return;
      untracked(() => {
        const view = this.map!.getView();
        view.animate({ center: fromLonLat([s.lon, s.lat]), zoom: Math.max(view.getZoom() ?? 12, 14), duration: 600 });
      });
    });
  }

  protected zoomBy(delta: number): void {
    const view = this.map?.getView();
    if (view) view.animate({ zoom: (view.getZoom() ?? 12) + delta, duration: 200 });
  }

  protected recenter(): void {
    const extent = this.stationExtent();
    if (extent) this.map?.getView().fit(extent, { padding: [20, 20, 20, 20], duration: 400 });
  }

  private init(): void {
    this.pulse = new Overlay({
      element: this.pulseEl().nativeElement,
      positioning: 'center-center',
      stopEvent: false,
    });

    const map = new OlMap({
      target: this.container().nativeElement,
      controls: defaultControls({ zoom: false, rotate: false, attributionOptions: { collapsible: false } }).extend([
        new ScaleLine({ units: 'metric' }),
      ]),
      layers: [
        new TileLayer({
          // fond OSM désaturé pour que les couleurs des lignes ressortent (classes Tailwind sur le canvas)
          className: 'ol-layer grayscale-[85%] brightness-105 contrast-90',
          source: new OSM({
            attributions: [ATTRIBUTION, 'Données IDFM'],
          }),
        }),
        this.lineLayer,
        this.overlayLayer,
        this.stationLayer,
        this.highlightLayer,
        this.pinLayer,
      ],
      overlays: [this.pulse],
      view: new View({ center: PARIS, zoom: 12, minZoom: 10, maxZoom: 18, enableRotation: false }),
    });

    map.on('click', (ev) => this.state.selectedStation.set(this.stationAt(ev)));
    map.on('pointermove', (ev) => this.onPointerMove(ev));
    this.container().nativeElement.addEventListener('pointerleave', () => this.tip.set(null));

    this.map = map;
    this.mapReady.set(true);
  }

  // ---------- interactions ----------

  /** Id de la station sous le pointeur (plan ou arrêt de l'itinéraire). */
  private stationAt(ev: MapBrowserEvent<PointerEvent | KeyboardEvent | WheelEvent>): string | null {
    const f = this.map?.forEachFeatureAtPixel(ev.pixel, (feat) => (feat.get('stationId') ? feat : undefined), {
      layerFilter: (l) => l === this.stationLayer || l === this.highlightLayer,
      hitTolerance: 4,
    });
    return (f?.get('stationId') as string | undefined) ?? null;
  }

  private onPointerMove(ev: MapBrowserEvent<PointerEvent | KeyboardEvent | WheelEvent>): void {
    if (ev.dragging) return;
    const id = this.stationAt(ev);
    this.container().nativeElement.style.cursor = id ? 'pointer' : '';
    const s = this.data.station(id);
    this.tip.set(s ? { name: s.name, lines: s.lines, x: ev.pixel[0], y: ev.pixel[1] } : null);
  }

  // ---------- styles ----------

  private cached(key: string, make: () => Style | Style[]): Style | Style[] {
    let s = this.styleCache.get(key);
    if (!s) {
      s = make();
      this.styleCache.set(key, s);
    }
    return s;
  }

  private lineStyle(f: FeatureLike): Style | Style[] {
    const color = this.greyLines ? GREY : (f.get('color') as string);
    const width = LINE_WIDTH[f.get('mode') as string] ?? 4;
    return this.cached(`line|${color}|${width}`, () => new Style({ stroke: new Stroke({ color, width }) }));
  }

  private stationStyle(f: FeatureLike, resolution: number): Style | Style[] {
    const id = f.get('stationId') as string;
    const hub = f.get('hub') as boolean;
    const zoom = Math.round(this.map?.getView().getZoomForResolution(resolution) ?? 12);
    const k = zoom <= 11 ? 0.6 : zoom === 12 ? 0.8 : zoom === 13 ? 1 : zoom === 14 ? 1.3 : 1.6;
    const radius = (hub ? 5 : 3.5) * k;
    const width = hub ? 2 : 1.5;

    let stroke = INK;
    let fill = '#ffffff';
    let opacity = this.stationOpacity;
    if (this.stationMode === 'mst') {
      const inTree = this.mstStations.has(id);
      stroke = inTree ? INK : GREY;
      fill = inTree ? '#ffffff' : '#f1f3f4';
      opacity = inTree ? 1 : 0.45;
    } else if (this.stationMode === 'components') {
      stroke = fill = this.componentColor.get(id) ?? this.componentFallback;
      opacity = 0.9;
    }
    if (f.get('kind') === 'connector') {
      // trait qui relie les points d'une même station de correspondance (une pastille par ligne)
      return this.cached(`co|${radius}|${width}|${stroke}|${fill}|${opacity}`, () => [
        new Style({
          stroke: new Stroke({ color: rgba(stroke, opacity), width: radius * 2 + width, lineCap: 'round', lineJoin: 'round' }),
        }),
        new Style({
          fill: new Fill({ color: rgba(fill, opacity) }),
          stroke: new Stroke({ color: rgba(fill, opacity), width: Math.max(1, radius * 2 - width), lineCap: 'round', lineJoin: 'round' }),
        }),
      ]);
    }
    return this.cached(`st|${radius}|${width}|${stroke}|${fill}|${opacity}`, () =>
      new Style({
        image: new CircleStyle({
          radius,
          fill: new Fill({ color: rgba(fill, opacity) }),
          stroke: new Stroke({ color: rgba(stroke, opacity), width }),
        }),
      }),
    );
  }

  private overlayStyle(f: FeatureLike): Style | Style[] {
    const kind = f.get('kind') as string;
    const color = f.get('color') as string;
    const step = f.get('step') as number | undefined;
    const dim = this.hoveredStep !== null && step !== undefined && step !== this.hoveredStep;
    const a = dim ? 0.3 : 1;
    switch (kind) {
      case 'casing':
        return this.cached(`casing|${a}`, () => new Style({ stroke: new Stroke({ color: rgba('#ffffff', a), width: 11 }) }));
      case 'ride':
        return this.cached(`ride|${color}|${a}`, () => new Style({ stroke: new Stroke({ color: rgba(color, a), width: 7 }) }));
      case 'walk':
        return this.cached(`walk|${a}`, () =>
          new Style({ stroke: new Stroke({ color: rgba('#5f6368', a), width: 4, lineDash: [2, 8], lineCap: 'round' }) }),
        );
      case 'explore':
        return this.cached('explore', () =>
          new Style({ stroke: new Stroke({ color: rgba(EXPLORE, 0.85), width: 3, lineCap: 'round' }) }),
        );
      case 'explore-done':
        return this.cached('explore-done', () =>
          new Style({ stroke: new Stroke({ color: rgba(EXPLORE, 0.35), width: 2.5, lineCap: 'round' }) }),
        );
      case 'settled':
        return this.cached('settled', () =>
          new Style({
            image: new CircleStyle({
              radius: 4,
              fill: new Fill({ color: EXPLORE }),
              stroke: new Stroke({ color: '#ffffff', width: 1.5 }),
            }),
          }),
        );
      default: // arête de l'ACPM
        return this.cached(`mst|${color}`, () =>
          new Style({ stroke: new Stroke({ color, width: 5, lineCap: 'round' }) }),
        );
    }
  }

  private highlightStyle(f: FeatureLike): Style | Style[] {
    const kind = f.get('kind') as string;
    if (kind === 'stop') {
      const end = f.get('end') as boolean;
      const color = end ? INK : (f.get('color') as string);
      return this.cached(`stop|${end}|${color}`, () =>
        new Style({
          image: new CircleStyle({
            radius: end ? 6 : 4,
            fill: new Fill({ color: '#ffffff' }),
            stroke: new Stroke({ color, width: end ? 2.5 : 2 }),
          }),
        }),
      );
    }
    if (kind === 'mst-edge') {
      return this.cached('mst-edge', () =>
        new Style({ stroke: new Stroke({ color: rgba(MST_LAST, 0.55), width: 9, lineCap: 'round' }) }),
      );
    }
    return this.cached('mst-node', () =>
      new Style({
        image: new CircleStyle({
          radius: 8,
          fill: new Fill({ color: '#ffffff' }),
          stroke: new Stroke({ color: MST_LAST, width: 3 }),
        }),
      }),
    );
  }

  private pinStyle(f: FeatureLike): Style | Style[] {
    const label = f.get('label') as 'A' | 'B';
    const start = label === 'A';
    return this.cached(`pin|${label}`, () =>
      new Style({
        image: new CircleStyle({
          radius: 14,
          fill: new Fill({ color: start ? '#ffffff' : BRAND }),
          stroke: new Stroke({ color: start ? BRAND : '#ffffff', width: 3 }),
        }),
        text: new Text({
          text: label,
          font: '800 13px Inter, system-ui, sans-serif',
          fill: new Fill({ color: start ? BRAND : '#ffffff' }),
        }),
      }),
    );
  }

  // ---------- fond de carte ----------

  private drawBase(stations: Station[], hidden: ReadonlySet<TransportMode>): void {
    const geo = this.data.linesGeo();
    if (!geo || !this.map) return;
    const lineMode = new Map(this.data.lines().map((l) => [l.id, l.mode ?? 'metro']));
    const visible = (lineId: string) => !hidden.has(lineMode.get(lineId) ?? 'metro');

    this.lineSource.clear();
    this.lineSource.addFeatures(
      geo.features.filter((f) => !hidden.has(f.properties.mode ?? 'metro')).map(
        (f) =>
          new Feature({
            geometry: new MultiLineString(f.geometry.coordinates.map((part) => part.map((c) => fromLonLat(c)))),
            color: f.properties.color,
            mode: f.properties.mode ?? 'metro',
          }),
      ),
    );

    // une pastille par ligne, posée sur le tracé ; les correspondances sont reliées par un trait.
    // Les traits sont ajoutés avant les pastilles pour être dessinés dessous.
    const connectors: Feature[] = [];
    const dots: Feature[] = [];
    for (const s of stations) {
      const shown = s.lines.filter((l) => visible(l.id));
      if (!shown.length) continue;
      const hub = shown.length > 1;
      const positions = s.positions?.length ? s.positions.filter((p) => visible(p.line)) : [{ lon: s.lon, lat: s.lat }];
      const pts = uniquePoints(positions.map((p) => fromLonLat([p.lon, p.lat])));
      if (pts.length > 1) {
        // 2 lignes : un trait ; 3 et plus : une forme pleine qui englobe les pastilles
        const geometry = pts.length > 2 ? new Polygon([ringAround(pts)]) : new LineString(pts);
        connectors.push(new Feature({ geometry, kind: 'connector', stationId: s.id, hub }));
      }
      for (const p of pts) dots.push(new Feature({ geometry: new Point(p), stationId: s.id, hub }));
    }
    this.stationSource.clear();
    this.stationSource.addFeatures([...connectors, ...dots]);

    if (!this.framed) {
      this.framed = true;
      this.recenter();
    }
  }

  private stationExtent(): Extent | null {
    const st = this.data.stations();
    if (!st.length) return null;
    return boundingExtent(st.map((s) => fromLonLat([s.lon, s.lat])));
  }

  /** Position d'une station sur le tracé d'une ligne (ou au centre de ses lignes). */
  private pos(id: string, line?: string | null): number[] | null {
    const s = this.data.station(id);
    if (!s) return null;
    const p = (line && s.positions?.find((x) => x.line === line)) || s;
    return fromLonLat([p.lon, p.lat]);
  }

  private resetOverlay(baseOpacity: number, grey = false): void {
    this.overlaySource.clear();
    this.highlightSource.clear();
    this.pinSource.clear();
    this.mstDrawn = 0;
    this.mstRef = null;
    this.mstLast = [];
    this.mstStations.clear();
    this.traceDrawn = 0;
    this.traceRef = null;
    this.traceFrontier = [];

    this.greyLines = grey;
    this.lineLayer.setOpacity(baseOpacity);
    this.lineLayer.changed();
    this.stationOpacity = Math.max(baseOpacity, 0.35);
    this.stationMode = 'normal';
    this.stationLayer.changed();
  }

  // ---------- itinéraire ----------

  private drawItinerary(it: Itinerary | null): void {
    this.resetOverlay(it ? 0.25 : 0.9);
    if (!it || !this.map) return;

    const points: number[][] = [];
    const overlay: Feature[] = [];
    const stops: Feature[] = [];
    it.steps.forEach((step, i) => {
      if (step.type === 'ride') {
        const geometry = new LineString(step.coordinates.map((c) => fromLonLat(c as LonLat)));
        overlay.push(new Feature({ geometry, kind: 'casing', step: i }));
        overlay.push(new Feature({ geometry, kind: 'ride', step: i, color: step.line.color }));
        step.stops.forEach((s, k) => {
          const p = fromLonLat([s.lon, s.lat]);
          points.push(p);
          stops.push(
            new Feature({
              geometry: new Point(p),
              kind: 'stop',
              stationId: s.id,
              end: k === 0 || k === step.stops.length - 1,
              color: step.line.color,
            }),
          );
        });
      } else if (step.station.id !== step.to_station.id) {
        overlay.push(
          new Feature({
            geometry: new LineString([
              fromLonLat([step.station.lon, step.station.lat]),
              fromLonLat([step.to_station.lon, step.to_station.lat]),
            ]),
            kind: 'walk',
            step: i,
          }),
        );
      }
    });
    // l'exploration de Dijkstra reste en fond, en pâle, une fois l'animation finie
    if (it.trace) overlay.unshift(...this.exploreFeatures(it.trace.settled, 'explore-done'));
    this.overlaySource.addFeatures(overlay);
    this.highlightSource.addFeatures(stops);

    // départ et arrivée
    this.pinSource.addFeatures([
      new Feature({ geometry: new Point(fromLonLat([it.from.lon, it.from.lat])), label: 'A' }),
      new Feature({ geometry: new Point(fromLonLat([it.to.lon, it.to.lat])), label: 'B' }),
    ]);

    if (points.length) {
      this.map.getView().fit(boundingExtent(points), { padding: [60, 60, 60, 60], maxZoom: 15, duration: 400 });
    }
  }

  // ---------- exploration de Dijkstra ----------

  private drawTrace(it: Itinerary, shown: number): void {
    const settled = it.trace?.settled ?? [];
    if (it !== this.traceRef || shown < this.traceDrawn) {
      this.resetOverlay(0.25);
      this.traceRef = it;
      this.pinSource.addFeatures([
        new Feature({ geometry: new Point(this.pos(it.from.id) ?? fromLonLat([it.from.lon, it.from.lat])), label: 'A' }),
        new Feature({ geometry: new Point(this.pos(it.to.id) ?? fromLonLat([it.to.lon, it.to.lat])), label: 'B' }),
      ]);
      // on cadre sur toute la zone que Dijkstra va explorer
      const pts = settled.map((n) => this.pos(n.id)).filter((p): p is number[] => !!p);
      if (pts.length) {
        this.map?.getView().fit(boundingExtent(pts), { padding: [60, 60, 60, 60], maxZoom: 14, duration: 400 });
      }
    }

    this.overlaySource.addFeatures(this.exploreFeatures(settled.slice(this.traceDrawn, shown), 'explore'));
    this.traceDrawn = shown;

    // station qui vient de sortir du tas
    for (const f of this.traceFrontier) this.highlightSource.removeFeature(f);
    this.traceFrontier = [];
    const last = shown > 0 ? settled[shown - 1] : null;
    const p = last && this.pos(last.id, last.line);
    if (p) {
      this.traceFrontier = [new Feature({ geometry: new Point(p), kind: 'mst-node' })];
      this.highlightSource.addFeatures(this.traceFrontier);
    }
  }

  /** Arêtes de l'arbre des plus courts chemins + stations fixées. */
  private exploreFeatures(nodes: SettledNode[], kind: 'explore' | 'explore-done'): Feature[] {
    const edges: Feature[] = [];
    const points: Feature[] = [];
    for (const n of nodes) {
      const to = this.pos(n.id, n.line);
      if (!to) continue;
      const from = n.from ? this.pos(n.from, n.line) : null;
      if (from) edges.push(new Feature({ geometry: new LineString([from, to]), kind }));
      if (kind === 'explore') points.push(new Feature({ geometry: new Point(to), kind: 'settled' }));
    }
    return [...edges, ...points];
  }

  // ---------- ACPM ----------

  private drawMst(ref: unknown, edges: MstEdge[], shown: number): void {
    if (ref !== this.mstRef || shown < this.mstDrawn) {
      this.resetOverlay(0.35, true);
      this.mstRef = ref;
    }
    this.stationMode = 'mst';

    const lines = this.data.lineById();
    const added: Feature[] = [];
    for (let i = this.mstDrawn; i < shown; i++) {
      const e = edges[i];
      const a = this.data.station(e.u);
      const b = this.data.station(e.v);
      if (!a || !b) continue;
      added.push(
        new Feature({
          geometry: new LineString([this.pos(a.id, e.line)!, this.pos(b.id, e.line)!]),
          kind: 'mst',
          color: (e.line && lines.get(e.line)?.color) || BRAND,
        }),
      );
      this.mstStations.add(a.id);
      this.mstStations.add(b.id);
    }
    this.overlaySource.addFeatures(added);
    this.mstDrawn = shown;
    this.stationLayer.changed();

    // dernière arête ajoutée
    for (const f of this.mstLast) this.highlightSource.removeFeature(f);
    this.mstLast = [];
    const last = shown > 0 && shown < edges.length ? edges[shown - 1] : null;
    const a = last && this.data.station(last.u);
    const b = last && this.data.station(last.v);
    if (a && b) {
      const pa = this.pos(a.id, last.line)!;
      const pb = this.pos(b.id, last.line)!;
      this.mstLast = [
        new Feature({ geometry: new LineString([pa, pb]), kind: 'mst-edge' }),
        new Feature({ geometry: new Point(pa), kind: 'mst-node' }),
        new Feature({ geometry: new Point(pb), kind: 'mst-node' }),
      ];
      this.highlightSource.addFeatures(this.mstLast);
    }
  }

  // ---------- connexité ----------

  private drawConnectivity(components: string[][], connected: boolean): void {
    this.resetOverlay(0.35, true);
    // la plus grosse composante en vert, les autres en couleurs vives
    const colorOf = new Map<string, string>();
    [...components]
      .sort((x, y) => y.length - x.length)
      .forEach((c, i) => c.forEach((id) => colorOf.set(id, COMPONENT_COLORS[i % COMPONENT_COLORS.length])));
    this.componentColor = colorOf;
    this.componentFallback = connected ? COMPONENT_COLORS[0] : GREY;
    this.stationMode = 'components';
    this.stationLayer.changed();
  }

  // ---------- station sélectionnée ----------

  private drawSelection(id: string | null): void {
    this.pulse?.setPosition((id && this.pos(id)) || undefined);
  }
}

/** Enlève les points confondus (deux lignes qui partagent le même quai). */
function uniquePoints(pts: number[][]): number[][] {
  const seen = new Set<string>();
  return pts.filter((p) => {
    const key = `${Math.round(p[0])}|${Math.round(p[1])}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** Points rangés autour de leur centre, en anneau fermé (contour de la correspondance). */
function ringAround(pts: number[][]): number[][] {
  if (pts.length < 3) return pts;
  const cx = pts.reduce((s, p) => s + p[0], 0) / pts.length;
  const cy = pts.reduce((s, p) => s + p[1], 0) / pts.length;
  const sorted = [...pts].sort((a, b) => Math.atan2(a[1] - cy, a[0] - cx) - Math.atan2(b[1] - cy, b[0] - cx));
  return [...sorted, sorted[0]];
}

/** "#233c8f" + 0.5 -> "rgba(35,60,143,0.5)" */
function rgba(color: string, alpha: number): string {
  const [r, g, b] = asArray(color);
  return `rgba(${r},${g},${b},${alpha})`;
}
=======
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
            'line-color': ['coalesce', ['get', 'color'], '#233c8f'],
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
        : ['coalesce', ['get', 'color'], '#233c8f'],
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
>>>>>>> master
