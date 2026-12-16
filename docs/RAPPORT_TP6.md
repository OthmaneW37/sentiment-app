# Rapport de TP6 : conteneuriser l'API et la déployer avec Docker Compose

Auteur : Othmane Moussawi (travail en solo)   Date : 16 décembre 2026

Poste : Windows 11, Intel i5-10300H, 16 Go de RAM, Docker 29.8.2 (WSL 2), Compose 5.6.0.

## 1. Mesures

| Mesure | Valeur | Contrôle |
|---|---|---|
| Contexte envoyé à Docker, build v1 sans .dockerignore | 685,95 Mo, dont 680 Mo de `.venv` | T3 |
| Contexte envoyé à Docker, build v1 avec .dockerignore | 2,38 ko au 2e envoi, 8,81 ko après modification du code | T3 |
| Fichier .env visible dans l'image v1 construite sans .dockerignore (oui/non) | **oui**, avec `.venv` et `.git` | T3 |
| Taille de l'image v1 | 1,73 Go sans .dockerignore, 760 Mo avec | T4 |
| Temps de build v1 à froid (s) | 604 s sans .dockerignore (envoi du contexte 219 s, pip 190 s) | T4 |
| Temps de build v1 après modification de api/main.py (s) | 413 s, dont 325 s de `pip install` refait | T4 |
| Taille de l'image v2 | 590 Mo | T5 |
| Temps de build v2 à froid (s) | 178 s, dont 67 s de pip | T5 |
| Temps de build v2 après modification de api/main.py (s) | 22 à 47 s (4 essais), `pip install` en `CACHED` | T5 |
| Temps de build v2 après modification de requirements-api.txt (s) | 147 s, dont 72 s de pip refait | T5 |
| Taille de l'image v3 (multi-étapes) | 607 Mo | T7 |
| Image de l'interface `sentiment-ui:tp6` | 806 Mo | T9 |

**Comment lire ces temps.**

- Le réseau était lent et irrégulier (0,15 à 0,8 Mo/s). La durée de `pip install` varie donc de 67 à 325 s pour les
  mêmes paquets. Ce qui compte est de savoir si l'étape est refaite ou lue dans le cache.
- BuildKit n'envoie que les fichiers changés depuis le dernier build : les tailles de contexte en ko sont des différences.
- **L'objectif O2 (« rebuild en moins de 5 s ») n'est pas atteint en temps total.** L'installation est bien en cache,
  et la copie du code prend 1,5 à 3 s. Mais un build où rien ne change prend déjà 19 à 30 s : 10 à 19 s d'export de
  l'image, plus la lecture des métadonnées sur Docker Hub. Ce coût fixe vient du poste, pas de l'ordre des couches.

## 2. Test de réception

Sortie complète de `python scripts/smoke_test.py` (contrôle T12) :

```
== Test de réception TP6 ==
1) Démarrage : docker compose up -d --wait --wait-timeout 180 --build
  [OK    ] docker compose up --wait (services healthy)
2) API
  [OK    ] GET /health répond 200 (code 200)
  [OK    ] l'API annonce son modèle ({"status":"OK","model":"tfidf-logreg (models/sentiment.joblib)"})
  [OK    ] POST /predict avis positif (pas NEGATIVE) ({"label":"POSITIVE","score":0.777,"text":"Livraison rapide, produit conforme, tr)
  [OK    ] POST /predict avis négatif (pas POSITIVE) ({"label":"NEGATIVE","score":0.7465,"text":"Produit cassé et service injoignable,)
  [OK    ] POST /predict texte vide refusé (422) (code 422)
3) Interface
  [OK    ] Streamlit répond (/_stcore/health) (code 200)
4) Hygiène de l'image
  [OK    ] l'API ne tourne pas en root (uid 10001)
  [OK    ] aucun .env dans l'image

5) Arrêt : docker compose down

Résultat : 9/9 vérifications réussies
```

Tests : `pytest -q` donne **150 passed, 1 skipped, 4 xfailed**, dont les 20 tests de conformité du TP6. Les 4 « xfail »
sont les erreurs connues du jeu d'or (TP4), et la couverture de `api/` reste à 100 %.

### Autres contrôles

| Contrôle | Observé |
|---|---|
| T6 : utilisateur | `uid=10001(appuser) gid=10001(appuser)` |
| T6 : panne 1, sans volume | `FileNotFoundError: /models/sentiment.joblib absent : lancez python src/train.py`, puis `Application startup failed. Exiting.` |
| T6 : panne 2, serveur sur 127.0.0.1 | `curl: (52) Empty reply from server`, alors que `docker ps` affiche `healthy` |
| T9 : modèle introuvable | `dependency failed to start: container sentiment-app-api-1 is unhealthy` ; `api` en `Restarting (3)`, `ui` en `Created` (jamais démarrée) |
| T9 : interface dans le navigateur | « Livraison rapide, produit conforme, tres satisfait » : avis positif, 71 % |
| T10 : `UVICORN_LOG_LEVEL=warning` | Conteneur recréé sans reconstruire l'image ; les lignes `GET /health` disparaissent |
| T11 : MLflow | Absent de `docker compose ps` sans le profil ; HTTP 200 après 72 s avec `--profile tracking` ; le volume `sentiment-app_mlflow-data` survit à `down` |

La panne 2 montre une limite du `HEALTHCHECK` : la sonde tourne **dans** le conteneur, où `127.0.0.1` répond. « healthy »
prouve que le processus marche, pas qu'il est joignable de l'extérieur. Le test de réception, lui, appelle l'API depuis l'hôte.

