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
