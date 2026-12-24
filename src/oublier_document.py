"""Oublier un document : le retirer de l'index quand son fichier a disparu.

Supprimer un fichier de ``Datas/`` ne retire rien : l'agent continue de le citer.
Le retrait reste un geste manuel, car un dossier mal monte ou deplace ferait
sinon disparaitre tout l'index.

Sans argument, la commande liste les documents indexes dont le fichier a
disparu, et ne change rien :

    docker compose run --rm --no-deps -T -e PYTHONPATH=/app -w /app \\
      docling-service python -m src.oublier_document

Avec un ou plusieurs chemins de cette liste, elle les retire du graphe et de
l'index vectoriel :

    ... python -m src.oublier_document "mds/B/Introduction.md"

Si le fichier revient un jour, meme avec sa date d'origine, il est reingere : la
commande laisse une marque dans ``Datas/.oublies/`` que le capteur consomme.

Les images du document restent dans le stockage objet. L'agent ne sert que
celles que le graphe reference, donc elles ne sont plus visibles.
"""

from __future__ import annotations

import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any


def fichiers_disparus(indexes: Iterable[str], racine: Path) -> list[str]:
    """Rend les documents indexes dont le fichier n'existe plus.

    Args:
        indexes: ``source_path`` des documents indexes.
        racine: Racine des donnees (``Datas/``).

    Returns:
        Les chemins concernes, tries.
    """
    return sorted(chemin for chemin in indexes if not (racine / chemin).is_file())


def documents_indexes(session: Any, collection: Any) -> set[str]:
    """Rend les documents presents dans au moins un des deux stores.

    L'union, et non le graphe seul : une purge interrompue peut n'avoir vide que
    l'un des deux, et c'est alors ce reste qu'il faut pouvoir retirer.

    Args:
        session: Session NebulaGraph placee sur le space.
        collection: Collection ChromaDB.

    Raises:
        RuntimeError: Si le graphe refuse la lecture.
    """
    resultat = session.execute("MATCH (d:Document) RETURN d.Document.source_path AS chemin;")
    if not resultat.is_succeeded():
        raise RuntimeError(f"lecture des documents refusee : {resultat.error_msg()}")
    valeurs = [resultat.row_values(ligne)[0] for ligne in range(resultat.row_size())]
    du_graphe = {valeur.as_string() for valeur in valeurs if not valeur.is_null()}
    metadatas = collection.get(include=["metadatas"])["metadatas"] or []
    des_vecteurs = {str(meta.get("source_path") or "") for meta in metadatas}
    return (du_graphe | des_vecteurs) - {""}


def executer(demandes: Sequence[str], indexes: set[str], racine: Path) -> int:
    """Liste les documents disparus, ou oublie ceux qui sont demandes.

    Args:
        demandes: Chemins a oublier. Vide, la commande ne fait que lister.
        indexes: Documents presents dans les stores.
        racine: Racine des donnees (``Datas/``).

    Returns:
        Le code de sortie : 1 si un chemin demande n'est pas indexe, 0 sinon.
    """
    from src.docling_service.elements import document_identity, forgotten_marker
    from src.docling_service.storage import forget_document

    if not demandes:
        disparus = fichiers_disparus(indexes, racine)
        print(f"{len(indexes)} documents indexes, {len(disparus)} dont le fichier a disparu")
        for chemin in disparus:
            print(f"  {chemin}")
        if disparus and len(disparus) == len(indexes):
            print(f"ATTENTION : tous ont disparu. {racine} est-il le bon dossier ?")
        return 0

    inconnus = [chemin for chemin in demandes if chemin not in indexes]
    if inconnus:
        # Rien n'est retire si un chemin est faux : une faute de frappe se
        # corrige avant, pas apres.
        print(f"Pas dans l'index, rien n'a ete retire : {', '.join(inconnus)}")
        return 1

    for chemin in demandes:
        present = (racine / chemin).is_file()
        if not present:
            # Posee avant le retrait : si le retrait echoue, elle ne coute au
            # plus qu'une reingestion du fichier a son retour.
            marque = forgotten_marker(racine, chemin)
            marque.parent.mkdir(parents=True, exist_ok=True)
            marque.touch()
        forget_document(document_identity(chemin))
        print(f"oublie : {chemin}")
        if present:
            print("  son fichier est encore la : il reviendra a sa prochaine modification")
    print(
        "Si un document a seulement change de nom, son nouveau fichier avait ete ecarte "
        "comme doublon : modifier sa date (touch) le fait ingerer."
    )
    return 0


def main() -> None:
    """Ouvre les stores et execute la commande."""
    from src.docling_service.nebula import get_writer
    from src.docling_service.vectors import get_collection
    from src.pipeline.settings import get_settings

    writer = get_writer()
    try:
        with writer.session() as session:
            indexes = documents_indexes(session, get_collection())
        sys.exit(executer(sys.argv[1:], indexes, Path(get_settings().source_dir)))
    finally:
        writer.close()


if __name__ == "__main__":
    main()
