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
| Touches | Une ligne par touche : `page/ligne/colonne` avec un libellé optionnel |

```
56/0/1: Lumière salle
56/0/2: Rideau
56/1/0: Vidéo
# les lignes qui commencent par # sont ignorées
```

Les touches et la taille se modifient ensuite dans **Configurer** sur l'intégration, sans la supprimer.

## Entités créées (par touche)

- `image.…` : rendu de la touche, mis à jour en push à chaque changement (feedbacks, variables, texte). Attributs : `location`, `text`, `color`, `text_color`, `pressed`.
- `button.…` : appui court (down puis up, comme une touche physique).

Service : `companion_satellite.press` avec `location: "56/0/1"`.

## Dashboard façon Stream Deck

Grille native, sans carte custom :

```yaml
type: grid
columns: 8          # 5 = Stream Deck MK.2, 8 = XL
square: true
cards:
  - type: picture-entity
    entity: image.companion_satellite_10_0_0_5_lumiere_salle
    show_name: false
    show_state: false
    tap_action:
      action: perform-action
      perform_action: button.press
      target:
        entity_id: button.companion_satellite_10_0_0_5_lumiere_salle
    hold_action:
      action: none
  # … une carte par touche
```

Optionnel avec card-mod, pour le look « touche » (coins arrondis, cadre noir) :

```yaml
    card_mod:
      style: |
        ha-card {
          border-radius: 14px;
          overflow: hidden;
          background: #000;
          box-shadow: inset 0 0 0 3px #0a0a0a, 0 2px 6px rgba(0,0,0,.6);
        }
        ha-card:active { transform: scale(0.96); }
```

## Limites

- Les touches de navigation (`PAGEUP`/`PAGEDOWN`) ne s'appliquent pas aux abonnements : chaque touche reste à son emplacement fixe.
- Un emplacement vide renvoie une touche noire (comportement de Companion).
