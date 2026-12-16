"""T5 : recherche seule. Exemple : python scripts/t5_recherche.py "Comment lancer MLflow ?" TP5"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rag.retrieve import Retriever  # noqa: E402

r = Retriever()
question = sys.argv[1]
tp = sys.argv[2] if len(sys.argv) > 2 else None
for h in r.search(question, k=4, tp=tp):
    print(f"{h.score:.2f}  {h.tp:6s} {h.source} § {h.section}")
