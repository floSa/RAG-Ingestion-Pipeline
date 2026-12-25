"""Crop des elements visuels d'un PDF et export vers le stockage objet.

Le document PDF est passe en argument au lieu d'etre rouvert pour chaque
image : un livre de 400 pages en compte des centaines.

Ce module est le seul de `src/` qui construit un client S3
(:func:`build_client`) et qui importe la bibliotheque cliente.
`pipeline/media.py` passe par lui, ce qui laisse une seule decision de
reglages et de ``secure=``.

La bibliotheque cliente est ``boto3``. Elle parle a n'importe quelle passerelle
S3 : seul ``S3_ENDPOINT`` designe le serveur en face (SeaweedFS aujourd'hui).
"""

from __future__ import annotations

import hashlib
import io
import logging
import re
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from src.docling_service.settings import get_settings
from src.reglages_s3 import MESSAGE_ENDPOINT_MANQUANT

logger = logging.getLogger(__name__)

# Adresses en style chemin : le nom du bucket ne doit pas passer dans l'hote, que
# le reseau Docker ne saurait pas resoudre. Les sommes de controle ajoutees par
# defaut par boto3 changent le format du corps envoye, que toutes les passerelles
# ne lisent pas : on ne les garde que la ou le protocole les exige.
_CONFIG = Config(
    signature_version="s3v4",
    s3={"addressing_style": "path"},
    request_checksum_calculation="when_required",
    response_checksum_validation="when_required",
    connect_timeout=10,
    read_timeout=60,
    retries={"max_attempts": 5, "mode": "standard"},
)


@dataclass(frozen=True)
class ObjetS3:
    """Un objet liste : sa cle, telle qu'elle a ete passee a ``put_object``."""

    object_name: str


class ClientS3:
    """Les cinq operations S3 dont le depot a besoin, au-dessus de ``boto3``.

    `pipeline/media.py` et les instruments l'emploient sans importer le SDK.
    """

    def __init__(self, client: Any) -> None:
        self._client = client

    def bucket_exists(self, bucket: str) -> bool:
        """Dit si le bucket existe. Tout refus autre qu'un 404 leve."""
        try:
            self._client.head_bucket(Bucket=bucket)
        except ClientError as exc:
            if exc.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
                return False
            raise
        return True

    def make_bucket(self, bucket: str) -> None:
        """Cree le bucket."""
        self._client.create_bucket(Bucket=bucket)

    def put_object(
        self, bucket: str, cle: str, flux: BinaryIO, length: int, content_type: str
    ) -> None:
        """Envoie un objet de ``length`` octets."""
        self._client.put_object(
            Bucket=bucket, Key=cle, Body=flux, ContentLength=length, ContentType=content_type
        )

    def list_objects(self, bucket: str, prefix: str = "") -> Iterator[ObjetS3]:
        """Rend tous les objets sous le prefixe, sous-dossiers compris."""
        pages = self._client.get_paginator("list_objects_v2")
        for page in pages.paginate(Bucket=bucket, Prefix=prefix):
            for objet in page.get("Contents", []):
                yield ObjetS3(object_name=objet["Key"])

    def remove_object(self, bucket: str, cle: str) -> None:
        """Supprime un objet."""
        self._client.delete_object(Bucket=bucket, Key=cle)


_client: ClientS3 | None = None
_client_lock = threading.Lock()


def build_client(
    endpoint: str, access_key: str, secret_key: str, *, secure: bool = False
) -> ClientS3:
    """Construit un client S3. C'est le seul site de construction du depot.

    L'adresse vide est refusee ici en plus des reglages : la fonction est
    publique, et un appelant qui lui passerait une adresse lue ailleurs
    contournerait la validation de `ReglagesDuStockageObjet`. Un client sans
    adresse ne leve pas a la construction, mais a l'appel, sur une erreur de
    resolution de nom qui ne dit pas ce qui manque.

    Args:
        endpoint: ``hote:port`` de la passerelle S3, sans schema.
        access_key: Cle d'acces.
        secret_key: Cle secrete.
        secure: TLS. Faux : la passerelle est jointe sur le reseau Docker
            interne, ou elle n'est pas exposee, et aucun certificat n'y est
            emis. Un deploiement qui la sortirait de ce reseau doit passer
            vrai, et c'est le seul site ou la question se pose.

    Returns:
        Un client S3 pret a l'emploi.

    Raises:
        ValueError: Si l'adresse est vide.
    """
    if not endpoint.strip():
        raise ValueError(MESSAGE_ENDPOINT_MANQUANT)
    return ClientS3(
        boto3.client(
            "s3",
            endpoint_url=f"{'https' if secure else 'http'}://{endpoint}",
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name="us-east-1",  # exigee par la signature, sans effet hors d'AWS
            config=_CONFIG,
        )
    )


