"""Tokeny Cn (firma) i COn (osoba kontaktowa), osoby z contact_persons: pseudonimizacja maila, PDF, brak wycieku do modelu."""
import json
from contextlib import closing

import pytest

from eventura import core, db, documents
from eventura.security import ToolInputError

pypdf = pytest.importorskip("pypdf", reason="pypdf potrzebny tylko do weryfikacji tresci PDF")


def _pdf_text(path) -> str:
    return "\n".join(p.extract_text() for p in pypdf.PdfReader(path).pages)


def _new_firm(name="Borealis Test"):
    return core.create_contact(name, force_new=True)["contact_token"]


def _add_person(token, first="Anna", last="Zielinski", phone="601 222 333", email="anna.zielinski@borealis.example"):
    cid = core.parse_contact_token(token)
    with closing(db._rw()) as con:
        pid = con.insert_id("INSERT INTO contact_persons (contact_id, first_name, last_name, phone, personal_email) VALUES (?,?,?,?,?)",
                            (cid, first, last, phone, email), "id")
        con.commit()
    return pid


def _offer(token, **over):
    base = {"venue_id": "V-KRK-01", "guests_count": 80, "catering_tier": "standard", "tech_package": "basic",
            "discount": 0, "contact": token, "event_name": "Konferencja 2027"}
    base.update(over)
    return base


def test_token_formats():
    tok = _new_firm()
    assert tok.startswith("C") and not tok.startswith("CO") and core.person_token(7) == "CO7"
    assert core.parse_contact_token(tok.lower()) == core.parse_contact_token(tok)
    for bad in ("CO5", "COT5", "5"):
        with pytest.raises(ToolInputError):
            core.parse_contact_token(bad)


def test_inquiry_id_uses_cu_prefix():
    tok = _new_firm()
    iid = core.save_inquiry(tok, city="Krakow", guests_count=50)["inquiry_id"]
    assert iid == f"{tok}_1"


def test_mail_is_pseudonymized_with_person_token_before_model():
    tok = _new_firm()
    pid = _add_person(tok)
    mail = ("Dzien dobry, pisze Anna Zielinski (anna.zielinski@borealis.example, tel. 601 222 333). "
            "Pozdrawiam, Zielinski. Prosze o kontakt z p. Zielinskiego. Anna")
    out = core.pseudonymize_text(mail)
    for secret in ("Anna", "Zielinsk", "borealis", "601 222 333"):
        assert secret not in out, out
    assert f"CO{pid}" in out
    assert core.firms_in_text(out) == [tok]          # osoba (COn) wskazuje swoja firme


def test_first_name_alone_not_replaced_when_shared_between_persons():
    t1, t2 = _new_firm("Firma Jeden"), _new_firm("Firma Dwa")
    _add_person(t1, "Jan", "Kowalczyk", "600 000 001", "jk@jeden.example")
    _add_person(t2, "Jan", "Wisniewski", "600 000 002", "jw@dwa.example")
    out = core.pseudonymize_text("Jan Kowalczyk prosi o oferte. Jan")
    assert "Kowalczyk" not in out and out.endswith("Jan")      # samo imie niejednoznaczne, wiec zostaje


def test_pdf_gets_person_from_crm_but_model_summary_does_not():
    tok = _new_firm()
    _add_person(tok)
    prep = core.prepare_offer(_offer(tok))
    info = documents.write_pdf(prep)
    text = _pdf_text(info["path"])
    assert "Anna Zielinski" in text and "601 222 333" in text and "anna.zielinski@borealis.example" in text
    summary = json.dumps(core.summarize_offer_for_model(prep, [info]), ensure_ascii=False)
    for secret in ("Anna", "Zielinski", "borealis", "601 222 333"):
        assert secret not in summary
    assert tok in summary


def test_pdf_without_person_has_blanks_not_names():
    tok = _new_firm("Pusta Firma")
    text = _pdf_text(documents.write_pdf(core.prepare_offer(_offer(tok)))["path"])
    assert "Pusta Firma" in text and "Zielinski" not in text and "Imię i nazwisko:" in text


def test_contract_gets_person_from_crm():
    tok = _new_firm()
    _add_person(tok)
    contract = core.prepare_offer(_offer(tok))
    assert "Anna Zielinski" in _pdf_text(documents.write_contract(contract)["path"])


def test_erase_removes_persons():
    tok = _new_firm()
    _add_person(tok)
    cid = core.parse_contact_token(tok)
    db.erase_contact(cid)
    assert db.list_persons(cid) == []
