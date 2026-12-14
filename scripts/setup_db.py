"""Create roles and databases, apply the ontology schema with row-level security, load the corpus.

Builds two databases: `engine` (the synthetic corpus) and `engine_attacks` (the same
corpus plus the attack-set documents in data/attacks/), so security runs never touch
the data the golden set is scored on.

Usage: ADMIN_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/postgres python scripts/setup_db.py
"""

from pathlib import Path

from engine.store import Store

ATTACK_DOCS = Path(__file__).resolve().parents[1] / "data" / "attacks" / "documents.jsonl"

if __name__ == "__main__":
    print("engine", Store(database="engine").setup())
    print("engine_attacks", Store(database="engine_attacks").setup(extra_documents=ATTACK_DOCS))
