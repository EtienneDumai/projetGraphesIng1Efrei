# Backend (données + algos + API)

API FastAPI du projet : chargement du réseau, Dijkstra V2 et V3, connexité, ACPM, temps réel, et scripts de préparation des données GTFS. Retour au [README principal](../README.md).

## Installation

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate      # sous Windows : .venv\Scripts\activate
pip install -r requirements.txt
```

Lancer l'API :

```bash
uvicorn app.main:app --reload
```

La doc Swagger est sur http://127.0.0.1:8000/docs

Lancer les tests :

```bash
pytest
```

## Données

Les fichiers de `data/` sont déjà générés, donc pas besoin du GTFS pour lancer l'API.

Pour les régénérer, mettre le GTFS dans `data/raw/gtfs/` et les tracés dans `data/raw/` (le dossier `raw` n'est pas versionné, le GTFS fait presque 1 Go), puis :

```bash
python -m pipeline.build_metro --gtfs data/raw/gtfs
python -m pipeline.build_geometry --traces data/raw/traces-du-reseau-ferre-idf.geojson
```

### Autres modes (RER, Transilien, tram...)

Par défaut le script ne garde que le métro (c'est ce que demande le sujet). L'option `--modes` en ajoute d'autres :

```bash
python -m pipeline.build_metro --gtfs data/raw/gtfs --modes rail --out data/idf
python -m pipeline.build_geometry --traces data/raw/traces-du-reseau-ferre-idf.geojson --data data/idf
```

- modes possibles : `metro`, `rer`, `train` (Transilien), `tram`, `navette` (CDG VAL, Orlyval, funiculaire, câble C1), `ter`, `bus`
- `rail` = métro + RER + train + tram + navettes, `all` = tout (bus compris, beaucoup plus lourd et sans tracés)
- chaque ligne a un champ `mode` dans `lines.json`
- `graph.json` contient en plus `walks` : les correspondances à pied entre deux stations différentes (Châtelet ↔ Châtelet - Les Halles). Le Dijkstra V2 s'en sert quand il y a plusieurs modes, sinon le métro et le RER ne seraient pas reliés. Le V3 utilise directement les correspondances entre quais.

`data/idf/` (49 lignes, 969 stations) est généré comme ça. Pour lancer l'API dessus : `METRO_DATA_DIR=data/idf uvicorn app.main:app --reload`. Docker l'utilise par défaut (voir `docker-compose.yml`).

Le GTFS complet se télécharge ici (zip de 128 Mo) : https://eu.ftp.opendatasoft.com/stif/GTFS/IDFM-gtfs.zip

Où trouver les fichiers :
- GTFS IDFM : lien SharePoint du sujet (version du 02/03/2024) ou https://data.iledefrance-mobilites.fr/explore/dataset/offre-horaires-tc-gtfs-idfm/
- Tracés : https://data.iledefrance-mobilites.fr/explore/dataset/traces-du-reseau-ferre-idf/ (export GeoJSON). Les 16 lignes y sont, 3bis et 7bis compris.

Pour l'instant, les données viennent du GTFS IDFM actuel (du 17/11 au 16/12/2026 pour `data/`, du 21/11 au 23/12/2026 pour `data/idf/`), parce que le lien SharePoint du prof demande une connexion. Pour revenir à la version de 2024, il suffit de relancer les deux commandes avec son GTFS. Ça prend une dizaine de secondes.

Ce qu'il y a dans `data/` :
- `stations.json` : les 321 stations (id, nom, position, lignes, quais, accessibilité)
- `lines.json` : les 16 lignes avec leurs couleurs
- `graph.json` : le graphe des stations, orienté. Une arête = `{from, to, line, duration}`, la durée vaut la médiane du GTFS + 10 s
- `platforms.json` : les quais et leur station
- `transfers.json` : les temps de correspondance entre quais
- `timetable.json.gz` : tous les horaires du métro, compressés
- `edges_geometry.json` et `lines.geojson` : les vrais tracés pour la carte

`MetroNetwork().undirected_edges()` renvoie le graphe non orienté utilisé pour la connexité et Kruskal. Si les deux sens n'ont pas la même durée, on garde la plus petite. En multimodal, les marches entre stations y sont aussi (avec `line` à `null`).

## API

- `GET /stations` : liste des stations. `accessible_lines` donne les lignes dont le quai est accessible en fauteuil dans la station. Chaque station a aussi `positions` : `[{line, lon, lat}]`, sa position sur le tracé de chacune de ses lignes (pour que les points de la carte tombent pile sur les lignes)
- `GET /lines` : les lignes en GeoJSON (MultiLineString + couleur + `mode`)
- `GET /route?from=...&to=...&depart=2026-11-18T08:30` : itinéraire
  - `from` / `to` : id ou nom de station
  - `arrivee=...` à la place de `depart` pour « arriver avant »
  - `version=2` pour le Dijkstra sans horaires (par défaut c'est la V3)
  - `modes=metro,rer` pour n'autoriser que certains modes (par défaut tous ceux des données). Les marches entre stations restent toujours permises
  - `trace=true` pour recevoir aussi `trace` : l'ordre dans lequel Dijkstra fixe les stations, `{algorithm, nodes, settled: [{id, from, line, cost}]}`. Le front s'en sert pour animer l'algorithme. En V3 l'algo travaille sur les quais : on garde le premier quai atteint de chaque station
  - `accessible=true` pour un trajet en fauteuil roulant : on ne monte et ne descend qu'à un quai accessible (`wheelchair_boarding = 1` dans le GTFS, quai par quai), et les correspondances se font seulement entre quais accessibles. On peut traverser un quai non accessible sans descendre du train. L'accessibilité est lue quai par quai parce qu'une station marquée non accessible peut avoir un quai accessible (la 14 à Châtelet). En V2, un sommet devient un couple (station, ligne), sinon Dijkstra ne saurait pas si on peut descendre de la ligne sur laquelle on arrive. En V3 les sommets sont déjà des quais. 29 stations sur 321 ont au moins un quai accessible (surtout la ligne 14), donc beaucoup de recherches renvoient `no_route`
- `GET /realtime/{station}` : prochains passages
- `GET /meta` : période couverte par le GTFS
- `GET /connectivity` : `{algorithm, connected, strongly_connected, stations, num_components, components, order}`. `components` contient les ids des stations, la plus grande composante en premier ; `order` est l'ordre de visite du parcours
- `GET /mst` : `{algorithm, stations, spanning, total_weight, edges: [{u, v, line, duration, coordinates}], rejected: [{u, v, line, duration}]}`. Les arêtes sont dans l'ordre où Kruskal les choisit, `rejected` contient celles qu'il a refusées parce qu'elles fermaient un cycle. L'Union-Find fait l'union par taille et la compression de chemin. `spanning` vaut `false` si le réseau n'est pas connexe (on renvoie alors une forêt)

Exemple de réponse de `/route` (raccourci) :

```json
{
  "version": 3,
  "mode": "depart",
  "from": {"id": "IDFM:71264", "name": "Châtelet", "lat": 48.858, "lon": 2.348},
  "to": {"id": "...", "name": "Neuilly - Porte Maillot", "lat": 48.878, "lon": 2.283},
  "departure": "2026-11-18T08:30:00+01:00",
  "arrival": "2026-11-18T08:44:37+01:00",
  "duration": 877,
  "transfers": 0,
  "warnings": [],
  "steps": [
    {
      "type": "ride",
      "line": {"id": "IDFM:C01371", "name": "1", "mode": "metro", "color": "#FFBE00", "text_color": "#000000"},
      "direction": "La Défense",
      "from": {"...": "..."}, "to": {"...": "..."},
      "departure": "...", "arrival": "...",
      "wait": 87, "duration": 790, "num_stops": 10,
      "stops": [{"id": "...", "name": "Châtelet", "lat": 48.858, "lon": 2.348, "time": "..."}],
      "coordinates": [[2.348, 48.858]]
    }
  ],
  "description": "Départ de Châtelet à 08:30, ..."
}
```

Entre deux étapes `ride`, il y a une étape `transfer` : `{station, to_station, from_line, to_line, walk, wait}`. Les durées sont en secondes.

En cas d'erreur l'API renvoie `{"error": "...", "message": "..."}`, avec les codes suivants :
- `station_not_found`
- `same_station`
- `no_route`
- `no_service` (plus de métro)
- `bad_request` (par exemple un mode inconnu dans `modes`)
- `not_accessible` (avec `accessible=true`, quand le départ ou l'arrivée n'est pas accessible en fauteuil)

## Algorithmes

La V2 (`metro/route_static.py`) est un Dijkstra classique sur le graphe des stations, sans horaires, avec des correspondances à 0 s.

La V3 (`metro/route_timed.py`) est plus intéressante. Les nœuds sont les quais, et on ne minimise pas une somme de poids mais l'heure d'arrivée. Quand on est sur un quai à l'heure t, on cherche par dichotomie le prochain train qui part après t. Une correspondance coûte le temps donné par `transfers.txt`. Comme partir plus tard ne fait jamais arriver plus tôt, Dijkstra reste correct.

Pour « arriver avant », c'est le même algo à l'envers : on part de l'arrivée et on cherche le départ le plus tard possible.

Il y a un piège que je n'avais pas vu au début. Avec seulement le premier Dijkstra, une recherche à 4 h du matin depuis Châtelet proposait de marcher jusqu'à Hôtel de Ville pour attendre le premier train de la 11, qui passe pourtant à Châtelet juste avant. Même heure d'arrivée, mais trajet absurde. Du coup, en mode départ, on fait trois passes :
1. au plus tôt, pour trouver l'heure d'arrivée ;
2. à rebours, pour trouver le départ le plus tard qui arrive à cette heure-là ;
3. au plus tôt depuis ce départ, pour construire le trajet affiché.

La connexité (`metro/connectivity.py`) est un parcours en largeur, en O(V + E). On répond à deux questions : le graphe non orienté est-il d'un seul morceau, et peut-on vraiment aller de partout à partout en respectant le sens des trains (forte connexité) ? Pour la deuxième, deux parcours depuis la même station suffisent : un dans le sens des arcs, un dans le graphe retourné.

L'ACPM (`metro/mst.py`) est un Kruskal : on sort les arêtes du tas par durée croissante et un Union-Find (union par taille, compression de chemin) refuse celles qui feraient un cycle. Il s'arrête dès qu'il a V - 1 arêtes. Les tests comparent son poids à celui d'un Prim.

Le sujet interdit les bibliothèques pour ces algorithmes : tout est dans `metro/`, y compris le tas (`metro/heap.py`) et la dichotomie sur les horaires (`metro/timetable.py`). Pour vérifier la V3, `test_dijkstra_matches_connection_scan` la compare à un autre algorithme (Connection Scan) sur 25 trajets tirés au hasard. Les heures d'arrivée doivent être exactement les mêmes.

Ce qui m'a pris du temps dans les données :
- les horaires au-delà de minuit : `25:06:00` veut dire 1h06 le lendemain, donc pour une recherche à 0h20 il faut aussi charger les trains de la veille ;
- les jours fériés, qui passent par `calendar_dates.txt` ;
- les dates hors de la période du GTFS : on prend le même jour de la semaine dans la période couverte, et on le signale dans `warnings` ;
- les branches des lignes 7 et 13 : elles sont vérifiées par un test (Maison Blanche et La Fourche).

## Temps réel

Il faut un compte sur https://prim.iledefrance-mobilites.fr. Copier `.env.example` en `.env` et mettre le jeton dans `PRIM_API_KEY`.

Les réponses sont gardées 60 s en cache, et on compte les appels de la journée pour ne pas dépasser le quota. S'il n'y a pas de jeton, ou si PRIM ne répond pas, l'API renvoie les horaires théoriques avec `"source": "theoretical"`. Le front peut donc toujours afficher quelque chose.

Attention : je n'ai pas encore pu tester avec la vraie API PRIM. Les tests utilisent de fausses réponses construites à partir de la doc SIRI Lite. Il faudra vérifier le format dès qu'on aura le jeton.
