# Backend : données, itinéraires, API

Partie « données et V3 » du projet : pipeline GTFS IDFM, Dijkstra V2 et V3 (avec « arriver avant »), tracés réels des lignes, temps réel PRIM, et l'API FastAPI qui expose tout ça au front.

## Démarrer

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate          # Windows : .venv\Scripts\activate
pip install -r requirements.txt

uvicorn app.main:app --reload      # http://127.0.0.1:8000/docs (Swagger)
pytest                             # 46 tests
```

Les données compactes sont déjà dans `data/` (~1 Mo), donc l'API démarre sans le GTFS.

## Régénérer les données

Les fichiers bruts vont dans `backend/data/raw/` (ignoré par git) :

```bash
# 1. GTFS : routes, trips, stops, stop_times, transfers, calendar, calendar_dates (+ object_codes_extension si présent)
python -m pipeline.build_metro --gtfs data/raw/gtfs

# 2. Tracés « Tracés du réseau ferré d'IDF » (GeoJSON IDFM). Sans --traces : segments droits.
python -m pipeline.build_geometry --traces data/raw/traces-du-reseau-ferre-idf.geojson
```

Sources :
- GTFS du prof (02/03/2024) : lien SharePoint du sujet. Le GTFS IDFM courant se télécharge aussi sur [data.iledefrance-mobilites.fr](https://data.iledefrance-mobilites.fr/explore/dataset/offre-horaires-tc-gtfs-idfm/).
- Tracés : [traces-du-reseau-ferre-idf](https://data.iledefrance-mobilites.fr/explore/dataset/traces-du-reseau-ferre-idf/) (export GeoJSON). Ils couvrent bien les 16 lignes, 3bis et 7bis compris. La jointure se fait par `idrefligc` = `route_id` GTFS.

Les données versionnées ont été générées depuis le **GTFS IDFM courant** (valable du 17/11 au 16/12/2026). Pour revenir au GTFS du 02/03/2024 du sujet, il suffit de relancer les deux commandes.

Le pipeline lit `stop_times.txt` (675 Mo) en flux en ~8 s et ~300 Mo de RAM.

## Fichiers produits (`data/`)

| Fichier | Contenu | Pour qui |
|---|---|---|
| `stations.json` | 321 stations commerciales (`parent_station`) : id, nom, lat/lon, lignes, quais, accessibilité, références PRIM | tous |
| `lines.json` | 16 lignes : id GTFS, nom (`3bis`, `7bis`), couleurs officielles | tous |
| `graph.json` | Graphe statique **orienté** : `nodes` (ids de station), `edges` `{from, to, line, duration, trips, headsigns}`. Durée = médiane GTFS + 10 s d'arrêt. | Lola (connexité, Kruskal), Dijkstra V2 |
| `platforms.json` | 803 quais → station, lignes, position | V3 |
| `transfers.json` | 1995 correspondances quai → quai en secondes (`transfers.txt`, filtré métro) | V3 |
| `timetable.json.gz` | Horaires compactés : motifs de desserte × profils de temps × heure de départ, plus le calendrier | V3 |
| `edges_geometry.json` | Tracé réel `[lon, lat]` de chaque arête `"u|v|route_id"` | Quentin (trajet, animation ACPM) |
| `lines.geojson` | Une `MultiLineString` par ligne avec ses couleurs | Quentin (couche des lignes) |

**Lola** : `MetroNetwork().undirected_edges()` donne directement le graphe non orienté (une arête par paire de stations et par ligne, poids min des deux sens) pour la connexité et Kruskal. Le graphe orienté garde les sens uniques (boucle d'Auteuil sur la 10, boucle de la 7bis).

## Contrat d'API

| Endpoint | Paramètres | Réponse |
|---|---|---|
| `GET /stations` | – | `[{id, name, lat, lon, lines: [{id, name, color, text_color}], wheelchair}]` |
| `GET /lines` | – | `FeatureCollection` GeoJSON, une `MultiLineString` par ligne |
| `GET /route` | `from`, `to` (id, id de quai ou nom), `depart` **ou** `arrivee` (ISO 8601, défaut : maintenant), `version` (2 ou 3, défaut 3) | itinéraire, voir ci-dessous |
| `GET /realtime/{station}` | id ou nom | `{station, source: realtime\|theoretical, fetched_at, message, departures: [{line, direction, next: [{time, realtime, minutes}]}]}` |
| `GET /meta` | – | période couverte par le GTFS, volumétrie |
| `GET /connectivity`, `GET /mst` | – | **à brancher par Lola** dans `app/main.py` |

Itinéraire (`/route`) :

```jsonc
{
  "version": 3, "mode": "depart",
  "from": {"id": "IDFM:71264", "name": "Châtelet", "lat": 48.858, "lon": 2.348}, "to": {…},
  "requested": "2026-11-18T08:30:00+01:00", "service_date": "2026-11-18", "warnings": [],
  "departure": "2026-11-18T08:30:00+01:00", "arrival": "2026-11-18T08:44:37+01:00",
  "duration": 877, "transfers": 0, "waiting": 87, "walking": 0, "in_vehicle": 790,
  "steps": [
    {"type": "ride", "line": {"id": "IDFM:C01371", "name": "1", "color": "#FFBE00", "text_color": "#000000"},
     "direction": "La Défense", "from": {…}, "to": {…},
     "departure": "…", "arrival": "…", "wait": 87, "duration": 790, "num_stops": 10,
     "stops": [{"id": "…", "name": "Châtelet", "lat": …, "lon": …, "time": "…"}, …],
     "coordinates": [[2.348, 48.858], …]},
    {"type": "transfer", "station": {…}, "to_station": {…}, "from_line": {…}, "to_line": {…}, "walk": 240, "wait": 120}
  ],
  "description": "Départ de Châtelet à 08:30, … (texte pour lecteurs d'écran)"
}
```

Les erreurs ont toujours la forme `{"error": code, "message": texte à afficher}` :
- 404 `station_not_found` (inconnue ou ambiguë) ;
- 404 `no_service` (fin de service : le message donne l'heure du premier métro) ;
- 404 `no_route` ;
- 422 `same_station` ou `bad_request`.

## Algorithmes

Tout est codé à la main, sans bibliothèque de graphe ni de routage : tas binaire (`metro/heap.py`), dichotomie (`metro/timetable.py`), Dijkstra.

**V2, `metro/route_static.py`.** Dijkstra classique sur le graphe orienté des stations. Poids = durée en secondes, correspondances à 0 s. Complexité O((V + E) log V). À durée égale, on préfère le moins de changements de ligne.

**V3, `metro/route_timed.py`.** Dijkstra dépendant du temps. Les nœuds sont les quais, et on minimise l'heure d'arrivée plutôt qu'une somme de poids :

```
arr(u, v, t) = min { arrivée(d) : d ∈ D(u, v), d ≥ t }   -- prochain départ par dichotomie
arr(u, v, t) = t + τ(u, v)                                -- correspondance à pied (transfers.txt)
```

Ces fonctions sont croissantes en t : partir plus tard ne fait jamais arriver plus tôt. Dijkstra reste donc exact. `D(u, v)` est construit pour le jour demandé à partir de `calendar` et `calendar_dates` (~0,1 s, puis mis en cache). Une requête prend quelques millisecondes.

**« Arriver avant ».** Même Dijkstra à rebours depuis l'arrivée, sur le graphe inversé, en maximisant l'heure de départ. On obtient T*, le départ le plus tardif. En mode « partir à », on enchaîne aussi les trois passes au plus tôt, au plus tard, puis au plus tôt. Sinon Dijkstra peut proposer de partir tôt pour attendre ailleurs le même train.

**Vérification.** `tests/test_real_data.py` compare l'heure d'arrivée de notre Dijkstra à celle d'un algorithme indépendant (Connection Scan) sur des requêtes aléatoires du vrai réseau. Les deux résultats doivent être identiques.

## Pièges gérés

- **Horaires au-delà de 24:00** : tout est en secondes depuis minuit du jour de service. Les trips de la veille notés 24:30 sont décalés de −24 h, donc un départ à 00:20 trouve bien le métro de 00:30.
- **Service du jour** : `calendar` + `calendar_dates` (jours fériés). Pour une date hors de la période du GTFS (par exemple le GTFS 2024 interrogé en 2026), on utilise le même jour de la semaine dans la période couverte, et on le signale dans `warnings`.
- **Branches 7 et 13** : toutes les courses sont agrégées, donc chaque terminus est couvert. Un test vérifie Maison Blanche et La Fourche, et qu'aucune station n'est orpheline. La direction affichée ne garde que les terminus compatibles avec toute l'étape.
- **Fin de service** : message clair avec l'heure du premier métro, plutôt qu'un trajet vide.
- **Temps d'arrêt de 10 s** : appliqué seulement aux durées statiques (V2, ACPM). En V3, on garde les horaires GTFS tels quels.

## Temps réel (PRIM)

Créer un compte sur [PRIM](https://prim.iledefrance-mobilites.fr), puis copier `.env.example` en `.env` et y mettre `PRIM_API_KEY`. Le jeton reste côté serveur.

- **Appels** : une requête `stop-monitoring` par zone d'arrêt (`STIF:StopArea:SP:…`, tirée de `object_codes_extension.txt`). Sans ce fichier, une requête par quai.
- **Cache et quota** : cache de 60 s par station, et compteur journalier (`PRIM_DAILY_QUOTA`).
- **Repli** : sans jeton, si le quota est atteint ou si PRIM est en panne, on renvoie l'horaire théorique avec `"source": "theoretical"` et un `message`.

Le parsing SIRI Lite est testé avec des réponses simulées. Il n'a pas encore été essayé contre la vraie API faute de jeton.
