# Rapport du TP 8 : orchestrer un entraînement avec Kubeflow Pipelines

Binôme : Othmane Moussawi (travail en solo) · Date : 23 décembre 2026

Environnement : Docker Desktop (`29.8.2 linux`) · image `tp8-kfp` (`python:3.12-slim`, `kfp==2.18.3`, `pandas==3.1.2`, `scikit-learn==1.10.0`, `joblib==1.6.0`).

---

## T1 : sortie du pipeline au seuil 0,80

Commande exécutée depuis `tp8/` :

```powershell
docker run --rm -v "${PWD}:/app" tp8-kfp python lancer.py
```

Sortie obtenue :

```text
train : 217 avis, test : 73 avis
17:38:37.284 - INFO - Task 'preparer' finished with status SUCCESS
ngram_max = 1 : F1 macro = 0.8445
17:38:41.089 - INFO - Task 'entrainer' finished with status SUCCESS
ngram_max = 2 : F1 macro = 0.8368
17:38:43.877 - INFO - Task 'entrainer' finished with status SUCCESS
ngram_max = 3 : F1 macro = 0.7693
17:38:46.428 - INFO - Task 'entrainer' finished with status SUCCESS
Meilleur F1 : 0.8445
17:38:47.332 - INFO - Task 'choisir' finished with status SUCCESS
Modèle promu (F1 = 0.8445)
17:38:48.042 - INFO - Task 'promouvoir' finished with status SUCCESS
17:38:48.053 - INFO - Pipeline 'sentiment-app' finished with status SUCCESS
Durée : 15.6 s (seuil 0.8, cache inactif)
```

Les trois scores F1 macro (`0.8445`, `0.8368`, `0.7693`) correspondent exactement à ceux du TP 5. Le modèle retenu (`ngram_max = 1`) est copié dans l'artefact `champion` sous `local_outputs/sentiment-app-.../promouvoir/champion`.

---

## T2 : graphe (DAG) lu dans `pipeline.yaml`

Compilation effectuée sans exécuter aucune étape :

```powershell
docker run --rm -v "${PWD}:/app" tp8-kfp python pipeline.py
Select-String -Path pipeline.yaml -Pattern "image:", "condition:"
```

Repères relevés dans `pipeline.yaml` (avant T4/T5) :
- 4 lignes `image: python:3.12-slim` (un par composant : `preparer`, `entrainer`, `choisir`, `promouvoir`).
- 1 ligne `condition: inputs.parameter_values['pipelinechannel--choisir-Output'] >= ...`.
- `raw: '[1, 2, 3]'` pour la boucle `dsl.ParallelFor`.
- `dependentTasks:` indiquant les flèches de dépendance entre étapes.

Schéma du DAG (incluant la branche `signaler_refus` ajoutée au T5) :

```mermaid
flowchart LR
    P["preparer\n(train: 217, test: 73)"]
    E1["entrainer\nngram_max = 1\nF1 = 0.8445"]
    E2["entrainer\nngram_max = 2\nF1 = 0.8368"]
    E3["entrainer\nngram_max = 3\nF1 = 0.7693"]
    E4["entrainer (T4)\nngram_max = 4\nF1 = 0.7564"]
    C["choisir\nmeilleur F1 = 0.8445"]
    D{"F1 >= seuil ?"}
    PR["promouvoir\n(artefact champion)"]
    RF["signaler_refus (T5)\n(journalise le refus)"]

    P --> E1
    P --> E2
    P --> E3
    P -.-> E4
    E1 --> C
    E2 --> C
    E3 --> C
    E4 -.-> C
    C --> D
    D -- "oui (ex. seuil 0.80)" --> PR
    D -- "non (ex. seuil 0.85)" --> RF
```

Les essais `entrainer` ne dépendent que de `preparer` et n'ont aucune dépendance entre eux : ils peuvent donc être exécutés en parallèle sur un cluster (en local, `SubprocessRunner` les enchaîne séquentiellement).

---

## T3 : sortie au seuil 0,85, et pourquoi ce silence est gênant

Commande exécutée :

```powershell
docker run --rm -v "${PWD}:/app" tp8-kfp python lancer.py 0.85
```

Sortie obtenue :

```text
train : 217 avis, test : 73 avis
17:39:18.819 - INFO - Task 'preparer' finished with status SUCCESS
ngram_max = 1 : F1 macro = 0.8445
17:39:21.002 - INFO - Task 'entrainer' finished with status SUCCESS
ngram_max = 2 : F1 macro = 0.8368
17:39:23.361 - INFO - Task 'entrainer' finished with status SUCCESS
ngram_max = 3 : F1 macro = 0.7693
17:39:26.095 - INFO - Task 'entrainer' finished with status SUCCESS
Meilleur F1 : 0.8445
17:39:26.728 - INFO - Task 'choisir' finished with status SUCCESS
17:39:26.743 - INFO - Pipeline 'sentiment-app' finished with status SUCCESS
Durée : 10.9 s (seuil 0.85, cache inactif)
```

