"""Szybki test polaczenia z baza: pokazuje, z jakiej bazy korzysta serwer i ile ma danych.

Uzycie:  uv run python scripts/check_db.py
"""
from __future__ import annotations

import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eventura import db  # noqa: E402


def main() -> int:
    print(f"Baza: {db.backend_name()}")
    try:
        with closing(db._ro()) as con:
            for table in ("venues", "contacts", "inquiries", "offers"):
                print(f"  {table}: {con.scalar(f'SELECT COUNT(*) FROM {table}')}")
    except Exception as e:  # noqa: BLE001
        print(f"BLAD: {type(e).__name__}: {e}")
        return 1
    print("OK: polaczenie dziala.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
