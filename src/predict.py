#!/usr/bin/env python
"""Prédiction unitaire : la fonction que l'API de la semaine 3 appellera.

Usage :
  python src/predict.py "Livraison rapide, très satisfait"
  >>> from predict import predict ; predict("texte")
"""
import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal, TypedDict

import joblib

MODELE = Path(__file__).resolve().parents[1] / "models" / "sentiment.joblib"  # chemin par défaut

ModelLabel = Literal["negative", "positive"]


class Prediction(TypedDict):
    label: ModelLabel
    score: float


def chemin_modele() -> Path:
    """Chemin du modèle : variable MODEL_PATH si elle existe (conteneur du TP6), sinon models/."""
    return Path(os.getenv("MODEL_PATH") or MODELE)


@lru_cache(maxsize=1)
def charger_modele():
    """Chargé une seule fois par processus, pas à chaque appel."""
    chemin = chemin_modele()
    if not chemin.exists():
        raise FileNotFoundError(f"{chemin} absent : lancez python src/train.py")
    return joblib.load(chemin)


def predict(texte: str) -> Prediction:
    """Renvoie {'label': 'positive'|'negative', 'score': float}."""
    if not isinstance(texte, str) or not texte.strip():
        raise ValueError("texte vide")
    pipeline = charger_modele()
    etiquette: ModelLabel = pipeline.predict([texte])[0]
    score = float(pipeline.predict_proba([texte]).max())
    return {"label": etiquette, "score": round(score, 4)}


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    resultat = predict(" ".join(sys.argv[1:]))
    print(f"{resultat['label']} (confiance {resultat['score']:.0%})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