**Pourquoi ce silence est gênant en production :**
- Le pipeline se termine en `SUCCESS` car toutes les tâches exécutées ont réussi et la branche `dsl.If` a simplement été ignorée.
- Aucun message, aucune alerte et aucun code de retour d'erreur ne distingue un entraînement ayant promu un nouveau modèle d'un entraînement qui a échoué à atteindre le seuil qualité.
- En production (réentraînement nocturne ou automatique), une équipe peut croire que le modèle en service a été mis à jour alors qu'un modèle obsolète continue de tourner, masquant une dérive des données ou une régression de qualité.

---

## T4 : durées avec le cache

Commandes exécutées avec `--cache` (puis ajout de `4` dans `dsl.ParallelFor([1, 2, 3, 4])` avant le troisième lancement) :

| Lancement | Durée | Étapes exécutées |
| --- | --- | --- |
| Premier (`0.80 --cache`, `[1, 2, 3]`) | `12.1 s` | Toutes (`preparer`, 3× `entrainer`, `choisir`, `promouvoir`) |
| Deuxième (`0.80 --cache`, rien changé) | `0.1 s` | Aucune (toutes réutilisées depuis le cache) |
| Troisième (`0.80 --cache`, `[1, 2, 3, 4]`) | `3.9 s` | `entrainer` pour `ngram_max = 4` (`F1 = 0.7564`), puis `choisir` et `promouvoir` |

Le quatrième essai (`ngram_max = 4`) obtient `F1 macro = 0.7564` : le meilleur modèle reste `ngram_max = 1` (`0.8445`), mais `choisir` et `promouvoir` sont tout de même relancés car la liste d'entrées de `choisir` a changé.

---

## T5 : code de `signaler_refus`, sorties à 0,85 et à 0,80

### Code ajouté dans `tp8/pipeline.py`

```python
@dsl.component(base_image=IMAGE)
def signaler_refus(f1: float, seuil: float):
    """Explique pourquoi aucun modèle n'est promu."""
    print(f"Refus : F1 = {f1:.4f}, sous le seuil {seuil}")
```

Et dans `pipeline_sentiment` :

```python
    with dsl.If(choix.outputs["Output"] >= seuil):
        promouvoir(candidat=choix.outputs["meilleur"], f1=choix.outputs["Output"])
    with dsl.Else():
        signaler_refus(f1=choix.outputs["Output"], seuil=seuil)
```

### Sortie au seuil 0,85

```text
train : 217 avis, test : 73 avis
17:41:42.826 - INFO - Task 'preparer' finished with status SUCCESS
ngram_max = 1 : F1 macro = 0.8445
17:41:45.454 - INFO - Task 'entrainer' finished with status SUCCESS
ngram_max = 2 : F1 macro = 0.8368
17:41:47.821 - INFO - Task 'entrainer' finished with status SUCCESS
ngram_max = 3 : F1 macro = 0.7693
17:41:50.263 - INFO - Task 'entrainer' finished with status SUCCESS
ngram_max = 4 : F1 macro = 0.7564
Meilleur F1 : 0.8445
17:41:53.598 - INFO - Task 'choisir' finished with status SUCCESS
17:41:53.613 - INFO - Skipping conditional task condition-4 (condition evaluated to False)
Refus : F1 = 0.8445, sous le seuil 0.85
17:41:54.223 - INFO - Task 'signaler-refus' finished with status SUCCESS
17:41:54.236 - INFO - Pipeline 'sentiment-app' finished with status SUCCESS
Durée : 13.9 s (seuil 0.85, cache inactif)
```

### Sortie au seuil 0,80

```text
train : 217 avis, test : 73 avis
17:42:13.093 - INFO - Task 'preparer' finished with status SUCCESS
ngram_max = 1 : F1 macro = 0.8445
17:42:15.337 - INFO - Task 'entrainer' finished with status SUCCESS
ngram_max = 2 : F1 macro = 0.8368
17:42:17.449 - INFO - Task 'entrainer' finished with status SUCCESS
ngram_max = 3 : F1 macro = 0.7693
17:42:19.607 - INFO - Task 'entrainer' finished with status SUCCESS
ngram_max = 4 : F1 macro = 0.7564
Meilleur F1 : 0.8445
17:42:22.340 - INFO - Task 'choisir' finished with status SUCCESS
17:42:22.354 - INFO - Skipping conditional task condition-5 (condition evaluated to False)
Modèle promu (F1 = 0.8445)
17:42:22.933 - INFO - Task 'promouvoir' finished with status SUCCESS
17:42:22.945 - INFO - Pipeline 'sentiment-app' finished with status SUCCESS
Durée : 12.4 s (seuil 0.8, cache inactif)
```

### Recompilation (`pipeline.yaml`)

`Select-String -Path pipeline.yaml -Pattern "image:", "condition:"` affiche bien **5 lignes `image:`** (`python:3.12-slim`) et **2 lignes `condition:`** (la condition positive pour `promouvoir` et sa négation `!(...)` pour `signaler_refus`). Les deux branches sont mutuellement exclusives et ne s'affichent jamais ensemble.

