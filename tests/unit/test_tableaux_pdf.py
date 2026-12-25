"""Les cellules d'un tableau PDF restent separees et rattachees a leur en-tete.

`docling` n'est pas dans le venv du depot. Les deux premiers tests verifient les
reglages avec de faux modules. Le dernier decoupe un vrai tableau : il tourne la
ou `docling_core` est installe (l'image d'extraction) et il est saute ailleurs.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from src.docling_service import extraction, vectors


@pytest.fixture(autouse=True)
def _sans_cache() -> Iterator[None]:
    extraction.get_converter.cache_clear()
    vectors.get_chunker.cache_clear()
    yield
    extraction.get_converter.cache_clear()
    vectors.get_chunker.cache_clear()


def _faux_module(monkeypatch: pytest.MonkeyPatch, nom: str, **contenu: Any) -> None:
    """Pose un faux module, et ses paquets parents, dans `sys.modules`."""
    parties = nom.split(".")
    for i in range(1, len(parties)):
        monkeypatch.setitem(sys.modules, ".".join(parties[:i]), ModuleType(parties[i - 1]))
    module = ModuleType(nom)
    module.__dict__.update(contenu)
    monkeypatch.setitem(sys.modules, nom, module)


def _options(**kwargs: Any) -> SimpleNamespace:
    return SimpleNamespace(**kwargs)


def test_la_structure_des_tables_est_lue_en_mode_precis(monkeypatch: pytest.MonkeyPatch) -> None:
    for nom, contenu in {
        "docling.datamodel.base_models": {"InputFormat": SimpleNamespace(PDF="pdf")},
        "docling.datamodel.pipeline_options": {
            "PdfPipelineOptions": _options,
            "TableStructureOptions": _options,
            "TableFormerMode": SimpleNamespace(FAST="fast", ACCURATE="accurate"),
        },
        "docling.document_converter": {
            "DocumentConverter": _options,
            "PdfFormatOption": _options,
        },
    }.items():
        _faux_module(monkeypatch, nom, **contenu)

    options = extraction.get_converter().format_options["pdf"].pipeline_options  # type: ignore[attr-defined]

    assert options.do_table_structure is True
    assert options.table_structure_options.mode == "accurate"


def test_le_decoupeur_n_emploie_pas_le_decoupage_ligne_a_ligne(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = "docling_core.transforms.chunker"
    _faux_module(monkeypatch, f"{base}.tokenizer.huggingface", HuggingFaceTokenizer=_options)
    _faux_module(monkeypatch, f"{base}.hybrid_chunker", HybridChunker=_options)
    modele = SimpleNamespace(max_seq_length=128, tokenizer=None)
    monkeypatch.setattr(vectors, "get_embedding_model", lambda: modele)

    assert vectors.get_chunker().repeat_table_header is False


@pytest.mark.parametrize("structure", [True, False], ids=["avec-structure", "sans-structure"])
def test_un_tableau_plus_long_que_la_fenetre_garde_ses_cellules_separees(
    monkeypatch: pytest.MonkeyPatch, structure: bool
) -> None:
    pytest.importorskip("docling_core")
    from docling_core.types.doc import DoclingDocument, TableCell, TableData
    from tokenizers import Tokenizer, models, pre_tokenizers
    from transformers import PreTrainedTokenizerFast

    # Un tokenizer sans telechargement : un mot, un token.
    brut = Tokenizer(models.WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
    brut.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer = PreTrainedTokenizerFast(tokenizer_object=brut, unk_token="[UNK]")
    modele = SimpleNamespace(max_seq_length=30, tokenizer=tokenizer)
    monkeypatch.setattr(vectors, "get_embedding_model", lambda: modele)

    lignes = [["Repère", "Désignation", "Fonction"]]
    lignes += [[f"Q{i}", f"TGBT{i}", f"Organe{i}"] for i in range(20)]
    # Sans structure, Docling rend une seule cellule qui porte tout le tableau.
    grille = lignes if structure else [["\n\n".join(c for ligne in lignes for c in ligne)]]
    cellules = [
        TableCell(
            text=texte,
            start_row_offset_idx=r,
            end_row_offset_idx=r + 1,
            start_col_offset_idx=c,
            end_col_offset_idx=c + 1,
            column_header=structure and r == 0,
        )
        for r, ligne in enumerate(grille)
        for c, texte in enumerate(ligne)
    ]
    document = DoclingDocument(name="essai")
    document.add_table(
        data=TableData(num_rows=len(grille), num_cols=len(grille[0]), table_cells=cellules)
    )

    textes = [chunk.text for chunk in vectors.get_chunker().chunk(document)]

    mots = {mot.strip(".,") for texte in textes for mot in texte.split()}
    assert {cellule for ligne in lignes[1:] for cellule in ligne} <= mots
    assert len(textes) > 1, "le tableau doit depasser la fenetre pour que le test prouve"
    if structure:
        assert all(
            any(f"Q{i}, Fonction = Organe{i}" in texte for texte in textes) for i in range(20)
        )
