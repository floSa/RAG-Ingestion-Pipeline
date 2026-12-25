"""Lit le texte des tableaux inseres comme image dans un PDF.

Un tel tableau sort de Docling sans une cellule : il a son image, mais aucune
recherche ne le trouve. Sa zone est lue ici par reconnaissance de caracteres
(OCR). Le texte est ecrit, invisible, sur une copie de la page, que le
convertisseur habituel range en lignes et en colonnes. Le tableau obtenu prend
la place du tableau vide, et le reste de la relecture est jete : aucun autre
element de la page ne change.

Un tableau faux est pire qu'un tableau absent. Le tableau relu est donc ecarte
en entier au premier doute (:func:`accorder`, :func:`douteux`), et ce qui est garde porte
:data:`MARQUE` dans le graphe et dans chaque passage.

PyMuPDF et l'OCR sont importes a l'usage ; Docling est lu par ses attributs.
"""

from __future__ import annotations

import logging
import os
import re
import tempfile
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

logger = logging.getLogger(__name__)

# onnxruntime, le moteur de l'OCR, envoie par defaut des mesures d'usage a
# Microsoft. La variable est lue a son chargement : elle est posee ici, avant.
os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")

MARQUE = "[Tableau lu dans une image par OCR]"

# Agrandissements des lectures : les deux premieres, puis celle qui departage.
ECHELLES = (2.0, 4.0)
ARBITRE = 3.0
# Dernier recours, compare a la seconde lecture seule : un chiffre isole d'une image
# fine n'est vu que tres agrandi.
LOUPE = 6.0
# Confiance minimale d'un texte retenu.
CONFIANCE_MIN = 0.8
# Part minimale de cases remplies : en dessous, la grille est mal lue, ou le
# tableau contient des symboles que l'OCR ne rend pas.
REMPLISSAGE_MIN = 0.75
# Recouvrement a partir duquel le tableau relu est celui de la premiere lecture.
RECOUVREMENT_MIN = 0.7

# Un I majuscule et un l minuscule ont le meme dessin dans beaucoup de polices.
# Aucun mot francais ou anglais ne commence par « l » puis une consonne, sauf ceux
# ecartes ici : « llesque » se lit « Ilesque », « lnput » se lit « Input ».
I_LU_L = re.compile(r"\bl(?!lama|bs\b|hs\b)(?=[bcdfghjklmnpqrstvwxz][^\W\d_])")

Boite = tuple[float, float, float, float]


@dataclass(frozen=True)
class Lu:
    """Un texte lu dans l'image, sa place et la confiance du lecteur."""

    boite: Boite
    texte: str
    confiance: float


def sans_texte(table: Any) -> bool:
    """Vrai pour un tableau dont Docling n'a lu aucune case."""
    return not any(cellule.text.strip() for cellule in table.data.table_cells)


def _au_meme_endroit(lu: Lu, lecture: Sequence[Lu]) -> list[Lu]:
    """Textes d'une autre lecture qui couvrent le milieu de ``lu``."""
    x = (lu.boite[0] + lu.boite[2]) / 2
    y = (lu.boite[1] + lu.boite[3]) / 2
    return [a for a in lecture if a.boite[0] <= x <= a.boite[2] and a.boite[1] <= y <= a.boite[3]]


def accorder(lectures: Sequence[Sequence[Lu]]) -> list[Lu] | None:
    """Garde chaque texte lu deux fois a l'identique.

    Une erreur d'OCR change presque toujours avec l'agrandissement : « 803 » lu
    « 808 » une fois ne l'est pas deux.

    Args:
        lectures: Deux lectures, ou trois si les deux premieres different.

    Returns:
        Les textes, ou None si l'un d'eux n'a pas ete confirme.
    """
    retenus: list[Lu] = []
    for rang, lecture in enumerate(lectures):
        for lu in lecture:
            vus = [_au_meme_endroit(lu, autre) for i, autre in enumerate(lectures) if i != rang]
            confirmes = [v[0] for v in vus if len(v) == 1 and v[0].texte == lu.texte]
            confiance = max([lu.confiance, *(c.confiance for c in confirmes)])
            sur = confirmes and confiance >= CONFIANCE_MIN and _imprimable(lu.texte)
            if sur and not _au_meme_endroit(lu, retenus):
                retenus.append(lu)
    # Chaque texte vu, par n'importe quelle lecture, doit avoir trouve sa version sure.
    complets = all(_au_meme_endroit(lu, retenus) for lecture in lectures for lu in lecture)
    return retenus if retenus and complets else None


