"""Persistance d'un lot d'elements : graphe puis index vectoriel.

Point d'entree unique des ecritures, pour que les deux stores restent
coherents : si NebulaGraph refuse le lot, les vecteurs correspondants ne sont
pas indexes, et l'erreur remonte jusqu'au job.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from src.docling_service import vectors
from src.docling_service.elements import DocumentFacts, DocumentIdentity
from src.docling_service.nebula import get_writer
from src.pipeline.schemas import DocumentElement

logger = logging.getLogger(__name__)


class StoreError(RuntimeError):
    """Un store a refuse une operation : la panne vient du store, pas du document.

    `jobs.JobQueue` publie `retryable` et Dagster retente alors le document.
    """

    retryable = True


class EcritureInterrompueError(StoreError):
    """Un store a refuse un lot, alors que des lots precedents etaient ecrits."""


class PurgeIncompleteError(StoreError):
    """Au moins un store n'a pas pu etre purge d'un document.

    Elle doit etre bruyante : une purge partielle laisse la moitie d'un document
    derriere elle, et c'est exactement l'etat que la purge existe pour eviter.
    """


def forget_document(identity: DocumentIdentity) -> None:
    """Retire un document des deux stores, ou dit lequel a resiste.

    **Point d'appel unique de la purge**, comme `persist` l'est de l'ecriture, et
    pour la meme raison : les deux stores doivent rester coherents. Purger le
    graphe seul laisserait les vecteurs en orphelins, et l'agent servirait des
    passages dont aucun sommet ne repond — sans qu'aucune erreur ne le signale.

    Un seul mecanisme (registre 4.1 et 4.2), et ses principaux appelants :

    - **avant de reecrire un document** : les identifiants derivent du texte, donc
      un texte modifie produit de nouveaux identifiants et les anciens
      survivraient. Le capteur declenchant sur ``mtime``, c'est le cas nominal ;
    - **apres l'echec d'un lot PDF** : sans cette purge, l'ouvrage reste dans
      l'index, tronque, sur une partition en echec — et `verify_contract` ne peut pas
      le voir, les `element_id` ecrits etant valides ;
    - **apres le refus d'un lot par un store**, pour la meme raison (`persist`).

    Les deux purges sont tentees meme si la premiere echoue : s'arreter au premier
    echec laisserait precisement l'etat mixte a eviter.

    Args:
        identity: Identite du document a oublier.

    Raises:
        PurgeIncompleteError: Si au moins un store a refuse la purge. Le message
            nomme les stores et leur cause.
    """
    echecs: list[str] = []

    try:
        get_writer().delete_document(identity.key)
    except Exception as exc:
        # Exception large voulue : l'index vectoriel doit etre tente quand meme, sans
        # quoi une panne du graphd laisse la moitie du document en place. Le
        # graphd leve `NebulaError`, et son pool leve ses propres types de
        # transport avant d'y arriver. L'echec n'est pas avale : il est nomme
        # et il fait lever plus bas.
        echecs.append(f"NebulaGraph ({type(exc).__name__}: {exc})")

    try:
        retires = vectors.delete_document(identity)
    except Exception as exc:
        # Exception large voulue, meme motif : le bilan doit se former meme si ChromaDB
        # est a terre. `chromadb` leve selon la couche qui echoue — HTTP,
        # protocole, collection absente — sans base commune utile.
        echecs.append(f"ChromaDB ({type(exc).__name__}: {exc})")
    else:
        logger.info("Oubli de %s : %d chunks retires", identity.source_path, retires)

    if echecs:
        raise PurgeIncompleteError(
            f"purge incomplete de {identity.source_path} : {', '.join(echecs)}. "
            "Le document est a moitie dans les stores ; l'agent peut servir des "
            "passages dont aucun sommet ne repond, ou l'inverse"
        )


def validate_elements(elements: Sequence[dict[str, Any]]) -> None:
    """Verifie que les elements respectent le schema partage.

    Garde-fou contre la derive de contrat : ``DocumentElement`` est le format
    documente cote ``rag-agent-chat``, et le service construit des dicts. Sans
    cette validation, un champ renomme ou oublie ne se verrait qu'a l'usage,
    dans les reponses de l'agent.

    Args:
        elements: Elements produits par ``DocumentAccumulator``.

    Raises:
        pydantic.ValidationError: Si un element ne respecte pas le schema.
    """
    for element in elements:
        DocumentElement.model_validate(element)


def persist(
    elements: Sequence[dict[str, Any]],
    identity: DocumentIdentity,
    facts: DocumentFacts,
    document: Any = None,
) -> int:
    """Ecrit un lot d'elements dans NebulaGraph puis ChromaDB.

    Si l'un des deux refuse le lot, tout le document est retire : un PDF est
    ecrit lot par lot, et les lots precedents laisseraient un ouvrage tronque.

    Args:
        elements: Elements a persister.
        identity: Identite du document (chemin, ouvrage, nom).
        facts: Format, pagination, langue et empreinte du document.
        document: Document Docling converti, dont le decoupeur a besoin pour
            respecter la structure.

    Returns:
        Nombre de chunks ecrits dans ChromaDB.

    Raises:
        pydantic.ValidationError: Si un element ne respecte pas le schema.
        EcritureInterrompueError: Si l'ecriture du graphe, l'encodage ou
            l'ecriture vectorielle echoue. Dagster retente le document.
    """
    if not elements:
        return 0

    validate_elements(elements)
    try:
        get_writer().write_elements(elements, identity, facts)
        return vectors.write_elements(elements, identity, facts, document)
    except Exception as exc:
        # Exception large voulue : chaque store leve ses propres types, et tous
        # demandent la meme chose, retirer le document.
        try:
            forget_document(identity)
            suite = "le document partiel a ete retire des stores"
        except PurgeIncompleteError as purge:
            # Le store est encore coupe. La reprise commence par purger : c'est
            # elle qui retirera le reste.
            suite = f"ET LE DOCUMENT PARTIEL N'A PAS PU ETRE RETIRE ({purge})"
        raise EcritureInterrompueError(
            f"ecriture interrompue ({type(exc).__name__}: {exc}) ; {suite}"
        ) from exc
