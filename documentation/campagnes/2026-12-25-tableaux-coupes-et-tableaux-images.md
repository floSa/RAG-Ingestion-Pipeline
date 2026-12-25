# Tableaux coupés par une page, tableaux en image

Deux défauts laissés ouverts par
[extraction_donnees.md](../extraction_donnees.md#tableaux-des-pdf). La règle
ci-dessous est écrite **avant** toute mesure.

## Règle de décision

Une valeur est « juste » si un passage la relie à sa ligne et à son en-tête,
mot pour mot. Les cas « gardés à part » sont dessinés avant la mise au point et
lus une seule fois, à la fin.

**Tableau coupé.** Adopté seulement si, à la fois :

1. au moins 95 % des valeurs justes sur les coupures sans en-tête répété, cas
   gardés à part compris, et aucun cas moins bon qu'avant ;
2. **aucun** en-tête donné à un tableau distinct. C'est la clause la plus
   forte : dans le doute, le tableau reste tel que Docling le rend ;
3. les passages des autres tableaux ne changent pas d'un caractère, sur les PDF
   fictifs et sur les deux vrais livres ;
4. au plus 5 % de temps et 0,1 Go de plus.

**Tableau en image.** Adopté seulement si, à la fois :

1. au moins 90 % des valeurs justes sur les images lisibles gardées à part ;
2. au plus 1 % de valeurs fausses parmi celles qui sont indexées : un tableau
   douteux est écarté et reste une image ;
3. le texte lu ainsi est marqué comme tel dans le passage ;
4. rien ne change pour les autres éléments ;
5. au plus 10 % de temps sur les vrais livres et 1 Go de mémoire en plus ;
6. aucun modèle à télécharger.

Une correction qui manque une clause n'est pas adoptée.

## Dernier jeu d'images, déclaré avant sa mesure

Dix images neuves. Regardées à l'œil avant tout passage : **neuf lisibles**, dont
des images de 72 à 100 points par pouce, et **une illisible** (50 points par
pouce, très compressée). Ce classement ne change plus.

## Résultat : aucune des deux corrections n'est adoptée

Le code d'ingestion ne change pas. **Rien à réingérer.**

### Tableau coupé : clause 1 manquée

La correction donnait à la suite une copie de l'en-tête, si tout concordait :
page suivante, colonnes alignées, rien d'écrit entre les deux, et une preuve que
la première ligne est une donnée.

| Mesure | Avant | Avec la correction | Exigé |
|---|---|---|---|
| valeurs justes, 6 coupures du dernier jeu gardé à part | 32 / 58 | **40 / 58 (69 %)** | 95 % |
| en-têtes donnés à tort, 9 paires de ce jeu | 0 | 0 | 0 |
| en-têtes donnés à tort, 15 896 paires de tableaux de la documentation (décision seule, sans Docling) | – | 0 | 0 |
| vrai livre de 71 pages | – | rien ne change | rien |
| vrai livre de 280 pages | – | 2 tableaux complétés, les 2 vraies coupures, justes à l'œil ; aucun autre passage changé | rien d'autre |
| temps processeur, deux livres | 1 268 s | 1 187 s (écart dû à la charge de la machine) | + 5 % |
| mémoire maximale | 3,00 Go | 3,32 Go, une seule mesure | + 0,1 Go |

Pourquoi elle échoue : sur 3 des 6 coupures, Docling ne voit **aucun tableau** en
haut de la seconde page, donc il n'y a rien à compléter. Ce sont de courtes
suites de lignes de texte. Une quatrième est laissée telle quelle exprès : des
nombres croissants (« 3,3 ; 19 ») peuvent être des noms de colonnes.

La règle anti-erreur a été resserrée cinq fois : à chaque fois, un jeu neuf ou un
croisement de tableaux a montré un en-tête donné à tort (années, « T1, T2, T3 »,
« Date », « 37, 39, 42 »). Le dernier jeu a donc servi une fois à la mise au
point de la décision, pas à celle de la lecture.

**Pour la reprendre** : le code, ses tests et ses mutations sont dans le commit
`1918075`. Annuler le commit `b184914` les remet. Les identifiants des tableaux
complétés changent alors : il faut réingérer les PDF à tableaux.

### Tableau en image : clauses 1 et 2 manquées

La zone était lue plusieurs fois par OCR ; le tableau était écarté si deux
lectures ne concordaient pas.

| Jeu gardé à part | Valeurs justes, images lisibles | Valeurs fausses indexées |
|---|---|---|
| premier | 171 / 177 (97 %) | 6 (« llesque » pour « Ilesque ») |
| deuxième, après correction du I | 157 / 201 (78 %) | 0 |
| dernier, après une lecture de plus | **120 / 141 (85 %)** | **4** (« 5.5 » pour « 5,5 ») et 1 perdue sans avertissement |
| exigé | 90 % | 1 % au plus |

Pourquoi elle échoue : le petit modèle d'OCR livré avec le service se trompe
parfois deux fois de la même façon sur une virgule, et ne voit pas toujours un
chiffre isolé. Écarter plus de tableaux ferait encore baisser la part lue.

**Pour la reprendre** : essayer le modèle moyen. Rien n'a été téléchargé, et rien
ne prouve qu'il suffise.

| Modèle | Taille | Source | Licence |
|---|---|---|---|
| `PP-OCRv6_det_medium.onnx` (repérage) | 62,1 Mo | ModelScope, `RapidAI/RapidOCR`, v3.10.0 | Apache-2.0 |
| `PP-OCRv6_rec_medium.onnx` (lecture) | 76,6 Mo | ModelScope, `RapidAI/RapidOCR`, v3.10.0 | Apache-2.0 |

Le code essayé est dans le commit `cdfae44`.

### Limites de ces mesures

- Les PDF fictifs et les résultats bruts ont été perdus dans un arrêt de la
  machine. Les chiffres ci-dessus avaient été relevés avant. Seule la mesure sur
  les deux vrais livres a été refaite après.
- La correction des images n'a pas été mesurée sur les vrais livres.
