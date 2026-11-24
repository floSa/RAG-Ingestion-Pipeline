# Audit technologies : RAG-Ingestion-Pipeline

Date : 2026-11-04. Ce n'est pas un avis juridique ; les points ⚖️ sont à faire valider par un juriste.

**Méthode.** Licences, dates et statuts vérifiés en direct (PyPI, GitHub, Hugging Face, Docker Hub). Pas de mémoire. Ce qui n'a pas pu être vérifié est listé en section 7.

**Légende.** ✅ OK · ⚠️ OK sous conditions · ❌ bloquant.
**Maintenance.** ACTIF < 6 mois · RALENTI 6 à 18 mois · ABANDONNÉ > 18 mois, archivé ou déprécié.
Un paquet abandonné mais permissif reste utilisable en code fermé : le risque est la sécurité, pas la licence.

---

## 1. Verdict

- ❌ **PyMuPDF est AGPL-3.0** (ou licence commerciale Artifex). Il est importé dans le code : livraison on-prem bloquée, SaaS en zone grise ⚖️.
- ❌ **Aucun fichier `LICENSE`** dans le projet.
- ⚠️ **NebulaGraph est à l'arrêt** (dernière release serveur 2024-05-17). Apache-2.0, donc commercialisable, mais sans correctifs. Le compose déploie même v3.6.0.
- ⚠️ **Plusieurs versions très en retard** : SeaweedFS 3.80, docling 2.117, torch 2.5.1, chromadb 0.6.3.
- ✅ Tout le reste est permissif (MIT, BSD, Apache-2.0), avec quelques MPL/LGPL acceptables non modifiés.

---

## 2. Actions

| Prio | Action | Pourquoi |
|---|---|---|
| **P0** | Remplacer PyMuPDF par **pypdfium2** (déjà installé via docling), ou acheter la licence Artifex | AGPL |
| **P0** | Créer un `LICENSE` propriétaire et un `NOTICE` | Obligatoire pour vendre |
| P1 | SeaweedFS 3.80 → 4.52 (tester `s3.json`) | Dizaines d'avis, dont IAM gRPC non authentifié et SSRF |
| P1 | docling → 2.132 ou plus (2.146 dispo), Pillow ≥ 13 | 10 avis docling, 39 avis Pillow |
| P1 | torch → version CPU (2.15), ou cu126 ou plus | 20 avis torch 2.5.1, dont RCE `torch.load` ; retire NVIDIA |
| P1 | Couper la télémétrie Chroma : `ANONYMIZED_TELEMETRY=False` | Active par défaut, jamais coupée dans le dépôt |
| P1 | Plan de sortie de chromadb 0.6.3 et NebulaGraph, avec RAG-Agent-Chat | Stores partagés |
| P1 | Pré-embarquer les poids OCR et embeddings | Téléchargés au runtime (HF, modelscope.cn) : bloque un site isolé |
| P2 | Retirer le pin `antlr4 4.9.3` (essai de build) | Semble sans objet |
| P2 | minio-py → boto3 (déjà prévu dans `livraison.md:847`) | SDK RALENTI |
| P2 | Ne pas exposer Nebula Studio (7001) ni l'UI Dagster (3002) aux clients | Pas d'authentification native |

---

## 3. Dépendances directes

