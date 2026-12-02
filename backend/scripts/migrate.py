"""Apply every migrations/*.sql file in order. Safe to re-run: each file uses IF NOT EXISTS.

Usage (from backend/, with the virtual environment active):
    python scripts/migrate.py
"""
import pathlib
import sys

from dotenv import load_dotenv

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
load_dotenv()

from app.core.db import get_engine  # noqa: E402

MIGRATIONS_DIR = pathlib.Path(__file__).resolve().parent.parent / "migrations"


def main() -> None:
    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    with get_engine().begin() as conn:
        for path in files:
            conn.exec_driver_sql(path.read_text(encoding="utf-8"))
            print(f"applied {path.name}")
    print(f"done: {len(files)} migration files")


if __name__ == "__main__":
    main()