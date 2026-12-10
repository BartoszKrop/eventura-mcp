"""Rezerwacja sali: umowa zaklada wstepna blokade (hold, klepsydra), create_booking potwierdza ja po podpisie (confirmed)."""
import json
from contextlib import closing

import pytest

from eventura import core, db, documents
from eventura.security import ToolInputError

DAY = "2027-05-15"   # V-WAW-01 jest wolna (w seedzie zajeta 2027-04-10)


def _inquiry(day=DAY, venue="V-WAW-01") -> str:
    r = core.save_inquiry("CU42", "Warszawa", 80, "standard", "basic", None, day, venue, None, None, None, None)
    return r["inquiry_id"]


def _contract(iid: str, **over) -> dict:
    """Tak jak narzedzie export_contract: umowa + rejestr + wstepna blokada sali."""
    data = {"venue_id": "V-WAW-01", "guests_count": 80, "catering_tier": "standard", "tech_package": "basic",
            "contact": "CU42", "inquiry_id": iid, "event_date": DAY}
    data.update(over)
    prep = core.prepare_contract(data)
    core.record_export(prep, documents.write_contract(prep), "contract")
    return core.hold_for_contract(prep)


def _bookings():
    return {(b["venue_id"], b["event_date"]): b["status"] for b in db.list_bookings()}


# --- wstepna blokada przy umowie ---------------------------------------------------------------------

def test_contract_puts_a_hold_on_the_venue_and_it_shows_as_unavailable():
    iid = _inquiry()
    assert core.check_availability("V-WAW-01", DAY)["available"] is True
    hold = _contract(iid)
    assert hold["held"] is True and hold["action"] == "created" and hold["status"] == "hold"
    assert _bookings()[("V-WAW-01", DAY)] == "hold"
    assert db.booking_owner("V-WAW-01", DAY) == iid
    avail = core.check_availability("V-WAW-01", DAY)
    assert avail["available"] is False and "hold" in avail["reason"]
    assert "V-WAW-01" not in [v["venue_id"] for v in core.search_venues("Warszawa", 80, DAY)["venues"]]


def test_offer_alone_does_not_hold_anything():
    iid = _inquiry()
    prep = core.prepare_offer({"venue_id": "V-WAW-01", "guests_count": 80, "catering_tier": "standard", "tech_package": "basic",
                               "contact": "CU42", "inquiry_id": iid, "event_date": DAY})
    core.record_export(prep, documents.write_pdf(prep), "offer")
    assert ("V-WAW-01", DAY) not in _bookings()


def test_regenerating_contract_for_same_inquiry_keeps_the_hold():
    iid = _inquiry()
    _contract(iid)
    again = _contract(iid)                                  # wersja _2 nie blokuje sama siebie
    assert again["held"] is True and again["action"] == "kept"
    assert len([k for k in _bookings() if k[0] == "V-WAW-01" and k[1] == DAY]) == 1


def test_changing_venue_or_date_moves_own_hold():
    iid = _inquiry()
    _contract(iid)
    moved = _contract(iid, venue_id="V-WAW-02", event_date="2027-07-01")
    assert moved["action"] == "moved"
    b = _bookings()
    assert ("V-WAW-01", DAY) not in b and b[("V-WAW-02", "2027-07-01")] == "hold"
    assert core.check_availability("V-WAW-01", DAY)["available"] is True          # stara sala znow wolna


def test_other_inquiry_cannot_take_a_held_date():
    first, second = _inquiry(), _inquiry()
    _contract(first)
    with pytest.raises(ToolInputError, match="VENUE_UNAVAILABLE"):
        _contract(second)
    assert db.booking_owner("V-WAW-01", DAY) == first


def test_contract_without_date_or_inquiry_holds_nothing_and_says_why():
    iid = _inquiry(day=None)
    assert _contract(iid, event_date=None)["held"] is False
    prep = core.prepare_contract({"venue_id": "V-WAW-01", "guests_count": 80, "catering_tier": "standard", "tech_package": "basic",
                                  "contact": "CU42", "event_date": DAY})
    h = core.hold_for_contract(prep)
    assert h["held"] is False and "numeru zapytania" in h["reason"]
    assert ("V-WAW-01", DAY) not in _bookings()


# --- potwierdzenie po podpisie -------------------------------------------------------------------------

def test_booking_refused_without_contract_and_nothing_is_written():
    iid = _inquiry()
    before = _bookings()
    with pytest.raises(ToolInputError) as e:
        core.create_booking(iid)
    assert "CONTRACT_REQUIRED" in str(e.value)
    assert _bookings() == before


