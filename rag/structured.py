"""Appel LLM avec sortie JSON validée par un schéma Pydantic, et relance ciblée."""
from __future__ import annotations

import json
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from llm.client import LLMClient

T = TypeVar("T", bound=BaseModel)

CONSIGNE_FORMAT = (
    "Réponds UNIQUEMENT par un objet JSON valide, sans texte autour, "
    "conforme au schéma suivant :\n{schema}"
)


def schema_strict(schema: type[BaseModel]) -> dict:
    """Schéma JSON où tous les champs sont obligatoires, y compris ceux qui ont une valeur par défaut.

    Un champ facultatif est omis quand le serveur impose le schéma : le modèle ne citait plus rien.
    """
    complet = schema.model_json_schema()
    for objet in (complet, *complet.get("$defs", {}).values()):
        if "properties" in objet:
            objet["required"] = list(objet["properties"])
    return complet


def ask_structured(llm: LLMClient, schema: type[T], system: str, user: str, *, essais: int = 2) -> T:
    """Renvoie une instance validée de `schema`, ou lève la dernière erreur après `essais` tentatives."""
    # Le schéma est dans le prompt (pour le sens des champs) et imposé au serveur (pour la forme) :
    # sans cela, qwen2.5:3b recopiait parfois le schéma au lieu de répondre (voir docs/RAPPORT_TP7.md).
    schema_json = schema_strict(schema)
    system_complet = system + "\n\n" + CONSIGNE_FORMAT.format(
        schema=json.dumps(schema_json, ensure_ascii=False)
    )
    message = user
    derniere_erreur: Exception | None = None
    for _ in range(essais):
        brut = llm.chat(system_complet, message, json_mode=schema_json)
        try:
            return schema.model_validate_json(brut)
        except (ValidationError, ValueError) as err:
            derniere_erreur = err
            # Relance : on renvoie la sortie fautive et l'erreur, le modèle corrige.
            message = (
                f"{user}\n\nTa réponse précédente était invalide :\n{brut}\n\n"
                f"Erreur de validation :\n{err}\n\nCorrige et renvoie uniquement le JSON."
            )
    assert derniere_erreur is not None
    raise derniere_erreur
