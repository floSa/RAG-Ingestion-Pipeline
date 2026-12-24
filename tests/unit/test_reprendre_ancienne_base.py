"""La montee de ChromaDB 0.6.3 a 1.x : recopie, garde au demarrage, deploiement."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml

from src.docling_service import vectors
from src.reprendre_ancienne_base import a_reingerer, ecarts, reprendre

RACINE = Path(__file__).resolve().parents[2]


class _Collection:
    """Ce que la recopie utilise d'une collection ChromaDB, en memoire."""

    def __init__(self, passages: dict[str, Any] | None = None, metadata: Any = None) -> None:
        self.passages = dict(passages or {})
        self.metadata = metadata
        self.ecrits: list[str] = []

    def count(self) -> int:
        return len(self.passages)

    def get(self, ids: list[str] | None = None, include: Any = ()) -> dict[str, Any]:
        gardes = [i for i in (self.passages if ids is None else ids) if i in self.passages]
        lignes = [self.passages[i] for i in gardes]
        return {
            "ids": gardes,
            "documents": [ligne[0] for ligne in lignes],
            "metadatas": [ligne[1] for ligne in lignes],
            "embeddings": [ligne[2] for ligne in lignes],
        }

    def add(self, ids: Any, documents: Any, metadatas: Any, embeddings: Any) -> None:
        self.ecrits += ids
        self.passages.update(
            zip(ids, zip(documents, metadatas, embeddings, strict=True), strict=True)
        )

    def modify(self, metadata: Any) -> None:
        self.metadata = metadata


def _passages(nombre: int) -> dict[str, Any]:
    return {f"id{n}": (f"texte {n}", {"page_no": n}, [n / 7, 1.0]) for n in range(nombre)}


def test_la_recopie_reprend_tout_sur_plusieurs_lots():
    ancienne = _Collection(_passages(1203), {"embedding_model": "m"})
    nouvelle = _Collection()
    assert reprendre(ancienne, nouvelle) == 0
    assert ecarts(ancienne, nouvelle) == ([], [])
    assert nouvelle.count() == 1203
    assert nouvelle.metadata == {"embedding_model": "m"}


def test_les_decimales_au_dela_de_32_bits_ne_comptent_pas():
    """Mesure sur une vraie base : fichier et serveur different de 3e-8, tous passages."""
    texte = _Collection({"a": ("t", {}, [0.1])})
    assert ecarts(texte, _Collection({"a": ("t", {}, [0.10000000149011612])})) == ([], [])
    assert ecarts(texte, _Collection({"a": ("t", {}, [0.1001])})) == ([], ["a"])


def test_une_recopie_interrompue_n_ecrit_que_ce_qui_manque():
    ancienne = _Collection(_passages(5))
    nouvelle = _Collection(_passages(3))
    assert reprendre(ancienne, nouvelle) == 0
    assert nouvelle.ecrits == ["id3", "id4"]


@pytest.mark.parametrize(
    "deja_la",
    [
        pytest.param({"autre": ("x", {}, [0.0, 1.0])}, id="passage inconnu"),
        pytest.param({"id1": ("texte 1", {"page_no": 99}, [1 / 7, 1.0])}, id="passage reingere"),
    ],
)
def test_une_base_deja_remplie_est_refusee_sans_rien_ecrire(deja_la, capsys):
    nouvelle = _Collection(deja_la)
    assert reprendre(_Collection(_passages(5)), nouvelle) == 1
    assert nouvelle.passages == deja_la
    assert "REFUS" in capsys.readouterr().out


def test_deux_modeles_d_embedding_ne_se_melangent_pas():
    nouvelle = _Collection(metadata={"embedding_model": "b"})
    assert reprendre(_Collection(_passages(2), {"embedding_model": "a"}), nouvelle) == 1
    assert nouvelle.passages == {}


def test_un_vecteur_abime_a_l_ecriture_fait_echouer_la_recopie(capsys):
    class _Abime(_Collection):
        def add(self, ids: Any, documents: Any, metadatas: Any, embeddings: Any) -> None:
            super().add(ids, documents, metadatas, [[0.0, 0.0] for _ in ids])

    assert reprendre(_Collection(_passages(3)), _Abime()) == 1
    assert "ECHEC" in capsys.readouterr().out


def test_les_passages_d_un_ancien_contrat_sont_comptes():
    assert a_reingerer(_Collection(_passages(4))) == 4


@pytest.fixture
def ancien_dossier(tmp_path, monkeypatch):
    monkeypatch.setattr(
        vectors, "get_settings", lambda: SimpleNamespace(chroma_ancien_dossier=str(tmp_path))
    )
    return tmp_path


def _client(*collections: _Collection) -> Any:
    return SimpleNamespace(list_collections=lambda: list(collections))


@pytest.mark.parametrize("collections", [(), (_Collection(),)])
def test_une_base_vide_a_cote_de_l_ancienne_est_signalee(ancien_dossier, collections):
    (ancien_dossier / "chroma.sqlite3").touch()
    assert "VIDE" in vectors.ancienne_base_oubliee(_client(*collections))


def test_la_garde_se_tait_quand_il_n_y_a_rien_a_dire(ancien_dossier):
    assert vectors.ancienne_base_oubliee(_client()) == "", "installation neuve"
    (ancien_dossier / "chroma.sqlite3").touch()
    assert vectors.ancienne_base_oubliee(_client(_Collection(_passages(1)))) == "", "base remplie"


def test_le_serveur_et_le_client_ont_la_meme_version_et_les_donnees_sont_dans_data():
    """Un client 0.6.3 echoue face a un serveur 1.x ; un mauvais montage demarre vide."""
    service = yaml.safe_load((RACINE / "docker-compose.yml").read_text())["services"]["chromadb"]
    exigences = (RACINE / "src/docling_service/requirements.txt").read_text().splitlines()
    client = next(ligne for ligne in exigences if ligne.startswith("chromadb==")).split("==")[1]
    assert service["image"].startswith(f"chromadb/chroma:{client}@sha256:")
    assert [volume.split(":")[1] for volume in service["volumes"]] == ["/data"]
    assert "ports" not in service, "ChromaDB n'a pas d'authentification"