def test_booking_turns_hold_into_confirmed():
    iid = _inquiry()
    _contract(iid)
    r = core.create_booking(iid)
    assert r["booked"] is True and r["status"] == "confirmed" and r["already_confirmed"] is False
    assert (r["venue"]["venue_id"], r["event_date"]) == ("V-WAW-01", DAY)
    assert _bookings()[("V-WAW-01", DAY)] == "confirmed"
    assert "zarezerwowana" in core.check_availability("V-WAW-01", DAY)["reason"]
    assert core.create_booking(iid)["already_confirmed"] is True            # drugi raz nic nie psuje
    assert len(db.list_bookings()) == 13                                       # 12 z seeda + 1


def test_confirmed_booking_does_not_block_regenerating_contract_for_same_inquiry():
    iid = _inquiry()
    _contract(iid)
    core.create_booking(iid)
    assert _contract(iid)["action"] == "kept"
    assert _bookings()[("V-WAW-01", DAY)] == "confirmed"


def test_venue_and_date_come_from_contract_not_from_inquiry():
    iid = _inquiry(day="2027-06-01", venue="V-WAW-02")       # zapytanie wskazuje inna sale i date
    _contract(iid)                                           # umowa: V-WAW-01, DAY
    r = core.create_booking(iid)
    assert (r["venue"]["venue_id"], r["event_date"]) == ("V-WAW-01", DAY)
    assert ("V-WAW-02", "2027-06-01") not in _bookings()


def test_latest_contract_wins():
    iid = _inquiry()
    _contract(iid)
    _contract(iid, venue_id="V-WAW-02", event_date="2027-07-01")
    r = core.create_booking(iid)
    assert (r["venue"]["venue_id"], r["event_date"]) == ("V-WAW-02", "2027-07-01")
    assert _bookings()[("V-WAW-02", "2027-07-01")] == "confirmed"


def test_booking_without_hold_inserts_confirmed_when_slot_is_free():
    iid = _inquiry()
    _contract(iid)
    with closing(db._rw()) as con:                            # np. blokada nie zapisala sie przy umowie
        con.execute("DELETE FROM bookings WHERE inquiry_id = ?", (iid,))
        con.commit()
    assert core.create_booking(iid)["status"] == "confirmed"
    assert _bookings()[("V-WAW-01", DAY)] == "confirmed"


def test_never_overwrites_someone_elses_booking():
    iid = _inquiry()
    _contract(iid)
    db.remove_booking("V-WAW-01", DAY)
    db.add_booking("V-WAW-01", DAY, "hold")                  # reczny wpis administratora (bez zapytania)
    with pytest.raises(ToolInputError, match="VENUE_UNAVAILABLE"):
        core.create_booking(iid)
    assert _bookings()[("V-WAW-01", DAY)] == "hold" and db.booking_owner("V-WAW-01", DAY) is None
    assert db.hold_booking("V-WAW-01", DAY, iid) == "unavailable"


def test_booking_requires_date():
    iid = _inquiry(day=None)
    _contract(iid, event_date=None)
    with pytest.raises(ToolInputError, match="EVENT_DATE_MISSING"):
        core.create_booking(iid)


def test_contract_without_stored_venue_asks_to_regenerate():
    iid = _inquiry()
    _contract(iid)
    with closing(db._rw()) as con:
        con.execute("UPDATE offers SET venue_id = NULL WHERE inquiry_id = ?", (iid,))
        con.commit()
    with pytest.raises(ToolInputError, match="CONTRACT_VENUE_UNKNOWN"):
        core.create_booking(iid)


@pytest.mark.parametrize("value", ["", "CU42", "CU42_1; DROP TABLE bookings", None, 5, "c42_1"])
def test_bad_inquiry_id_rejected(value):
    with pytest.raises(ToolInputError):
        core.create_booking(value)


def test_unknown_inquiry():
    with pytest.raises(ToolInputError, match="INQUIRY_NOT_FOUND"):
        core.create_booking("CU42_999")


def test_sqlite_migration_adds_new_columns_to_old_tables(tmp_path, monkeypatch):
    import sqlite3
    path = tmp_path / "old.db"
    old = (db.SCHEMA.replace("    venue_id TEXT,\n    created_at TEXT NOT NULL\n);", "    created_at TEXT NOT NULL\n);")
           .replace("    inquiry_id TEXT,\n    UNIQUE (venue_id, event_date)", "    UNIQUE (venue_id, event_date)"))
    with sqlite3.connect(path) as con:
        con.executescript(old)
    monkeypatch.setattr(db, "DB_PATH", path)
    with sqlite3.connect(path) as probe:
        assert db._sqlite_needs_migration(probe) is True
    db._sqlite_connect(True).close()
    with sqlite3.connect(path) as probe:
        assert "venue_id" in {r[1] for r in probe.execute("PRAGMA table_info(offers)")}
        assert "inquiry_id" in {r[1] for r in probe.execute("PRAGMA table_info(bookings)")}
        assert db._sqlite_needs_migration(probe) is False
