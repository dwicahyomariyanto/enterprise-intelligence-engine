"""Create roles and the database, apply the ontology schema with row-level security, load the corpus.

Usage: ADMIN_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/postgres python scripts/setup_db.py
"""

from engine.store import Store

if __name__ == "__main__":
    print(Store().setup())
