# Essai de bout en bout, isolé

Cette pile d'essai démarre le pipeline entier avec quatre petits documents
inventés. Elle a ses propres conteneurs, volumes, réseau, ports et clés : la
vraie pile, le `.env` et `Datas/` ne sont ni lus ni modifiés.

## Prérequis

- Docker Compose 2.24 ou plus récent, `uv`, et environ 6 Go de mémoire libre.
- Le volume `rag-ingestion-pipeline_docling_models`, où sont déjà les modèles.
  Il est copié, jamais modifié. S'il porte un autre nom :
  `SOURCE_DES_MODELES=<nom> essai/essai.sh monter`.

La carte graphique n'est pas utilisée.

## Utiliser

```bash
essai/essai.sh monter       # construit, démarre, ingère
essai/essai.sh controler    # verify_data puis verify_contract
essai/essai.sh reingerer    # redemande tous les documents
essai/essai.sh mesurer      # rang du bon passage sur trente questions
essai/essai.sh demonter     # supprime les conteneurs et les volumes de l'essai
```

Dagster est sur <http://127.0.0.1:13002>. Les quatre runs prennent environ
deux minutes sur processeur. `controler` doit finir par « Contrat respecte. ».

`essai/essai.sh outil src.<module>` lance un autre outil du dépôt, et
`essai/essai.sh dc <commande>` une commande Docker Compose sur cette pile.

## Ce qu'il faut voir

Résultats du 24 décembre 2026 après `monter` : 4 documents, 153 éléments,
52 chunks, 18 images.

| Geste dans `essai/Datas/` | Résultat attendu |
|---|---|
| `essai/essai.sh reingerer` | mêmes comptes qu'avant |
| changer le titre de `mds/A/Introduction.md` | `verify_contract` : 0 élément à plusieurs parents |
| ajouter un PDF nommé `C# test.pdf` | `verify_contract` : aucune image sans clé |
| vider une note, ou abîmer un PDF | run rouge, document retiré de l'index |
| remettre l'ancienne version d'un fichier avec son ancienne date | nouveau run |
| copier une note sur une autre | le run signale `duplicate_of`, l'ancien texte est retiré |
| supprimer une note, puis `essai/essai.sh outil src.oublier_document` | elle est listée ; avec son chemin en argument, elle est retirée |
| `docker stop essai-rag-chromadb` pendant un PDF, puis `docker start` | le run attend deux minutes, reprend et réussit |
| `docker kill -s KILL essai-rag-chromadb` pendant une ingestion, puis `docker start` | les runs touchés recommencent après deux minutes et réussissent, mêmes comptes qu'avant |
| `docker stop essai-rag-seaweedfs` pendant une note | run vert avec avertissement et `images_failed` |

`mesurer` ne juge que la recherche vectorielle. Au 24 décembre 2026 : le bon
passage est premier 15 fois sur 30 (8 fois avant que le chemin des titres soit
vectorisé), dont 5 sur 10 quand seul le chapitre nomme le sujet (0 avant).

Pour revenir aux documents d'origine : supprimer `essai/Datas`, puis
`demonter` et `monter`.

## Brancher `rag-agent-chat`

Réseau Docker : `essai-rag-net`. Les services y gardent leurs noms habituels
(`graphd:9669`, `chromadb:8000`, `seaweedfs:8333`). Les clés de lecture du
stockage d'objets sont dans `essai/.env`, sous `SEAWEEDFS_RO_*`.
