# ChromaDB (base vectorielle)

## Rôle

Base vectorielle qui stocke les chunks des documents et leurs embeddings, pour la recherche sémantique. Modèle de données, modèle d'embedding et découpage : [base_vectorielle.md](../base_vectorielle.md). Contrat avec l'agent (identifiants, 20 clés de métadonnées définies par `ChunkMetadata` dans `src/pipeline/schemas.py`) : [llm_integration_plan.md §4.1](../llm_integration_plan.md#41-chromadb--collection-rag_documents).

Écrite par `docling-service` seul (`src/docling_service/vectors.py`) ; le pipeline Dagster n'y touche pas. Lue par `rag-agent-chat` (autre dépôt) et par les instruments `verify_data`, `verify_contract`, `index_report` ; `wipe_stores` supprime la collection.

## Conteneur

| Service | Image | Conteneur | Port d'écoute | Publié sur l'hôte |
|---|---|---|---|---|
| `chromadb` | `chromadb/chroma:1.5.9`, figée par empreinte | nom attribué par Compose | 8000 (`expose`) | non |

Réseau `rag_network`, `restart: unless-stopped`.

Le client Python (`chromadb==1.5.9`, `src/docling_service/requirements.txt`), l'image serveur et le client de `rag-agent-chat` ont la même version. Les trois se montent ensemble : le client 0.6.3 échoue face au serveur 1.5.9.

**Ne jamais publier le port.** ChromaDB n'a aucune authentification. Pour un dépannage, `127.0.0.1:18000:8000` dans un `docker-compose.override.yml` local, jamais `8080:8000` (ouvert à tout le réseau).

## Collection

Une seule collection, `rag_documents` (`vectors.COLLECTION_NAME`), créée au premier accès (`get_or_create_collection`).

Ses métadonnées de collection portent la clé `embedding_model` : le modèle qui a produit ses vecteurs, inscrit à la première ouverture de la collection par le service (`vectors._inscrire_le_modele`). Une ingestion sous un autre modèle est refusée, et `verify_contract` affiche ce nom (ligne `modele des vecteurs`, [livraison.md §4.5](../livraison.md#45-verify_contract--le-contrat-avec-lagent)).

## Volume

`./Datas/database/chromadb-1.x:/data`

La 1.x écrit dans `/data` (la 0.6.3 écrivait dans `/chroma/chroma`). Un autre point de montage démarre une base vide, sans erreur, et la perd à la recréation du conteneur ; un test du dépôt le vérifie.

`Datas/database/chromadb` est l'ancien dossier de la 0.6.3. Il n'est plus monté ni modifié : il sert au retour arrière.

**Lignes mortes.** La 0.6.3 gardait les lignes des collections supprimées : 131 730 sur 137 854 dans une vraie base de 6 124 passages. La 1.5.9 n'en laisse aucune (0 après cinq réingestions du corpus d'essai et une purge, 24 décembre 2026). Le dossier d'index d'une collection supprimée, lui, reste sur le disque : à surveiller, sans effet sur les réponses. Ouvrir l'ancien dossier en 1.5.9 marcherait, mais garderait les lignes mortes : d'où le dossier neuf.

## Variables consommées

Le conteneur n'en lit aucune. Les clients lisent `CHROMA_HOST` (défaut `chromadb`) et `CHROMA_PORT` (défaut `8000`) dans `src/docling_service/settings.py`, et `EMBEDDING_MODEL_NAME` pour le modèle. Rôle : [livraison.md §2.2](../livraison.md#22-le-env--toutes-les-variables).

## Dépendances

Aucune. `docling-service` ne déclare pas de `depends_on` vers `chromadb`.

## Sonde de santé

`GET /api/v2/heartbeat`, ouverte par bash : l'image n'a ni `curl`, ni `wget`, ni Python. Le service doit afficher `healthy`.

## Diagnostic

Les images de la pile n'embarquent pas `curl` (`Dockerfile.docling`, `Dockerfile.dagster`). Interroger le battement de cœur depuis `docling-service` :

```bash
docker compose exec -T docling-service python -c \
  "import urllib.request; print(urllib.request.urlopen('http://chromadb:8000/api/v2/heartbeat', timeout=10).read().decode())"
```

Compter les chunks : `python -m src.verify_data` ; état de l'index : `python -m src.index_report`. Forme de lancement et valeurs attendues : [livraison.md §4](../livraison.md#4-vérifier).

Journaux :

```bash
docker compose logs chromadb --tail 50
```

## Passer de la 0.6.3 à la 1.5.9

À faire une fois, sur une pile qui tournait en 0.6.3. Sur une installation neuve, rien à faire.

### Réingérer ou recopier ?

| | Réingérer (conseillé) | Recopier |
|---|---|---|
| Ce que c'est | relire tous les documents | copier passages et vecteurs, sans recalcul |
| Durée | celle d'une ingestion complète | 16 s pour 6 124 passages |
| Résultat | index à jour : chemin des titres vectorisé, métadonnées actuelles | index identique à l'ancien, défauts compris |

**Réingérer.** Depuis le 24 décembre 2026, le vecteur d'un passage contient le chemin de ses titres : tout l'index est à refaire de toute façon ([livraison.md §7.1](../livraison.md#71-ce-que-les-corrections-du-24-décembre-2026-demandent)). La recopie ne sert qu'à interroger l'ancien index en attendant. Une base écrite avant septembre 2026 porte en plus `minio_url` au lieu de `media_url` et `object_key` : recopiée, `verify_contract` la refuse.

### 1. Préparer les réglages

- `.env` : il doit contenir toutes les variables de `.env.example`, dont `S3_ENDPOINT`, `S3_BUCKET` et les quatre `SEAWEEDFS_*`. Un `.env` antérieur au 25 septembre 2026 n'a que des `MINIO_*`.
- `docker-compose.override.yml`, s'il existe : retirer le bloc `minio` (ce service n'existe plus et Compose refuse de démarrer) et le bloc `chromadb` (il publiait la base sur tout le réseau).

```bash
docker compose config -q      # ne doit rien afficher
```

### 2. Arrêter et sauvegarder

```bash
docker compose down
sudo cp -a Datas/database Datas/database-avant-chroma-1.x
git rev-parse HEAD            # noter ce numéro : c'est le code du retour arrière
```

### 3. Mettre à jour et démarrer

```bash
git pull
docker compose up -d --build
docker compose ps             # chromadb, seaweedfs et docling-service : healthy
docker compose logs docling-service | grep "index vectoriel est VIDE"
```

**Les capteurs sont actifs par défaut** : dès que `dagster-daemon` tourne, tout document nouveau ou modifié de `Datas/` est ingéré. Pour garder la main, les arrêter avant de lancer le démon. L'arrêt est enregistré dans Postgres et survit aux redémarrages :

```bash
docker compose up -d dagster-webserver
for capteur in pdfs_sensor livres_html_sensor markdown_sensor agent_reindex_sensor; do
  docker compose exec -T -w /opt/dagster/app -e PYTHONPATH=/opt/dagster/app \
    dagster-webserver dagster sensor stop "$capteur" -w src/workspace.yaml
done
```

Le message « L'index vectoriel est VIDE, mais l'ancienne base… » est normal : la nouvelle base est neuve.

### 4. Réingérer

```bash
docker compose run --rm --no-deps -T -e PYTHONPATH=/app -w /app \
  docling-service python -m src.wipe_stores --oui
docker compose restart docling-service
for capteur in pdfs_sensor livres_html_sensor markdown_sensor; do
  docker compose exec -T -w /opt/dagster/app -e PYTHONPATH=/opt/dagster/app \
    dagster-webserver dagster sensor cursor "$capteur" \
    --set "reingerer:chroma-1.5.9" -w src/workspace.yaml
  docker compose exec -T -w /opt/dagster/app -e PYTHONPATH=/opt/dagster/app \
    dagster-webserver dagster sensor start "$capteur" -w src/workspace.yaml
done
```

`wipe_stores` vide aussi le graphe et les images : la réingestion les refait. Il ne touche ni l'ancien dossier, ni la sauvegarde. `agent_reindex_sensor` ne se redémarre que si `rag-agent-chat` tourne : sinon il échoue toutes les 30 secondes. Suivre les runs sur <http://localhost:3002>.

### 4 bis. Ou recopier

À la place de l'étape 4, et avant toute ingestion :

```bash
docker compose run --rm --no-deps -T -e PYTHONPATH=/app -w /app \
  docling-service python -m src.reprendre_ancienne_base
```

La commande lit une copie temporaire de l'ancien dossier, ne supprime rien, relit tout et finit par « Recopie exacte. ». Interrompue, elle se relance. Elle refuse une base déjà remplie. Le graphe n'est pas concerné : il garde ses données.

### 5. Vérifier

```bash
docker compose run --rm --no-deps -T -e PYTHONPATH=/app -w /app \
  docling-service python -m src.verify_data
docker compose run --rm --no-deps -T -e PYTHONPATH=/app -w /app \
  docling-service python -m src.verify_contract
```

`rag-agent-chat` n'a rien à changer : son client est déjà en 1.5.9. Le redémarrer après une bascule (`docker compose restart agent-api` dans son dossier).

### Revenir en arrière

```bash
docker compose down
sudo mv Datas/database Datas/database-chroma-1.x
sudo cp -a Datas/database-avant-chroma-1.x Datas/database
git switch --detach <numéro noté à l'étape 2>
docker compose up -d --build
```

Les quatre bases reviennent ensemble à leur état d'avant. Une fois la nouvelle pile validée, `Datas/database-avant-chroma-1.x` et `Datas/database/chromadb` peuvent être supprimés à la main ; supprimer le second fait aussi taire l'avertissement si l'index redevient vide.

### Ce qui a été essayé, et ce qui ne l'a pas été

Le 24 décembre 2026, sur le corpus d'essai : ingestion, document modifié, document oublié, redémarrage, purge puis réingestion avec ChromaDB tué en pleine écriture (quatre runs verts après reprise, « Contrat respecte. »). Sur une copie d'une vraie base de 6 124 passages : recopie exacte, y compris après deux coupures brutales du serveur.

Reste à faire, sur la vraie pile : la réingestion complète du corpus, le retour arrière du début à la fin, et la mesure du disque après plusieurs semaines.
