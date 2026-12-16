"""Interface Streamlit pour interroger le RAG du TP7 et gérer son corpus.

Lancement, depuis la racine du dépôt (l'API doit tourner dans un autre terminal) :
    python -m streamlit run ui\\rag_app.py --server.port 8502

Onglet « Interroger » : appelle l'API FastAPI
    GET  /v1/rag/stats  : état de l'index
    POST /v1/rag/ask    : question -> réponse citée ou abstention
Onglet « Corpus » : ajoute, met à jour ou retire un document de data/corpus,
puis réindexe (par la route POST /v1/rag/ingest si l'API la propose,
sinon par python -m rag.ingest), et revérifie le seuil.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import httpx
import streamlit as st

RACINE = Path(__file__).resolve().parents[1]      # ui/.. = racine du dépôt
CORPUS = RACINE / "data" / "corpus"
FICHIER_ENV = RACINE / ".env"
DELAI_S = 300                # un appel au modèle peut prendre plus d'une minute sur un processeur
DELAI_INGESTION_S = 900      # réindexer tout le corpus peut prendre plusieurs minutes


# ---------------------------------------------------------------------------
# Appels à l'API
# ---------------------------------------------------------------------------

def lire_stats(api: str) -> dict:
    r = httpx.get(f"{api}/v1/rag/stats", timeout=10)
    r.raise_for_status()
    return r.json()


def champs_de_la_route(api: str, chemin: str) -> set[str] | None:
    """Champs du corps JSON accepté par POST <chemin>, lus dans /openapi.json.

    None : la route n'existe pas (ou l'API est injoignable).
    Ensemble vide : la route existe mais n'attend pas de corps.
    """
    try:
        spec = httpx.get(f"{api}/openapi.json", timeout=10).json()
    except Exception:
        return None
    operation = spec.get("paths", {}).get(chemin, {}).get("post")
    if operation is None:
        return None
    schema = (operation.get("requestBody", {}).get("content", {})
              .get("application/json", {}).get("schema"))
    if not schema:
        return set()
    if "$ref" in schema:
        schema = spec.get("components", {}).get("schemas", {}).get(schema["$ref"].split("/")[-1], {})
    return set(schema.get("properties", {}))


def poser(api: str, corps: dict) -> dict:
    r = httpx.post(f"{api}/v1/rag/ask", json=corps, timeout=DELAI_S)
    r.raise_for_status()
    return r.json()


# ---------------------------------------------------------------------------
# Corpus : vérification, réindexation, seuil
# ---------------------------------------------------------------------------

def environnement_python() -> dict:
    return {**os.environ, "PYTHONIOENCODING": "utf-8"}


def tp_du_nom(nom: str) -> str:
    m = re.search(r"TP\d+", nom)
    return m.group(0) if m else "AUTRE"


def alertes_document(nom: str, texte: str) -> list[str]:
    """Les mêmes contrôles que ajouter_document.ps1."""
    alertes = []
    if not re.search(r"(?m)^#{1,3} ", texte):
        alertes.append("Aucun titre (#, ##, ###) : le document sera découpé sans sections, les citations seront moins précises.")
    if tp_du_nom(nom) == "AUTRE":
        alertes.append("Pas de numéro de TP dans le nom : la métadonnée tp vaudra AUTRE, et le filtre par TP ne le trouvera pas.")
    if "<!--" in texte:
        alertes.append("Le document contient des commentaires HTML. Ils seront retirés à l'ingestion ; "
                       "vérifier qu'ils ne cachent pas d'instructions (injection, T8).")
    return alertes


def reindexer(api: str, vider: bool) -> tuple[bool, str, bool]:
    """Réindexe le corpus. Renvoie (succès, compte rendu, redémarrage de l'API nécessaire).

    1. Si l'API propose POST /v1/rag/ingest (et accepte « vider » quand il le faut),
       c'est elle qui réindexe : elle voit le nouvel index sans redémarrer.
    2. Sinon, python -m rag.ingest est lancé dans un processus séparé :
       l'API devra être redémarrée, car elle n'ouvre l'index qu'au démarrage.
    """
    repli = ""
    champs = champs_de_la_route(api, "/v1/rag/ingest")
    if champs is not None and (not vider or "vider" in champs):
        corps = {"vider": vider} if "vider" in champs else None
        try:
            r = httpx.post(f"{api}/v1/rag/ingest", json=corps, timeout=DELAI_INGESTION_S)
            r.raise_for_status()
            return True, "Réindexé par l'API (POST /v1/rag/ingest) :\n" + json.dumps(r.json(), ensure_ascii=False, indent=2), False
        except Exception as e:
            repli = f"La route POST /v1/rag/ingest a échoué ({e}) : repli sur python -m rag.ingest.\n\n"

    commande = [sys.executable, "-m", "rag.ingest"] + (["--vider"] if vider else [])
    p = subprocess.run(commande, cwd=RACINE, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=environnement_python(), timeout=DELAI_INGESTION_S)
    sortie = p.stdout.strip()
    if p.returncode != 0:
        sortie += "\n" + p.stderr.strip()
    return p.returncode == 0, repli + "$ python " + " ".join(commande[1:]) + "\n" + sortie, True


def verifier_seuil() -> tuple[float | None, float | None, str]:
    """Lance la recherche seule sur le jeu d'évaluation et compare RAG_SEUIL à score_top_min_in."""
    p = subprocess.run([sys.executable, "-m", "rag.eval", "--recherche"], cwd=RACINE,
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=environnement_python(), timeout=DELAI_INGESTION_S)
    metriques = "\n".join(ligne for ligne in p.stdout.splitlines()
                          if ligne.startswith(("rappel@k", "score_top_min_in", "score_top_max_out")))
    m = re.search(r"score_top_min_in\s+([\d.]+)", p.stdout)
    min_in = float(m.group(1)) if m else None
    seuil = None
    if FICHIER_ENV.exists():
        s = re.search(r"(?m)^RAG_SEUIL=([\d.]+)", FICHIER_ENV.read_text(encoding="utf-8-sig", errors="replace"))
        seuil = float(s.group(1)) if s else None
    if not metriques:
        metriques = (p.stdout + "\n" + p.stderr).strip()[-2000:]
    return min_in, seuil, metriques


def memoriser_compte_rendu(titre: str, succes: bool, rapport: str, redemarrer: bool, alertes: list[str] | None = None) -> None:
    st.session_state.compte_rendu = {"titre": titre, "succes": succes, "rapport": rapport,
                                     "redemarrer": redemarrer, "alertes": alertes or []}


def ajouter_document(api: str, nom: str, contenu: bytes, remplacer: bool) -> None:
    nom = Path(nom).name                           # jamais de chemin : seulement un nom de fichier
    if Path(nom).suffix.lower() != ".md":
        st.error("Le corpus n'accepte que des fichiers Markdown (.md). Convertissez d'abord le document.")
        return
    try:
        texte = contenu.decode("utf-8-sig")
    except UnicodeDecodeError:
        st.error("Le fichier n'est pas en UTF-8 : réenregistrez-le en UTF-8, puis recommencez.")
        return
    destination = CORPUS / nom
    existait = destination.exists()
    if existait and not remplacer:
        st.error(f"{nom} existe déjà dans data/corpus. Cochez « Remplacer » pour le mettre à jour.")
        return

    alertes = alertes_document(nom, texte)
    destination.write_bytes(contenu)
    with st.spinner("Réindexation du corpus (souvent 1 à 3 minutes)..."):
        succes, rapport, redemarrer = reindexer(api, vider=existait)
    action = "mis à jour" if existait else "ajouté"
    memoriser_compte_rendu(f"{nom} {action} dans data/corpus", succes, rapport, redemarrer, alertes)
    st.rerun()


# ---------------------------------------------------------------------------
# Affichage d'une réponse
# ---------------------------------------------------------------------------

def afficher(question: str, resultat: dict) -> None:
    answer = resultat.get("answer", {})
    abstention = answer.get("hors_corpus", False)

    st.markdown(f"**Question :** {question}")
    if abstention:
        st.warning(answer.get("reponse", ""), icon="🚫")
    else:
        st.success(answer.get("reponse", ""), icon="✅")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Abstention", "oui" if abstention else "non")
    c2.metric("Modèle appelé", "oui" if resultat.get("llm_appele") else "non (seuil)")
    c3.metric("Citations rejetées", resultat.get("citations_rejetees", 0))
    latence = resultat.get("latence_s")
    c4.metric("Latence", f"{latence:.1f} s" if isinstance(latence, (int, float)) else "n.d.")
    st.caption(f"Confiance déclarée par le modèle : {answer.get('confiance', 'n.d.')} "
               "(une valeur donnée par le modèle, pas une mesure)")

    citations = answer.get("citations", [])
    st.subheader(f"Citations vérifiées par le code ({len(citations)})")
    if not citations:
        st.write("Aucune citation.")
    for c in citations:
        st.markdown(f"**{c.get('source', '?')}**, section « {c.get('section', '?')} »")
        st.code(c.get("extrait", ""), language=None)

    sources = resultat.get("sources", [])
    st.subheader(f"Passages retrouvés ({len(sources)})")
    if sources:
        st.dataframe(
            sources,
            hide_index=True,
            column_config={
                "score": st.column_config.ProgressColumn(
                    "score", min_value=0.0, max_value=1.0, format="%.2f"
                ),
            },
        )
        st.caption("Le modèle n'a lu que ces passages. Un score se compare aux autres, il ne se lit jamais seul.")

    st.caption("JSON complet renvoyé par l'API (cliquer pour déplier) :")
    st.json(resultat, expanded=False)


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------

st.set_page_config(page_title="RAG du cours", page_icon="📚", layout="wide")
st.title("Assistant du cours (RAG local)")

if "historique" not in st.session_state:
    st.session_state.historique = []

with st.sidebar:
    st.header("Connexion")
    api = st.text_input("Adresse de l'API", os.getenv("API_URL", "http://localhost:8000")).rstrip("/")
    try:
        stats = lire_stats(api)
        st.success("API joignable")
        st.metric("Chunks dans l'index", stats.get("chunks", "?"))
        st.write(f"Modèle : `{stats.get('modele_llm', '?')}`")
        st.write(f"Local : `{stats.get('local', '?')}`")
        if stats.get("chunks") == 0:
            st.error("Index vide : lancer python -m rag.ingest, puis redémarrer l'API.")
    except Exception:
        st.error("API injoignable. Dans un autre terminal : uvicorn api.main:app --port 8000")

    champs = champs_de_la_route(api, "/v1/rag/ask") or {"question"}
    options = {}
    if "tp" in champs:
        tp = st.text_input("Limiter à un TP (ex. TP7), vide = tous", "")
        if tp.strip():
            options["tp"] = tp.strip()
    if "k" in champs:
        options["k"] = st.slider("Nombre de passages (k)", 1, 8, 4)

    if st.session_state.historique and st.button("Effacer l'historique"):
        st.session_state.historique = []

onglet_questions, onglet_corpus = st.tabs(["Interroger", "Corpus"])

# --- Onglet « Interroger » --------------------------------------------------
with onglet_questions:
    with st.form("question"):
        question = st.text_area("Votre question", placeholder="Quelle commande télécharge le modèle de langage ?")
        envoyer = st.form_submit_button("Interroger")

    if envoyer:
        if len(question.strip()) < 3:
            st.error("La question doit contenir au moins 3 caractères (l'API répondrait 422).")
        else:
            with st.spinner("Recherche des passages, puis réponse du modèle (souvent 20 à 60 s)..."):
                try:
                    resultat = poser(api, {"question": question.strip(), **options})
                    st.session_state.historique.insert(0, (question.strip(), resultat))
                except httpx.ConnectError:
                    st.error("API injoignable. Dans un autre terminal : uvicorn api.main:app --port 8000")
                except httpx.ReadTimeout:
                    st.error(f"Pas de réponse en {DELAI_S} s : Ollama est peut-être occupé ou arrêté.")
                except httpx.HTTPStatusError as e:
                    st.error(f"L'API a répondu {e.response.status_code} : {e.response.text[:300]}")

    if st.session_state.historique:
        derniere_q, dernier_r = st.session_state.historique[0]
        afficher(derniere_q, dernier_r)

        if len(st.session_state.historique) > 1:
            st.divider()
            st.subheader("Questions précédentes")
            for q, r in st.session_state.historique[1:]:
                etat = "abstention" if r.get("answer", {}).get("hors_corpus") else "réponse"
                with st.expander(f"{q}  ({etat})"):
                    afficher(q, r)

# --- Onglet « Corpus » ------------------------------------------------------
with onglet_corpus:
    compte_rendu = st.session_state.pop("compte_rendu", None)
    if compte_rendu:
        for alerte in compte_rendu["alertes"]:
            st.warning(alerte)
        if compte_rendu["succes"]:
            st.success(compte_rendu["titre"] + " : réindexation terminée.")
        else:
            st.error(compte_rendu["titre"] + " : la réindexation a échoué (voir le compte rendu).")
        st.code(compte_rendu["rapport"], language=None)
        if compte_rendu["redemarrer"]:
            st.warning("L'index a été reconstruit hors de l'API : redémarrez-la (Ctrl+C dans son terminal, "
                       "puis uvicorn api.main:app --port 8000) pour qu'elle voie les changements.")
        else:
            st.info("L'API a réindexé elle-même. Si le nombre de chunks de la barre latérale n'a pas changé, redémarrez-la.")
        st.info("Étape suivante : revérifier le seuil (bas de cet onglet), car un nouveau document change les scores.")

    if not CORPUS.is_dir():
        st.error(f"Dossier introuvable : {CORPUS}. Placez rag_app.py dans le dossier ui du dépôt.")
        st.stop()

    fichiers = sorted(CORPUS.glob("*.md"))
    st.subheader(f"Documents du corpus ({len(fichiers)})")
    st.dataframe(
        [{"fichier": f.name, "tp": tp_du_nom(f.name), "taille (ko)": round(f.stat().st_size / 1024, 1)} for f in fichiers],
        hide_index=True,
    )

    st.subheader("Ajouter ou mettre à jour une ressource")
    st.caption("Tout document ajouté sera lu par le modèle : n'ajoutez que des sources fiables (leçon du T8). "
               "Format Markdown (.md), en UTF-8, avec des titres et le numéro de TP dans le nom.")
    televerse = st.file_uploader("Choisir un document (.md)", type=["md"])
    chemin_local = st.text_input("ou chemin d'un fichier .md sur ce poste",
                                 placeholder=r"C:\\chemin\TP5_enonce.md", key="chemin_local")
    remplacer = st.checkbox("Remplacer le document s'il existe déjà (l'index sera reconstruit entièrement)", key="remplacer")
    if st.button("Ajouter et réindexer", type="primary", key="ajouter"):
        if televerse is not None:
            ajouter_document(api, televerse.name, televerse.getvalue(), remplacer)
        elif chemin_local.strip():
            chemin = Path(chemin_local.strip().strip('"'))
            if chemin.is_file():
                ajouter_document(api, chemin.name, chemin.read_bytes(), remplacer)
            else:
                st.error(f"Fichier introuvable : {chemin}")
        else:
            st.error("Choisissez un fichier ou indiquez son chemin.")

    st.subheader("Retirer une ressource")
    if fichiers:
        a_retirer = st.selectbox("Document à retirer", [f.name for f in fichiers], key="a_retirer")
        confirme = st.checkbox(f"Je confirme le retrait de {a_retirer} (l'index sera reconstruit entièrement)", key="confirme")
        if st.button("Retirer et réindexer", disabled=not confirme, key="retirer"):
            (CORPUS / a_retirer).unlink()
            with st.spinner("Reconstruction de l'index (souvent 1 à 3 minutes)..."):
                succes, rapport, redemarrer = reindexer(api, vider=True)
            memoriser_compte_rendu(f"{a_retirer} retiré de data/corpus", succes, rapport, redemarrer)
            st.rerun()
    else:
        st.write("Le corpus est vide.")

    st.subheader("Revérifier le seuil")
    st.caption("Lance python -m rag.eval --recherche (recherche seule, sans le modèle de langage) "
               "et vérifie que RAG_SEUIL reste sous score_top_min_in.")
    if st.button("Revérifier le seuil", key="verifier_seuil"):
        with st.spinner("Recherche sur le jeu d'évaluation..."):
            min_in, seuil, metriques = verifier_seuil()
        st.code(metriques, language=None)
        if min_in is None or seuil is None:
            st.warning("Impossible de lire score_top_min_in ou RAG_SEUIL : comparez-les à la main.")
        elif seuil < min_in:
            st.success(f"RAG_SEUIL ({seuil:.2f}) est sous score_top_min_in ({min_in:.2f}) : "
                       "aucune vraie question n'est refusée. Rien à changer.")
        else:
            st.warning(f"RAG_SEUIL ({seuil:.2f}) n'est pas sous score_top_min_in ({min_in:.2f}) : "
                       f"de vraies questions seraient refusées. Mettez RAG_SEUIL={min_in - 0.02:.2f} dans .env, "
                       "puis redémarrez l'API.")
