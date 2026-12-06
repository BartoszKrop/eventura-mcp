"""Rejestracja zgody CZLOWIEKA (manager / dzial prawny) dla konkretnej oferty (human-in-the-loop).

To jest celowo skrypt administracyjny, a NIE narzedzie MCP: agent AI nie ma jak sam sobie przyznac zgody.
Zgoda jest przypisana do identyfikatora oferty (OFR-...), wiec kazda zmiana parametrow oferty ja uniewaznia.

Rola 'client' = handlowiec potwierdza, ze klient zaakceptowal wyslana oferte (wymagane do umowy).

Uzycie:  uv run python scripts/approve_offer.py OFR-0123456789AB --role manager --by jan.kowalski
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eventura import db  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("offer_id", help="identyfikator oferty, np. OFR-0123456789AB")
    ap.add_argument("--role", required=True, choices=["manager", "legal", "client"])
    ap.add_argument("--by", required=True, help="kto zatwierdza (imie.nazwisko)")
    args = ap.parse_args()
    if not re.fullmatch(r"OFR-[0-9A-F]{12}", args.offer_id):
        print("Niepoprawny identyfikator oferty (oczekiwano OFR- i 12 znakow szesnastkowych).", file=sys.stderr)
        return 2
    if not re.fullmatch(r"[\w.\- ]{3,60}", args.by):
        print("Niepoprawne pole --by.", file=sys.stderr)
        return 2
    db.init_db()
    db.record_approval(args.offer_id, args.role, args.by)
    print(f"OK: zarejestrowano zgode '{args.role}' dla {args.offer_id} (zatwierdzil: {args.by}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
