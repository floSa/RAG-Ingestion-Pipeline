"""Recopie l'index vectoriel d'un dossier ChromaDB 0.6.3 dans la base en service.

Passages, metadonnees et vecteurs sont recopies tels quels, sans recalcul. Le
dossier d'origine n'est jamais ouvert : ChromaDB modifie les fichiers qu'il
ouvre, donc la commande travaille sur une copie temporaire. Elle ne supprime
rien, et refuse une base qui contient deja autre chose.

    docker compose run --rm --no-deps -T -e PYTHONPATH=/app -w /app \\
      docling-service python -m src.reprendre_ancienne_base

Interrompue, elle se relance : seuls les passages manquants sont ecrits.
Recopier ou reingerer : documentation/services/chromadb.md.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from array import array
from collections.abc import Iterator
from pathlib import Path
from typing import Any

LOT = 500

# Un passage : son texte, ses metadonnees, son vecteur.
Passage = tuple[Any, Any, "array[float]"]


def lire(collection: Any, ids: list[str]) -> dict[str, Passage]:
    """Lit les passages demandes ; ceux qui n'existent pas manquent au resultat.

    Les vecteurs sont ramenes en 32 bits, la precision a laquelle ChromaDB les
    range : le fichier et le serveur rendent le meme nombre avec des decimales
    differentes au-dela.
    """
    lu = collection.get(ids=ids, include=["documents", "metadatas", "embeddings"])
    return {
        identifiant: (texte, meta, array("f", vecteur))
        for identifiant, texte, meta, vecteur in zip(
            lu["ids"], lu["documents"], lu["metadatas"], lu["embeddings"], strict=True
        )
    }


def lots(collection: Any) -> Iterator[dict[str, Passage]]:
    """Rend tous les passages d'une collection, par lots."""
    ids = collection.get(include=[])["ids"]
    for debut in range(0, len(ids), LOT):
        yield lire(collection, ids[debut : debut + LOT])


def ecarts(ancienne: Any, nouvelle: Any) -> tuple[list[str], list[str]]:
    """Compare les deux bases, passage par passage.

    Returns:
        Les ids absents de la nouvelle base, puis ceux dont le texte, les
        metadonnees ou le vecteur different.
    """
    absents: list[str] = []
    differents: list[str] = []
    for lot in lots(ancienne):
        presents = lire(nouvelle, list(lot))
        absents += [i for i in lot if i not in presents]
        differents += [i for i in lot if i in presents and presents[i] != lot[i]]
    return absents, differents


def reprendre(ancienne: Any, nouvelle: Any) -> int:
    """Recopie ``ancienne`` dans ``nouvelle``, puis relit tout pour comparer.

    Args:
        ancienne: Collection ouverte sur la copie de l'ancien dossier.
        nouvelle: Collection de la base en service.

    Returns:
        Le code de sortie : 0 si les deux bases sont identiques, 1 sinon.
    """
    total = ancienne.count()
    if not total:
        print("L'ancienne base ne contient aucun passage : rien a recopier.")
        return 1

    # Un document deja reingere garde ses ids avec un contenu plus recent :
    # ecrire par-dessus remettrait l'ancien.
    absents, differents = ecarts(ancienne, nouvelle)
    etrangers = nouvelle.count() - (total - len(absents))
    if etrangers or differents:
        print(
            f"REFUS : la nouvelle base contient deja {etrangers} passages inconnus de l'ancienne "
            f"et {len(differents)} passages differents. Rien n'a ete ecrit. La recopie "
            "demande une base neuve."
        )
        return 1

    modele_ancien = (ancienne.metadata or {}).get("embedding_model")
    modele_nouveau = (nouvelle.metadata or {}).get("embedding_model")
    if modele_ancien and modele_nouveau and modele_ancien != modele_nouveau:
        print(
            f"REFUS : l'ancienne base vient du modele {modele_ancien}, la nouvelle de "
            f"{modele_nouveau}. Rien n'a ete ecrit."
        )
        return 1

    a_ecrire = set(absents)
    for lot in lots(ancienne):
        ids = [i for i in lot if i in a_ecrire]
        if ids:
            nouvelle.add(
                ids=ids,
                documents=[lot[i][0] for i in ids],
                metadatas=[lot[i][1] for i in ids],
                embeddings=[lot[i][2].tolist() for i in ids],
            )
    if modele_ancien and not modele_nouveau:
        nouvelle.modify(metadata={"embedding_model": modele_ancien})

    absents, differents = ecarts(ancienne, nouvelle)
    print(f"passages dans l'ancienne base  : {total}")
    print(f"passages dans la nouvelle base : {nouvelle.count()} ({len(a_ecrire)} ecrits)")
    print(f"passages absents               : {len(absents)}")
    print(f"texte, metadonnees ou vecteur differents : {len(differents)}")
    if absents or differents or nouvelle.count() != total:
        print("ECHEC : les deux bases different. L'ancien dossier est intact.")
        return 1
    print("Recopie exacte.")
    if not modele_ancien:
        print("ATTENTION : l'ancienne base ne dit pas quel modele a ecrit ses vecteurs.")
    return 0


def a_reingerer(collection: Any) -> int:
    """Compte les passages ecrits avant le contrat actuel : il leur manque des cles."""
    from src.pipeline.schemas import ChunkMetadata

    attendues = set(ChunkMetadata.model_fields)
    metadatas = collection.get(include=["metadatas"])["metadatas"] or []
    return sum(1 for meta in metadatas if attendues - set(meta or {}))


def main() -> None:
    """Copie l'ancien dossier, l'ouvre et le recopie dans la base en service."""
    import chromadb

    from src.docling_service.settings import get_settings
    from src.docling_service.vectors import COLLECTION_NAME

    settings = get_settings()
    dossier = Path(sys.argv[1] if len(sys.argv) > 1 else settings.chroma_ancien_dossier)
    if not (dossier / "chroma.sqlite3").is_file():
        print(f"Pas d'ancienne base ChromaDB dans {dossier} : rien a recopier.")
        sys.exit(1)

    with tempfile.TemporaryDirectory() as travail:
        copie = Path(travail) / "copie"
        shutil.copytree(dossier, copie)
        ancienne = chromadb.PersistentClient(path=str(copie)).get_collection(COLLECTION_NAME)
        client = chromadb.HttpClient(host=settings.chroma_host, port=settings.chroma_port)
        code = reprendre(ancienne, client.get_or_create_collection(name=COLLECTION_NAME))
        perimes = a_reingerer(ancienne)
        if perimes:
            print(
                f"A REINGERER : {perimes} passages ont ete ecrits avant le contrat actuel et "
                "n'ont pas toutes ses metadonnees. La recopie ne les met pas a jour."
            )
    sys.exit(code)


if __name__ == "__main__":
    main()
