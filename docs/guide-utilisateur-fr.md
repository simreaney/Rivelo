# Guide de l'utilisateur (français)

[← Retour au README (en anglais)](../README.md)

Rivelo mesure la vitesse de surface d'une rivière à partir d'une vidéo. Vous
marquez une section en travers sur l'image, et Rivelo calcule la vitesse en des
points régulièrement espacés, appelés **stations**. Si vous fournissez les
profondeurs, il calcule aussi le **débit**.

Ce guide couvre l'essentiel, de l'installation à la lecture des résultats.
L'interface, les messages et les fichiers produits par Rivelo sont en anglais :
les noms de boutons et de champs sont donc cités ici tels qu'ils apparaissent à
l'écran, et un [glossaire](#glossaire) les traduit. Les guides détaillés, vers
lesquels cette page renvoie, sont en anglais.

- [Choisir son outil](#choisir-son-outil)
- [Installer Rivelo](#installer-rivelo)
- [Premier essai : la rivière de démonstration](#premier-essai--la-rivière-de-démonstration)
- [Filmer la rivière](#filmer-la-rivière)
- [Une mesure en six étapes](#une-mesure-en-six-étapes)
- [En ligne de commande](#en-ligne-de-commande)
- [Avec un iPhone](#avec-un-iphone)
- [Choisir la méthode de mesure](#choisir-la-méthode-de-mesure)
- [Calculer le débit](#calculer-le-débit)
- [Lire les résultats](#lire-les-résultats)
- [Résoudre les problèmes courants](#résoudre-les-problèmes-courants)
- [Limites](#limites)
- [Glossaire](#glossaire)

---

## Choisir son outil

| Outil | Pour quel usage | Méthodes | Débit |
|---|---|---|---|
| **Application de bureau** (Windows, macOS, Linux) | un assistant pas à pas, dans sa propre fenêtre | toutes | oui |
| **Notebook** (Google Colab ou Jupyter) | le même assistant ; rien à installer avec Colab | toutes | oui |
| **Ligne de commande et module Python** | traitements par lots, vues obliques avec points de contrôle au sol, recherche | toutes | oui |
| **Application iPhone** | mesurer sur le terrain, sans drone | STIV seulement | pas encore |

L'application de bureau, le notebook et la ligne de commande effectuent la même
analyse et produisent les mêmes fichiers. Pour une première mesure, choisissez
l'application de bureau ou le notebook.

---

## Installer Rivelo

### Notebook, dans le navigateur

Ouvrez le
[notebook dans Google Colab](https://colab.research.google.com/github/simreaney/Rivelo/blob/main/notebooks/Rivelo_Interactive.ipynb).
La première cellule installe Rivelo et connecte Google Drive, l'endroit le plus
pratique pour conserver les vidéos et les résultats.

### Application de bureau

Chaque version publiée sur GitHub fournit une application prête à l'emploi,
Python compris :

| Système | Fichier |
|---|---|
| Windows (64 bits) | `Rivelo-<version>-windows-x64.zip` : décompressez-le et lancez `Rivelo.exe` |
| macOS, puce Apple | `Rivelo-<version>-macos-arm64.dmg` : ouvrez-le et faites glisser Rivelo dans Applications |
| macOS, Intel | `Rivelo-<version>-macos-x64.dmg` |
| Linux (64 bits) | `Rivelo-<version>-linux-x64.tar.gz` : décompressez-le et lancez `Rivelo/Rivelo` |

L'application n'est pas signée, d'où un avertissement au premier lancement :

- **Windows** : dans la fenêtre SmartScreen, choisissez **Informations
  complémentaires**, puis **Exécuter quand même**.
- **macOS** : fermez l'avertissement, ouvrez **Réglages Système →
  Confidentialité et sécurité**, puis choisissez **Ouvrir quand même** à côté du
  message concernant Rivelo.

Les versions requises de macOS et de Linux figurent dans le
[guide de l'application de bureau](desktop-app.md#installing).

### Avec Python

Il faut Python 3.10 ou une version ultérieure.

```bash
# l'application de bureau
pip install "rivelo[desktop] @ git+https://github.com/simreaney/Rivelo.git"
rivelo-desktop

# la ligne de commande, avec la sélection des points à la souris
pip install "rivelo[gui] @ git+https://github.com/simreaney/Rivelo.git"
```

---

## Premier essai : la rivière de démonstration

Rivelo peut générer la vidéo d'une rivière synthétique dont la vitesse est
connue. C'est la meilleure façon de découvrir le logiciel et de vérifier
l'installation.

- **Dans l'assistant** : à la première étape, choisissez **Try the demo river**,
  puis **Generate demo river**.
- **En ligne de commande** : lancez `rivelo demo`. L'erreur quadratique moyenne
  relative (*relative RMSE*) doit être d'environ 0,6 %.

---

## Filmer la rivière

La qualité de la mesure se joue surtout avant le décollage.

- **L'eau doit présenter une texture visible** : rides, bouillonnements, écume
  ou débris flottants. Aucune méthode ne peut mesurer une eau lisse comme un
  miroir.
- **Filmez à la verticale si possible** (nacelle à −90°). Une seule échelle
  suffit alors pour toute l'image. Une vue oblique exige des points de contrôle
  au sol et la ligne de commande.
- **Gardez les deux berges dans l'image**, avec des détails fixes et bien
  visibles. Rivelo s'en sert pour corriger les mouvements du drone.
- **Restez immobile** pendant environ 30 secondes, sans toucher aux commandes.
  Placez la section près du centre de l'image.
- **Filmez en 4K, à 50 ou 60 images par seconde** si le drone le permet, avec le
  débit binaire le plus élevé.
- **Utilisez une cadence d'images constante.** Évitez le ralenti, l'hyperlapse,
  le zoom numérique et la stabilisation électronique.
- **Verrouillez l'exposition, la balance des blancs et la mise au point.**
- **Notez la hauteur du drone au-dessus de l'eau**, et non au-dessus du point de
  décollage. Activez aussi les sous-titres vidéo (*video captions*) de
  l'application DJI, qui enregistrent un journal de vol `.SRT`.

Voir aussi les [recommandations pour les drones](../droneRecommendations.md) et
[Getting good numbers](good-numbers.md), en anglais.

---

## Une mesure en six étapes

L'application de bureau et le notebook suivent les mêmes six étapes. Les
libellés ci-dessous sont ceux de l'application de bureau ; ceux du notebook
peuvent différer légèrement.

> **Attention à la virgule décimale.** Dans les champs de texte, comme la
> hauteur de vol ou la résolution au sol, écrivez les nombres avec un **point** :
> `0.021`, et non `0,021`. Cela vaut aussi pour les fichiers `.yaml` et `.csv`.

### 1. Video : la vidéo

Choisissez l'une des trois options :

- **Use my own video** : ouvrir votre vidéo ;
- **Reopen a saved survey** : rouvrir une mesure enregistrée, par exemple le
  fichier `config_used.yaml` d'une analyse précédente, avec tous ses réglages ;
- **Try the demo river** : essayer la rivière de démonstration.

### 2. Scale : l'échelle

**Toutes les vitesses sont proportionnelles à l'échelle.** Une erreur de 10 %
sur l'échelle donne une erreur de 10 % sur chaque vitesse. Rivelo ne suppose
donc aucune valeur par défaut.

- **I know the ground resolution** : saisissez directement la résolution au sol,
  en mètres par pixel.
- **Calculate from flight altitude** : saisissez la hauteur au-dessus de l'eau
  (**Altitude above water**), puis choisissez votre drone dans la liste **Drone /
  camera**.

Deux pièges à éviter :

- **Le champ de vision.** Rivelo attend le champ **horizontal**. Les fiches
  techniques de DJI donnent le champ *diagonal*, qui rend toutes les vitesses
  trop élevées d'environ 25 %. La liste des drones fait la conversion pour vous.
- **La hauteur du journal de vol.** Le fichier `.SRT` indique la hauteur
  au-dessus du **point de décollage**. Indiquez la hauteur de ce point au-dessus
  de l'eau dans **Take-off height above water**, puis cliquez sur **Use
  flight-log altitude**.

C'est aussi à cette étape que vous choisissez la partie de la vidéo à analyser,
avec **Start** (début) et **Duration** (durée).

### 3. Cross-section : la section en travers

1. Cliquez sur les deux extrémités de la section, d'abord en **rive gauche**
   puis en **rive droite** (en regardant vers l'aval). Appuyez sur **Confirm**.
2. Cliquez sur un point situé **en aval** de la section, puis sur **Confirm**. Il
   indique le sens de l'écoulement.
3. Rivelo trace automatiquement le contour de l'eau. Vérifiez-le, puis appuyez
   sur **Confirm**. S'il est faux, appuyez sur **Clear stage** et tracez le
   vôtre. Trop d'eau dans le contour vaut mieux que pas assez.

Pour corriger une erreur, utilisez **Undo point** (annuler le dernier point) ou
**Restart** (tout recommencer). Pour mesurer à plusieurs endroits dans la même
vidéo, cliquez sur **Add another cross-section**.

### 4. Settings : les réglages

Les valeurs par défaut conviennent à la plupart des mesures. Vérifiez surtout :

- **Stations** : le nombre de points de mesure en travers de la section ;
- **Expected velocity** : la plage de vitesses attendue. Prenez-la large, sans
  excès : trop large, elle laisse passer du bruit ; trop étroite, elle biaise le
  résultat ;
- **Velocity method** : la méthode de mesure, et celles à lui comparer (voir
  [Choisir la méthode de mesure](#choisir-la-méthode-de-mesure)) ;
- **Camera motion** : la correction des mouvements du drone. Laissez-la activée,
  sauf si la caméra était réellement fixe ;
- **Discharge** : le calcul du débit, si vous disposez des profondeurs (voir
  [Calculer le débit](#calculer-le-débit)) ;
- **Save results to** : le dossier des résultats.

Les réglages plus fins se trouvent sous **Advanced (optional)**.

### 5. Run : l'analyse

Relisez le récapitulatif, puis cliquez sur **Run analysis**. Dans l'application
de bureau, **Stop the analysis** interrompt le calcul. Aucun résultat n'est
écrit avant la fin de l'analyse.

### 6. Results : les résultats

L'assistant affiche les vitesses principales, la carte des vitesses, le profil
de vitesse, les images spatio-temporelles et le tableau des stations. Dans
l'application de bureau, vous pouvez ensuite :

- ouvrir le dossier des résultats (**Open the results folder**) ;
- ouvrir ou créer le rapport PDF (**Open the PDF report** ou **Make a PDF
  report**) ;
- compresser les résultats dans un fichier zip (**Zip the results**) ;
- changer un réglage et relancer l'analyse (**Change settings and re-run**).

Sauf choix contraire, l'application de bureau enregistre les résultats dans
`Documents/Rivelo`, avec un dossier par vidéo.

---

## En ligne de commande

Une mesure complète tient en trois commandes :

```bash
# 1. vérifier la vidéo et l'échelle
rivelo info vol.mp4 --camera mini-4-pro --altitude-m 60

# 2. cliquer la section sur une image, et enregistrer la mesure
rivelo pick vol.mp4 -o mesure.yaml --camera mini-4-pro --altitude-m 60

# 3. analyser, tracer les figures, écrire les tableaux et le rapport PDF
rivelo run mesure.yaml --pdf
```

Quelques points utiles :

- `rivelo cameras` affiche la liste des drones reconnus. Pour un autre appareil,
  donnez son champ de vision **horizontal** avec `--hfov-deg`.
- Avec un journal de vol `.SRT` portant le même nom que la vidéo, remplacez
  `--altitude-m` par `--takeoff-height`, suivi de la hauteur du point de
  décollage au-dessus de l'eau, en mètres.
- Sans ces options, `rivelo pick` laisse l'échelle vide (`m_per_px: null`), et
  `rivelo run` refuse le fichier tant qu'elle n'est pas renseignée.
- `rivelo pick vol.mp4 --sections 3 -o mesure.yaml` définit trois sections dans
  la même vidéo.

**Vues obliques.** Partez de l'exemple
[`examples/oblique_gcp.yaml`](../examples/oblique_gcp.yaml). Relevez au moins 5
points de contrôle au sol, et de préférence 6 ou plus. Avec 4 points seulement,
l'ajustement est toujours parfait en apparence, et une erreur de relevé passe
inaperçue.

Le [guide du module Python](python-package.md) détaille toutes les options.

---

## Avec un iPhone

L'application iPhone mesure la vitesse de surface depuis une berge ou un pont.
Le **scanner LiDAR** donne l'échelle : ni hauteur de vol ni points de contrôle ne
sont nécessaires.

**Il vous faut :**

- un iPhone sous iOS 17 ou une version ultérieure ;
- un modèle **Pro ou Pro Max, à partir de l'iPhone 12**, pour le LiDAR. Sur les
  autres modèles, vous saisissez la hauteur de l'appareil au-dessus de l'eau ;
- un Mac avec Xcode 16 ou une version ultérieure pour installer l'application,
  ou une invitation TestFlight. Elle n'est pas sur l'App Store. Voir
  [`ios/DEPLOYING.md`](../ios/DEPLOYING.md).

**Déroulement d'une mesure :**

1. **Accueil.** L'application présente ce qu'elle mesure et ses limites.
2. **Niveau de l'eau.** Visez la **ligne d'eau**, là où l'eau touche la berge, et
   non l'eau elle-même, qui absorbe l'infrarouge du LiDAR.
3. **Section.** Touchez les deux extrémités de la section, puis un point en aval.
   Vérifiez aussitôt la largeur affichée : si elle est absurde, le niveau de
   l'eau est faux. Si une berge est trop éloignée ou hors de vue, choisissez la
   section sur une carte (**Pick the section on a map**).
4. **Réglages.** Vérifiez d'abord le pas d'image (**Frame step**).
5. **Enregistrement.** Tenez le téléphone aussi immobile que possible, trente
   secondes par défaut.
6. **Résultats.** Vous pouvez encore modifier le pas d'image ici : l'analyse est
   refaite en une ou deux secondes, sans nouvel enregistrement.

**Conseils de terrain :**

- **Placez-vous en hauteur.** L'erreur d'échelle augmente avec la distance et
  diminue avec la hauteur de l'appareil. Un pont vaut mieux qu'une berge basse.
- **Faites un essai à vitesse nulle**, sur de l'eau immobile ou un mur texturé.
  Aucune station ne doit donner une vitesse non nulle sans la signaler comme
  douteuse.
- **Comparez avec des flotteurs** chronométrés sur une distance connue.

L'application n'enregistre pas la vidéo et ne calcule pas le débit. Le
[guide de l'iPhone](iphone-app.md) explique comment reprendre une mesure sur un
ordinateur.

---

## Choisir la méthode de mesure

Toutes les méthodes suivent la texture de la surface de l'eau. Elles diffèrent
par ce qu'elles suivent et par la façon de le suivre.

| Méthode | Principe | Résultat | Idéale pour | En difficulté avec |
|---|---|---|---|---|
| **STIV** (`stiv`) | pente des traînées dans une image spatio-temporelle | vitesse dans le sens de l'écoulement | texture rare ou irrégulière, vues obliques | écoulement très écarté des lignes de recherche |
| **LS-PIV** (`lspiv`) | corrélation d'une zone d'eau entre deux images | vecteur 2D | texture dense et durable : rides, bouillonnements | eau lisse, traceurs très rares |
| **Suivi de particules** (`ptv`) | suivi d'éléments distincts d'une image à l'autre | vecteur 2D | écume, feuilles, débris | eau lisse, sans détail net |

**Commencez par STIV**, la méthode par défaut. STIV peut lire l'angle des
traînées de trois façons :

- `eq14` (par défaut) : la méthode de l'article de référence ;
- `peak` : utile quand les vagues dues au vent ou les reflets ajoutent une
  seconde direction de traînées ;
- `fft` : utile quand les images spatio-temporelles sont peu contrastées ou
  bruitées, si la vidéo dure plus de quelques secondes.

**En cas de doute, comparez les méthodes.** Dans l'assistant, cochez-les à la
ligne **Also run, to compare**. En ligne de commande :

```bash
rivelo run mesure.yaml --compare lspiv,ptv
```

Si les méthodes concordent, vous pouvez avoir confiance dans le résultat. Si
elles divergent, les indicateurs de qualité et les figures de diagnostic aident
à comprendre pourquoi. Voir [les méthodes en détail](methods.md), en anglais.

---

## Calculer le débit

Le débit ne se déduit pas de la vidéo seule. Il faut deux informations de plus.

**1. Les profondeurs**, dans un fichier CSV :

```csv
distance_m,depth_m
0.0,0.00
1.0,0.22
2.0,0.51
3.0,0.78
```

- `distance_m` est la distance le long de la section, en mètres, à partir de la
  **première extrémité cliquée**.
- `depth_m` est la profondeur d'eau, en mètres.
- Séparez les colonnes par une **virgule** et écrivez les décimales avec un
  **point**. Un tableur configuré en français exporte souvent des
  points-virgules et des virgules décimales, que Rivelo refuse.

Vous pouvez aussi donner la cote du fond (`bed_elevation_m`) au lieu de la
profondeur. Indiquez alors le niveau de l'eau avec `water_level_m` dans le
fichier `.yaml`.

**2. Le coefficient de vitesse `alpha`**, c'est-à-dire le rapport entre la
vitesse moyenne sur la verticale et la vitesse de surface. La valeur par défaut,
0,85, convient à un chenal large. **C'est la plus grande source d'incertitude sur
le débit.** Si le site est important, calez-le sur un jaugeage de référence, par
exemple à l'ADCP.

Dans l'assistant, cochez **Also compute discharge**, puis cliquez sur **Choose a
bathymetry CSV…**. Dans un fichier `.yaml` :

```yaml
discharge:
  enabled: true
  bathymetry_csv: profondeurs.csv
  alpha: 0.85
  bank_coefficient: 0.7
```

---

## Lire les résultats

### Les fichiers principaux

| Fichier | Contenu |
|---|---|
| `report.pdf` | le rapport complet : vitesses, avertissements, figures et tableau |
| `velocity.csv` | une ligne par station : distance, vitesse, dispersion, indicateurs de qualité |
| `report.txt`, `summary.json` | le résumé de l'analyse et ses avertissements |
| `velocity_profile.png` | le profil de vitesse en travers de la section |
| `velocity_map.png` | une image de la vidéo avec une flèche de vitesse par station |
| `sti_panel.png` | les images spatio-temporelles |
| `discharge.png`, `discharge_panels.csv` | le débit, si les profondeurs sont fournies |
| `config_used.yaml` | tous les réglages utilisés, pour refaire l'analyse |

Avec plusieurs sections, chacune a son propre sous-dossier, et `sections.csv`
les compare. La [liste complète](python-package.md#outputs) est en anglais.

**Lisez toujours les avertissements** avant d'utiliser les chiffres.

### Les indicateurs de qualité

Chaque station de `velocity.csv` peut porter un ou plusieurs indicateurs
(*flags*).

| Indicateur | Méthode | Signification et remède |
|---|---|---|
| `no_orientation` | STIV | aucun angle de traînée exploitable |
| `sti_too_small` | STIV | image spatio-temporelle trop petite ; allongez la ligne de recherche |
| `low_coherency` | STIV | pas de traînées nettes ; vérifiez que l'eau est texturée |
| `high_uncertainty` | STIV | angle mal défini ; souvent une ligne à cheval sur la berge |
| `low_valid_fraction` | STIV | la plupart des valeurs sortent de la plage de vitesses ; élargissez-la |
| `tan_phi_high`, `tan_phi_low` | STIV | angle hors du domaine validé ; modifiez le pas d'image |
| `no_correlation_peak` | LS-PIV | aucune corrélation : eau sans texture, ou zone hors de l'image |
| `low_peak_ratio` | LS-PIV | le pic de corrélation se détache à peine du suivant |
| `displacement_at_search_edge` | LS-PIV | déplacement à la limite de la recherche ; relevez la vitesse maximale attendue |
| `displacement_low` | LS-PIV | déplacement trop faible ; augmentez `lspiv.pair_step` |
| `too_few_tracks` | PTV | trop peu de trajectoires à cette station |
| `cross_flow_high` | LS-PIV, PTV | écoulement à plus de 30° de la direction indiquée : tourbillon ou direction mal définie |
| `out_of_frame` | STIV, LS-PIV | la ligne ou la zone est sortie de l'image, souvent à cause de la dérive du drone |
| `interpolated` | toutes | la mesure a échoué ; la valeur vient des stations voisines |
| `median_filtered` | toutes | la vitesse a été modifiée par le filtre médian |

Une station marquée `interpolated` **n'est pas une mesure**. Si elles sont
nombreuses, revoyez la vidéo ou les réglages.

### Que signifie le ± ?

Pour STIV, avec les estimateurs `eq14` et `peak`, le ± (colonne
`velocity_std_ms`) indique la **dispersion** des valeurs au sein d'une station.
Ce n'est pas l'erreur type de la vitesse, et il ne tient pas compte d'une erreur
d'échelle. Le calcul diffère pour `fft` et LS-PIV : voir
[What the ± means](good-numbers.md#what-the--means).

---

## Résoudre les problèmes courants

| Problème | Que faire |
|---|---|
| Un nombre saisi n'est pas accepté | Remplacez la virgule décimale par un point. |
| Le fichier CSV est refusé (*needs a distance column*) | Vérifiez le nom des colonnes, et séparez-les par des virgules et non des points-virgules. |
| Toutes les vitesses semblent trop élevées d'environ 25 % | Vous avez sans doute saisi le champ de vision diagonal. Choisissez votre drone dans la liste, ou donnez le champ horizontal. |
| Toutes les vitesses sont fausses dans la même proportion | Vérifiez la hauteur au-dessus de l'**eau**, et non au-dessus du point de décollage. |
| `DISABLED AUTOMATICALLY` dans le résumé | Trop peu de repères fixes sur les berges : la dérive du drone n'est pas corrigée et s'ajoute aux vitesses. Refilmez avec plus de berge, ou délimitez une zone de berge texturée avec `stabilise.static_mask_px`. |
| Rivelo signale que `tan φ` est trop grand ou trop petit | Appliquez le pas d'image (`frame_step`) proposé. S'il vaut déjà 1 et que `tan φ` reste supérieur à 4 environ, filmez à une cadence plus élevée ou volez plus haut. |
| Avertissement sur la cadence d'images | La cadence est variable ou des images manquent. Refilmez à cadence constante. |
| L'eau semble couler vers l'amont | Vérifiez la position du point aval à l'étape 3. |
| Beaucoup de stations échouent | Vérifiez la texture de l'eau, la plage de vitesses et la durée de la vidéo. Essayez une autre méthode. |

---

## Limites

- **STIV ne mesure que la vitesse dans le sens de l'écoulement.** Utilisez LS-PIV
  ou le suivi de particules là où l'eau tourne ou recircule.
- **La surface de l'eau est supposée plane et horizontale.** Les tronçons très
  pentus ne conviennent pas.
- **Le vent, la forte pluie et les reflets** dégradent la mesure.
- **Le coefficient `alpha` est une hypothèse**, sauf si vous l'avez calé sur une
  mesure de référence.

---

## Glossaire

| Anglais | Français |
|---|---|
| *alpha*, *velocity index* | coefficient de vitesse (vitesse moyenne / vitesse de surface) |
| *bank* | berge, rive |
| *bathymetry* | bathymétrie, profil du fond |
| *coherency* | cohérence : netteté des traînées |
| *cross-section* | section en travers |
| *depth* | profondeur |
| *discharge* | débit |
| *downstream*, *upstream* | aval, amont |
| *edge trim* | part de la section ignorée près de chaque berge |
| *field of view* (FOV) | champ de vision |
| *flag* | indicateur de qualité |
| *flow map* | carte des vitesses |
| *frame*, *frame rate* | image, cadence d'images |
| *frame step* | pas d'image : analyser une image sur *n* |
| *ground control point* (GCP) | point de contrôle au sol |
| *ground resolution*, *GSD* | résolution au sol, en mètres par pixel |
| *scale* | échelle |
| *search line* | ligne de recherche, tracée dans le sens de l'écoulement |
| *space-time image* (STI) | image spatio-temporelle |
| *station* | station : point de mesure sur la section |
| *streak* | traînée |
| *survey* | mesure, relevé ; aussi le fichier `.yaml` qui la décrit |
| *take-off height* | hauteur du point de décollage |
| *velocity profile* | profil de vitesse |
| *water outline* | contour de l'eau |
