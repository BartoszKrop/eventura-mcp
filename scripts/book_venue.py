"""Zarzadzanie kalendarzem rezerwacji sal (operacja administracyjna: reczne dodanie, zmiana statusu i usuniecie).
Agent tworzy rezerwacje tylko narzedziem create_booking (po wygenerowaniu umowy) i nigdy nie nadpisuje ani nie usuwa wpisow.

Uzycie:
  uv run python scripts/book_venue.py list
  uv run python scripts/book_venue.py add V-KRK-01 2027-03-20 --status confirmed
  uv run python scripts/book_venue.py remove V-KRK-01 2027-03-20
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eventura import db  # noqa: E402
from eventura.security import ToolInputError, validate_event_date, validate_venue_id  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    a = sub.add_parser("add")
    a.add_argument("venue_id")
    a.add_argument("date")
    a.add_argument("--status", choices=["confirmed", "hold"], default="confirmed")
    r = sub.add_parser("remove")
    r.add_argument("venue_id")
    r.add_argument("date")
    args = ap.parse_args()

    if args.cmd == "list":
        for b in db.list_bookings():
            print(f"{b['event_date']}  {b['venue_id']}  {b['status']}")
        return 0
    try:
        vid = validate_venue_id(args.venue_id)
        day = validate_event_date(args.date, db.today())
    except ToolInputError as e:
        print(e, file=sys.stderr)
        return 2
    if db.get_venue(vid) is None:
        print(f"Nie ma sali {vid}.", file=sys.stderr)
        return 2
    if args.cmd == "add":
        db.add_booking(vid, day, args.status)
        print(f"OK: {vid} zajeta {day} ({args.status}).")
    else:
        print("OK: rezerwacja usunieta." if db.remove_booking(vid, day) else "Nie znaleziono takiej rezerwacji.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
