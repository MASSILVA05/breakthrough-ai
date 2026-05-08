# Breakthrough — Projet IA

**Auteurs** : Massilva Djennadi & Djamila Khoulalene
**UE** : Intelligence Artificielle
**Université** : Université Paris Cité — L3 Informatique
**Année** : 2025–2026

Implémentation du jeu **Breakthrough** avec une IA basée sur Minimax + élagage
alpha-bêta, table de transposition (hash Zobrist incrémental), iterative deepening,
fenêtre d'aspiration, killer moves, history heuristic et quiescence search.

Cinq niveaux de difficulté sont proposés, allant d'une recherche peu profonde
avec heuristique simple à une recherche profonde avec heuristique experte
intégrant détection de percées par BFS, structure de pions, multi-menaces et
race score avec parité de tour.

---

## Structure du projet

├── breakthrough.py             # Code principal (moteur, IA, GUI, CLI)
├── test_breakthrough.py        # 19 tests unitaires
├── run_tournoi.py              # Script standalone pour le tournoi complet
├── benchmark_agents.py         # Benchmark des 4 agents (Greedy/MM/AB/AB+TT)
├── Djennadi_Khoulalene.pdf     # Le rapport
├── plot_pst.py                 # Génère figures/pst_heatmap.png
├── plot_nodes_vs_depth.py      # Génère figures/nodes_vs_depth.png + time_vs_depth.png
├── plot_winrate_matrix.py      # Génère figures/winrate_matrix.png
├── tournoi_resultats.csv       # Résultats du tournoi (500 parties)
├── benchmark_agents.csv        # Résultats du benchmark
├── figures/                    # Graphiques générés (PNG)
│   ├── pst_heatmap.png         # Heatmap de la Piece-Square Table
│   ├── nodes_vs_depth.png      # Nœuds explorés vs profondeur
│   ├── time_vs_depth.png       # Temps de calcul vs profondeur
│   └── winrate_matrix.png      # Matrice des taux de victoire
└── README.md                   # Ce fichier


---

## Prérequis

- **Python 3.8 ou plus récent** (testé sur Python 3.14)
- Bibliothèque standard uniquement : `tkinter`, `random`, `time`, `math`, `csv`, `datetime`, `unittest`
- Pour les graphiques : `matplotlib` et `numpy` (optionnel, uniquement pour régénérer les figures)
- Aucune autre dépendance

`tkinter` est livré avec Python sur la plupart des systèmes. Si l'interface
graphique n'est pas disponible (machine Linux headless par exemple), le code
détecte automatiquement l'absence et permet quand même l'usage en CLI.

---

## Lancement

### 1. Interface graphique (Tkinter)

```bash
python3 breakthrough.py
```

Ouvre une fenêtre avec le plateau cliquable. À droite : choix Humain/IA pour
chaque couleur, choix de la difficulté, boutons Nouvelle Partie, Annuler le
coup, Sauvegarder.

### 2. Mode CLI (Humain vs IA en ligne de commande)

```bash
python3 breakthrough.py --play
```

Affiche le plateau en ASCII et accepte les coups au format `e2 e3`,
`e2-e3` ou `e2e3`.

Commandes pendant la partie :
- `q` ou `quit` : quitter
- `u` ou `undo` : annuler les 2 derniers coups
- `l` ou `list` : afficher la liste des coups légaux

### 3. Menu CLI complet

```bash
python3 breakthrough.py --cli
```

Menu interactif proposant :
1. Tournoi complet entre les 5 niveaux
2. Duel personnalisé entre deux niveaux choisis
3. Estimation du facteur de branchement
4. Jouer Humain vs IA
5. Quitter

### 4. Tests unitaires

```bash
python3 test_breakthrough.py
```

19 tests vérifiant la génération des coups légaux, l'identité
`apply_move ∘ undo_move`, la cohérence du hash Zobrist incrémental,
les conditions de victoire, et le comportement de l'IA. L'ensemble passe
en moins de 0,3 seconde.

### 5. Tournoi automatisé

Pour lancer le tournoi complet (10 duels × 50 parties = 500 parties) sans interaction :

```bash
python3 run_tournoi.py
```

