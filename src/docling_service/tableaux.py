"""Rend ses noms de colonnes a la suite d'un tableau coupe par un saut de page.

Docling lit chaque page seule : la suite d'un tableau, sans en-tete repete,
devient un tableau a part dont la premiere ligne sert d'en-tete. La suite recoit
ici les lignes d'en-tete du tableau precedent, et sa premiere ligne redevient une
donnee. Les deux morceaux restent deux elements, chacun avec sa page et son
image : rien n'est fusionne, et la coupure entre deux lots de pages se traite
comme les autres.

Donner a un tableau l'en-tete d'un autre est pire que de laisser la suite sans
noms. Chaque condition de :func:`est_la_suite` est donc necessaire, et une
mesure absente vaut un refus.

Le module n'importe ni Docling ni PyMuPDF : les tables et les pages sont lues
par leurs attributs.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

# Le premier morceau finit dans le bas de sa page, la suite commence en haut.
BAS_DE_PAGE = 0.8
HAUT_DE_PAGE = 0.2
# Ecart admis entre deux colonnes alignees, en points.
ECART_DE_COLONNE = 6.0
# Au-dela, ce que Docling prend pour un en-tete est sans doute des donnees.
LIGNES_D_ENTETE_MAX = 3

# Une annee est un nombre, et aussi un nom de colonne courant.
ANNEE = re.compile(r"(19|20|21)\d\d")

# Aspect d'une ligne : police, taille, couleur du texte, couleur du fond.
Style = tuple[str, float, int, tuple[int, ...]]


@dataclass(frozen=True)
class Morceau:
    """Ce qu'il faut retenir d'un tableau pour reconnaitre sa suite.

    Attributes:
        page: Page du morceau.
        haut: Haut du tableau, en part de la hauteur de page (0 en haut).
        bas: Bas du tableau, dans la meme unite.
        colonnes: Bords gauche et droit de chaque colonne sur ses seules
            donnees, None si elle est vide.
        colonnes_entieres: Les memes, premieres lignes comprises : c'est ce qui
            se compare si le tableau est une suite.
        entete: Cellules des lignes d'en-tete, sur ``lignes_d_entete`` lignes.
        lignes_d_entete: Nombre de lignes d'en-tete.
        textes: Toutes les lignes du tableau, en-tete compris.
        styles: Aspect de chaque ligne, None s'il n'a pas pu etre mesure.
    """

    page: int
    haut: float
    bas: float
    colonnes: tuple[tuple[float, float] | None, ...]
    colonnes_entieres: tuple[tuple[float, float] | None, ...]
    entete: tuple[Any, ...]
    lignes_d_entete: int
    textes: tuple[tuple[str, ...], ...]
    styles: tuple[Style | None, ...]


def decrire(table: Any, page: Any) -> Morceau | None:
    """Mesure un tableau Docling sur sa page PyMuPDF.

    Args:
        table: Item ``table`` de Docling.
        page: Page PyMuPDF correspondante.

    Returns:
        Le morceau, ou None si le tableau n'a pas de texte, ou s'il ne touche ni
        le haut ni le bas de sa page : il n'est alors pas coupe.
    """
    prov = table.prov[0] if table.prov else None
    cellules = table.data.table_cells
    if prov is None or not cellules or not any(c.text.strip() for c in cellules):
        return None

    hauteur = float(page.rect.height)
    # Docling compte la hauteur depuis le bas de la page.
    haut, bas = 1 - prov.bbox.t / hauteur, 1 - prov.bbox.b / hauteur
    if haut > HAUT_DE_PAGE and bas < BAS_DE_PAGE:
        return None
    lignes = [[""] * table.data.num_cols for _ in range(table.data.num_rows)]
    for cellule in cellules:
        for r in range(cellule.start_row_offset_idx, cellule.end_row_offset_idx):
            for c in range(cellule.start_col_offset_idx, cellule.end_col_offset_idx):
                lignes[r][c] = " ".join(cellule.text.split())

    entetes = 0
    while entetes < len(lignes) and _est_un_entete(cellules, entetes):
        entetes += 1

    return Morceau(
        page=int(prov.page_no),
        haut=haut,
        bas=bas,
        colonnes=tuple(_bords(cellules, c, entetes) for c in range(table.data.num_cols)),
        colonnes_entieres=tuple(_bords(cellules, c, 0) for c in range(table.data.num_cols)),
        entete=tuple(c for c in cellules if c.start_row_offset_idx < entetes),
        lignes_d_entete=entetes,
        textes=tuple(tuple(ligne) for ligne in lignes),
        styles=tuple(_style(cellules, r, page) for r in range(len(lignes))),
    )


def _est_un_entete(cellules: Sequence[Any], ligne: int) -> bool:
    """Vrai si Docling donne toute la ligne pour un en-tete de colonnes."""
    portees = [c for c in cellules if c.start_row_offset_idx <= ligne < c.end_row_offset_idx]
    return bool(portees) and all(c.column_header for c in portees)


def _bords(cellules: Sequence[Any], colonne: int, entetes: int) -> tuple[float, float] | None:
    """Bords d'une colonne, lus sur ses donnees : l'en-tete peut etre centre."""
    boites = [
        c.bbox
        for c in cellules
        if c.bbox
        and c.text.strip()
        and c.start_row_offset_idx >= entetes
        and c.start_col_offset_idx == colonne
        and c.end_col_offset_idx == colonne + 1
    ]
    return (min(b.l for b in boites), max(b.r for b in boites)) if boites else None


def _style(cellules: Sequence[Any], ligne: int, page: Any) -> Style | None:
    """Aspect dominant d'une ligne, lu dans le PDF.

    Returns:
        L'aspect, ou None si la ligne ne porte aucun texte lisible.
    """
    boites = [c.bbox for c in cellules if c.bbox and c.start_row_offset_idx == ligne]
    if not boites:
        return None
    zone = (
        min(b.l for b in boites),
        min(b.t for b in boites),
        max(b.r for b in boites),
        max(b.b for b in boites),
    )
    polices: Counter[tuple[str, float, int]] = Counter()
    for bloc in page.get_text("dict", clip=zone)["blocks"]:
        for trait in bloc.get("lines", []):
            for span in trait["spans"]:
                milieu = (span["bbox"][1] + span["bbox"][3]) / 2
                if zone[1] <= milieu <= zone[3]:
                    cle = (str(span["font"]), round(float(span["size"]), 1), int(span["color"]))
                    polices[cle] += len(span["text"].strip())
    if not polices:
        return None
    fond = page.get_pixmap(clip=zone, dpi=72).color_topusage()[1]
    return (*polices.most_common(1)[0][0], tuple(fond))


def _nature(textes: Sequence[str]) -> str:
    """« nombre », « texte », ou rien si la colonne melange les deux."""
    remplis = [t for t in textes if t]
    nombres = sum(_est_un_nombre(t) for t in remplis)
    if not remplis or 0 < nombres < len(remplis):
        return ""
    return "nombre" if nombres else "texte"


def _est_un_nombre(texte: str) -> bool:
    """Vrai pour « 1 250,00 », « -3 % » ou « 12h15 » ; faux pour « T1 » et « 3 mois »."""
    signes = [c for c in texte if c.isalnum()]
    return bool(signes) and signes[0].isdigit() and 2 * sum(map(str.isdigit, signes)) >= len(signes)


def _colonnes_alignees(a: Morceau, b: Morceau) -> bool:
    """Les colonnes se superposent, a un decalage d'ensemble pres.

    Le decalage couvre les marges alternees d'un livre. Une colonne compte pour
    alignee par la gauche, par la droite ou par le milieu.
    """
    paires = [(x, y) for x, y in zip(a.colonnes, b.colonnes_entieres, strict=True) if x and y]
    if len(paires) < 2:
        return False
    for bord in (0, 1):
        decalage = paires[0][1][bord] - paires[0][0][bord]
        if all(
            min(
                abs(y[0] - x[0] - decalage),
                abs(y[1] - x[1] - decalage),
                abs(sum(y) - sum(x) - 2 * decalage) / 2,
            )
            <= ECART_DE_COLONNE
            for x, y in paires
        ):
            return True
    return False


def est_la_suite(a: Morceau, b: Morceau) -> bool:
    """Decide si ``b`` continue ``a``, sans avoir repete son en-tete.

    L'appelant garantit que rien n'est ecrit entre les deux.

    Args:
        a: Dernier element d'une page.
        b: Premier element d'une page.

    Returns:
        Vrai si tout concorde ; faux au moindre doute.
    """
    n = a.lignes_d_entete
    corps = a.textes[n:]
    if not (
        b.page == a.page + 1
        and len(a.colonnes) == len(b.colonnes)
        and a.bas >= BAS_DE_PAGE
        and b.haut <= HAUT_DE_PAGE
        and 0 < n <= LIGNES_D_ENTETE_MAX
        and corps
        and b.textes[0] != a.textes[0]
        and _colonnes_alignees(a, b)
    ):
        return False

    # La premiere ligne de la suite a l'aspect des donnees de `a`, et l'en-tete
    # de `a` s'en distingue. Sans cette difference, rien ne dirait qu'un second
    # tableau commence par son propre en-tete.
    donnees = {style for style in a.styles[n:] if style}
    premiere = b.styles[0]
    if premiere is None or premiere not in donnees or donnees & set(a.styles[:n]):
        return False

    # Une colonne de nombres reste une colonne de nombres, des la premiere ligne.
    for colonne in range(len(a.colonnes)):
        avant = _nature([ligne[colonne] for ligne in corps])
        for textes in ([b.textes[0][colonne]], [ligne[colonne] for ligne in b.textes]):
            if {avant, _nature(textes)} == {"nombre", "texte"}:
                return False

    # Reste a prouver que cette ligne est une donnee. L'avis de Docling ne suffit
    # pas : il ne voit pas toujours l'en-tete maigre d'un tableau de textes.
    noms = {texte for ligne in a.textes[:n] for texte in ligne if texte}
    return not noms & set(b.textes[0]) and _commence_par_une_donnee(corps, b.textes)


def _commence_par_une_donnee(
    corps: Sequence[Sequence[str]], suite: Sequence[Sequence[str]]
) -> bool:
    """Vrai si la premiere ligne de ``suite`` ne peut pas etre un en-tete.

    Une preuve suffit :

    - son nom suit la forme des precedents, au numero pres (« Pompe 7 », puis
      « Pompe 8 ») ;
    - une de ses valeurs est deja dans la meme colonne (« en service »), et une
      ligne plus bas en reprend une aussi : un seul mot commun ne suffit pas,
      « Date » est une valeur dans une liste de champs et un nom ailleurs ;
    - elle remplit d'un nombre une colonne de nombres ;
    - elle n'a ni nom de ligne ni toutes ses cases, et rien n'y commence par une
      majuscule : c'est la fin d'une ligne coupee.

    Une annee ne prouve rien, ni des nombres croissants de gauche a droite
    (« 37, 39, 42 », « 10 %, 50 %, 90 % ») : ce sont aussi des noms de colonnes.
    """
    ligne = suite[0]
    if not ligne[0] and "" in ligne[1:]:
        return not any(texte[:1].isupper() for texte in ligne)
    forme = _forme(ligne[0])
    numerotee = "#" in forme and any(c.isalpha() for c in forme)
    if numerotee and forme in {_forme(li[0]) for li in corps}:
        return True

    nombres = []
    for colonne, texte in enumerate(ligne):
        avant = [li[colonne] for li in corps]
        if not texte or ANNEE.fullmatch(texte):
            continue
        if _nature([texte]) == "nombre":
            if _nature(avant) == "nombre":
                nombres.append(texte)
        elif colonne and texte in avant and any(li[colonne] in avant for li in suite[1:]):
            return True
    return bool(nombres) and not _croissants(nombres)


def _croissants(nombres: Sequence[str]) -> bool:
    """Vrai si au moins deux nombres se suivent en ordre croissant."""
    valeurs = [
        float(re.sub(r"\s", "", trouve[0]).replace(",", "."))
        for texte in nombres
        if (trouve := re.search(r"\d[\d\s]*(?:[.,]\d+)?", texte))
    ]
    return len(valeurs) > 1 and all(x < y for x, y in zip(valeurs, valeurs[1:], strict=False))


def _forme(texte: str) -> str:
    """Le texte, chaque nombre remplace par « # »."""
    return re.sub(r"\d+", "#", texte)


