"""Tests des documents de l'essai isole (`essai/creer_les_documents.py`)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

from src.pipeline.sources import CleaningOptions, load_sources

SCRIPT = Path(__file__).resolve().parents[2] / "essai" / "creer_les_documents.py"


def _module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("creer_les_documents", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["creer_les_documents"] = module
    spec.loader.exec_module(module)
    return module


def test_les_documents_couvrent_les_trois_sources_et_ne_varient_pas(tmp_path: Path) -> None:
    """Deux creations rendent les memes octets : deux essais se comparent."""
    module = _module()
    une = module.ecrire_les_documents(tmp_path / "une")
    autre = module.ecrire_les_documents(tmp_path / "autre")

    assert [c.read_bytes() for c in une] == [c.read_bytes() for c in autre]
    for source in load_sources():
        assert source.discover(tmp_path / "une")[0], source.name

    images = [c.read_bytes() for c in une if c.name == "image.png"]
    assert len(images) == 2 and images[0] != images[1]
    # En dessous de ce seuil, le nettoyage n'exporte pas l'image du HTML.
    assert len(module.creer_un_png(50, 900, 500)) > CleaningOptions().max_data_uri_bytes
