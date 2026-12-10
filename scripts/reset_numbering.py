"""Zeruje numeracje firm: nastepna firma dostanie contact_id = 1 (token CU1).

Uzycie (z folderu projektu, wymaga administratorskiego DATABASE_URL w .env):
  uv run python scripts/reset_numbering.py            # tylko sprawdza stan, niczego nie zmienia
  uv run python scripts/reset_numbering.py --yes      # zeruje numeracje, ale TYLKO gdy firmy/zapytania/oferty sa puste
  uv run python scripts/reset_numbering.py --yes --wipe-companies
                                                      # kasuje firmy, osoby kontaktowe, zapytania, oferty, zgody,
                                                      # WSZYSTKIE rezerwacje (zajete terminy) i log audytowy, potem zeruje numeracje

Katalog sal zostaje nietkniety. Z --wipe-companies znikaja tez WSZYSTKIE rezerwacje (takze demonstracyjne z seed_db.py), czyli kalendarz sal jest pusty.
SQLite: contact_id to INTEGER PRIMARY KEY bez AUTOINCREMENT, wiec po usunieciu firm numeracja i tak zaczyna od 1.
"""
from __future__ import annotations

import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eventura import db  # noqa: E402

COUNT_TABLES = ("contacts", "inquiries", "offers", "approvals", "audit_log")


def _table_exists(con, name: str) -> bool:
    if con.pg:
        return bool(con.scalar("SELECT to_regclass(?) IS NOT NULL", (f"public.{name}",)))
    return bool(con.scalar("SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)))


def _column_exists(con, table: str, column: str) -> bool:
    if con.pg:
        return bool(con.scalar(
            "SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = 'public' AND table_name = ? AND column_name = ?",
            (table, column)))
    return any(r["name"] == column for r in con.rows(f"PRAGMA table_info({table})"))


def main(argv: list[str]) -> int:
    confirm, wipe = "--yes" in argv, "--wipe-companies" in argv
    print(f"Baza: {db.backend_name()}")
    with closing(db._rw()) as con:
        counts = {t: con.scalar(f"SELECT COUNT(*) FROM {t}") for t in COUNT_TABLES}
        has_persons = _table_exists(con, "contact_persons")
        if has_persons:
            counts["contact_persons"] = con.scalar("SELECT COUNT(*) FROM contact_persons")
        counts["bookings (zajete terminy, wszystkie)"] = con.scalar("SELECT COUNT(*) FROM bookings")
        for name, n in counts.items():
            print(f"  {name}: {n}")
        business = counts["contacts"] + counts["inquiries"] + counts["offers"] + counts["approvals"] + counts["bookings (zajete terminy, wszystkie)"]

        if not confirm:
            print("\nTryb podgladu: nic nie zmieniono. Dodaj --yes, aby wykonac.")
            return 0
        if business and not wipe:
            print("\nPRZERWANO: w bazie sa dane (firmy / zapytania / oferty / zgody / rezerwacje). Zerowanie numeracji bez kasowania ich"
                  "\ngrozi kolizjami identyfikatorow. Jesli chcesz je skasowac, dodaj --wipe-companies.")
            return 2

        if wipe:
            con.execute("DELETE FROM bookings")
            for t in ("approvals", "offers", "inquiries"):
                con.execute(f"DELETE FROM {t}")
            if has_persons:
                con.execute("DELETE FROM contact_persons")
            con.execute("DELETE FROM contacts")
            con.execute("DELETE FROM audit_log")
        if con.pg:
            con.execute("SELECT setval(pg_get_serial_sequence('contacts', 'contact_id'), 1, false)")
            for t in ("contact_persons", "bookings", "offers", "approvals", "audit_log"):
                if t != "contact_persons" or has_persons:
                    con.execute(f"SELECT setval(pg_get_serial_sequence('{t}', 'id'), 1, false)")
        con.commit()
        nxt = con.scalar("SELECT COALESCE(MAX(contact_id), 0) + 1 FROM contacts")
    print(f"\nOK: nastepna firma dostanie contact_id = {nxt} (token CU{nxt}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
