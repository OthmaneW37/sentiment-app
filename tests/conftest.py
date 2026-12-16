import importlib.util
import os
from pathlib import Path

import pytest

# Les tests de l'API de sentiment ne chargent pas le RAG, même si .env contient RAG_ACTIF=1 ;
# test_rag_branchement.py l'active lui-même, avec un faux pipeline.
os.environ["RAG_ACTIF"] = "0"
# test_rag.py exige ChromaDB et un modèle d'embedding : ignoré là où ils ne sont pas installés (CI).
collect_ignore = [] if importlib.util.find_spec("chromadb") else ["test_rag.py"]

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def root() -> Path:
    return ROOT


@pytest.fixture(scope="session")
def cadrage_dir(root: Path) -> Path:
    return root / "docs" / "cadrage"