| Composant | Rôle | Version → dernière | Maintenance | Licence | Verdict |
|---|---|---|---|---|---|
| **pymupdf** | PDF : texte, TOC, crops | 1.28.0 → 2.1 (2026-11-02) | ACTIF | **AGPL-3.0 ou commerciale** | ❌ |
| dagster, dagster-webserver | Orchestration | 1.13.16 → 1.13.28 | ACTIF | Apache-2.0 | ✅ NOTICE |
| dagster-postgres, dagster-docker | Stockage, lancement Docker | 0.29.16 → 0.29.28 | ACTIF | Apache-2.0 | ✅ (tire psycopg2 LGPL) |
| beautifulsoup4 | Parsing HTML | 4.15.0 | ACTIF | MIT | ✅ |
| lxml | Parsing | 6.1.1 → 6.1.3 | ACTIF | BSD-3-Clause | ✅ |
| trafilatura | Extraction web | 2.2.0 → 2.3.1 | ACTIF | Apache-2.0 | ✅ |
| readability-lxml | Extraction d'article | 0.8.4.1 → 0.9 | ACTIF | Apache-2.0 | ⚠️ tire chardet ⚖️ |
| PyYAML | Lecture de `sources.yaml` | 6.0.3 (2025-09) | RALENTI (stable) | MIT | ✅ |
| requests | HTTP | 2.34.2 | ACTIF | Apache-2.0 | ✅ |
| pydantic, pydantic-settings | Modèles, réglages | 2.13.4, 2.14.2 | ACTIF | MIT | ✅ |
| minio (SDK) | Client S3 | 7.2.20 (2025-11) | RALENTI | Apache-2.0 | ✅ |
| **docling** | Extraction de documents | 2.117.0 → 2.146.0 | ACTIF | MIT | ✅ mais 10 avis |
| docling-core | Modèle de document | 2.89.0 → 2.105.0 | ACTIF | MIT | ✅ |
| fastapi, uvicorn, python-multipart | API du service | 0.141.1, 0.52.1, 0.0.32 | ACTIF | MIT, BSD-3, Apache-2.0 | ✅ |
| **nebula3-python** | Client graphe | 3.8.3 (2024-10-22) | **ABANDONNÉ** | Apache-2.0 | ⚠️ |
| chromadb (client) | Base vectorielle | 0.6.3 (2025-01) → 1.5.9 | Version figée ancienne | Apache-2.0 | ⚠️ 3 avis sans correctif |
| sentence-transformers | Embeddings | 5.6.1 → 6.2.0 | ACTIF | Apache-2.0 | ✅ |
| transformers | Dépendance | 5.14.1 → 5.22.1 | ACTIF | Apache-2.0 | ✅ |
| torch, torchvision, torchaudio | Calcul | 2.5.1 (cu121) → 2.15.0 | Amont ACTIF, index cu121 figé | BSD-3 + NVIDIA | ⚠️ voir 3 bis |
| antlr4-python3-runtime | Pin « grammaires » | 4.9.3 → 4.13.2 | Amont ACTIF | BSD-3-Clause | ✅ |

**Dev, non livré :** ruff, mypy, pytest, pytest-cov, pre-commit : MIT. pip-audit, types-* : Apache-2.0. detect-secrets : Apache-2.0 (dernière release 2024-05).

### 3 bis. Transitifs à connaître

