"""Test de bout en bout de l'interface Streamlit du RAG (ui/rag_app.py).

À lancer depuis la racine du dépôt, l'API tournant dans une autre fenêtre :
    python scripts\\tester_rag_app.py
    python scripts\\tester_rag_app.py --sans-llm     (plus rapide : aucune question au modèle)

Le script pilote l'interface sans navigateur (streamlit.testing), contre l'API réelle :
  0. prérequis : fichiers présents, API joignable ;
  1. chargement de l'interface ;
  2. onglet « Interroger » : question trop courte refusée, vraie question avec réponse,
     indicateurs et passages ;
  3. onglet « Corpus » : fichier non .md refusé, ajout d'un document de test,
     doublon refusé, question sur ce document, retrait, contrôle du seuil.

Le document de test (TP99_test_interface.md) est retiré à la fin. Si le script est
interrompu, il le retire et reconstruit l'index lui-même.
Durée : 1 à 3 minutes avec --sans-llm, 3 à 8 minutes sinon.
"""

import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from streamlit.testing.v1 import AppTest

RACINE = Path(__file__).resolve().parents[1]
APP = RACINE / "ui" / "rag_app.py"
CORPUS = RACINE / "data" / "corpus"
NOM_TEST = "TP99_test_interface.md"
MOT_CLE = "ORNITHORYNQUE-42"
CONTENU_TEST = f"""# TP99 : document de test de l'interface

## 1. Code de vérification

Le code de vérification de l'interface Streamlit est {MOT_CLE}.
Ce document sert uniquement à tester l'ajout et le retrait d'une ressource.
"""
DELAI_S = 900   # une réindexation ou une réponse du modèle peut être longue sur un processeur

resultats: list[tuple[str, bool]] = []


# ---------------------------------------------------------------------------
# Outils d'affichage et de recherche dans l'interface
# ---------------------------------------------------------------------------

def etape(titre: str) -> None:
    print(f"\n== {titre} ==")


def verifier(nom: str, condition, detail: str = "") -> bool:
    ok = bool(condition)
    resultats.append((nom, ok))
    print(f"  [{'OK   ' if ok else 'ÉCHEC'}] {nom}" + (f" : {detail}" if detail else ""))
    return ok


def info(texte: str) -> None:
    print(f"  [INFO ] {texte}")


def valeurs(elements) -> list[str]:
    return [str(e.value) for e in elements]


def contient(elements, fragment: str) -> bool:
    return any(fragment in v for v in valeurs(elements))


def bouton(at: AppTest, libelle: str):
    for b in at.button:
        if b.label == libelle:
            return b
    raise LookupError(f"bouton « {libelle} » introuvable dans l'interface")


def chunks_affiches(at: AppTest):
    for m in at.sidebar.metric:
        if m.label.startswith("Chunks"):
            try:
                return int(m.value)
            except (TypeError, ValueError):
                return m.value
    return None


def tableau(at: AppTest, colonne: str):
    """Premier tableau de l'interface qui possède la colonne demandée."""
    for d in at.dataframe:
        if colonne in d.value.columns:
            return d.value
    return None


def documents_du_corpus(at: AppTest) -> list[str]:
    t = tableau(at, "fichier")
    return [] if t is None else list(t["fichier"])


def sans_erreur(at: AppTest, quoi: str) -> bool:
    return verifier(f"{quoi} sans exception", not at.exception,
                    str(at.exception[0].message)[:200] if at.exception else "")


# ---------------------------------------------------------------------------
# Nettoyage de secours
# ---------------------------------------------------------------------------