---

## Réponses aux questions 1 à 5

### Question 1 : Quelle différence entre orchestrer (Kubeflow Pipelines), tracer (MLflow), versionner les données (DVC) et déployer des services (Docker Compose) ?
Chaque outil répond à une responsabilité distincte :
- **Git** versionne le code source (« quel code ? »).
- **DVC** versionne les jeux de données et permet de rejouer un pipeline localement (« quelles données ? »).
- **MLflow** trace les expériences (hyperparamètres, métriques, artefacts) et gère le registre de modèles (« quel essai, quel score ? »).
- **Docker Compose** fait tourner ensemble des services permanents (API FastAPI, interface Streamlit) qui restent ouverts (« l'application est-elle prête ? »).
- **Kubeflow Pipelines** orchestre des tâches éphémères qui se terminent : il enchaîne les étapes dans l'ordre du DAG, transporte leurs paramètres et artefacts, gère le cache, les conditions et la parallélisation (« quelle étape lancer maintenant ? »).

### Question 2 : Pourquoi chaque composant KFP est-il isolé (imports à l'intérieur, distinction paramètres/artefacts, compilation en `pipeline.yaml`) ?
- **Isolation et imports internes :** lors de la compilation (`pipeline.py` -> `pipeline.yaml`), KFP sérialise le code de chaque fonction `@dsl.component` indépendamment pour qu'elle puisse s'exécuter dans son propre conteneur (`base_image`). Tout import placé en tête du fichier est absent du conteneur de l'étape, ce qui provoquerait une `NameError`.
- **Paramètres vs artefacts :** les composants ne partagent pas de mémoire. Les petites valeurs (`int`, `float`, `str`, ex. `ngram_max`, `seuil`, le score `F1`) passent en **paramètres** écrits directement dans la spec du pipeline. Les objets volumineux (`Dataset`, `Model`, `Metrics`, ex. les CSV train/test et le modèle joblib `champion`) passent en **artefacts** via des chemins de fichiers (`.path`).
- **Compilation :** `compiler.Compiler().compile(...)` traduit le graphe Python en description portable `pipeline.yaml` (IR YAML) sans entraîner aucun modèle.

### Question 3 : Qu'est-ce qui change entre notre exécution locale (Docker Desktop) et un cluster Kubernetes ?
- **Exécution des étapes :** en local, toutes les étapes tournent dans le même conteneur `tp8-kfp` via `SubprocessRunner`. Sur un cluster Kubernetes, chaque composant s'exécute dans son propre **pod** avec sa propre `base_image`, réparti sur les **nœuds** du cluster.
- **Parallélisme :** en local, les 4 itérations de `dsl.ParallelFor` s'exécutent l'une après l'autre. Sur un cluster, elles peuvent tourner en parallèle sur plusieurs machines/GPU.
- **Stockage et déclenchement :** les artefacts passent par le dossier local `local_outputs` en local, contre un stockage partagé (S3/MinIO/GCS) entre pods sur un cluster, où les exécutions peuvent aussi être planifiées (cron) ou déclenchées automatiquement sur alerte de dérive.

### Question 4 : Application des cinq critères à une entreprise gérant dix modèles
Pour une entreprise ayant **dix modèles** réentraînés régulièrement (ex. chaque nuit ou sur alerte), avec des essais longs (minutes ou heures), partagés par **plusieurs équipes**, et disposant de compétences Kubernetes (ou d'un service géré comme Azure ML / Vertex AI) :
- **Durée d'un essai :** longue -> le parallélisme sur cluster et le cache distribué font gagner beaucoup de temps.
- **Fréquence :** élevée (planifiée ou sur dérive) -> besoin d'orchestration automatisée et d'alertes explicites en cas de refus.
- **Nombre de modèles :** dix modèles suivis ensemble -> besoin d'un cadre uniforme et reproductible.
- **Équipes :** plusieurs équipes -> réutilisation de composants typés et isolation par conteneur.
- **Compétences :** présentes ou déléguées à un service géré -> le coût d'administration est absorbé.
**Conclusion :** une plateforme d'orchestration (Kubeflow Pipelines ou service géré équivalent) est pleinement justifiée.

### Question 5 : Application des cinq critères à `sentiment-app`
Pour **`sentiment-app`** :
- **Durée d'un essai :** ~2–3 secondes par modèle (moins de 15 s pour tout le pipeline).
- **Fréquence :** réentraînement ponctuel, lancé à la main.
- **Nombre de modèles :** un seul modèle léger (TF-IDF + régression logistique sur ~290 avis).
- **Équipes :** un binôme ou un développeur seul.
- **Compétences :** pas d'équipe dédiée à l'administration d'un cluster Kubernetes.
**Conclusion :** pour `sentiment-app`, déployer un cluster Kubeflow complet serait surdimensionné par rapport au besoin ; des scripts Python avec DVC + MLflow (TP 5) et Docker (TP 6) suffisent largement. Le pipeline KFP local a surtout ici une valeur pédagogique et prépare le passage à l'échelle si le projet grandit.