## 3. Réponses aux questions

**1. Cache.** Docker réutilise une couche si l'instruction et ses fichiers d'entrée n'ont pas changé, et si toutes les
couches précédentes sont réutilisées. En v1, `COPY . .` vient avant `pip install` : un commentaire dans `api/main.py`
change l'empreinte de cette copie et invalide tout ce qui suit (325 s de pip refaites). En v2, seul
`requirements-api.txt` est copié avant `pip install`, et le code vient après : pip reste `CACHED`. Si je modifie
`requirements-api.txt` en v2, la couche de copie change et l'installation est refaite (72 s de pip, 147 s au total), ce
qui est voulu.

**2. Réseau.** (a) Chaque conteneur a sa propre interface `127.0.0.1`. Le trafic du port publié arrive par l'interface
réseau du conteneur : un serveur lié à `127.0.0.1` ne le reçoit pas (réponse vide, panne 2). `0.0.0.0` écoute sur toutes
les interfaces. Sur mon poste, `127.0.0.1` suffit car le client est sur la même machine. (b) Dans le conteneur `ui`,
`localhost` désigne `ui` lui-même, où rien n'écoute sur 8000. Compose enregistre chaque service sous son nom dans le DNS
du réseau `backend` : `http://api:8000` mène donc au conteneur de l'API.

**3. Multi-étapes.** Non : 607 Mo pour la v3 contre 590 Mo pour la v2. Les dépendances sont des paquets déjà compilés :
l'étape `builder` n'installe aucun outil à laisser derrière elle, et l'environnement virtuel ajoute sa propre copie de
pip. L'essentiel est la couche `/opt/venv` (331 Mo, surtout SciPy, scikit-learn et NumPy), puis l'image de base. Le code de l'API
pèse 41 ko. Deux étapes réduisent fortement la taille quand la construction exige un compilateur, des en-têtes ou Node.js,
inutiles à l'exécution.

**4. Modèle.** Avantages du volume : on change de modèle sans reconstruire l'image, et une même image sert plusieurs
modèles ; l'image ne contient pas d'artefact qui a son propre cycle de vie. Inconvénients : l'image ne suffit plus, il
faut livrer le fichier au bon endroit (panne 1) ; rien ne garantit que le modèle monté a été entraîné avec la version de
scikit-learn de l'image. J'embarquerais le modèle pour un déploiement automatique sur plusieurs machines, où l'on veut
une version unique, testée en bloc, et un retour arrière par simple changement d'étiquette.

**5. Hygiène et secrets.** Risque 1 : fuite. L'image construite en T3 contenait `.env`, donc mes clés d'API, et `.git`,
donc tout l'historique ; toute personne qui récupère l'image peut les lire. Risque 2 : 686 Mo envoyés à chaque build, une
image de 1,73 Go au lieu de 760 Mo, et un `.venv` Windows inutilisable sous Linux. Pour un service externe, je fournirais la
clé à l'exécution : `env_file` hors de Git en développement, secret Compose ou gestionnaire de secrets en production. Je
ne la mettrais jamais dans `ENV` ou `ARG`, que `docker history` affiche.

## 4. Difficultés rencontrées

| Symptôme (message exact) | Cause | Correction |
|---|---|---|
| `ReadTimeoutError: HTTPSConnectionPool(host='files.pythonhosted.org', port=443): Read timed out.` | Réseau très lent pendant l'installation du `.venv` | `pip install --timeout 120 --retries 15` |
| L'API a besoin d'un fichier hors de `api/` | `api/model.py` importe `src/predict.py`, ce que le Dockerfile de l'énoncé ne prévoit pas | `COPY src/predict.py ./src/predict.py` ; `MODEL_PATH` est lu dans `src/predict.py` |
| Dépendance absente de `requirements-api.txt` et `requirements-ui.txt` | Mon API et mon interface utilisent `python-dotenv` | Ligne `python-dotenv==1.0.*` ajoutée aux deux fichiers |
| L'interface doit s'authentifier | Elle appelle `/v1/predict`, protégée par clé depuis le TP2 | `API_KEY` transmise au service `ui` depuis `.env`, sans la clé administrateur |
| `"/models/sentiment.joblib": not found` | Image autonome : `.dockerignore` exclut `models/` | Voir l'extension |

## 5. Extension (facultative) : image autonome

`Dockerfile.autonome` part de `sentiment-api:tp6` et copie le modèle avec `COPY --chown=appuser:appuser`.

La première tentative échoue : `failed to calculate checksum [...] "/models/sentiment.joblib": not found`. Le fichier
existe sur le disque, mais `.dockerignore` l'exclut : il n'est jamais envoyé à Docker. Sans toucher à `.dockerignore`, j'ai
ajouté `Dockerfile.autonome.dockerignore` : BuildKit utilise ce fichier à la place de `.dockerignore` pour ce seul
Dockerfile. Il exclut tout sauf `models/sentiment.joblib`.

```powershell
docker compose build api
docker build -f Dockerfile.autonome -t sentiment-api:autonome .
docker run -d --name autonome -p 8002:8000 sentiment-api:autonome
curl.exe -s http://localhost:8002/health
```

Vérifié : `/health` répond `{"status":"OK",...}`, l'état est `healthy`, aucun montage (`montages=0`), et
`/models/sentiment.joblib` appartient à `appuser`.

## 6. Répartition du travail

| Membre | Contributions |
|---|---|
| Othmane Moussawi | À compléter |