def _imprimable(texte: str) -> bool:
    """Le calque ne sait ecrire que les caracteres d'Europe de l'Ouest."""
    try:
        texte.encode("cp1252")
    except UnicodeEncodeError:
        return False
    return True


def douteux(table: Any, lus: Sequence[Lu]) -> str:
    """Raison d'ecarter un tableau relu, vide s'il est sur.

    Args:
        table: Tableau relu par Docling.
        lus: Textes places dans l'image de ce tableau.
    """
    donnees = table.data
    if donnees.num_rows < 2 or donnees.num_cols < 2:
        return "moins de deux lignes ou de deux colonnes"
    grille = [[""] * donnees.num_cols for _ in range(donnees.num_rows)]
    for c in donnees.table_cells:
        for ligne in range(c.start_row_offset_idx, c.end_row_offset_idx):
            for colonne in range(c.start_col_offset_idx, c.end_col_offset_idx):
                grille[ligne][colonne] = c.text.strip()
    if not any(c.column_header for c in donnees.table_cells):
        return "aucun en-tete"
    if not all(ligne[0] for ligne in grille[1:]) or not all(grille[0][1:]):
        return "une ligne ou une colonne sans nom"
    if sum(bool(t) for li in grille for t in li) < REMPLISSAGE_MIN * len(grille) * len(grille[0]):
        return "trop de cases vides"
    places = Counter(mot for c in donnees.table_cells for mot in c.text.split())
    if places != Counter(mot for lu in lus for mot in lu.texte.split()):
        return "des mots lus ne sont pas dans le tableau, ou y sont deux fois"
    return ""


@lru_cache(maxsize=1)
def get_lecteur() -> Any:
    """Moteur d'OCR, construit au premier tableau en image.

    Ses modeles sont livres dans le paquet ``rapidocr`` : rien n'est telecharge.
    Le classifieur d'orientation est coupe : il retournait des nombres courts,
    « 79% » devenant « %6L » et « 9 » devenant « 6 » avec une confiance elevee.
    """
    from rapidocr import RapidOCR

    return RapidOCR(params={"Global.use_cls": False, "Global.log_level": "error"})


def lire_zone(page: Any, zone: Boite, echelle: float) -> list[Lu]:
    """Lit une zone de page avec l'OCR, coordonnees rendues dans la page."""
    import fitz

    image = page.get_pixmap(clip=zone, matrix=fitz.Matrix(echelle, echelle), alpha=False)
    sortie = get_lecteur()(image.tobytes("png"))
    if sortie.boxes is None:
        return []
    # `image.x` et `image.y` : l'origine de la zone, en pixels de la page.
    return [
        Lu(
            boite=(
                float(coins[:, 0].min() + image.x) / echelle,
                float(coins[:, 1].min() + image.y) / echelle,
                float(coins[:, 0].max() + image.x) / echelle,
                float(coins[:, 1].max() + image.y) / echelle,
            ),
            texte=I_LU_L.sub("I", texte.strip()),
            confiance=float(confiance),
        )
        for coins, texte, confiance in zip(sortie.boxes, sortie.txts, sortie.scores, strict=True)
        if texte.strip()
    ]


def lire_surement(page: Any, zone: Boite) -> list[Lu] | None:
    """Lit une zone deux fois, puis une ou deux de plus si les lectures different."""
    lectures = [lire_zone(page, zone, echelle) for echelle in ECHELLES]
    if not all(lectures):
        return None
    accord = accorder(lectures)
    if accord is None:
        accord = accorder([*lectures, lire_zone(page, zone, ARBITRE)])
    if accord is None:
        accord = accorder([lectures[-1], lire_zone(page, zone, LOUPE)])
    return accord


