"""Tests de la commande « oublier un document »."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from src import oublier_document
from src.docling_service import storage
from src.docling_service.elements import forgotten_marker


class _Valeur:
    def __init__(self, valeur: str | None) -> None:
        self._valeur = valeur

    def is_null(self) -> bool:
        return self._valeur is None

    def as_string(self) -> str:
        return str(self._valeur)


class _Resultat:
    def __init__(self, chemins: list[str | None], succes: bool = True) -> None:
        self._chemins, self._succes = chemins, succes

    def is_succeeded(self) -> bool:
        return self._succes

    def error_msg(self) -> str:
        return "refus"

    def row_size(self) -> int:
        return len(self._chemins)

    def row_values(self, ligne: int) -> list[_Valeur]:
        return [_Valeur(self._chemins[ligne])]


class _Session:
    def __init__(self, resultat: _Resultat) -> None:
        self._resultat = resultat

    def execute(self, requete: str) -> _Resultat:
        return self._resultat


class _Collection:
    def get(self, include: list[str]) -> dict[str, Any]:
        return {"metadatas": [{"source_path": "b.md"}, {"source_path": "c.md"}, {}]}


@pytest.fixture
def oublies(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    chemins: list[str] = []
    monkeypatch.setattr(storage, "forget_document", lambda i: chemins.append(i.source_path))
    return chemins


@pytest.fixture
def racine(tmp_path: Path) -> Path:
    (tmp_path / "mds").mkdir()
    (tmp_path / "mds" / "present.md").write_text("x", encoding="utf-8")
    return tmp_path


INDEXES = {"mds/present.md", "mds/disparu.md"}


def test_les_deux_stores_sont_lus() -> None:
    session = _Session(_Resultat(["a.md", "b.md", None]))
    assert oublier_document.documents_indexes(session, _Collection()) == {"a.md", "b.md", "c.md"}


def test_une_lecture_refusee_leve() -> None:
    with pytest.raises(RuntimeError, match="refus"):
        oublier_document.documents_indexes(_Session(_Resultat([], succes=False)), _Collection())


def test_sans_argument_la_commande_liste_et_ne_retire_rien(
    racine: Path, oublies: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert oublier_document.executer([], INDEXES, racine) == 0
    sortie = capsys.readouterr().out
    assert "mds/disparu.md" in sortie and "mds/present.md" not in sortie
    assert "ATTENTION" not in sortie
    assert oublies == []


def test_un_dossier_vide_est_signale(
    tmp_path: Path, oublies: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    """`Datas/` mal monte : tout semble disparu, et rien ne doit etre retire."""
    oublier_document.executer([], INDEXES, tmp_path)
    assert "ATTENTION" in capsys.readouterr().out
    assert oublies == []


def test_le_document_nomme_est_retire(racine: Path, oublies: list[str]) -> None:
    assert oublier_document.executer(["mds/disparu.md"], INDEXES, racine) == 0
    assert oublies == ["mds/disparu.md"]


def test_un_chemin_faux_ne_retire_rien(racine: Path, oublies: list[str]) -> None:
    assert oublier_document.executer(["mds/disparu.md", "mds/dsparu.md"], INDEXES, racine) == 1
    assert oublies == []


def test_un_document_disparu_laisse_une_marque_au_capteur(racine: Path, oublies: list[str]) -> None:
    oublier_document.executer(["mds/disparu.md", "mds/present.md"], INDEXES, racine)
    assert forgotten_marker(racine, "mds/disparu.md").is_file()
    # Un fichier encore la ne revient qu'a sa prochaine modification : une
    # marque le ferait revenir aussitot.
    assert not forgotten_marker(racine, "mds/present.md").exists()
