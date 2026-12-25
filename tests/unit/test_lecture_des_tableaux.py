"""Chaque valeur d'un tableau PDF reste liee a sa ligne et a son en-tete.

Les PDF sont inventes et dessines ici. Le test lit les passages produits par le
vrai convertisseur et le vrai decoupeur, puis compare les couples attendus
(« ligne, colonne = valeur ») : un texte present mais range sous le mauvais
en-tete echoue. Il lui faut Docling et ses modeles, donc l'image d'extraction ;
il est saute ailleurs. Commande : documentation/extraction_donnees.md.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("docling")
pymupdf = pytest.importorskip("pymupdf")

from src.docling_service import extraction, tableaux, tableaux_image, vectors  # noqa: E402
from src.docling_service.elements import DocumentAccumulator, document_identity  # noqa: E402

Grille = list[list[str]]
HAUTEUR = 24
HAUT_DE_PAGE = 60
STATIONS: Grille = [
    ["Station", "Altitude (m)", "Temperature (C)"],
    ["Valbrume", "1240", "14,5"],
    ["Port-Cendre", "12", "21,3"],
    ["Mont-Ocre", "2870", "6,8"],
]


def _grille(colonnes: int, lignes: int = 5) -> Grille:
    """Grille inventee, ou chaque valeur dit sa ligne et sa colonne."""
    corps = [
        [f"Nom{i}", *(str(i * 100 + j) for j in range(1, colonnes))] for i in range(1, lignes + 1)
    ]
    return [[f"Colonne{j}" for j in range(colonnes)], *corps]


def _couples(grille: Grille) -> set[str]:
    entetes = grille[0]
    return {
        f"{ligne[0]}, {entete} = {valeur}"
        for ligne in grille[1:]
        for entete, valeur in zip(entetes[1:], ligne[1:], strict=True)
    }


def _case(page: object, x: float, y: float, large: float, haut: float, texte: str, **style) -> None:
    if style["traits"]:
        page.draw_rect(pymupdf.Rect(x, y, x + large, y + haut), width=0.7)  # type: ignore[attr-defined]
    police = "hebo" if style["gras"] else "helv"
    page.insert_text((x + 5, y + haut / 2 + 4), texte, fontsize=10, fontname=police)  # type: ignore[attr-defined]


def _dessiner(
    chemin: Path,
    morceaux: list[Grille],
    traits: bool,
    fusion: bool = False,
    second_gras: bool = False,
) -> None:
    """Un morceau par page. `fusion` : la premiere colonne couvre deux lignes."""
    document = pymupdf.open()
    for rang, grille in enumerate(morceaux):
        page = document.new_page()
        y = HAUT_DE_PAGE
        if rang == 0:
            page.insert_text((60, 70), "Releves fictifs", fontsize=16)
            page.insert_text((60, 100), "Ce tableau est invente pour un essai.", fontsize=11)
            y = 130
            if len(morceaux) > 1:  # le tableau touche le bas de la page
                y = int(page.rect.height) - 50 - HAUTEUR * len(grille)
        large = 480 / len(grille[0])
        for i, ligne in enumerate(grille):
            for j, texte in enumerate(ligne):
                haut = HAUTEUR
                if fusion and j == 0 and i > 0:
                    if i % 2 == 0:
                        continue
                    haut = 2 * HAUTEUR
                gras = i == 0 and (second_gras or grille[0] == morceaux[0][0])
                _case(
                    page,
                    60 + j * large,
                    y + i * HAUTEUR,
                    large,
                    haut,
                    texte,
                    traits=traits,
                    gras=gras,
                )
    document.save(chemin)


def _passages(chemin: Path, lot: int = 5) -> str:
    """Passages produits par la vraie boucle de lots, stores exclus."""
    identite = document_identity("pdfs/t.pdf")
    accumulateur, suivi, passages = DocumentAccumulator(identite), tableaux.Suivi(), []
    with pymupdf.open(chemin) as pages:
        for debut in range(1, len(pages) + 1, lot):
            elements, document, _ = extraction._convert_batch(
                extraction.get_converter(),
                str(chemin),
                "t",
                pages,
                accumulateur,
                debut,
                min(debut + lot - 1, len(pages)),
                suivi=suivi,
                lire_les_images=True,
            )
            passages += vectors.build_chunks(elements, identite, None, document)[1]
    return "\n".join(passages)


@pytest.fixture(autouse=True)
def _sans_televersement(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extraction.images, "crop_and_upload", lambda *a, **k: None)


def _manquants(attendus: set[str], texte: str) -> set[str]:
    return {couple for couple in attendus if couple not in texte}


@pytest.mark.parametrize(
    ("grille", "traits"),
    [
        (STATIONS, True),
        (_grille(3), True),
        (_grille(3), False),
        (_grille(5), True),
        (_grille(5), False),
    ],
    ids=["stations", "3-colonnes-traits", "3-colonnes", "5-colonnes-traits", "5-colonnes"],
)
def test_chaque_valeur_garde_sa_ligne_et_son_en_tete(
    tmp_path: Path, grille: Grille, traits: bool
) -> None:
    _dessiner(tmp_path / "t.pdf", [grille], traits)

    assert _manquants(_couples(grille), _passages(tmp_path / "t.pdf")) == set()


FUSION: Grille = [
    ["Zone", "Capteur", "Seuil"],
    ["Nord", "K11", "41"],
    ["Nord", "K12", "42"],
    ["Sud", "K21", "51"],
    ["Sud", "K22", "52"],
]


def test_une_cellule_fusionnee_vaut_pour_ses_deux_lignes(tmp_path: Path) -> None:
    _dessiner(tmp_path / "t.pdf", [FUSION], True, fusion=True)

    assert _manquants(_couples(FUSION), _passages(tmp_path / "t.pdf")) == set()


@pytest.mark.parametrize("repete", [True, False], ids=["en-tete-repete", "en-tete-absent"])
@pytest.mark.parametrize("lot", [5, 1], ids=["un-lot", "deux-lots"])
def test_un_tableau_coupe_sur_deux_pages(tmp_path: Path, repete: bool, lot: int) -> None:
    grille = _grille(3, 12)
    suite = [grille[0], *grille[7:]] if repete else grille[7:]
    _dessiner(tmp_path / "t.pdf", [grille[:7], suite], True)

    assert _manquants(_couples(grille), _passages(tmp_path / "t.pdf", lot)) == set()


def test_un_tableau_coupe_sur_trois_pages(tmp_path: Path) -> None:
    grille = _grille(3, 40)
    _dessiner(tmp_path / "t.pdf", [grille[:7], grille[7:36], grille[36:]], True)

    assert _manquants(_couples(grille), _passages(tmp_path / "t.pdf")) == set()


def test_une_ligne_coupee_par_la_page_garde_son_nom(tmp_path: Path) -> None:
    debut: Grille = [["Repere", "Role", "Seuil"], ["Q1", "vanne", "41"], ["Q2", "pompe du", "42"]]
    suite: Grille = [["", "quai nord", ""], ["Q3", "filtre", "43"], ["Q4", "clapet", "44"]]
    _dessiner(tmp_path / "t.pdf", [debut, suite], True)

    texte = _passages(tmp_path / "t.pdf")

    attendus = _couples(debut) | {"Q2, Role = quai nord"} | _couples([debut[0], *suite[1:]])
    assert _manquants(attendus, texte) == set()


@pytest.mark.parametrize("gras", [True, False], ids=["en-tete-gras", "en-tete-maigre"])
@pytest.mark.parametrize(
    "second",
    [
        [["Ville", "Habitants", "Surface"], ["Olm", "9001", "41"], ["Vern", "9002", "42"]],
        [["Projet", "2031", "2032"], ["Alpha", "7", "8"], ["Beta", "9", "10"]],
        [["Metier", "Outil", "Lieu"], ["Potier", "tour", "Olm"], ["Luthier", "gouge", "Vern"]],
    ],
    ids=["nombres", "annees", "textes"],
)
def test_deux_tableaux_distincts_gardent_chacun_leur_en_tete(
    tmp_path: Path, second: Grille, gras: bool
) -> None:
    """Meme nombre de colonnes, memes largeurs, rien d'ecrit entre les deux."""
    premier = _grille(3, 6)
    _dessiner(tmp_path / "t.pdf", [premier, second], True, second_gras=gras)

    attendus = _couples(premier) | _couples(second)
    assert _manquants(attendus, _passages(tmp_path / "t.pdf")) == set()


