# Frontend

Application Angular de Métro, Efrei, Dodo : un plan interactif des transports d'Île-de-France, la recherche d'itinéraire avec Dijkstra (et son traçage en direct), les prochains passages et l'analyse du réseau. Retour au [README principal](../README.md).

![Itinéraire Versailles → Gare du Nord](../docs/images/itineraire.webp "Itinéraire multimodal : RER C puis RER B")

## 🌐 Contexte

Le front ne calcule aucun chemin lui-même : il interroge l'API FastAPI du [backend](../backend/README.md) et met le résultat en forme sur une carte.

Endpoints utilisés :
- `GET /stations`, `GET /lines`, `GET /meta` : chargés une seule fois au démarrage (`services/metro-data`).
- `GET /route` : recherche d'itinéraire, avec `version`, `depart` / `arrivee`, `modes` et `trace` (`services/itinerary-store`).
- `GET /realtime/{station}` : prochains passages, rappelé toutes les 30 s (`pages/realtime`).
- `GET /connectivity`, `GET /mst` : connexité et ACPM (`services/network-store`). Ces deux endpoints sont en cours d'écriture côté backend ; en attendant, le front affiche un message clair au lieu d'une erreur.

## ✨ Ce qui a été fait

### 🗺 Une carte OpenLayers

