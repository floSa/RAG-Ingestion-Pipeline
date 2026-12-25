"""Un tableau en image n'est indexe que si sa lecture est sure, et il est marque.

L'OCR et Docling sont de faux ici ; la lecture reelle est dans
`test_lecture_des_tableaux.py`.
"""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace
from typing import Any

import pytest

from src.docling_service import tableaux_image as ti
from src.docling_service.tableaux_image import Lu

HAUTEUR = 800.0
GRILLE = [["Nom", "Debit"], ["Pompe A", "12"], ["Pompe B", "15"]]


def _lu(texte: str, x: float = 0, y: float = 0, confiance: float = 0.99) -> Lu:
    return Lu(boite=(x, y, x + 50, y + 10), texte=texte, confiance=confiance)


def _lecture(grille: list[list[str]] = GRILLE) -> list[Lu]:
    return [_lu(t, 100 * c, 20 * r) for r, li in enumerate(grille) for c, t in enumerate(li) if t]


def _table(grille: list[list[str]] | None, entete: bool = True, ref: str = "#/tables/0") -> Any:
    lignes = grille or []
    cellules = [
        SimpleNamespace(
            text=texte,
            start_row_offset_idx=r,
            end_row_offset_idx=r + 1,
            start_col_offset_idx=c,
            end_col_offset_idx=c + 1,
            column_header=entete and r == 0,
        )
        for r, ligne in enumerate(lignes)
        for c, texte in enumerate(ligne)
    ]
    boite = SimpleNamespace(l=0, r=300, t=HAUTEUR, b=HAUTEUR - 100)
    return SimpleNamespace(
        self_ref=ref,
        prov=[SimpleNamespace(page_no=1, bbox=boite)],
        data=SimpleNamespace(
            table_cells=cellules, num_rows=len(lignes), num_cols=len(lignes[0]) if lignes else 0
        ),
    )


# --- accord des lectures -----------------------------------------------------


def test_deux_lectures_identiques_suffisent() -> None:
    accord = ti.accorder([_lecture(), _lecture()])

    assert accord is not None
    assert [lu.texte for lu in accord] == ["Nom", "Debit", "Pompe A", "12", "Pompe B", "15"]


def test_deux_lectures_differentes_ne_suffisent_pas() -> None:
    assert ti.accorder([[_lu("803")], [_lu("808")]]) is None


def test_la_troisieme_lecture_departage() -> None:
    accord = ti.accorder([[_lu("803")], [_lu("808")], [_lu("803")]])

    assert accord is not None
    assert [lu.texte for lu in accord] == ["803"]


@pytest.mark.parametrize(
    "lectures",
    [
        [[_lu("1"), _lu("2", x=200)], [_lu("1")]],
        [[_lu("1")], [_lu("1"), _lu("2", x=200)]],
        [[_lu("3 Braund")], [_lu("3"), _lu("Braund", x=1)]],
        [[_lu("s", confiance=0.6)], [_lu("s", confiance=0.7)]],
        [[_lu("9ε")], [_lu("9ε")]],
        [[], []],
    ],
    ids=["vu-une-fois", "vu-une-fois-2", "decoupe-autrement", "peu-sur", "hors-calque", "rien"],
)
def test_un_seul_texte_non_confirme_ecarte_tout(lectures: list[list[Lu]]) -> None:
    assert ti.accorder(lectures) is None


