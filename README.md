# Métro, Efrei, Dodo

Recherche du plus court chemin dans les transports d'Île-de-France (métro, RER, Transilien, tram), avec les horaires réels du GTFS IDFM. Projet de théorie des graphes, ING1 Efrei.

![Itinéraire Versailles → Gare du Nord](./docs/images/itineraire.webp "Itinéraire multimodal : RER C puis RER B")

## Contexte

Le sujet ([Sujet projet.pdf](./Sujet%20projet.pdf), données dans [Solution_Factory_IT-main](./Solution_Factory_IT-main/README.md)) demande de modéliser le métro parisien comme un graphe et propose trois versions :
- **Version 1** : les données historiques de 1998-2002 (`metro.txt`), sans horaires ;
- **Version 2** : les données GTFS d'IDFM, à extraire et filtrer, toujours sans horaires ni temps de correspondance ;
- **Version 3** : la version 2 avec les horaires de passage, les temps d'attente et les temps de correspondance. L'utilisateur donne une date et une heure.

Nous avons fait la **version 3** (la version 2 reste disponible dans l'application). Sur ce graphe, on calcule la connexité, le plus court chemin (Dijkstra) et l'arbre couvrant de poids minimum (Kruskal).

Ce qu'on a ajouté en plus :
- une interface web avec un plan OpenLayers sur fond OpenStreetMap ;
- « arriver avant » (heure d'arrivée au lieu de l'heure de départ) ;
- les trajets en fauteuil roulant ;
- les autres modes ferrés (RER, Transilien, tram, CDG VAL, Orlyval...) que l'on peut mélanger ou filtrer ;
- les prochains passages en temps réel (API PRIM d'IDFM) ;
- une option qui montre Dijkstra en train d'explorer le graphe, station par station.

## Architecture du dépôt

- [Frontend](./frontend) : application Angular (carte, recherche d'itinéraire, temps réel, réseau). Voir son [README](./frontend/README.md).
- [Backend](./backend) : API FastAPI, algorithmes de graphes et pipeline de préparation des données. Voir son [README](./backend/README.md).
- [Solution_Factory_IT-main](./Solution_Factory_IT-main) : le dépôt fourni avec le sujet et ses données d'exemple.
- [docs](./docs) : schémas et captures d'écran de cette documentation.
- `docker-compose.yml` : lance le front et le back ensemble.
- `utils.sh` : menu pour lancer le front, générer composants, services et pages Angular, et faire les commandes git courantes.

Chaque partie a sa propre documentation et sa propre procédure d'installation.

## Architecture de la solution et technologies

### Architecture

![Architecture de la solution](./docs/images/architecture.svg "Architecture de Métro, Efrei, Dodo")

- Le **navigateur** charge l'application Angular servie par **nginx**. Les appels `/api/...` sont relayés par nginx vers le **backend** (même origine, pas de CORS en production).
- Le **backend FastAPI** charge au démarrage les fichiers JSON de `backend/data/` : graphe, quais, correspondances, horaires compressés et tracés. Il ne lit jamais le GTFS brut.
- Les JSON sont produits une fois pour toutes par le **pipeline Python** à partir de l'open data IDFM (GTFS et tracés du réseau ferré).
- Le temps réel passe par l'**API PRIM**, avec un cache de 60 s et un repli sur les horaires théoriques si PRIM ne répond pas ou s'il n'y a pas de jeton.

### Technologies

- **Frontend** : Angular 21 (composants standalone, signals, nouvelle syntaxe `@if` / `@for`), OpenLayers pour la carte, Tailwind CSS 4 pour tout le style.
- **Backend** : Python 3.12, FastAPI, Uvicorn. Comme le demande le sujet, la connexité, Dijkstra et Kruskal sont écrits par nous, sans bibliothèque de graphes. Le tas binaire, l'Union-Find et la recherche dichotomique dans les horaires aussi.
- **Données** : GTFS Île-de-France Mobilités, tracés du réseau ferré IDFM, fond de carte OpenStreetMap.
- **Déploiement** : Docker et Docker Compose, nginx pour servir le front.

## Algorithmes

- **Dijkstra V2** (`backend/metro/route_static.py`) : un sommet par station, poids = durée médiane entre deux stations + 10 s d'arrêt. Les correspondances sont gratuites, comme le demande le sujet. À durée égale, on préfère le chemin avec le moins de changements.
- **Dijkstra V3** (`backend/metro/route_timed.py`) : un sommet par **quai**. On ne somme pas des poids, on garde l'heure d'arrivée sur chaque quai. Pour passer d'un quai au suivant, on cherche par dichotomie le prochain train après l'heure courante. Ça reste correct parce que partir plus tard ne fait jamais arriver plus tôt.
- **Arriver avant** : le même Dijkstra à l'envers, en cherchant le départ le plus tard possible.
- **Fauteuil roulant** : on ne monte, ne descend et ne change qu'à des quais accessibles. En V2 un sommet devient un couple (station, ligne) ; en V3 les sommets sont déjà des quais.
- **Connexité** (`backend/metro/connectivity.py`) : parcours en largeur sur le graphe non orienté, et test de forte connexité sur le graphe orienté (la 10 et la 7bis ont des tronçons à sens unique).
- **ACPM** (`backend/metro/mst.py`) : Kruskal avec Union-Find (union par taille et compression de chemin). La carte anime les arêtes dans l'ordre renvoyé par `/mst` ; elle ne recalcule pas l'arbre.

Le détail (pièges des données, tests, format des réponses) est dans le [README du backend](./backend/README.md#algorithmes).

## Fonctionnalités

- **Itinéraire** : départ / arrivée avec suggestions, « partir à » ou « arriver avant », choix V2 / V3, choix des modes de transport autorisés, option fauteuil roulant. La feuille de route détaille chaque étape, et le trajet s'affiche sur le plan.
- **Traçage de l'algorithme** : en option, la carte montre Dijkstra en train de fixer les stations une à une (en orange), puis le chemin trouvé.

  ![Dijkstra en direct](./docs/images/dijkstra.webp "Dijkstra V3 en cours d'exploration")

- **Prochains passages** : tableau des départs d'une station, en temps réel ou théoriques, actualisé toutes les 30 s.
- **Réseau** : chiffres du graphe, test de connexité, animation de la construction de l'ACPM.
- **Carte** : chaque station est posée sur le tracé de ses lignes, les correspondances sont reliées comme sur le plan RATP. Le bouton calques permet de masquer des modes.

  ![Filtre des modes affichés](./docs/images/reseau.webp "Onglet Réseau et filtre des modes")

## Développer en mode local

- Prérequis : Python 3.12+, Node.js 22+ et npm, et `ng` (`npm install -g @angular/cli`).
- Installer et lancer le backend :
    ```bash
    cd backend
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    uvicorn app.main:app --reload
    ```
    L'API répond sur http://localhost:8000 et la doc Swagger est sur http://localhost:8000/docs.
- Pour avoir le RER, le Transilien et le tram (et pas seulement le métro) :
    ```bash
    METRO_DATA_DIR=data/idf uvicorn app.main:app --reload
    ```
- Installer et lancer le frontend, dans un autre terminal :
    ```bash
    cd frontend
    npm install
    ng serve
    ```
    L'application est sur http://localhost:4200. Le serveur de dev relaie `/api` vers le backend (`frontend/proxy.conf.json`).
- Ou passer par le menu, depuis la racine :
    ```bash
    bash utils.sh
    ```
- Lancer les tests du backend :
    ```bash
    cd backend
    pytest
    ```

## Lancer l'application avec Docker

- Tout construire et lancer :
    ```bash
    docker compose up --build -d
    ```
- Ouvrir http://localhost:4200 (l'API est aussi exposée sur http://localhost:8000/docs).
- Par défaut, Docker utilise les données multimodales (`backend/data/idf`). Pour le métro seul :
    ```bash
    METRO_DATA_DIR=/app/data docker compose up --build -d
    ```
- Pour le temps réel, copier `backend/.env.example` en `backend/.env` et y mettre le jeton PRIM (`PRIM_API_KEY`). Sans jeton, l'application affiche les horaires théoriques.
- Arrêter :
    ```bash
    docker compose down
    ```

## Régénérer les données

Les fichiers de `backend/data/` sont versionnés, il n'y a rien à faire pour lancer le projet. Pour les reconstruire (nouveau GTFS, autres modes) :

- Télécharger le GTFS IDFM et les tracés dans `backend/data/raw/` (dossier non versionné) :
    ```bash
    cd backend
    mkdir -p data/raw/gtfs
    curl -o data/raw/IDFM-gtfs.zip https://eu.ftp.opendatasoft.com/stif/GTFS/IDFM-gtfs.zip
    unzip -o data/raw/IDFM-gtfs.zip -d data/raw/gtfs
    curl -o data/raw/traces.geojson.gz "https://data.iledefrance-mobilites.fr/api/explore/v2.1/catalog/datasets/traces-du-reseau-ferre-idf/exports/geojson"
    gunzip -c data/raw/traces.geojson.gz > data/raw/traces-du-reseau-ferre-idf.geojson
    ```
- Métro seul (`data/`) :
    ```bash
    python -m pipeline.build_metro --gtfs data/raw/gtfs
    python -m pipeline.build_geometry --traces data/raw/traces-du-reseau-ferre-idf.geojson
    ```
- Métro + RER + Transilien + tram + navettes (`data/idf/`) :
    ```bash
    python -m pipeline.build_metro --gtfs data/raw/gtfs --modes rail --out data/idf
    python -m pipeline.build_geometry --traces data/raw/traces-du-reseau-ferre-idf.geojson --data data/idf
    ```
