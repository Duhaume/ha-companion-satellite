# Companion Satellite pour Home Assistant

Affiche dans Home Assistant le **rendu réel** des touches Bitfocus Companion (images, couleurs, feedbacks) et permet de les presser. Les touches s'affichent comme sur un Stream Deck.

Cette intégration est séparée de l'intégration `companion` (HTTP), qui ne fait que presser des boutons. Elle s'appuie sur l'**API Satellite de Companion**, en mode *abonnement* (`ADD-SUB` / `SUB-STATE` / `SUB-PRESS`) : chaque touche suivie est un emplacement fixe `page/ligne/colonne`, comme dans l'intégration HTTP. Elle n'ajoute aucune surface dans Companion et ne dépend d'aucune navigation de pages.

## Prérequis

- Companion **4.3 ou plus récent** (API Satellite ≥ 1.10). Les images arrivent en PNG à partir de Companion 5.0, en RGB brut avant (converties par l'intégration).
- Port TCP **16622** joignable depuis Home Assistant (API Satellite, activée par défaut).

## Installation

1. Copier `custom_components/companion_satellite` dans `config/custom_components/`, ou ajouter le dépôt dans HACS comme dépôt personnalisé.
2. Redémarrer Home Assistant.
3. *Paramètres → Appareils et services → Ajouter une intégration → Companion Satellite*.

## Configuration

| Champ | Description |
|---|---|
| Hôte | IP ou nom de la machine Companion |
| Port | 16622 par défaut |
| Taille des images | Taille du rendu en px (144 par défaut, pour un affichage net sur tablette) |
| Touches | Une entrée par ligne (voir ci-dessous) |

```
# pages entières
56            # page 56, grille Companion standard 4 lignes × 8 colonnes
57: 3x5       # page 57 en 3 lignes × 5 colonnes (Stream Deck MK.2)
# touches seules, avec libellé optionnel
60/0/1: Lumière salle
```

Une touche listée seule garde son libellé, même si sa page entière est aussi listée. Les touches et la taille se modifient ensuite dans **Configurer** sur l'intégration, sans la supprimer.

## Entités créées (par touche)

- `image.…` : rendu de la touche, mis à jour en push à chaque changement (feedbacks, variables, texte). Attributs : `location`, `page`, `row`, `column`, `companion_host`, `text`, `color`, `text_color`, `pressed`.
- `button.…` : appui court (down puis up, comme une touche physique).

Service : `companion_satellite.press` avec `location: "56/0/1"` (et `host` facultatif si plusieurs serveurs Companion).

## Dashboard : une page entière avec `companion-page-card`

L'intégration fournit une carte Lovelace et la charge automatiquement, sans ressource à ajouter. La carte reproduit la page à l'identique : chaque touche est à sa position, les cases vides sont noires, et une touche s'enfonce quand on appuie dessus.

```yaml
type: custom:companion-page-card
page: 56
title: Régie        # facultatif
# host: 10.0.0.5    # si plusieurs serveurs Companion
# rows: 4           # facultatif, déduit des touches suivies
# columns: 8
# gap: 8            # espace entre touches (px)
# radius: 12        # arrondi des touches (px)
```

Pour une tablette dédiée, mets la carte seule dans une vue de type **Panneau** : la page occupe alors tout l'écran.

Si la carte n'apparaît pas après une mise à jour, vide le cache du navigateur ou de l'app (l'URL de la carte change à chaque version).

### Touches individuelles

Pour mélanger des touches avec d'autres cartes HA, la carte native `picture-entity` suffit :

```yaml
type: picture-entity
entity: image.companion_satellite_10_0_0_5_lumiere_salle
show_name: false
show_state: false
tap_action:
  action: perform-action
  perform_action: button.press
  target:
    entity_id: button.companion_satellite_10_0_0_5_lumiere_salle
```

## Limites

- Les touches de navigation (`PAGEUP`/`PAGEDOWN`) ne changent pas la page affichée : la carte montre toujours la page configurée. Pour plusieurs pages, mets plusieurs cartes ou plusieurs vues.
- Une page entière crée 2 entités par touche (64 pour une page 4×8).
- Un emplacement vide renvoie une touche noire (comportement de Companion).
