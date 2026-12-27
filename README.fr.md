<p align="right"><a href="README.md">English</a> | Français</p>

# Murmark

**Dix personnes ont reçu votre chanson avant sa sortie. L'une d'elles l'a mise en ligne. Laquelle ?**

Murmark cache un message dans le son lui-même, différent dans chaque copie. Coupez le fichier, convertissez-le en MP3,
filtrez-le, ajoutez du bruit : le message se relit encore, sans l'original.

[![Tests](https://github.com/amen-hadded/murmark/actions/workflows/tests.yml/badge.svg?event=push)](https://github.com/amen-hadded/murmark/actions/workflows/tests.yml)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-1f3fb0)](#8-licence)
[![Python 3.12 ou 3.13](https://img.shields.io/badge/python-3.12_ou_3.13-1f3fb0)](#1-installer-et-lancer)
[![Marche hors connexion](https://img.shields.io/badge/marche-hors_connexion-1f3fb0)](#1-installer-et-lancer)
[![La page est en français et en anglais](https://img.shields.io/badge/page-fran%C3%A7ais%2C_English-1f3fb0)](README.md)

![L'histoire en quatre lignes. Votre chanson. La copie 7 reçoit son message : « Copy 7 of 10, for Alex ». La copie est retrouvée en ligne, coupée de 3 secondes et comprimée en MP3. Murmark lit : « Copy 7 of 10, for Alex »](docs/demo.webp)

<sub>Alex est inventé. Le reste est vrai : un son d'exemple du projet, marqué, coupé, converti en MP3 à 64 kb/s, puis relu par
le programme. Environ trois fragments du message sur dix sont faux à l'arrivée, et le code correcteur rend quand même le texte exact.</sub>

| | |
|---:|:---|
| **199&nbsp;sur&nbsp;199** | enregistrements rendent encore leur message après un MP3 ou un AAC à 128 kb/s. La meilleure des deux méthodes de départ : 179 après le MP3, 73 après l'AAC |
| **198&nbsp;sur&nbsp;199** | quand la première seconde et demie est coupée. Avant : aucun |
| **0** | message « trouvé » dans 200 enregistrements qui n'en portent pas |
| **0,3&nbsp;s** | pour marquer une minute et demie de son, sur un ordinateur portable, sans carte graphique |
| **0&nbsp;octet** | de vos sons ne quitte votre ordinateur |

<sub>Ces comptes viennent de la version précédente de Murmark, qui corrige moins d'erreurs. La version actuelle a tourné sur 25 de
ces enregistrements, tirés au hasard : elle a relu le message après chacun des 15 traitements.</sub>

Le point de départ est la méthode de mon projet de fin d'études, pour ma licence à l'ISET'Com (2025), publiée dans
[audio-watermarking](https://github.com/amen-hadded/audio-watermarking). Le code d'origine est ici, sans modification :
rejoué, il rend les chiffres du rapport et montre où le message se perd (AAC, filtre passe-bas, coupe). Murmark a été écrit
pour y résister. Son nom réunit deux mots anglais, *murmur* (murmure) et *mark* (marque).

Cette page est plus détaillée que la [version anglaise](README.md).

## 1. Installer et lancer

Il faut [Python](https://www.python.org/downloads/) 3.12 ou 3.13, et [ffmpeg](https://ffmpeg.org/download.html), qui lit et
écrit les fichiers son :

- sous Windows, `winget install Gyan.FFmpeg`, puis ouvrir un nouveau terminal ;
- sous macOS, `brew install ffmpeg` ;
- sous Debian ou Ubuntu, `sudo apt install ffmpeg python3-tk`.

À chaque changement, GitHub lance les tests sous Windows et Linux, avec Python 3.12 et 3.13. Ils ont aussi réussi sous macOS
(Python 3.12, décembre 2026). La page elle-même n'a été utilisée que sous Windows 11 pour l'instant. Les versions plus
anciennes de Python ne lisent pas le code d'origine, qui sert à la comparaison.

```bash
git clone https://github.com/amen-hadded/murmark
cd murmark
pip install -r requirements.txt
python -m murmark --lang fr
```

La page s'ouvre sur http://127.0.0.1:8765. Pour arrêter : Ctrl+C dans le terminal. Elle ne charge rien d'extérieur et
marche hors connexion. Options : `--port 8766`, `--no-browser`, `--lang en|fr` (anglais par défaut, et le sélecteur
EN | FR change à tout moment sans perdre le travail en cours).

### Ligne de commande

```bash
python -m murmark inserer morceau.mp3 marque.wav --texte "Un texte de 80 octets au plus" --cle "ma clé"
python -m murmark extraire marque.wav --cle "ma clé"
```

- Le format de sortie suit l'extension : `.wav` ou `.flac` sans perte, `.mp3` à 320k, `.m4a` en AAC 256k. La stéréo est
  conservée.
- **`--cle` : à toujours donner pour un usage réel.** La clé par défaut est écrite dans ce dépôt, donc publique : avec
  elle, n'importe qui peut lire le message.
- `--format auto|compact|texte` (`auto` par défaut). Un texte au format du rapport `A:<auteur>|D:<12 chiffres>|H:<40 hex>`
  est codé sans perte sur 48 octets au lieu de 80, donc répété plus souvent et plus robuste. Tout autre texte est inséré
  tel quel. À la lecture, `auto` essaie les deux.
- `--profil standard|robuste` à l'insertion : `robuste` ajoute 3 dB de distorsion pour mieux résister au bruit fort. Il n'a
  pas été validé avec le code correcteur actuel.
- Code de sortie : 0 si le message est trouvé, 1 sinon, 2 en cas d'erreur.

### À vous : qui a fait fuiter cette copie ?

[docs/leaked.mp3](docs/leaked.mp3) est une autre des dix copies. Elle a été coupée aux deux bouts, passée en mono et comprimée en
MP3 à 64 kb/s. La clé est `ten copies`.

```bash
python -m murmark extraire docs/leaked.mp3 --cle "ten copies"
```

## 2. La page

Cinq lignes sur un même axe du temps, une par état du son. Chaque état a son encre, sur le modèle des sonagrammes imprimés
sur papier : plus c'est foncé, plus le niveau est élevé.

| Ligne | Encre | Contenu |
|---|---|---|
| Original | noir | le son de départ : un exemple ou votre fichier (bouton, ou glisser-déposer n'importe où) |
| Marqué | bleu | le son avec le filigrane, et tous les réglages de l'insertion |
| Attaqué | rouge | le son après les attaques choisies |
| Message | vert | le message relu, fragment par fragment, puis le verdict |
| Banc d'essai | gris | 19 attaques sur 3 méthodes, en un tableau |

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/bench-night.webp">
  <img src="docs/bench.webp" alt="La page : son d'origine, marqué, comprimé en MP3, puis message relu fragment par fragment">
</picture>

Un clic sur le nom d'une ligne l'ouvre. Le triangle la fait écouter, et l'on passe d'une ligne à l'autre au même instant.
Un réglage modifié quelque part refait tout ce qui suit.

Les trois exemples (oud, darbouka, et les deux ensemble avec une nappe) sont fabriqués par calcul au démarrage : aucun
enregistrement n'est fourni. Pour en ajouter, déposer des fichiers dans un dossier `sons/` à la racine.

- **Marquer** avec Murmark, ou avec la DCT ou la DWT+DCT du rapport, dont le code est exécuté tel quel.
- **Voir le filigrane** à travers le son pâli, ou seul.
- **Test à l'aveugle** : dix essais où il faut dire si X est l'original ou le marqué, avec la probabilité d'un tel score au
  hasard.
- **Attaquer** : 13 attaques réglables, à enchaîner. « Chercher la limite » trouve la valeur à partir de laquelle le message
  est perdu.
- **Lire** : la bande du message montre chaque fragment à sa place dans le temps et en fréquence, en vert s'il est relu
  juste. C'est un constat fait après coup, quand le message est connu ; il ne sert pas à la lecture.
- **Banc d'essai** : 19 attaques sur trois méthodes, tableau CSV et fiche imprimable.
- **Enregistrer** chaque son en WAV et chaque image en PNG.

![Dix-neuf attaques sur trois méthodes, pour le premier exemple](docs/attacks.webp)

| Geste ou touche | Effet |
|---|---|
| Cliquer, glisser | placer la tête de lecture, surligner un passage |
| Double clic | zoomer sur le passage surligné, ou tout montrer |
| Molette, pincer | zoomer sous le pointeur (Maj + molette : avancer dans le temps) |
| Espace | lecture ou pause |
| 1 2 3 4 | écouter l'original, le marqué, l'attaqué, le filigrane seul |
| ← → | une seconde (cinq avec Maj) |
| L, Z, Échap | répéter le passage, zoomer dessus, l'effacer |
| + − 0 | zoom avant, arrière, tout le son |
| M, B, N | spectre, onde ou les deux ; bande du filigrane ; papier sombre |
| T, O | par transparence, surimpression |

La page s'adapte de 375 à 1920 px de large, en clair et en sombre. C'est vérifié dans un navigateur Chromium avec des
écrans et des gestes tactiles simulés, pas sur un vrai téléphone, ni sous Safari ou Firefox. Le serveur n'écoute que sur
l'ordinateur où il tourne.

## 3. Résultats

Les chiffres détaillés et la façon de les refaire sont dans [results/](results/README.md) (en anglais).

### Le rapport est retrouvé

Le code d'origine ([original_code/rapport6.py](original_code/rapport6.py), empreinte SHA-256 vérifiée par les tests) a été
rejoué sans modification sur les 200 fichiers du corpus. Tous les chiffres comparés sont identiques à ceux du rapport : SNR
moyen (43,38 et 41,09 dB), PSNR (63,92 et 61,63 dB), messages relus après chaque attaque, figures 4.6 et 4.8.

La reproduction montre aussi deux défauts :

- **199 fichiers, pas 200.** L'insertion échoue sur un fichier. L'outil affiche quand même « 200/200 » et calcule ses
  statistiques sur les 199 autres.
- **Débordement à l'export.** `(x * 32768).astype(int16)` transforme +1,0 en −32768, ce qui produit un clic.

### Comparaison sur le corpus

Messages relus sur 199 fichiers (les 200 du rapport, sauf celui où l'insertion d'origine échoue) :

| Traitement | Murmark (version précédente) | DCT du rapport | DWT+DCT du rapport |
|---|---|---|---|
| Aucun | 199 | non mesuré | non mesuré |
| MP3 128 kb/s | 199 | 179 | 163 |
| AAC 128 kb/s | 199 | 70 | 73 |
| Passe-haut 500 Hz | 199 | 198 | 194 |
| Rééchantillonnage à la moitié | 199 | 2 | 131 |
| Bruit d'écart-type 0,005 | 190 | 182 | 157 |
| MP3 64 kb/s | 199 | 153 | 127 |
| AAC 64 kb/s | 198 | 60 | 56 |
| AAC brut 128 kb/s (décale le son) | 197 | 0 | 0 |
| Opus 64 kb/s | 199 | 157 | 140 |
| Passe-bas 4 kHz | 199 | 0 | 5 |
| Passe-bande 500 à 4000 Hz | 199 | 0 | 1 |
| Volume divisé par deux | 199 | 198 | 196 |
| Les 1,5 premières secondes coupées | 198 | 0 | 0 |
| Conversion en 48 kHz | 199 | 8 | 8 |
| MP3 128 kb/s, puis bruit et volume | 197 | 179 | 155 |
| SNR moyen (dB) | 31,8 | 43,4 | 41,1 |
| Rapport bruit sur masque moyen (dB) | −14,3 | −8,0 | 3,1 |
| Trames au-dessus du seuil (%) | 4,4 | 61,8 | 69,5 |

Les chiffres de la DCT et de la DWT+DCT sur les cinq attaques du rapport sont exactement ceux du rapport. Aucun message n'a
été trouvé dans les 200 fichiers non marqués.

La colonne Murmark vient de la **version précédente** : même insertion, même qualité, mais un code correcteur moins
efficace et un message non compacté. La version actuelle a tourné sur 25 de ces fichiers, tirés au hasard : elle a relu le
message après chacun des 15 traitements, bruit compris (23 sur 25 après le bruit pour la version précédente). Vingt-cinq fichiers
restent un petit échantillon.

### Comparaison sur cinq extraits de réglage

Cinq extraits de 90 s qui ne viennent pas du corpus. Les réglages ont été choisis sur ces mêmes extraits : ces chiffres
servent à comparer les méthodes entre elles, pas à prédire un taux de réussite.

| Méthode | Rapport bruit sur masque | Trames au-dessus du seuil | 10 attaques usuelles | 10 attaques dures | Insertion (90 s) | Lecture |
|---|---|---|---|---|---|---|
| DCT du rapport | −10,0 dB | 31,7 % | 22/50 | 4/50 | 10,0 s | non mesurée |
| DWT+DCT du rapport | +3,6 dB | 49,1 % | 18/50 | 4/50 | 18,3 s | non mesurée |
| Murmark, texte libre de 80 octets | −15,3 dB | 3,0 % | 50/50 | 34/50 | 0,35 s | 0,36 s |
| **Murmark, message compact** | **−15,4 dB** | **3,3 %** | **50/50** | **40/50** | **0,35 s** | **0,23 s** |

- **Usuelles** : MP3 et AAC à 128, 96 et 64 kb/s, Opus 64 kb/s, passe-haut 500 Hz, rééchantillonnage à la moitié, bruit
  d'écart-type 0,005.
- **Dures** : bruit blanc à 15, 12, 10, 8 et 6 dB sous le signal, MP3 32 kb/s, Opus 24 kb/s, AAC 48 kb/s, coupe de 1,37 s
  suivie d'un MP3 128 kb/s, AAC brut (qui décale le son).
- **Rapport bruit sur masque** : estimation de ce que l'oreille perçoit, inspirée de PEAQ, plus bas vaut mieux. Ce n'est ni
  PEAQ ni un test d'écoute. Le masquage temporel est compté ici, pas dans le tableau du corpus.
- **Durées** : mesurées avec cinq ou six calculs en même temps. Seule, sur un extrait, la version actuelle insère en 0,26 s et
  relit en 0,10 s.

## 4. Ce qui change par rapport au rapport, et pourquoi

| Méthode du rapport | Murmark | Effet |
|---|---|---|
| DCT par blocs disjoints de 2048 | MDCT à blocs recouvrants | pas d'effet de bloc ; la lecture retrouve exactement ce qui a été inséré |
| Bande 33 à 66 % de la moitié de la fréquence d'échantillonnage (7 à 14 kHz) | 600 à 4200 Hz, bande choisie par mesure | survit aux codecs, au passe-haut et au rééchantillonnage |
| Une valeur fixe ajoutée à 5 coefficients par bit, décision par le signe | quantification d'une combinaison de 14 coefficients (STDM), pas proportionnel au niveau local | le son lui-même ne brouille plus la décision ; rien n'est ajouté dans les silences |
| Force unique, augmentée jusqu'à ce que la lecture réussisse | pas relatif et compensation de distorsion de Costa | même distorsion, bien plus robuste au bruit et aux codecs à bas débit |
| Aucune garde | pas d'insertion là où le filigrane déborderait sur un passage calme | moins d'échos avant et après les attaques de notes, surtout sur la parole |
| Hamming (7,4), vote majoritaire, CRC-32 | turbo-code de rendement 1/5 et CRC-32, décodage itératif | corrige bien plus d'erreurs |
| Texte de 80 caractères | message compact sans perte de 48 octets pour le format auteur, date, empreinte | plus de copies dans le même son |
| Aucune synchronisation | pilotes, recherche du décalage par FFT, seuil de détection | résiste aux coupes, lecture rapide, pas de fausse détection |
| Graine fixe 42 | clé secrète (SHA-256) pour toutes les positions | sans la clé, rien n'est lisible |

Le décodage n'est lancé que si les pilotes dépassent 4 écarts-types. Dans les essais, les sons marqués et relus sont tous
au-dessus de 8 (chiffre déduit du plus faible score de pilotes, pas mesuré directement). Quand il n'y a rien à trouver, le score
va de −1,0 à 2,5 sur la grille d'origine (60 mesures), et de 2,0 à 5,5 après la recherche du décalage, qui garde le meilleur de
très nombreux essais (environ 150 mesures). Le CRC-32 écarte alors tout faux message, et la page n'annonce un filigrane illisible qu'à
partir de 7.

## 5. Limites

- **Attaques non couvertes** : changement de vitesse ou de hauteur, enregistrement d'un haut-parleur par un micro,
  compression dynamique forte.
- **Bruit très fort** : à 6 ou 8 dB sous le signal, seuls 2 extraits sur 5 passent.
- **Sons courts** : il faut au moins une copie entière du message, soit 5,4 s en format compact et 8,7 s pour 80 octets de
  texte. Un extrait stéréo de 16 s a perdu son texte après un MP3 à 64 kb/s. Sur un extrait de parole de 20 s, 13 attaques sur 18 passent ; sur un extrait musical de 20 s, 15 sur 18 ; sur un
  morceau de 317 s, 18 sur 18 (un fichier chacun).
- **Qualité** : aucun test d'écoute n'a été organisé. L'estimation utilisée s'appuie sur des principes proches de ceux de
  l'insertion, ce qui peut avantager Murmark dans cette mesure. Le SNR, lui, est plus bas que celui du rapport :
  Murmark ajoute plus d'énergie, mais là où le son la masque mieux.
- **Sécurité** : la résistance à quelqu'un qui connaît la méthode et cherche à effacer le message n'a pas été étudiée.

## 6. Refaire les mesures

```bash
pip install pytest
python -m pytest tests -q
python eval/corpus_table.py
```

Les autres scripts ont besoin de sons, qui ne sont pas fournis : un dossier `dev_audio/` (quelques sons de 2 minutes ou
plus) et un dossier `corpus/` (fichiers mp3), ou les variables `MURMARK_DEV` et `MURMARK_CORPUS`.

```bash
python eval/fec_dev.py --set release
python eval/run_improved.py --extra --compact --sample 25
python eval/run_baseline.py --extra --limit 5
```

Chaque campagne écrit dans un nouveau dossier `results/run_NNN_*` ; rien n'est écrasé. Compter 1 à 2 Go de mémoire par
processus (`--workers`).

## 7. Fichiers

| Chemin | Rôle |
|---|---|
| `murmark/improved.py` | la méthode : insertion, lecture, synchronisation, préréglages |
| `murmark/turbo.py`, `ecc.py`, `payload.py` | turbo-code, ancien code convolutif, message compact |
| `murmark/mdct.py`, `metrics.py`, `psycho.py` | transformée, mesures de qualité, modèle de masquage (variante non retenue) |
| `murmark/cli.py` | ligne de commande |
| `murmark/interface.py`, `puces.py`, `sons.py` | serveur local, bande du message, sons d'exemple |
| `murmark/web/` | la page, sans bibliothèque externe |
| `murmark/original_adapter.py` | rejoue le code du rapport sans le modifier |
| `original_code/rapport6.py` | le code du rapport |
| `eval/`, `results/` | campagnes de mesure et résultats |
| `tests/` | 33 tests |

## 8. Licence

Murmark est sous [licence MIT](LICENSE) : vous pouvez l'utiliser, le modifier et le partager, gratuitement ou non, tant que la
licence reste avec lui. Le dossier `original_code/` n'est pas concerné : il contient le code de mon projet de fin d'études,
gardé seulement pour la comparaison.

Pour citer ce travail : le bouton « Cite this repository » ou [CITATION.cff](CITATION.cff).

Le plus utile à apporter est un traitement qui efface le message : [dites-le-moi](https://github.com/amen-hadded/murmark/issues/new/choose),
en français ou en anglais. [CONTRIBUTING.md](CONTRIBUTING.md) explique comment lancer les tests et ce qui peut être changé.
