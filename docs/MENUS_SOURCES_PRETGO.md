# Menus de la semaine — brancher une autre source que Pronote

**Date** : 7 décembre 2026 · **État** : chaîne Pronote en place, testée avec des
passerelles injectées ; **aucune vérification sur le compte Pronote réel n'a pu
être faite depuis ce poste** (voir §5).

> **Intégration Pronote désactivée par défaut (16/12/2026).** Aucun appel
> vers Pronote n'est émis et les écrans liés sont masqués (widget FabBoard
> compris). Le code et les données restent en place ; réactiver avec
> `FABSUITE_PRONOTE_ENABLED=1` dans le fichier d'environnement de la suite
> (`fabsuite-ubuntu.env` en stable, `.env` du dossier bêta pour `servlefchr`)
> puis redémarrer la suite. Dans FabBoard, le widget « Menu de la semaine »
> demande en plus `FABSUITE_MENU_SEMAINE_ENABLED=1` (désactivé par défaut).

Cette note répond à la crainte de verrouillage : si un lycée utilise Mon Bureau
Numérique, un CSV ou une saisie manuelle, tout ne repose pas sur Pronote. Le
point de branchement existe déjà ; il ne faut pas ajouter de couche.

## 1. Chaîne actuelle

```
Pronote (PageMenus, onglet 10)
  → PretGo/pronote_menus.py         fetch_menu_week() : lit et normalise
  → PretGo/menus_service.py         cache hebdomadaire, clé = lundi ISO
  → GET /api/fabsuite/menus         JSON normalisé, jeton inter-apps
  → FabBoard/routes/api_pretgo.py   proxy + filtrage défensif de la semaine
  → FabBoard/templates/widgets/pretgo_menus.html   rendu TV
```

Tout l'accès Pronote est derrière **`PretGo/pronote_menus.py`** :
`MenusGateway` ne contient qu'un `fetch_week(lundi) -> dict`, et
`build_menus_gateway()` est la seule fabrique utilisée par
`menus_service.get_menus()`. FabBoard ne connaît que les deux endpoints PretGo
et ne stocke aucun identifiant Pronote.

PretGo ne renvoie jamais la réponse Pronote brute. `fetch_menu_week` ne garde
que les jours de la semaine demandée, regroupe les plats par catégorie et
limite chaque item à `name`, `allergens` et `quality_labels`. Contrat exposé :

```json
{
  "week_start": "2026-12-07",
  "week_end": "2026-12-13",
  "source": "PageMenus",
  "days": [{
    "date": "2026-12-07",
    "weekday": "lundi",
    "meals": [{
      "kind": "midi",
      "label": "Déjeuner",
      "dishes": [{
        "category": "Entrée",
        "items": [{"name": "Salade composée", "allergens": ["Œuf"], "quality_labels": ["Produits locaux"]}]
      }]
    }]
  }]
}
```

## 2. Brancher une autre source

Produire ce dictionnaire pour le lundi demandé, puis choisir la fabrique.

| Source | Module à ajouter | Rôle |
|---|---|---|
| CSV | `PretGo/menus_csv.py` | lit un CSV de la semaine et le normalise |
| Saisie manuelle | `PretGo/menus_manuels.py` + table `menus_manuels` | lit la semaine saisie dans PretGo |
| Autre ENT | `PretGo/menus_ent.py` | interroge l'ENT puis normalise |

Dans `PretGo/menus_service.py`, remplacer `build_menus_gateway()` par une
fabrique qui lit un réglage `menus_source` (`pronote`, `csv`, `manuel`, `ent`)
et retourne le `MenusGateway` correspondant. Le cache, la clé « lundi ISO »,
les 30 secondes sur erreur et la semaine courante ne changent pas.

## 3. Fichiers concernés

**À changer** : `PretGo/menus_service.py` (choix de la fabrique) ; le nouveau
module de source ; `PretGo/pronote_config.py` et
`PretGo/templates/admin_reglages.html` seulement si la source se configure dans
l'interface ; `PretGo/routes/admin.py` seulement pour une saisie manuelle ;
`PretGo/tests/` ; `PretGo/README.md` et cette note.

**À ne pas changer** : `PretGo/routes/api_pronote.py` (même contrat JSON, même
`config_url`, même 403) ; `PretGo/pronote_menus.py` (reste la source Pronote) ;
tout FabBoard (`routes/api_pretgo.py`, `fabsuite_core/pretgo_client.py`,
`templates/widgets/pretgo_menus.html`, filtrage de semaine, cache 60 s) ; le
cache de `menus_service.py`.

## 4. Ce que la source doit garantir

- `week_start` = lundi ISO demandé, `week_end` = dimanche.
- Uniquement cette semaine ; PretGo ignore le reste, FabBoard le refiltre.
- `kind` vaut `midi` ou `soir`, `category` est un libellé lisible.
- Aucune donnée nominative ; `days: []` est un état vide valide, pas une erreur.

## 5. Vérification sur le vrai compte Pronote

Aucun identifiant Pronote n'est disponible sur ce poste : le droit accordé à
Steven n'a pas pu être exercé ici. À faire sur le serveur PretGo, avec le jeton
inter-apps :

```bash
curl -s -H "Authorization: Bearer $PRETGO_API_TOKEN" \
  http://localhost:5000/api/fabsuite/menus | python3 -m json.tool | head -40
```

Attendu : `week_start` = lundi de la semaine en cours, `days` du lundi au
vendredi (ou davantage), repas `midi`/`soir` avec plats, allergènes et labels.
Sans le droit, la réponse doit être un 403 `menu_forbidden` avec un message
français actionnable et `config_url`, jamais le message Pronote brut.

## 6. Points ouverts

- Cache **en mémoire du processus PretGo** : perdu au redémarrage, une requête
  est alors refaite ; pas de partage entre workers, pas de persistance disque.
- Le message de droit est propre à Pronote ; une autre source devra fournir son
  message et son code, sans changer la forme de la réponse.
- Aucune source alternative n'est testée sur données réelles.