| Paquet | Licence | Conséquence |
|---|---|---|
| nvidia-* (cublas, cudnn, cufft, curand, cusolver, cusparse, nvrtc, runtime, cupti, nvjitlink, nvtx, nccl) | NVIDIA propriétaire | Redistribution permise sous 5 conditions (fonction additionnelle propre, accès exclusif par l'application, fichiers non modifiés, termes cohérents, GPU NVIDIA). Rien d'explicite sur Docker ⚖️. **Solution : torch CPU.** |
| psycopg2-binary | LGPL v3+ | ⚠️ OK non modifié et remplaçable. À citer dans le NOTICE. |
| chardet 7.4.3 | 0BSD (relicencié depuis LGPL) | ⚖️ Relicenciement par réécriture, contesté par l'auteur. Plan B : `chardet<6` (LGPL-2.1). |
| opencv-python-headless | Apache-2.0 + FFmpeg **LGPL-2.1** | ⚠️ OK non modifié. NOTICE. Brevets codecs ⚖️. |
| shapely | BSD-3 + GEOS **LGPL-2.1** | ⚠️ Idem. |
| tld | MPL-1.1 ou GPL-2.0 ou LGPL-2.1+ | ✅ Choisir MPL-1.1. |
| certifi, tqdm, orjson | MPL-2.0 | ✅ non modifiés |
| chroma-hnswlib | Apache-2.0 | ABANDONNÉ (2024-07), disparaît avec chromadb 1.x |
| pypdfium2 | BSD-3 ou Apache-2.0 | ✅ Déjà présent : solution pour PyMuPDF |

L'image docling ne verrouille que ses dépendances directes. Ce qu'elle installe dépend de la date de build.

---

## 4. Modèles ML

| Modèle | Rôle | Licence des poids | Dernière MAJ | Verdict |
|---|---|---|---|---|
| `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | Embeddings 384 dim | Apache-2.0 | 2026-01-28 | ✅ (données d'entraînement non listées) |
| `docling-project/docling-layout-heron` | Mise en page PDF | Apache-2.0 | 2026-02-09 | ✅ (corpus partiellement propriétaire, non détaillé) |
| RapidOCR (PP-OCRv6 / v4, ONNX) | OCR si pas de couche texte | Apache-2.0 | 2026-10-08 | ✅ Téléchargé au runtime depuis modelscope.cn |
| `docling-project/docling-models` (TableFormer) | Tables | CDLA-permissive-2.0 et Apache-2.0 | 2025-12-03 | ✅ Probablement non chargé |

Aucun LLM ni reranker dans ce projet.

---

## 5. Images Docker et infra

| Composant | Version | Dernière | Maintenance | Licence | Risque |
|---|---|---|---|---|---|
| chromadb/chroma (serveur) | 0.6.3 | 1.5.9 | Version figée ancienne | Apache-2.0 | Passer en 1.x change l'API **et** les données |
| nebula-metad, storaged, graphd | **v3.6.0** | v3.8.0 (2024-05-17) | **ABANDONNÉ** | Apache-2.0 | Pas de correctif. Édition Enterprise à clé distincte. |
| nebula-graph-studio | v3.8.0 | v3.10.0 (2024-05) | ABANDONNÉ | Apache-2.0 | Ne pas livrer (port 7001) |
| seaweedfs | **3.80** | 4.52 (2026-11-02) | ACTIF | Apache-2.0 | Dizaines d'avis. Seuls les ports internes sont exposés. |
| postgres:15-alpine | 15 | 15.x | ACTIF | PostgreSQL License | Fin de support PG 15 : 2027-11-11 |
| python:3.12-slim (×2) | 3.12 | 2026-11-02 | ACTIF | PSF + paquets Debian (dont GPL) | ⚠️ Livrer l'image = NOTICE et sources GPL |
| MinIO serveur | retiré du compose | archivé 2026-04-24 | — | AGPL-3.0 | Retrait justifié |

---

## 6. Alternatives

### PyMuPDF (bloquant)

Usage : `fitz.open`, TOC, intersection de spans, `get_pixmap(clip=…)` (`extraction.py`, `images.py`).

| Alternative | Licence | Dernière release | Effort | Limites |
|---|---|---|---|---|
| **pypdfium2** | BSD-3 ou Apache-2.0 | 5.14.0 (2026-10-04) | S-M | Déjà installé. Plus lent et moins riche que MuPDF sur certains PDF. |
| pypdf | BSD-3-Clause | 6.21.4 (2026-10-28) | M | Texte et TOC, pas de raster |
| pdfplumber | MIT | 0.11.10 (2026-06-15) | M | Texte, bbox, crops via pypdfium2 |
| pdfminer.six | MIT | 20260107 | M | Texte et bbox seulement |
| docling-parse | MIT | 7.24.2 (2026-10-29) | M | Déjà là, pas de raster |
| Licence Artifex | Commerciale | n/a | S | Prix non vérifié |

### NebulaGraph 3.x et nebula3-python

Apache-2.0 : utilisable en code fermé. Palier sans migration : v3.6.0 → v3.8.0, figer, isoler le réseau, retirer Studio.

| Alternative | Licence | Dernière release | Effort | Limites |
|---|---|---|---|---|
| Apache AGE (extension Postgres) | Apache-2.0 | v1.8.0-rc0 (2026-07) | L | openCypher : requêtes à réécrire (aussi côté Chat). Releases en RC. |
| ArcadeDB | Apache-2.0 | 26.10.2 (2026-10-15) | L | Base jeune |
| JanusGraph | Apache-2.0 | v1.2.0 (2026-10-25) | L | Backend de stockage requis, lourd |
| Apache HugeGraph | Apache-2.0 | 1.7.0 (2025-11) | L | RALENTI |
| ❌ Neo4j Community | GPL-3.0 | n/a | L | GPL sur le serveur livré |
| ❌ Memgraph | BSL 1.1 | v3.14.0 | L | Interdit d'embarquer ou de distribuer à des tiers, et le DBaaS |
| ❌ FalkorDB | SSPLv1 | v6.0.3 | L | SSPL non OSI : bloque le SaaS |
| ❌ Kuzu | MIT | 0.11.3 (2025-10) | n/a | **Archivé** |

### chromadb 0.6.3

| Alternative | Licence | Dernière release | Effort | Limites |
|---|---|---|---|---|
| chromadb 1.5.9 | Apache-2.0 | 2026-05-05 | M | Client, serveur et données. À coordonner avec Chat (déjà en 1.5.9). |
| Qdrant 1.20.0 | Apache-2.0 | 2026-10-22 | M | Serveur dédié |
| pgvector 0.8.7 | PostgreSQL License | ACTIF | M | Postgres déjà dans la pile |
| LanceDB 0.41.0 | Apache-2.0 | 2026-10-29 | M | Embarqué |
| Milvus 3.0.5 | Apache-2.0 | 2026-10-30 | L | Lourd |
| Weaviate 1.40.3 | BSD-3 (dossier `wl/` Enterprise exclu) | 2026-10-28 | M | OK hors fonctions Enterprise |

### Autres

| Sujet | Alternative | Licence | Effort | Note |
|---|---|---|---|---|
| minio-py | **boto3** 1.43.123 (2026-10-30) | Apache-2.0 | S | Fonctionne avec SeaweedFS |
| Stockage objet | SeaweedFS (actuel, passer en 4.x), RustFS 1.0.4 | Apache-2.0 | S / M | RustFS est jeune |
| Stockage objet | Garage v2.5.0 | AGPL-3.0 | M | Serveur séparé non modifié : OK pour votre code, mais livrer l'image impose les obligations AGPL ⚖️ |
| torch cu121 | **torch CPU 2.15.0** | BSD-3 | S | Retire NVIDIA. Compatibilité transformers/docling non testée. |
| Embeddings (ré-ingestion obligatoire) | multilingual-e5-small, bge-m3 (MIT) ; Qwen3-Embedding-0.6B, gte-multilingual-base (Apache-2.0) | MIT / Apache-2.0 | M | Dimension 384 non vérifiée |
| Embeddings à éviter | jina-embeddings-v3 (CC-BY-NC-4.0) ; embeddinggemma-300m (licence « gemma », gated) | | | ❌ |

---

## 7. À valider et non vérifié

**⚖️ Juriste :** PyMuPDF en SaaS · redistribution NVIDIA dans une image Docker · relicenciement chardet · brevets codecs FFmpeg.

**Non vérifié :**
- Aucune image Docker construite ni scannée (tags seulement).
- Aucune alternative exécutée : licence, date et maintenance seulement.
- Statut de NebulaGraph 5.x.
- Licence de la police `FZYTK.TTF` (RapidOCR).
- Données d'entraînement du MiniLM et de heron.
- Prix Artifex et SeaweedFS Enterprise.
- Licences des paquets Debian (libgl1, libglib2.0).
