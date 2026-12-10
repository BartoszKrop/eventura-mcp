"""Rezerwacja sali (create_booking): tylko PO wygenerowaniu umowy, sala i termin z umowy, bez nadpisywania."""
import json
from contextlib import closing

import pytest

from eventura import core, db
from eventura.security import ToolInputError

DAY = "2027-05-15"   # V-WAW-01 jest wolna (w seedzie zajeta 2027-04-10)


def _inquiry(day=DAY, venue="V-WAW-01") -> str:
    r = core.save_inquiry("C42", "Warszawa", 80, "standard", "basic", None, day, venue, None, None, None, None)
    return r["inquiry_id"]


def _contract(iid: str, **over):
    data = {"venue_id": "V-WAW-01", "guests_count": 80, "catering_tier": "standard", "tech_package": "basic",
            "contact": "C42", "inquiry_id": iid, "event_date": DAY}
    data.update(over)
    prep = core.prepare_contract(data)
    from eventura import documents
    info = documents.write_contract(prep)
    core.record_export(prep, info, "contract")
    return prep


def _bookings():
    return {(b["venue_id"], b["event_date"]): b["status"] for b in db.list_bookings()}


def test_booking_refused_without_contract_and_nothing_is_written():
    iid = _inquiry()
    before = _bookings()
    with pytest.raises(ToolInputError) as e:
        core.create_booking(iid)
    assert "CONTRACT_REQUIRED" in str(e.value)
    assert _bookings() == before


def test_offer_alone_is_not_enough():
    from eventura import documents
    iid = _inquiry()
    prep = core.prepare_offer({"venue_id": "V-WAW-01", "guests_count": 80, "catering_tier": "standard", "tech_package": "basic",
                               "contact": "C42", "inquiry_id": iid, "event_date": DAY})
    core.record_export(prep, documents.write_pdf(prep), "offer")
    with pytest.raises(ToolInputError, match="CONTRACT_REQUIRED|umow"):
        core.create_booking(iid)
    assert ("V-WAW-01", DAY) not in _bookings()


def test_booking_after_contract_blocks_the_venue_for_everyone():
    iid = _inquiry()
    _contract(iid)
    assert core.check_availability("V-WAW-01", DAY)["available"] is True
    r = core.create_booking(iid)
    assert r["booked"] is True and r["venue"]["venue_id"] == "V-WAW-01" and r["event_date"] == DAY and r["status"] == "confirmed"
    assert _bookings()[("V-WAW-01", DAY)] == "confirmed"
    assert core.check_availability("V-WAW-01", DAY)["available"] is False
    found = core.search_venues("Warszawa", 80, DAY)
    assert "V-WAW-01" not in [v["venue_id"] for v in found["venues"]]
    assert "V-WAW-01" in json.dumps(found["unavailable_on_date"])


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


def test_hold_status_and_no_overwrite():
    iid = _inquiry()
    _contract(iid)
    assert core.create_booking(iid, "hold")["status"] == "hold"
    with pytest.raises(ToolInputError, match="VENUE_UNAVAILABLE"):
        core.create_booking(iid, "confirmed")
    assert _bookings()[("V-WAW-01", DAY)] == "hold"          # druga proba niczego nie zmienila


def test_second_inquiry_cannot_take_booked_date():
    first, second = _inquiry(), _inquiry()
    _contract(first)
    # umowa do drugiego zapytania powstala, zanim pierwsze zarezerwowalo sale
    _contract(second)
    core.create_booking(first)
    with pytest.raises(ToolInputError, match="VENUE_UNAVAILABLE"):
        core.create_booking(second)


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


@pytest.mark.parametrize("value", ["", "C42", "C42_1; DROP TABLE bookings", None, 5, "c42_1"])
def test_bad_inquiry_id_rejected(value):
    with pytest.raises(ToolInputError):
        core.create_booking(value)


def test_unknown_inquiry_and_bad_status():
    with pytest.raises(ToolInputError, match="INQUIRY_NOT_FOUND"):
        core.create_booking("C42_999")
    iid = _inquiry()
    _contract(iid)
    with pytest.raises(ToolInputError):
        core.create_booking(iid, "paid")
    assert ("V-WAW-01", DAY) not in _bookings()


def test_sqlite_migration_adds_venue_id_to_old_offers_table(tmp_path, monkeypatch):
    import sqlite3
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as con:
        con.executescript(db.SCHEMA.replace("    venue_id TEXT,\n    created_at TEXT NOT NULL\n);", "    created_at TEXT NOT NULL\n);"))
    monkeypatch.setattr(db, "DB_PATH", path)
    with sqlite3.connect(path) as probe:
        assert db._sqlite_needs_migration(probe) is True
    db._sqlite_connect(True).close()
    with sqlite3.connect(path) as probe:
        assert "venue_id" in {r[1] for r in probe.execute("PRAGMA table_info(offers)")}
        assert db._sqlite_needs_migration(probe) is False