Pour le faire tourner en arrière-plan :

```bash
nohup python3 -u run_tournoi.py > tournoi.log 2>&1 &
disown
```

Sur macOS, empêcher la mise en veille pendant l'exécution :

```bash
caffeinate -i -s &
```

Le tournoi exporte automatiquement `tournoi_resultats.csv` à la fin.
**Durée estimée : ~24 heures** sur un MacBook Air M4.

### 6. Benchmark des 4 agents algorithmiques

```bash
python3 benchmark_agents.py
```

Compare Greedy / Minimax pur / Alpha-Beta / Alpha-Beta+TT à profondeurs
1 à 6, sur la position initiale. Exporte `benchmark_agents.csv`.

### 7. Génération des figures

```bash
python3 plot_pst.py                # → figures/pst_heatmap.png
python3 plot_nodes_vs_depth.py     # → figures/nodes_vs_depth.png + time_vs_depth.png
python3 plot_winrate_matrix.py     # → figures/winrate_matrix.png
```

---

## Niveaux de difficulté

| Niveau     | Profondeur max | Timeout | Heuristique           |
|------------|----------------|---------|-----------------------|
| Facile     | 2              | 1,0 s   | Évaluateur de base    |
| Moyen      | 4              | 2,0 s   | Évaluateur de base    |
| Difficile  | 14             | 4,7 s   | Évaluateur de base    |
| Fort       | 14             | 4,7 s   | eval_strong_v2        |
| Expert     | 14             | 4,7 s   | eval_expert_v2        |

La profondeur effectivement atteinte dépend du timeout : Difficile, Fort et
Expert atteignent typiquement les profondeurs 6 à 8 selon la complexité de
la position.

---

## Règles du jeu Breakthrough

- Plateau 8×8, 16 pions par joueur (2 rangées de chaque côté)
- À son tour, un joueur déplace un pion d'une case en avant ou en diagonale avant
- La capture diagonale est autorisée ; pas de capture droit devant
- Conditions de victoire :
  - **Percée** : un pion atteint la rangée adverse
  - **Élimination** : l'adversaire n'a plus aucun pion
  - **Pat** : l'adversaire n'a plus aucun coup légal (l'adversaire perd)

---

## Architecture du code

`breakthrough.py` est organisé en couches logiques :

**Couche Logique de jeu**
- `Board` : représentation 1D, hash Zobrist incrémental, génération des coups
- `ZobristHasher` : hash 64 bits par position, RNG local pour reproductibilité
- `GameController` : gestion d'une partie (coups, historique, victoire)
- `GameSaver` : sauvegarde au format texte

**Couche IA**
- `AIEngine` : Minimax + α-β + iterative deepening + fenêtre d'aspiration + killers + history + quiescence
- `TranspositionTable` : remplacement *depth-preferred*
- `Evaluator` : évaluation classique (matériel, PST, structure, pions passés)
- `eval_strong_v2`, `eval_expert_v2` : heuristiques avancées
- `GreedyAgent`, `MinimaxAgent`, `AlphaBetaAgent`, `AlphaBetaTTAgent` : agents de comparaison

**Couche Interface**
- `BreakthroughGUI` : interface Tkinter (optionnelle)
- `menu_cli`, `jouer_cli` : interfaces ligne de commande
- `tournoi`, `tournoi_complet`, `export_csv` : gestion des tournois

---

## Format des coups en CLI

| Format       | Exemple    |
|--------------|------------|
| Espacé       | `e2 e3`    |
| Avec tiret   | `e2-e3`    |
| Concaténé    | `e2e3`     |

Les colonnes vont de `a` à `h`, les rangées de `1` (côté blanc) à `8` (côté noir).

---

## Compatibilité

Testé sur :
- macOS 14+ (Apple Silicon, Python 3.14)
- Linux (Ubuntu 22.04+) — interface CLI uniquement si tkinter absent

Le code n'utilise que des modules de la bibliothèque standard.

---

## Sauvegarde de partie

Depuis l'interface graphique, le bouton « Sauvegarder » exporte la partie
courante au format texte (date, joueurs, difficulté, résultat, liste des coups
en notation `A1 → B2`).