def donner_l_entete(table: Any, a: Morceau) -> None:
    """Place l'en-tete de ``a`` en tete de ``table``, modifiee en place.

    Si la page a coupe une ligne en deux, sa fin arrive sans nom de ligne : elle
    prend celui de la derniere ligne de ``a``.

    Args:
        table: Item ``table`` de Docling, suite de ``a``.
        a: Morceau precedent.
    """
    n = a.lignes_d_entete
    # Docling ne rend pas les cases vides : le nom manquant est une case a creer.
    cellules = [c for c in table.data.table_cells if c.text.strip()]
    if not any(c.start_row_offset_idx == c.start_col_offset_idx == 0 for c in cellules):
        coin = {
            "text": a.textes[-1][0],
            "bbox": None,
            "row_span": 1,
            "col_span": 1,
            "start_row_offset_idx": 0,
            "end_row_offset_idx": 1,
            "start_col_offset_idx": 0,
            "end_col_offset_idx": 1,
        }
        cellules.insert(0, cellules[0].model_copy(update=coin))
    cellules = [
        c.model_copy(
            update={
                "start_row_offset_idx": c.start_row_offset_idx + n,
                "end_row_offset_idx": c.end_row_offset_idx + n,
                "column_header": False,
            }
        )
        for c in cellules
    ]
    # Sans boite : ces cellules viennent d'une autre page.
    table.data.table_cells = [c.model_copy(update={"bbox": None}) for c in a.entete] + cellules
    table.data.num_rows += n