def get_client() -> ClientS3:
    """Retourne le client S3 partage du service d'extraction, cree au premier appel."""
    global _client
    with _client_lock:
        if _client is None:
            settings = get_settings()
            _client = build_client(
                settings.s3_endpoint,
                settings.s3_access_key,
                settings.s3_secret_key,
            )
        return _client


def ensure_bucket(max_attempts: int = 15, wait_seconds: float = 5.0) -> bool:
    """S'assure que le bucket existe, avec retry au demarrage.

    Returns:
        True si le bucket est pret.
    """
    settings = get_settings()
    for attempt in range(1, max_attempts + 1):
        try:
            client = get_client()
            if not client.bucket_exists(settings.s3_bucket):
                client.make_bucket(settings.s3_bucket)
                logger.info("Bucket '%s' cree sur %s.", settings.s3_bucket, settings.s3_endpoint)
            else:
                logger.info("Bucket '%s' pret sur %s.", settings.s3_bucket, settings.s3_endpoint)
            return True
        except Exception as exc:
            logger.warning(
                "Stockage objet %s indisponible (%s), tentative %d/%d",
                settings.s3_endpoint,
                exc,
                attempt,
                max_attempts,
            )
            if attempt < max_attempts:
                time.sleep(wait_seconds)
    logger.error(
        "Stockage objet %s injoignable apres %d tentatives.", settings.s3_endpoint, max_attempts
    )
    return False


def object_url(object_name: str) -> str:
    """Adresse d'un objet du bucket : interne et authentifiee, pas publique.

    Ce n'est pas une URL qu'un navigateur peut ouvrir (registre 4.25). Mesure
    le 1er septembre 2026 :

    - les 13 URL portees par le graphe designent des objets qui existent
      (`stat_object` avec un client S3 authentifie : 0 URL morte sur 13) ;
    - un `GET` anonyme rend 403 AccessDenied, y compris depuis un conteneur
      de `rag_network` : le bucket n'est pas public ;
    - l'hote est un nom de service Docker, qui ne resout pas hors du reseau.

    `rag-agent-chat` sert de proxy : il est sur `rag_network`, porte
    `RESTRICT_MEDIA_TO_GRAPH=true` (il ne sert que ce que le graphe
    reference), lit l'objet avec ses propres identifiants S3 en lecture seule
    et le re-sert a son client. Il ne doit jamais passer cette adresse telle
    quelle a un navigateur.

    Deux alternatives sont ecartees :

    - rendre le bucket public en lecture ne servirait que dans le reseau, et
      rendrait chaque image lisible par tout ce qui y tourne, sans gain pour
      l'agent qui a deja ses identifiants ;
    - stocker une URL presignee la ferait expirer : un graphe est durable, une
      signature ne l'est pas, et les images cesseraient de s'afficher sans
      erreur.

    L'hote reste un reglage (`S3_ENDPOINT`) : un deploiement qui expose la
    passerelle sous un autre nom stocke une adresse atteignable, sans changer
    de code. Cette fonction est le seul site de cette forme ; `pipeline/media.py`
    l'appelle.

    Args:
        object_name: Cle de l'objet dans le bucket.

    Returns:
        L'adresse interne de l'objet, en style chemin
        (``http://hote:port/bucket/cle``). La forme est celle que
        :func:`object_key` sait inverser exactement.
    """
    settings = get_settings()
    return f"http://{settings.s3_endpoint}/{settings.s3_bucket}/{object_name}"


def object_key(url: str) -> str:
    """La cle nue d'un objet, retrouvee depuis l'adresse que le contrat publie.

    Le contrat publie la cle a cote de l'adresse (`media_url` + `object_key`)
    parce que l'adresse contient l'hote et perime avec lui : le changement de
    stockage du 25 septembre 2026 a change l'hote de 212 objets. La cle, elle,
    ne change pas d'un stockage a l'autre : c'est l'identite de l'objet. La
    publier evite a chaque consommateur de defaire l'adresse a sa facon.

    C'est l'inverse exact de :func:`object_url`, qui concatene sans encoder.
    Retrouver la cle, c'est retirer le schema, l'hote et le premier segment (le
    bucket), sans rien decoder ni analyser. La cle d'une image de PDF porte le
    nom du fichier tel quel : ``urlsplit`` couperait « C# avance » au ``#``, et
    un ``unquote`` changerait un ``%``. `stat_object` rendrait alors 404.

    Args:
        url: Adresse produite par :func:`object_url`, ou chaine vide.

    Returns:
        La cle, exactement telle qu'elle a ete passee a ``put_object``. Chaine
        vide si l'adresse est vide ou ne porte pas de cle sous un bucket : une
        absence se lit comme une absence, et non comme une cle fausse.
    """
    if not url:
        return ""
    _hote, _, chemin = url.partition("://")[2].partition("/")
    return chemin.partition("/")[2]