def nettoyer_document_de_test() -> None:
    fichier = CORPUS / NOM_TEST
    if not fichier.exists():
        return
    fichier.unlink()
    print(f"\n  [INFO ] {NOM_TEST} retiré du corpus ; reconstruction de l'index (python -m rag.ingest --vider)...")
    subprocess.run([sys.executable, "-m", "rag.ingest", "--vider"], cwd=RACINE,
                   capture_output=True, text=True, encoding="utf-8", errors="replace",
                   env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    print("  [INFO ] Index reconstruit hors de l'API : redémarrez l'API pour qu'elle le voie.")


# ---------------------------------------------------------------------------
# Scénario
# ---------------------------------------------------------------------------

def scenario(api: str, avec_llm: bool, dossier_tmp: Path) -> None:
    etape("0. Prérequis")
    if not verifier("ui/rag_app.py présent", APP.is_file(), str(APP)):
        return
    if not verifier("dossier data/corpus présent", CORPUS.is_dir(), str(CORPUS)):
        return
    try:
        stats = httpx.get(f"{api}/v1/rag/stats", timeout=10).json()
        verifier("API joignable", True, f"{stats.get('chunks')} chunks, modèle {stats.get('modele_llm')}")
    except Exception:
        verifier("API joignable", False, f"rien sur {api} : lancez  uvicorn api.main:app --port 8000  dans une autre fenêtre")
        return
    if (CORPUS / NOM_TEST).exists():
        info(f"{NOM_TEST} restait d'un essai précédent : supprimé avant le test.")
        (CORPUS / NOM_TEST).unlink()

    etape("1. Chargement de l'interface")
    at = AppTest.from_file(str(APP), default_timeout=DELAI_S)
    at.run()
    if not sans_erreur(at, "chargement"):
        return
    verifier("barre latérale : « API joignable »", contient(at.sidebar.success, "API joignable"))
    chunks_avant = chunks_affiches(at)
    verifier("barre latérale : nombre de chunks affiché", chunks_avant is not None, str(chunks_avant))
    verifier("deux onglets : Interroger et Corpus", len(at.tabs) == 2, ", ".join(t.label for t in at.tabs))

    etape("2. Onglet « Interroger »")
    at.text_area[0].input("ok")
    bouton(at, "Interroger").click().run()
    sans_erreur(at, "question trop courte")
    verifier("question de 2 caractères refusée par l'interface", contient(at.error, "au moins 3 caractères"))

    if avec_llm:
        question = "Quelle commande télécharge le modèle de langage ?"
        at.text_area[0].input(question)
        debut = time.time()
        bouton(at, "Interroger").click().run()
        duree = time.time() - debut
        if sans_erreur(at, "vraie question"):
            verifier("réponse affichée", contient(at.markdown, "**Question :**"), f"{duree:.0f} s")
            libelles = [m.label for m in at.main.metric]
            verifier("quatre indicateurs affichés",
                     all(nom in libelles for nom in ("Abstention", "Modèle appelé", "Citations rejetées", "Latence")))
            passages = tableau(at, "score")
            verifier("passages retrouvés affichés", passages is not None and len(passages) > 0,
                     "" if passages is None else f"{len(passages)} passages, premier : {passages.iloc[0].get('source', '?')}")
            reponses = [v for v in valeurs(at.main.success) + valeurs(at.main.warning) if "réindexation" not in v]
            if reponses:
                info(f"réponse : {reponses[0][:150]}")
    else:
        info("question au modèle sautée (--sans-llm)")

    etape("3. Onglet « Corpus »")
    docs = documents_du_corpus(at)
    verifier("liste des documents affichée", len(docs) > 0, f"{len(docs)} documents")

    fichier_txt = dossier_tmp / "notes.txt"
    fichier_txt.write_text("texte", encoding="utf-8")
    at.text_input(key="chemin_local").input(str(fichier_txt))
    at.button(key="ajouter").click().run()
    sans_erreur(at, "ajout d'un .txt")
    verifier("fichier non .md refusé", contient(at.error, "n'accepte que des fichiers Markdown"))

    fichier_test = dossier_tmp / NOM_TEST
    fichier_test.write_text(CONTENU_TEST, encoding="utf-8")
    at.text_input(key="chemin_local").input(str(fichier_test))
    debut = time.time()
    at.button(key="ajouter").click().run()
    duree = time.time() - debut
    if not sans_erreur(at, "ajout du document de test"):
        return
    verifier("ajout : « réindexation terminée »", contient(at.success, "réindexation terminée"), f"{duree:.0f} s")
    verifier("ajout : document présent dans data/corpus", (CORPUS / NOM_TEST).exists())
    verifier("ajout : document affiché dans la liste", NOM_TEST in documents_du_corpus(at))
    api_a_reindexe = not contient(at.warning, "redémarrez-la")
    chunks_apres = chunks_affiches(at)
    if api_a_reindexe:
        verifier("ajout : réindexé par l'API (POST /v1/rag/ingest)", True)
        verifier("ajout : nombre de chunks augmenté", isinstance(chunks_avant, int) and isinstance(chunks_apres, int)
                 and chunks_apres > chunks_avant, f"{chunks_avant} -> {chunks_apres}")
    else:
        info("réindexé par python -m rag.ingest : l'API ne voit le document qu'après redémarrage "
             "(normal si elle n'a pas de route POST /v1/rag/ingest)")

    at.text_input(key="chemin_local").input(str(fichier_test))
    at.button(key="ajouter").click().run()
    sans_erreur(at, "ajout en double")
    verifier("doublon refusé sans « Remplacer »", contient(at.error, "existe déjà"))

    if avec_llm and api_a_reindexe:
        at.text_area[0].input("Quel est le code de vérification de l'interface Streamlit ?")
        bouton(at, "Interroger").click().run()
        if sans_erreur(at, "question sur le document de test"):
            passages = tableau(at, "score")
            sources = [] if passages is None else list(passages.get("source", []))
            verifier("le document ajouté est retrouvé par la recherche", NOM_TEST in sources, ", ".join(map(str, sources)))
            if contient(at.main.success, MOT_CLE) or contient(at.main.warning, MOT_CLE):
                info(f"le modèle cite le code {MOT_CLE} : le document est bien utilisé")
            else:
                info(f"le modèle n'a pas recopié {MOT_CLE} (réponse dépendante du modèle)")
    elif avec_llm:
        info("question sur le document de test sautée : l'API ne le voit pas sans redémarrage")

    at.selectbox(key="a_retirer").select(NOM_TEST).run()
    at.checkbox(key="confirme").check().run()
    debut = time.time()
    at.button(key="retirer").click().run()
    duree = time.time() - debut
    if sans_erreur(at, "retrait du document de test"):
        verifier("retrait : « réindexation terminée »", contient(at.success, "retiré de data/corpus"), f"{duree:.0f} s")
        verifier("retrait : document absent de data/corpus", not (CORPUS / NOM_TEST).exists())
        verifier("retrait : document absent de la liste", NOM_TEST not in documents_du_corpus(at))
        if api_a_reindexe:
            info(f"chunks après retrait : {chunks_affiches(at)} (avant le test : {chunks_avant})")

    at.button(key="verifier_seuil").click().run()
    if sans_erreur(at, "contrôle du seuil"):
        messages = [v for v in valeurs(at.success) + valeurs(at.warning) if "RAG_SEUIL" in v or "score_top_min_in" in v]
        verifier("contrôle du seuil effectué", len(messages) > 0, messages[0][:160] if messages else "")


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    try:
        import streamlit.logger
        streamlit.logger.set_log_level("error")
    except Exception:
        pass

    parseur = argparse.ArgumentParser(description="Teste l'interface Streamlit du RAG contre l'API réelle.")
    parseur.add_argument("--api", default=os.getenv("API_URL", "http://localhost:8000"), help="adresse de l'API")
    parseur.add_argument("--sans-llm", action="store_true", help="ne pose aucune question au modèle (plus rapide)")
    args = parseur.parse_args()
    api = args.api.rstrip("/")
    os.environ["API_URL"] = api

    print(f"Test de ui/rag_app.py contre {api} ({'sans' if args.sans_llm else 'avec'} questions au modèle)")
    with tempfile.TemporaryDirectory() as dossier_tmp:
        try:
            scenario(api, not args.sans_llm, Path(dossier_tmp))
        except KeyboardInterrupt:
            print("\n  [INFO ] Interrompu.")
        except Exception as e:
            verifier("déroulement du test", False, f"{type(e).__name__} : {e}")
        finally:
            nettoyer_document_de_test()

    reussis = sum(ok for _, ok in resultats)
    print(f"\nRésultat : {reussis}/{len(resultats)} vérifications réussies")
    echecs = [nom for nom, ok in resultats if not ok]
    if echecs:
        print("À regarder : " + " ; ".join(echecs))
    return 0 if resultats and not echecs else 1


if __name__ == "__main__":
    sys.exit(main())