La carte (`components/metro-map`) est passée de Leaflet à **OpenLayers 10**.
- **Fond OpenStreetMap désaturé** (classes Tailwind `grayscale` sur la couche de tuiles) pour que les couleurs des lignes ressortent. Le fond CARTO utilisé avant demande maintenant une clé d'API.
- **Cinq couches vectorielles**, de bas en haut : lignes, surcouche (trajet, exploration, ACPM), stations, arrêts mis en avant, pins A/B.
- **Stations posées sur les lignes** : chaque station a un point sur le tracé de chacune de ses lignes (champ `positions` de `/stations`). Avant, elles étaient au centre de la zone d'arrêt, jusqu'à 500 m à côté des lignes (Montparnasse). Les correspondances sont reliées comme sur le plan RATP : un trait pour 2 lignes, une forme pleine à partir de 3.
- **Taille des points selon le zoom**, épaisseur des lignes selon le mode (RER plus épais, tram plus fin). Les styles sont mis en cache pour rester fluides avec près de 1 000 stations.
- **Infobulle** au survol (nom + pastilles des lignes), **fiche station** au clic (partir d'ici, aller ici, prochains passages), **halo** animé sur la station choisie.
- **Contrôles en Tailwind** : zoom, recentrer sur tout le réseau, menu des modes affichés.

### 🧭 La recherche d'itinéraire

Onglet Itinéraire (`pages/itinerary`, `services/itinerary-store`).
- **Champ station** avec suggestions, sans accents, utilisable au clavier (flèches, Entrée, Échap) : `components/station-picker`.
- Inversion départ / arrivée, « Partir à » / « Arriver avant », date et heure, choix **Dijkstra V3** (horaires réels) ou **V2** (durées moyennes).
- **Feuille de route** (`components/itinerary-result`) dessinée comme un plan de ligne : heures, direction, arrêts intermédiaires dépliables, attentes, correspondances à pied. Survoler une étape la met en avant sur la carte, cliquer sur une station centre la carte dessus.
- Le formulaire et le résultat sont gardés quand on change d'onglet (service `providedIn: 'root'`).

### 🔍 Le traçage de Dijkstra en direct

Option « Montrer le traçage de l'algorithme » dans le formulaire, décochée par défaut.

![Dijkstra en direct](../docs/images/dijkstra.webp "Dijkstra V3 en cours d'exploration")

- Le front envoie `trace=true`. L'API renvoie en plus l'ordre dans lequel les stations sortent du tas : `{id, from, line, cost}`.
- `ItineraryStore` rejoue cette liste en **6 secondes environ**, quel que soit le nombre de stations (`traceShown`, `tracing`).
- La carte dessine au fil de l'eau l'**arbre des plus courts chemins** en orange, avec un cercle rouge sur la dernière station fixée. Elle cadre d'avance toute la zone qui sera explorée.
- Le panneau montre la progression, la station en cours et son coût, avec une phrase d'explication de l'algorithme. Il propose « Passer » pendant l'animation, puis « Rejouer » une fois qu'elle est finie.
- À la fin, le trajet trouvé s'affiche par-dessus, et l'exploration reste en pâle dessous : on voit tout ce que Dijkstra a visité pour rien.

### 🚦 Les filtres de modes de transport

Avec les données multimodales (métro, RER, Transilien, tram, navettes), deux filtres indépendants, **tout coché par défaut** :
- **Sur la carte** : le bouton calques ouvre « Modes affichés ». Les lignes et les stations des modes décochés disparaissent du plan (`MapState.hiddenModes`). Un point orange sur le bouton signale qu'un filtre est actif.
- **Dans la recherche** : « Modes de transport » restreint les modes autorisés pour Dijkstra (`ItineraryStore.excludedModes`, envoyé à l'API comme `modes=metro,tram`).

Les deux utilisent le même composant `components/mode-filter`. On stocke les modes **décochés** (un ensemble vide veut dire « tout »), on ne peut pas décocher le dernier, et « Tout cocher » remet tout. Avec les données métro seules, les filtres n'apparaissent pas.

![Filtre des modes affichés](../docs/images/reseau.webp "Onglet Réseau et filtre des modes")

### ⏱ Les prochains passages

Onglet Passages (`pages/realtime`), route `/passages/:id`.
- L'URL fait foi : choisir une station change l'URL, et l'id de l'URL arrive en `input()` grâce à `withComponentInputBinding()`.
- Actualisation automatique toutes les 30 s (`timer` + `switchMap`), et un bouton « Actualiser ».
- Pastille « Temps réel » (API PRIM) ou « Horaires théoriques » (repli du backend), groupes par ligne et direction.

### 🕸 Le réseau

Onglet Réseau (`pages/network`, `services/network-store`).
- Chiffres du graphe (stations, lignes, arcs) et toutes les pastilles de lignes.
- **Connexité** : verdict, et si le graphe n'est pas connexe, la liste des composantes coloriées de la même couleur sur la carte.
- **ACPM (Kruskal)** : poids total, et un lecteur pour regarder l'arbre se construire arête par arête (lecture/pause, pas à pas, curseur, vitesse de 5 à 200 arêtes/s). La dernière arête ajoutée est mise en avant sur la carte.

### 🚇 Les pastilles de lignes

`components/line-badge` reprend les formes du plan IDFM : **rond** pour le métro, **carré arrondi** pour le RER et le Transilien, **allongé** pour le tram et les navettes. Les couleurs viennent du GTFS. Les noms trop longs sont abrégés (CDG VAL → VAL, Orlyval → OV).

### 🎨 Tout en Tailwind

- Plus aucun fichier `.css` par composant. Tout le style est en classes **Tailwind CSS 4** dans les templates.
- Le thème du projet est dans `src/styles.css` (`@theme`) : couleurs `brand`, `ink`, `canvas`, `line`..., ombres `shadow-card` / `shadow-float`, animation `animate-rise`.
- Le style de l'élément hôte se met dans `host: { class: '...' }`. Les boutons radio et les interrupteurs utilisent les variantes `has-checked:` et `peer-checked:`.
- Responsive : sur mobile, la carte passe en haut et le panneau en dessous.

### 🧱 Code régénéré avec utils.sh

Tous les composants, pages et services ont été recréés avec `utils.sh`, puis remplis. D'où les noms `*.component.ts` et `*.service.ts`. Le générateur est réglé dans `angular.json` pour ne créer **ni `.css` ni `.spec.ts`**.

Les templates n'utilisent que la nouvelle syntaxe de contrôle : `@if`, `@else`, `@for`, `@switch`, `@let`. Jamais `*ngIf` ni `*ngFor`.

## 🏗 Architecture du dossier

```
src/
├── index.html, main.ts
├── styles.css                 Tailwind + thème du projet
└── app/
    ├── app.component.*        coquille : en-tête, onglets, panneau, carte
    ├── app.routes.ts          /itineraire, /passages/:id, /reseau
    ├── components/
    │   ├── metro-map/         la carte OpenLayers
    │   ├── itinerary-result/  feuille de route d'un trajet
    │   ├── station-picker/    champ station avec suggestions
    │   ├── station-card/      fiche d'une station cliquée sur la carte
    │   ├── mode-filter/       cases à cocher des modes de transport
    │   └── line-badge/        pastille d'une ligne
    ├── pages/
    │   ├── itinerary/         onglet Itinéraire
    │   ├── realtime/          onglet Passages
    │   └── network/           onglet Réseau
    ├── services/
    │   ├── api/               appels HTTP + messages d'erreur lisibles
    │   ├── metro-data/        stations, lignes, méta (chargées une fois)
    │   ├── itinerary-store/   formulaire, résultat, animation de Dijkstra
    │   ├── network-store/     connexité, ACPM et son animation
    │   └── map-state/         état partagé entre les pages et la carte
    ├── models/api.models.ts   types des réponses de l'API
    └── utils/                 heures et durées, couleurs, noms des modes
```

## 🔄 Comment les données circulent

- **Tout est en signals.** Les services exposent des `signal` et des `computed`, et les composants sont en `OnPush`.
- **`MetroData`** charge `/stations`, `/lines` et `/meta` une fois, puis sert l'index de recherche, les lignes triées et les modes disponibles.
- **Les pages** écrivent dans les stores (`ItineraryStore`, `NetworkStore`) et dans **`MapState`** : surcouche à afficher, station choisie, étape survolée, modes masqués.
- **La carte** ne reçoit aucun `@Input` : des `effect()` lisent ces signals et redessinent seulement la couche concernée. Par exemple, changer de filtre redessine le fond sans recadrer la vue, et avancer l'animation n'ajoute que les nouvelles arêtes.

## 💻 Développer en mode local :

- Installer les dépendances :
    ```bash
    cd frontend
    npm install
    ```
- Lancer le backend (voir son [README](../backend/README.md)), puis le serveur de dev :
    ```bash
    ng serve
    ```
- Ouvrir http://localhost:4200. Les appels `/api/...` sont relayés vers http://localhost:8000 par `proxy.conf.json`.
- Vérifier que tout compile :
    ```bash
    ng build
    ```

## 🧰 Générer du code avec utils.sh :

Depuis la racine du dépôt :
```bash
bash utils.sh
```

- `3` : composant → `src/app/components/<nom>/`
- `4` : service → `src/app/services/<nom>/<nom>.service.ts`
- `5` : modèle → `src/app/models/<nom>/`
- `6` : page → `src/app/pages/<nom>/`
- `7` : enum → `src/app/enums/<nom>/`
- `1` / `2` : lancer le front en mode développement / production

On remplit ensuite les fichiers générés. Le style se fait en classes Tailwind dans le `.html`.

## 🐳 Production :

Le `Dockerfile` construit l'application (`ng build --configuration production`), puis la sert avec nginx (`nginx.conf`) :
- `/api/...` est relayé vers le conteneur `backend` ;
- les fichiers avec hash sont mis en cache 30 jours ;
- toutes les autres routes renvoient `index.html` (routes Angular).

Pour tout lancer d'un coup, voir la section Docker du [README principal](../README.md).