def _page_avec_calque(pages: Any, numero: int, lus: Sequence[Lu], chemin: str) -> None:
    """Copie une page et y ecrit les textes lus, invisibles, a leur place."""
    import fitz

    with fitz.open() as copie:
        copie.insert_pdf(pages, from_page=numero - 1, to_page=numero - 1)
        page = copie[0]
        for lu in lus:
            gauche, haut, droite, bas = lu.boite
            corps = 0.8 * (bas - haut)
            origine = fitz.Point(gauche, bas - 0.2 * (bas - haut))
            largeur = fitz.get_text_length(lu.texte, fontsize=corps)
            page.insert_text(
                origine,
                lu.texte,
                fontsize=corps,
                render_mode=3,
                morph=(origine, fitz.Matrix((droite - gauche) / largeur, 1)),
            )
        copie.save(chemin)


def _zone(table: Any, hauteur: float) -> Boite:
    """Boite d'un tableau, origine en haut de page comme PyMuPDF."""
    boite = table.prov[0].bbox
    return (boite.l, hauteur - boite.t, boite.r, hauteur - boite.b)


def _recouvrement(a: Boite, b: Boite) -> float:
    """Part commune de deux boites, de 0 a 1."""
    large = min(a[2], b[2]) - max(a[0], b[0])
    haut = min(a[3], b[3]) - max(a[1], b[1])
    if large <= 0 or haut <= 0:
        return 0.0
    commun = large * haut
    return commun / (sum((c[2] - c[0]) * (c[3] - c[1]) for c in (a, b)) - commun)


def completer(document: Any, pages: Any, convertisseur: Any, nom: str) -> set[str]:
    """Donne leur texte aux tableaux en image d'un lot de pages.

    Args:
        document: Document Docling du lot. Ses tableaux sans texte sont
            completes en place quand la relecture est sure.
        pages: Document PyMuPDF ouvert.
        convertisseur: Convertisseur Docling habituel, sans OCR.
        nom: Nom du document, pour le journal.

    Returns:
        Les references Docling des tableaux completes.
    """
    par_page: dict[int, list[Any]] = {}
    for table in document.tables:
        if table.prov and sans_texte(table):
            par_page.setdefault(int(table.prov[0].page_no), []).append(table)

    completes: set[str] = set()
    for numero, tables in par_page.items():
        try:
            completes |= _completer_page(numero, tables, pages, convertisseur, nom)
        except Exception:
            # Exception large voulue : la page est deja convertie. Un echec de
            # l'OCR laisse le tableau en image, il ne perd pas le document.
            logger.exception("[%s] page %d : relecture du tableau en echec", nom, numero)
    return completes


def _completer_page(
    numero: int, tables: Sequence[Any], pages: Any, convertisseur: Any, nom: str
) -> set[str]:
    """Relit les tableaux en image d'une page."""
    page = pages[numero - 1]
    hauteur = float(page.rect.height)
    lus = {}
    for table in tables:
        textes = lire_surement(page, _zone(table, hauteur))
        if textes is None:
            logger.info("[%s] page %d : tableau en image illisible, laisse tel quel", nom, numero)
        else:
            lus[table.self_ref] = textes
    if not lus:
        return set()

    with tempfile.TemporaryDirectory(prefix="tableau-image-") as dossier:
        chemin = f"{dossier}/page.pdf"
        _page_avec_calque(pages, numero, [lu for textes in lus.values() for lu in textes], chemin)
        relu = convertisseur.convert(chemin).document

    completes = set()
    for table in tables:
        if table.self_ref not in lus:
            continue
        zone = _zone(table, hauteur)
        candidat = next(
            (
                t
                for t in relu.tables
                if t.prov and _recouvrement(zone, _zone(t, hauteur)) >= RECOUVREMENT_MIN
            ),
            None,
        )
        raison = douteux(candidat, lus[table.self_ref]) if candidat else "tableau non retrouve"
        if raison or candidat is None:
            logger.info("[%s] page %d : tableau en image ecarte (%s)", nom, numero, raison)
            continue
        table.data = candidat.data
        completes.add(str(table.self_ref))
        logger.info("[%s] page %d : tableau en image lu par OCR", nom, numero)
    return completes
