"""Quand la suite d'un tableau coupe recoit-elle l'en-tete du precedent ?

Les tables et les pages sont de fausses : ces tests tournent sans Docling ni
PyMuPDF. Les memes cas, dessines puis lus par le vrai convertisseur, sont dans
`test_lecture_des_tableaux.py`.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from src.docling_service.tableaux import Suivi

HAUTEUR = 800.0
LARGE = 100.0
LIGNE = 20.0
CORPS = ("Helvetica", 10.0, 0)
GRAS = ("Helvetica-Bold", 10.0, 0)
BLANC, GRIS = (255, 255, 255), (200, 200, 200)

TETE = ["Nom", "Debit", "Etat"]
LIGNES = [["Pompe A", "12", "marche"], ["Pompe B", "15", "arret"], ["Pompe C", "9", "marche"]]
SUITE = [["Pompe D", "31", "marche"], ["Pompe E", "7", "arret"]]


class Cellule(SimpleNamespace):
    def model_copy(self, update: dict[str, Any]) -> Cellule:
        return Cellule(**{**self.__dict__, **update})


class Page:
    """Page dont chaque ligne de tableau a un aspect connu."""

    def __init__(self) -> None:
        self.rect = SimpleNamespace(height=HAUTEUR)
        self.aspects: list[tuple[float, float, tuple[str, float, int], tuple[int, ...]]] = []

    def _a(self, clip: tuple[float, ...]) -> Any:
        milieu = (clip[1] + clip[3]) / 2
        return next((a for a in self.aspects if a[0] <= milieu <= a[1]), None)

    def get_text(self, _: str, clip: tuple[float, ...]) -> dict[str, Any]:
        aspect = self._a(clip)
        if aspect is None:
            return {"blocks": []}
        police, taille, couleur = aspect[2]
        span = {"font": police, "size": taille, "color": couleur, "text": "abc"}
        # Une ligne voisine, qui deborde dans la zone, ne doit pas compter.
        voisine = {"font": "Voisine", "size": 30, "color": 9, "text": "beaucoup plus de texte"}
        return {
            "blocks": [
                {},
                {
                    "lines": [
                        {"spans": [{**span, "bbox": clip}]},
                        {"spans": [{**voisine, "bbox": (0, clip[3] - 1, 9, clip[3] + 30)}]},
                    ]
                },
            ]
        }

    def get_pixmap(self, clip: tuple[float, ...], dpi: int) -> Any:
        return SimpleNamespace(color_topusage=lambda: (0.9, self._a(clip)[3]))


def _table(
    pages: list[Page],
    numero: int,
    haut: float,
    lignes: list[list[str]],
    premier: tuple[str, float, int] = CORPS,
    fond: tuple[int, ...] = BLANC,
    decalages: tuple[float, ...] = (0, 0, 0, 0),
    legendes: int = 0,
    entetes: int = 1,
) -> Any:
    """Tableau pose a `haut`. Docling donne toujours la premiere ligne pour un en-tete."""
    cellules = []
    for r, ligne in enumerate(lignes):
        y = haut + r * LIGNE
        pages[numero - 1].aspects.append(
            (y, y + LIGNE, premier if r == 0 else CORPS, fond if r == 0 else BLANC)
        )
        for c, texte in enumerate(ligne):
            x = 50 + c * LARGE + decalages[c]
            cellules.append(
                Cellule(
                    text=texte,
                    bbox=SimpleNamespace(l=x, r=x + 60, t=y + 2, b=y + LIGNE - 2),
                    start_row_offset_idx=r,
                    end_row_offset_idx=r + 1,
                    start_col_offset_idx=c,
                    end_col_offset_idx=c + 1,
                    column_header=r < entetes,
                )
            )
    boite = SimpleNamespace(t=HAUTEUR - haut, b=HAUTEUR - haut - LIGNE * len(lignes))
    return SimpleNamespace(
        label="table",
        prov=[SimpleNamespace(page_no=numero, bbox=boite)],
        captions=["legende"] * legendes,
        data=SimpleNamespace(table_cells=cellules, num_rows=len(lignes), num_cols=len(lignes[0])),
    )


def _lignes(table: Any) -> list[list[str]]:
    grille = [[""] * table.data.num_cols for _ in range(table.data.num_rows)]
    for c in table.data.table_cells:
        grille[c.start_row_offset_idx][c.start_col_offset_idx] = c.text
    return grille


def _premier(pages: list[Page], **options: Any) -> Any:
    options = {"premier": GRAS, **options}
    return _table(pages, 1, options.pop("haut", 660), [TETE, *LIGNES], **options)


def _pages(n: int = 3) -> list[Page]:
    return [Page() for _ in range(n)]


def _autre(label: str, page: int, haut: float) -> Any:
    boite = SimpleNamespace(t=HAUTEUR - haut, b=HAUTEUR - haut - 10)
    return SimpleNamespace(label=label, prov=[SimpleNamespace(page_no=page, bbox=boite)])


def test_la_suite_recoit_l_en_tete_et_garde_toutes_ses_lignes() -> None:
    pages, suivi = _pages(), Suivi()
    b = _table(pages, 2, 60, SUITE)

    assert suivi.passer(_premier(pages), pages) is False
    assert suivi.passer(b, pages) is True

    assert _lignes(b) == [TETE, *SUITE]
    entetes = {c.text for c in b.data.table_cells if c.column_header}
    assert entetes == set(TETE)
    assert all(c.bbox is None for c in b.data.table_cells if c.column_header)


def test_une_troisieme_page_recoit_le_meme_en_tete() -> None:
    pages, suivi = _pages(), Suivi()
    plein = [[f"Pompe {i}", str(i), "marche"] for i in range(33)]
    c = _table(pages, 3, 60, SUITE)
    suivi.passer(_premier(pages), pages)
    suivi.passer(_table(pages, 2, 60, plein), pages)

    assert suivi.passer(c, pages) is True
    assert _lignes(c) == [TETE, *SUITE]


def test_un_en_tete_de_deux_lignes_est_repris_en_entier() -> None:
    pages, suivi = _pages(), Suivi()
    a = _table(pages, 1, 660, [TETE, ["", "(m3/h)", ""], *LIGNES], premier=GRAS, entetes=2)
    debut, fin, _, fond = pages[0].aspects[1]
    pages[0].aspects[1] = (debut, fin, GRAS, fond)
    b = _table(pages, 2, 60, SUITE)
    suivi.passer(a, pages)

    assert suivi.passer(b, pages) is True
    assert _lignes(b) == [TETE, ["", "(m3/h)", ""], *SUITE]


@pytest.mark.parametrize("absente", [True, False], ids=["case-absente", "case-vide"])
def test_la_fin_d_une_ligne_coupee_prend_le_nom_de_sa_ligne(absente: bool) -> None:
    pages, suivi = _pages(), Suivi()
    b = _table(pages, 2, 60, [["", "", "depuis mardi"], *SUITE])
    if absente:  # Docling ne rend pas toujours les cases vides
        b.data.table_cells = [c for c in b.data.table_cells if c.text]
    suivi.passer(_premier(pages), pages)

    assert suivi.passer(b, pages) is True
    assert _lignes(b)[1] == ["Pompe C", "", "depuis mardi"]


def test_des_marges_alternees_ne_genent_pas() -> None:
    pages, suivi = _pages(), Suivi()
    suivi.passer(_premier(pages), pages)

    assert suivi.passer(_table(pages, 2, 60, SUITE, decalages=(30, 30, 30)), pages) is True


def test_la_legende_du_dessus_ne_termine_pas_le_tableau() -> None:
    pages, suivi = _pages(), Suivi()
    suivi.passer(_premier(pages), pages)
    suivi.passer(_autre("caption", 1, 640), pages)

    assert suivi.passer(_table(pages, 2, 60, SUITE), pages) is True


TEXTES = [["Pompe D", "", "en panne"], ["Pompe E", "7", "arret"]]


@pytest.mark.parametrize("entetes", [0, 1])
def test_une_valeur_deja_vue_dans_la_colonne_prouve_la_suite(entetes: int) -> None:
    pages, suivi = _pages(), Suivi()
    b = _table(pages, 2, 60, [["Pompe D", "", "marche"], *SUITE], entetes=entetes)
    suivi.passer(_premier(pages), pages)

    assert suivi.passer(b, pages) is True


ANNEES = [["Site", "Ouvert"], ["Site 1", "1998"], ["Site 2", "2003"]]


def test_le_numero_suivant_dans_les_noms_de_ligne_prouve_la_suite() -> None:
    pages, suivi = _pages(), Suivi()
    suivi.passer(_table(pages, 1, 680, ANNEES, GRAS), pages)

    assert suivi.passer(_table(pages, 2, 60, [["Site 3", "2011"]]), pages) is True


def test_une_annee_deja_vue_ne_prouve_rien() -> None:
    pages, suivi = _pages(), Suivi()
    suivi.passer(_table(pages, 1, 680, ANNEES, GRAS), pages)

    assert suivi.passer(_table(pages, 2, 60, [["Poste", "1998"], ["a", "3"]]), pages) is False


def test_un_mot_commun_isole_ne_prouve_rien() -> None:
    """« Date » est une valeur du premier tableau et un en-tete du second."""
    champs = [["Champ", "Type"], ["nom", "texte"], ["jour", "Date"], ["fin", "Date"]]
    pages, suivi = _pages(), Suivi()
    b = _table(pages, 2, 60, [["Reunion", "Date"], ["Budget", "3 mars"]])
    suivi.passer(_table(pages, 1, 680, champs, GRAS), pages)

    assert suivi.passer(b, pages) is False


TAILLES = [["Ville", "Est", "Sud", "Nord"], ["Olm", "3", "9", "4"], ["Vern", "8", "2", "7"]]


@pytest.mark.parametrize(
    ("premiere", "attendu"),
    [
        (["Taille", "36", "38", "40"], False),
        (["Tour", "1", "2", ""], False),
        (["Secteur", "T1", "T2", "T4"], False),
        (["Pointure", "37", "39", "42"], False),
        (["Seuil", "10 %", "50 %", "90 %"], False),
        (["Age", "0-5", "6-12", "13-18"], False),
        (["Montant", "900", "1 000", "1 250,50"], False),
        (["Tarn", "36", "41", "38"], True),
        (["Tarn", "8", "6", ""], True),
        (["Tarn", "6", "", ""], True),
        (["Tarn", "1,5", "1,5", "3,5"], True),
    ],
)
def test_des_nombres_qui_sont_des_noms_ne_prouvent_rien(premiere: list[str], attendu: bool) -> None:
    pages, suivi = _pages(), Suivi()
    suivi.passer(_table(pages, 1, 680, TAILLES, GRAS), pages)

    b = _table(pages, 2, 60, [premiere, ["Isle", "5", "1", "6"]])
    assert suivi.passer(b, pages) is attendu


@pytest.mark.parametrize("nom", ["Poste", "2030"])
def test_des_annees_sous_des_annees_ne_prouvent_rien(nom: str) -> None:
    """Un budget par annee, juste apres une liste de sites et leur ouverture."""
    pages, suivi = _pages(), Suivi()
    b = _table(pages, 2, 60, [[nom, "2031"], ["Loyer", "110"]])
    suivi.passer(_table(pages, 1, 680, ANNEES, GRAS), pages)

    assert suivi.passer(b, pages) is False


@pytest.mark.parametrize(
    ("premier", "second"),
    [
        pytest.param({}, {"premier": GRAS}, id="second-en-tete-gras"),
        pytest.param({}, {"fond": GRIS}, id="second-en-tete-sur-fond"),
        pytest.param({"premier": CORPS}, {}, id="premier-en-tete-sans-aspect-propre"),
        pytest.param({}, {"lignes": [["Ville", "Pays", "Etat"], *SUITE]}, id="texte-sur-nombres"),
        pytest.param(
            {},
            {"lignes": [["Pompe D", "31", "4"], ["Pompe E", "7", "5"]]},
            id="nombres-sur-texte",
        ),
        pytest.param(
            {},
            {"lignes": [["Pompe D", "31", ""], ["Pompe E", "7", "5"]]},
            id="nombres-sur-texte-plus-bas",
        ),
        pytest.param(
            {}, {"lignes": [["Debit", "4", "marche"], *SUITE]}, id="nom-de-colonne-du-premier"
        ),
        pytest.param(
            {}, {"lignes": [["", "", "Pression"], *SUITE]}, id="en-tete-incomplet-a-majuscule"
        ),
        pytest.param({}, {"lignes": TEXTES}, id="rien-ne-prouve-la-suite"),
        pytest.param({}, {"lignes": TEXTES, "entetes": 0}, id="rien-ne-le-prouve-selon-docling"),
        pytest.param(
            {}, {"lignes": [["Pompe", "2031", "Etat"], *SUITE]}, id="annee-en-guise-d-en-tete"
        ),
        pytest.param(
            {}, {"lignes": [["", "Debit", "Etat"], ["Pompe E", "", "arret"]]}, id="coin-vide"
        ),
        pytest.param({}, {"decalages": (0, 40, 0)}, id="colonnes-decalees"),
        pytest.param({}, {"lignes": [["a", "1"], ["b", "2"]]}, id="nombre-de-colonnes"),
        pytest.param({}, {"numero": 3}, id="page-sautee"),
        pytest.param({}, {"haut": 300}, id="suite-au-milieu-de-la-page"),
        pytest.param({}, {"haut": 300, "lignes": SUITE * 10}, id="suite-du-milieu-au-bas"),
        pytest.param({"haut": 300}, {}, id="premier-finit-a-mi-page"),
        pytest.param({"haut": 100}, {}, id="premier-finit-en-haut"),
        pytest.param({}, {"legendes": 1}, id="second-avec-legende"),
        pytest.param({"entetes": 0}, {}, id="premier-sans-en-tete"),
        pytest.param({"entetes": 4}, {}, id="premier-tout-en-en-tete"),
        pytest.param({}, {"lignes": [TETE, *SUITE]}, id="en-tete-repete"),
    ],
)
def test_au_moindre_doute_le_tableau_reste_tel_quel(
    premier: dict[str, Any], second: dict[str, Any]
) -> None:
    pages, suivi = _pages(), Suivi()
    second = {"numero": 2, "haut": 60, "lignes": SUITE, **second}
    b = _table(pages, second.pop("numero"), second.pop("haut"), second.pop("lignes"), **second)
    avant = _lignes(b)
    suivi.passer(_premier(pages, **premier), pages)

    assert suivi.passer(b, pages) is False
    assert _lignes(b) == avant


@pytest.mark.parametrize(
    "entre",
    [
        ("text", 1, 760),
        ("section_header", 2, 30),
        ("caption", 1, 760),
        ("caption", 2, 40),
        ("picture", 2, 30),
    ],
    ids=["paragraphe", "titre", "legende-dessous", "legende-page-suivante", "image"],
)
def test_tout_ce_qui_est_ecrit_entre_deux_tableaux_les_separe(
    entre: tuple[str, int, float],
) -> None:
    pages, suivi = _pages(), Suivi()
    suivi.passer(_premier(pages), pages)
    suivi.passer(_autre(*entre), pages)

    assert suivi.passer(_table(pages, 2, 60, SUITE), pages) is False


def test_sans_texte_lisible_dans_la_page_rien_n_est_suppose() -> None:
    pages, suivi = _pages(), Suivi()
    b = _table(pages, 2, 60, SUITE)
    pages[1].aspects.clear()
    suivi.passer(_premier(pages), pages)

    assert suivi.passer(b, pages) is False


def test_un_tableau_vide_ou_sans_place_ne_fait_rien() -> None:
    pages, suivi = _pages(), Suivi()
    vide = _table(pages, 2, 60, [["", ""], ["", ""]])
    sans_place = SimpleNamespace(label="table", prov=[], captions=[], data=vide.data)
    suivi.passer(_premier(pages), pages)

    assert suivi.passer(vide, pages) is False
    assert suivi.passer(sans_place, pages) is False
    assert suivi.passer(_table(pages, 2, 60, SUITE), pages) is False


# Des tableaux inventes, de meme largeur. Chacun suit chaque autre, en-tete maigre :
# aucun ne doit recevoir l'en-tete du precedent.
DISTINCTS = [
    [["Modele", "36", "38", "40"], ["Veste", "14", "9", "3"], ["Jupe", "7", "22", "5"]],
    [
        ["Equipe", "Joues", "Gagnes", "Points"],
        ["Lynx", "18", "11", "35"],
        ["Ours", "17", "9", "30"],
    ],
    [["Poste", "2030", "2031", "2032"], ["Loyer", "110", "120", "135"], ["Eau", "12", "15", "9"]],
    [
        ["Site", "Ouvert", "Ferme", "Places"],
        ["Olm", "1951", "1996", "40"],
        ["Vern", "2030", "2031", "66"],
    ],
    [["Secteur", "T1", "T2", "T3"], ["Bois", "41", "39", "52"], ["Cuir", "12", "19", "8"]],
    [["Atelier", "1", "2", "3"], ["Forge", "8", "3", "1"], ["Encre", "4", "4", "6"]],
    [
        ["Plat", "Cuisson", "Prix", "Avis"],
        ["Flan", "four", "4,50", "bon"],
        ["Riz", "eau", "2,10", "bon"],
    ],
    [
        ["Mot", "Langue", "Sens", "Genre"],
        ["aket", "norvin", "eau", "f"],
        ["bol", "sudan", "pain", "m"],
    ],
]


def test_aucun_tableau_distinct_n_est_pris_pour_une_suite() -> None:
    fausses = []
    for premier in DISTINCTS:
        for second in DISTINCTS:
            if premier is second:
                continue
            pages, suivi = _pages(), Suivi()
            suivi.passer(_table(pages, 1, 680, premier, GRAS), pages)
            if suivi.passer(_table(pages, 2, 60, second), pages):
                fausses.append((premier[0], second[0]))

    assert fausses == []
