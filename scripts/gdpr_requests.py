"""Obsluga zadan osob, ktorych dotyczą dane (RODO): usuniecie (art. 17) i sprostowanie (art. 16).

Dane osobowe zyja WYLACZNIE w rejestrze kontaktow (SQLite). Model jezykowy dostaje tylko tokeny CUn,
wiec zmiana lub usuniecie rekordu natychmiast obowiazuje we wszystkich kolejnych ofertach, a w modelu nic
nie trzeba "oduczac" (dane nie sa uzywane do trenowania).

Uzycie:
  uv run python scripts/gdpr_requests.py erase 42
  uv run python scripts/gdpr_requests.py rectify 42 email nowy.adres@firma.example
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eventura import db  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("erase", help="usun dane osobowe kontaktu (anonimizacja rekordu)")
    e.add_argument("contact_id", type=int)
    r = sub.add_parser("rectify", help="sprostuj pole danych kontaktu")
    r.add_argument("contact_id", type=int)
    r.add_argument("field", choices=sorted(db.RECTIFIABLE))
    r.add_argument("value")
    args = ap.parse_args()

    if args.cmd == "erase":
        ok = db.erase_contact(args.contact_id)
        print("OK: dane usuniete (rekord zanonimizowany)." if ok else "Nie znaleziono kontaktu.")
    else:
        ok = db.rectify_contact(args.contact_id, args.field, args.value)
        print("OK: dane sprostowane." if ok else "Nie znaleziono kontaktu (lub dane usuniete).")
    db.audit("gdpr_" + args.cmd, {"contact_id": args.contact_id}, "OK" if ok else "NOT_FOUND")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