class Suivi:
    """Retient, d'un element au suivant, le tableau qui peut continuer.

    Il survit aux lots de pages : un tableau coupe entre deux lots se traite
    comme un tableau coupe a l'interieur d'un lot.
    """

    def __init__(self) -> None:
        self._precedent: Morceau | None = None

    def passer(self, item: Any, pages: Any) -> bool:
        """Regarde un element du corps, dans l'ordre de lecture.

        Args:
            item: Item Docling. Un tableau reconnu comme une suite est complete
                en place.
            pages: Document PyMuPDF ouvert.

        Returns:
            Vrai si l'item vient de recevoir l'en-tete du tableau precedent.
        """
        if str(getattr(item, "label", "")).lower() != "table" or not hasattr(item, "data"):
            if self._precedent and not _legende_du_dessus(item, self._precedent, pages):
                self._precedent = None
            return False

        avant, prov = self._precedent, item.prov[0] if item.prov else None
        actuel = decrire(item, pages[int(prov.page_no) - 1]) if prov else None
        suite = bool(avant and actuel and not item.captions and est_la_suite(avant, actuel))
        if suite and avant and actuel:
            donner_l_entete(item, avant)
            n = avant.lignes_d_entete
            actuel = replace(
                actuel,
                colonnes=actuel.colonnes_entieres,
                entete=avant.entete,
                lignes_d_entete=n,
                textes=avant.textes[:n] + actuel.textes,
                styles=avant.styles[:n] + actuel.styles,
            )
        self._precedent = actuel
        return suite


def _legende_du_dessus(item: Any, tableau: Morceau, pages: Any) -> bool:
    """Vrai pour la legende posee au-dessus du tableau.

    Docling la rend apres lui, alors qu'elle ne le termine pas. Tout autre
    element lu apres un tableau, legende du dessous comprise, le termine.
    """
    if str(getattr(item, "label", "")).lower() != "caption" or not item.prov:
        return False
    prov = item.prov[0]
    hauteur = float(pages[int(prov.page_no) - 1].rect.height)
    return int(prov.page_no) == tableau.page and 1 - prov.bbox.b / hauteur <= tableau.haut + 0.01
