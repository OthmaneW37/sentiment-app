"""TP7 : règle de vérification des citations, sans index ni modèle de langage."""
import pytest

pytest.importorskip("chromadb")

from rag.generate import verifier_citations  # noqa: E402
from rag.retrieve import Hit  # noqa: E402
from rag.schemas import RagAnswer  # noqa: E402
from rag.structured import schema_strict  # noqa: E402

PASSAGE = "| Premier appel **très lent** | le modèle se charge en mémoire |"


def verifier(extrait: str, source: str = "a.md"):
    hit = Hit(texte=PASSAGE, source="a.md", section="1", tp="TP7", score=0.8)
    reponse = RagAnswer(reponse="r", confiance=0.9, citations=[{"source": source, "extrait": extrait}])
    return verifier_citations(reponse, [hit])


def test_balisage_markdown_ignore():
    reponse, rejetees = verifier("Premier appel très lent : le modèle se charge en mémoire")
    assert not rejetees and not reponse.hors_corpus


@pytest.mark.parametrize("extrait", [
    "Premier appel très rapide : le modèle se charge en mémoire",  # un mot changé
    "le modèle se charge en mémoire, premier appel très lent",      # ordre changé
    "| ** |",                                                       # aucun mot
])
def test_texte_different_rejete(extrait):
    reponse, rejetees = verifier(extrait)
    assert len(rejetees) == 1 and reponse.hors_corpus


def test_mauvaise_source_rejetee():
    assert verifier("Premier appel très lent", source="b.md")[0].hors_corpus


def test_schema_strict_rend_tout_obligatoire():
    assert set(schema_strict(RagAnswer)["required"]) == {"reponse", "citations", "confiance", "hors_corpus"}