def test_la_lecture_d_arbitrage_n_a_lieu_qu_en_cas_de_desaccord(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    demandees: list[float] = []
    textes = {2.0: "803", 4.0: "803", 3.0: "803"}

    def lire(page: Any, zone: Any, echelle: float) -> list[Lu]:
        demandees.append(echelle)
        return [_lu(textes[echelle])]

    monkeypatch.setattr(ti, "lire_zone", lire)

    assert ti.lire_surement(None, (0, 0, 1, 1)) is not None
    assert demandees == [2.0, 4.0]

    demandees.clear()
    textes[4.0] = "808"
    assert ti.lire_surement(None, (0, 0, 1, 1)) is not None
    assert demandees == [2.0, 4.0, 3.0]


@pytest.mark.parametrize("a_la_loupe", ["1", "7"])
def test_un_chiffre_vu_seulement_tres_agrandi_est_confirme_par_une_quatrieme_lecture(
    monkeypatch: pytest.MonkeyPatch, a_la_loupe: str
) -> None:
    """Le « 1 » echappe aux lectures 2 et 3 : sans la derniere, tout est perdu."""
    nom, chiffre = Lu((0, 0, 20, 10), "Pompe", 0.9), Lu((50, 0, 55, 10), "1", 0.9)
    vus = {2.0: [nom], 3.0: [nom], 4.0: [nom, chiffre]}
    vus[6.0] = [nom, Lu(chiffre.boite, a_la_loupe, 0.9)]
    monkeypatch.setattr(ti, "lire_zone", lambda p, z, echelle: vus[echelle])

    attendu = [nom, chiffre] if a_la_loupe == "1" else None
    assert ti.lire_surement(None, (0, 0, 1, 1)) == attendu


def test_une_zone_sans_texte_n_est_pas_lue_une_troisieme_fois(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    demandees: list[float] = []
    monkeypatch.setattr(ti, "lire_zone", lambda p, z, e: demandees.append(e) or [])

    assert ti.lire_surement(None, (0, 0, 1, 1)) is None
    assert demandees == [2.0, 4.0]


@pytest.mark.parametrize(
    ("lu", "attendu"),
    [
        ("llesque", "Ilesque"),
        ("Zone lnput", "Zone Input"),
        ("lvo", "Ivo"),
        ("lac", "lac"),
        ("12 lbs", "12 lbs"),
        ("ln", "ln"),
        ("salle", "salle"),
        ("l'eau", "l'eau"),
        ("llama", "llama"),
    ],
)
def test_un_i_majuscule_lu_l_est_retabli(lu: str, attendu: str) -> None:
    class Coins(list[tuple[float, float]]):
        def __getitem__(self, cle: Any) -> Any:
            colonne = [p[cle[1]] for p in self]
            return SimpleNamespace(min=lambda: min(colonne), max=lambda: max(colonne))

    page = SimpleNamespace(
        get_pixmap=lambda **k: SimpleNamespace(tobytes=lambda f: b"", x=20, y=40)
    )
    sortie = SimpleNamespace(boxes=[Coins([(2, 4), (10, 8)])], txts=[f" {lu} "], scores=[0.9])
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(sys.modules, "fitz", SimpleNamespace(Matrix=lambda a, b: None))
        patch.setattr(ti, "get_lecteur", lambda: lambda image: sortie)
        lus = ti.lire_zone(page, (10, 20, 30, 40), 2.0)

    assert [t.texte for t in lus] == [attendu]
    # Rendues dans le repere de la page : l'origine de la zone est ajoutee.
    assert lus[0].boite == (11, 22, 15, 24)


# --- controle du tableau relu -------------------------------------------------


def test_un_tableau_complet_est_sur() -> None:
    assert ti.douteux(_table(GRILLE), _lecture()) == ""


@pytest.mark.parametrize(
    ("grille", "entete", "raison"),
    [
        ([["Nom", "Debit"]], True, "moins de deux"),
        ([["Nom"], ["Pompe A"]], True, "moins de deux"),
        (GRILLE, False, "aucun en-tete"),
        ([["Nom", "Debit"], ["", "12"], ["Pompe B", "15"]], True, "sans nom"),
        ([["Nom", ""], ["Pompe A", "12"], ["Pompe B", "15"]], True, "sans nom"),
        ([["Nom", "Etat"], ["Pompe A", ""], ["Pompe B", ""]], True, "cases vides"),
    ],
)
def test_une_grille_mal_formee_est_ecartee(
    grille: list[list[str]], entete: bool, raison: str
) -> None:
    assert raison in ti.douteux(_table(grille, entete), _lecture(grille))


def test_un_coin_vide_est_admis() -> None:
    grille = [["", "Debit"], ["Pompe A", "12"], ["Pompe B", "15"]]

    assert ti.douteux(_table(grille), _lecture(grille)) == ""


@pytest.mark.parametrize("lus", [_lecture()[:-1], [*_lecture(), _lu("perdu", 500)]])
def test_chaque_mot_lu_est_dans_le_tableau_une_seule_fois(lus: list[Lu]) -> None:
    assert "mots lus" in ti.douteux(_table(GRILLE), lus)


# --- completer un lot ---------------------------------------------------------


def _monter(
    monkeypatch: pytest.MonkeyPatch, relu: Any, lus: list[Lu] | None
) -> tuple[Any, list[str]]:
    convertis: list[str] = []

    def convertir(chemin: str) -> Any:
        convertis.append(chemin)
        if isinstance(relu, Exception):
            raise relu
        return SimpleNamespace(document=SimpleNamespace(tables=relu))

    monkeypatch.setattr(ti, "lire_surement", lambda page, zone: lus)
    monkeypatch.setattr(ti, "_page_avec_calque", lambda *a: None)
    return SimpleNamespace(convert=convertir), convertis


PAGES = [SimpleNamespace(rect=SimpleNamespace(height=HAUTEUR))]


def test_un_tableau_en_image_recoit_son_texte(monkeypatch: pytest.MonkeyPatch) -> None:
    convertisseur, _ = _monter(monkeypatch, [_table(GRILLE)], _lecture())
    vide, lisible = _table(None), _table(GRILLE, ref="#/tables/1")
    avant = lisible.data

    lus = ti.completer(SimpleNamespace(tables=[vide, lisible]), PAGES, convertisseur, "livre")

    assert lus == {"#/tables/0"}
    assert [c.text for c in vide.data.table_cells] == [
        "Nom",
        "Debit",
        "Pompe A",
        "12",
        "Pompe B",
        "15",
    ]
    assert lisible.data is avant


def test_sans_tableau_en_image_rien_n_est_lu(monkeypatch: pytest.MonkeyPatch) -> None:
    convertisseur, convertis = _monter(monkeypatch, [], _lecture())

    assert (
        ti.completer(SimpleNamespace(tables=[_table(GRILLE)]), PAGES, convertisseur, "l") == set()
    )
    assert convertis == []


def test_une_image_illisible_ne_coute_pas_de_conversion(monkeypatch: pytest.MonkeyPatch) -> None:
    convertisseur, convertis = _monter(monkeypatch, [_table(GRILLE)], None)
    vide = _table(None)

    assert ti.completer(SimpleNamespace(tables=[vide]), PAGES, convertisseur, "livre") == set()
    assert convertis == []
    assert ti.sans_texte(vide)


def _ailleurs() -> Any:
    table = _table(GRILLE)
    table.prov[0].bbox = SimpleNamespace(l=0, r=300, t=400, b=300)
    return table


@pytest.mark.parametrize(
    "relu",
    [[], [_ailleurs()], [_table(GRILLE, entete=False)], RuntimeError("modele absent")],
    ids=["non-retrouve", "ailleurs", "douteux", "echec"],
)
def test_au_moindre_doute_le_tableau_reste_une_image(
    monkeypatch: pytest.MonkeyPatch, relu: Any
) -> None:
    convertisseur, _ = _monter(monkeypatch, relu, _lecture())
    vide = _table(None)

    assert ti.completer(SimpleNamespace(tables=[vide]), PAGES, convertisseur, "livre") == set()
    assert ti.sans_texte(vide)


def test_onnxruntime_n_envoie_rien() -> None:
    assert os.environ["ORT_DISABLE_TELEMETRY"] == "1"