_CONTENT_TYPES: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".avif": "image/avif",
    ".bmp": "image/bmp",
}


# Images que le stockage objet a refusees depuis le demarrage du service.
_envois_en_echec = 0


def envois_en_echec() -> int:
    """Nombre d'images refusees depuis le demarrage du service.

    Une image absente du stockage n'arrete pas l'ingestion : le texte reste
    utile. `extraction.extract` compare ce compte avant et apres un document,
    et publie la difference. Le worker est unique, donc rien ne s'y melange.
    """
    return _envois_en_echec


def _compter_un_echec(object_name: str, exc: Exception) -> None:
    global _envois_en_echec
    _envois_en_echec += 1
    logger.warning("Upload vers le stockage objet echoue (%s) : %s", object_name, exc)


def sanitize_key(value: str) -> str:
    """Rend un chemin utilisable comme prefixe d'objet dans le bucket."""
    return re.sub(r"[^A-Za-z0-9/_.-]+", "_", value).strip("/_")


def upload_file(source: Path, doc_key: str, index: int) -> str | None:
    """Envoie un fichier image du disque vers le stockage objet.

    Sert aux images des documents Markdown, qui vivent a cote de la note au
    lieu d'etre embarquees. Les images des PDF passent par ``crop_and_upload``,
    celles des captures HTML par le nettoyage en amont.

    Args:
        source: Chemin du fichier image sur le disque.
        doc_key: Cle du document (``identity.key``), et non son seul nom : deux
            notes homonymes de dossiers differents ecraseraient leurs images.
        index: Rang de l'image dans le document.

    Returns:
        L'URL de l'image, ou None si la lecture ou l'envoi echoue.
    """
    try:
        payload = source.read_bytes()
    except OSError as exc:
        logger.warning("Image illisible (%s) : %s", source, exc)
        return None

    extension = source.suffix.lower()
    prefixe = sanitize_key(doc_key)
    if prefixe != doc_key:
        # « Été » et « Ère » donnent le meme prefixe une fois nettoyes : une
        # empreinte courte les separe.
        prefixe += f"_{hashlib.sha256(doc_key.encode()).hexdigest()[:8]}"
    object_name = f"images/md/{prefixe}/{index:04d}_{sanitize_key(source.name)}"
    try:
        get_client().put_object(
            get_settings().s3_bucket,
            object_name,
            io.BytesIO(payload),
            length=len(payload),
            content_type=_CONTENT_TYPES.get(extension, "application/octet-stream"),
        )
    except Exception as exc:
        _compter_un_echec(object_name, exc)
        return None

    return object_url(object_name)


def crop_and_upload(
    doc: Any,
    pdf_stem: str,
    page_no: int,
    bbox: dict[str, float],
    image_id: str,
    element_type: str,
) -> str | None:
    """Extrait la zone d'une page PDF en PNG et l'envoie sur le stockage objet.

    Args:
        doc: Document PyMuPDF deja ouvert.
        pdf_stem: Nom du PDF sans extension, utilise comme prefixe d'objet.
        page_no: Numero de page (1-indexe).
        bbox: Zone au format Docling (``l``, ``t``, ``r``, ``b``).
        image_id: Identifiant de l'element, utilise dans le nom de l'objet.
        element_type: Label de l'element (``picture``, ``table``...).

    Returns:
        L'URL de l'image, ou None si la zone est vide ou l'upload echoue.
    """
    import fitz  # import local : PyMuPDF n'est present que dans l'image d'extraction

    if not bbox or not all(key in bbox for key in ("l", "t", "r", "b")):
        return None

    try:
        page = doc[page_no - 1]

        # Docling raisonne en origine BOTTOMLEFT (t > b), PyMuPDF en TOPLEFT.
        top, bottom = bbox["t"], bbox["b"]
        if top > bottom:
            page_height = page.rect.height
            top, bottom = page_height - top, page_height - bottom

        rect = fitz.Rect(bbox["l"], min(top, bottom), bbox["r"], max(top, bottom)) & page.rect
        if rect.is_empty or rect.width < 1 or rect.height < 1:
            return None

        zoom = get_settings().image_crop_zoom
        pixmap = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=rect)
        payload: bytes = pixmap.tobytes("png")
    except Exception as exc:
        logger.warning("Crop impossible (%s p.%d) : %s", image_id, page_no, exc)
        return None

    object_name = f"images/{pdf_stem}/{image_id}_{element_type}.png"
    try:
        get_client().put_object(
            get_settings().s3_bucket,
            object_name,
            io.BytesIO(payload),
            length=len(payload),
            content_type="image/png",
        )
    except Exception as exc:
        _compter_un_echec(object_name, exc)
        return None

    return object_url(object_name)
