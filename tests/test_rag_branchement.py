"""TP7 : le RAG branché dans api/main.py, sans ChromaDB ni modèle (faux pipeline)."""
import importlib
import sys
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

ABSTENTION = {"reponse": "Hors du cours.", "citations": [], "confiance": 0.0, "hors_corpus": True}


class FauxPipeline:
    def __init__(self):
        self.llm = SimpleNamespace(config=SimpleNamespace(model="faux", is_local=True))
        self.retriever = SimpleNamespace(col=SimpleNamespace(name="cours", count=lambda: 3), emb=None)

    def ask(self, question, k=4, tp=None):
        hits = [{"source": "TP6_enonce.md", "section": "1", "score": 0.456, "texte": "t"}]
        return {"answer": ABSTENTION, "hits": hits, "citations_rejetees": 0, "llm_appele": False}


@pytest.fixture
def app_rag(monkeypatch):
    """Recharge api.main avec RAG_ACTIF=1, puis le remet dans son état normal."""
    import api.main

    monkeypatch.setenv("RAG_ACTIF", "1")
    monkeypatch.setitem(sys.modules, "rag.generate", SimpleNamespace(RagPipeline=FauxPipeline))
    monkeypatch.setitem(sys.modules, "rag.ingest",
                        SimpleNamespace(ingerer=lambda col, emb: {"a.md": {"chunks": 3, "tronques": 0}}))
    yield importlib.reload(api.main).app
    monkeypatch.undo()
    importlib.reload(api.main)


def test_routes_rag_et_sentiment_cohabitent(app_rag):
    with TestClient(app_rag) as c:
        assert c.get("/health").status_code == 200
        assert c.get("/v1/rag/stats").json() == {
            "collection": "cours", "chunks": 3, "modele_llm": "faux", "local": True}
        r = c.post("/v1/rag/ask", json={"question": "Quelle est la capitale ?"}).json()
        assert r["answer"]["hors_corpus"] and r["sources"][0]["score"] == 0.46
        assert c.post("/v1/rag/ingest").json()["total"] == 3


def test_question_trop_courte_422_au_format_v1(app_rag):
    with TestClient(app_rag) as c:
        r = c.post("/v1/rag/ask", json={"question": "ok"})
    assert r.status_code == 422 and r.json()["erreur"]["code"] == "ENTREE_INVALIDE"


def test_rag_non_initialise_503(app_rag):
    r = TestClient(app_rag).post("/v1/rag/ask", json={"question": "une question"})  # sans lifespan
    assert r.status_code == 503


def test_rag_absent_par_defaut():
    import api.main

    assert not any(r.path.startswith("/v1/rag") for r in api.main.app.routes)
