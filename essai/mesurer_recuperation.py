"""Rang du bon passage, dans la recherche vectorielle seule, pour trente questions.

Lance par `essai/essai.sh mesurer`, apres l'ingestion des documents d'essai. Ne
juge ni la recherche par mots, ni le reclassement : ils vivent dans l'agent.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml

from src.docling_service.embedding import get_embedding_model
from src.docling_service.vectors import get_collection

QUESTIONS = Path(__file__).with_name("questions_recuperation.yaml")
ABSENT = 10_000


def repond(question: dict[str, Any], meta: dict[str, Any]) -> bool:
    """Dit si ce passage est celui qui repond a la question."""
    return (
        str(meta["source_path"]).rsplit(".", 1)[0].endswith(question["source"])
        and meta["page_no"] == question["page"]
        and meta["section_title"] in question["sections"]
    )


def main() -> None:
    """Affiche le rang par question, puis le compte par genre de question."""
    questions = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))["questions"]
    collection = get_collection()
    vecteurs = get_embedding_model().encode([q["question"] for q in questions]).tolist()
    trouves = collection.query(
        query_embeddings=vecteurs, n_results=collection.count(), include=["metadatas"]
    )
    rangs: dict[str, list[int]] = defaultdict(list)
    for question, metas in zip(questions, trouves["metadatas"] or [], strict=True):
        rang = next((r for r, m in enumerate(metas, 1) if repond(question, dict(m))), ABSENT)
        rangs[question["genre"]].append(rang)
        rangs["total"].append(rang)
        print(f"{question['id']} {rang:4d}  {question['question']}")
    for genre, liste in rangs.items():
        premiers = sum(r == 1 for r in liste)
        trois = sum(r <= 3 for r in liste)
        mrr = sum(1 / r for r in liste) / len(liste)
        print(
            f"{genre:15s} sur {len(liste):2d} : premier {premiers:2d}, dans les 3 {trois:2d}, "
            f"MRR {mrr:.2f}"
        )


if __name__ == "__main__":
    main()
