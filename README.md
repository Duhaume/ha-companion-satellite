# Companion Satellite pour Home Assistant

Home Assistant devient une **surface Stream Deck virtuelle** de Bitfocus Companion, grâce à l'API Satellite. La surface apparaît dans l'onglet **Surfaces** de Companion comme un vrai Stream Deck. Tu choisis sa page dans Companion, et les touches page suivante / page précédente fonctionnent. Le rendu de chaque touche (image, couleurs, feedbacks) s'affiche dans HA.

Cette intégration est séparée de l'intégration `companion` (HTTP).

## Prérequis

- Bitfocus Companion avec l'API Satellite (port TCP **16622**, activée par défaut). Toutes les versions de l'API sont gérées, mais les versions antérieures à Companion 3.0 limitent la surface à 32 touches et 8 colonnes.
- Le port 16622 doit être joignable depuis Home Assistant.

## Installation

1. HACS → dépôt personnalisé `Duhaume/ha-companion-satellite` (type Intégration), ou copier `custom_components/companion_satellite` dans `config/custom_components/`.
2. Redémarrer Home Assistant.
3. *Paramètres → Appareils et services → Ajouter une intégration → Companion Satellite*.
4. Dans Companion, onglet **Surfaces** : la surface (par ex. « Salon ») apparaît. Choisis-y sa page.

## Configuration

| Champ | Description |
|---|---|
| Hôte | IP de la machine Companion |
| Port | 16622 par défaut |
| Nom de la surface | Nom affiché dans Companion et dans HA |
| Lignes / Colonnes | Taille du Stream Deck virtuel (4×8 = XL, 3×5 = MK.2) |
| Taille des images | Résolution du rendu en px (144 par défaut, pour un affichage net sur tablette) |

Pour changer l'IP ou le port de Companion : *Paramètres → Appareils et services → Companion Satellite → ⋮ → Reconfigurer*. La surface garde son identifiant, donc Companion la retrouve avec sa page.

Pour avoir plusieurs dashboards sur des pages différentes en même temps, ajoute l'intégration plusieurs fois : une surface par écran.

## Dashboard

L'intégration fournit la carte `companion-page-card` et la charge automatiquement, sans ressource à ajouter :

```yaml
type: custom:companion-page-card
title: Régie          # facultatif
# surface: Salon      # si plusieurs surfaces
# gap: 8              # espace entre touches (px)
# radius: 12          # arrondi des touches (px)
# border_color: "#bbb" # contour clair des touches ("none" pour l'enlever)
# border_width: 2     # épaisseur du contour (px)
```

La carte se comporte comme un Stream Deck :

- La touche reste enfoncée tant que le doigt est dessus, donc les actions « hold » de Companion fonctionnent.
- Les feedbacks s'affichent en direct.
- Quand Companion change de page, la carte suit.

Pour une tablette dédiée, mets la carte seule dans une vue de type **Panneau**.

Si la carte n'apparaît pas après une mise à jour, vide le cache du navigateur ou de l'app.

## Entités et service

Pour chaque touche, l'intégration crée :

- `image.<surface>_touche_<ligne>_<colonne>` : le rendu de la touche, mis à jour en direct. Attributs : `row`, `column`, `location` (page/ligne/colonne actuelle dans Companion), `text`, `color`, `pressed`…
- `button.<surface>_touche_<ligne>_<colonne>` : un appui court.

Service `companion_satellite.press` :

```yaml
action: companion_satellite.press
data:
  surface: Salon     # facultatif s'il n'y a qu'une surface
  row: 0
  column: 2
  # pressed: true    # true = enfoncer, false = relâcher ; absent = appui court
```

## Mise à jour depuis la 0.2

Les anciennes entrées configurées par emplacement sont converties automatiquement en surface 4×8 nommée « Home Assistant », et leurs anciennes entités sont supprimées. Il reste à choisir la page de la surface dans Companion.