def _en_image(chemin: Path, grille: Grille, dpi: int) -> None:
    """Le tableau est dessine, photographie, puis pose dans une page de texte."""
    _dessiner(chemin, [grille], True)
    haut = 125
    zone = pymupdf.Rect(55, haut, 545, haut + HAUTEUR * len(grille) + 10)
    with pymupdf.open(chemin) as source:
        photo = source[0].get_pixmap(clip=zone, dpi=dpi).tobytes("png")
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((60, 70), "Releves fictifs", fontsize=16)
    page.insert_text((60, 100), "Ce tableau est invente pour un essai.", fontsize=11)
    page.insert_image(zone, stream=photo)
    document.save(chemin.with_name("image.pdf"))


def test_un_tableau_en_image_est_lu_et_marque(tmp_path: Path) -> None:
    _en_image(tmp_path / "t.pdf", STATIONS, dpi=150)

    texte = _passages(tmp_path / "image.pdf")

    assert _manquants(_couples(STATIONS), texte) == set()
    assert tableaux_image.MARQUE in texte


def test_un_tableau_en_image_illisible_n_est_pas_indexe(tmp_path: Path) -> None:
    _en_image(tmp_path / "t.pdf", STATIONS, dpi=30)

    texte = _passages(tmp_path / "image.pdf")

    assert " = " not in texte
    assert tableaux_image.MARQUE not in texte
