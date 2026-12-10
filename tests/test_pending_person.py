"""Nowa firma zawsze dostaje osobe kontaktowa (z danymi z maila albo pusta); firma istniejaca: nic sie nie tworzy."""
import pytest

from eventura import core, db, documents
from eventura.security import ToolInputError

pypdf = pytest.importorskip("pypdf", reason="pypdf potrzebny tylko do weryfikacji tresci PDF")

MAIL = "Dzien dobry, prosimy o oferte. Pozdrawiam, Ewa Test, ewa@nowa-firma.example, tel. +48 602 111 222"


def _firm(name, domain=None):
    return core.create_contact(name, email_domain=domain, force_new=True)["contact_token"]


def _cid(tok):
    return core.parse_contact_token(tok)


def test_unknown_person_is_captured_and_masked():
    out = core.pseudonymize_mail(MAIL, ["nowa-firma.example"])
    assert "COT" in out and "ewa@nowa-firma.example" not in out and "602 111 222" not in out
    assert "[EMAIL]" not in out and "[PHONE]" not in out          # dane zastapione tokenem, nie tylko zamaskowane


def test_pesel_still_masked_not_captured():
    out = core.pseudonymize_mail("PESEL 44051401359, e-mail x@y.example", [])
    assert "44051401359" not in out and "[PESEL]" in out


def test_existing_firm_gets_no_person_even_if_mail_has_its_domain():
    tok = _firm("Delta Test", "delta-test.example")
    before = db.list_persons(_cid(tok))                          # firma powstala wczesniej (z pusta osoba)
    out = core.pseudonymize_mail("Prosze o oferte. Kasia, kasia@delta-test.example, 603 333 444", ["delta-test.example"])
    assert db.list_persons(_cid(tok)) == before                  # istniejaca firma: nic sie nie dzieje
    assert "kasia@delta-test.example" not in out and "603 333 444" not in out


def test_new_firm_gets_person_with_mail_data_and_no_duplicate():
    token = f"COT{core._register_pending('anna@nowa.example', '604 555 666')}"
    res = core.create_contact("Nowa Firma", email_domain="nowa.example", person=token)
    assert res["created"] and res["person"]["linked"]
    cid = _cid(res["contact_token"])
    persons = db.list_persons(cid)
    assert len(persons) == 1 and persons[0]["personal_email"] == "anna@nowa.example" and persons[0]["first_name"] == ""
    again = core.save_inquiry(res["contact_token"], city="Krakow")
    assert "person" not in again and len(db.list_persons(cid)) == 1


def test_new_firm_gets_person_even_if_model_omits_person_parameter():
    out = core.pseudonymize_mail(MAIL, ["nowa-firma.example"])
    assert "COT" in out
    res = core.create_contact("Firma Bez Parametru", email_domain="nowa-firma.example")
    assert res["person"]["linked"] and res["person"]["auto"]
    persons = db.list_persons(_cid(res["contact_token"]))
    assert len(persons) == 1 and persons[0]["personal_email"] == "ewa@nowa-firma.example" and persons[0]["first_name"] == ""


def test_new_firm_without_mail_data_gets_empty_person():
    res = core.create_contact("Firma Bez Maila")
    assert res["created"] and res["person"]["linked"] and res["person"]["empty"]
    persons = db.list_persons(_cid(res["contact_token"]))
    assert len(persons) == 1 and persons[0]["first_name"] == "" and persons[0]["personal_email"] is None and persons[0]["contact_id"] == _cid(res["contact_token"])


def test_ambiguous_or_stale_pending_gives_empty_person():
    core.pseudonymize_mail("a@jeden.example 601 000 001", [])
    core.pseudonymize_mail("b@dwa.example 602 000 002", [])
    res = core.create_contact("Niejednoznaczna Firma")
    p = db.list_persons(_cid(res["contact_token"]))
    assert len(p) == 1 and p[0]["personal_email"] is None                 # nie zgadujemy, ktora osoba
    core._pending_persons.clear()
    core.pseudonymize_mail("c@trzy.example 603 000 003", [])
    for x in core._pending_persons.values():
        x["ts"] -= 3600
    res2 = core.create_contact("Stara Firma")
    assert db.list_persons(_cid(res2["contact_token"]))[0]["personal_email"] is None


def test_invalid_person_token_still_creates_empty_person():
    res = core.create_contact("Firma Zly Token", person="COT99999")
    assert res["created"] and db.list_persons(_cid(res["contact_token"]))[0]["first_name"] == ""
    res2 = core.create_contact("Inna Firma", person="Jan Kowalski")
    assert res2["created"] and len(db.list_persons(_cid(res2["contact_token"]))) == 1


def test_existing_firm_match_creates_no_person():
    tok = _firm("Acme Twin")
    core.pseudonymize_mail("d@cztery.example 604 000 004", [])
    res = core.create_contact("Acme Twin")                                  # ta sama firma: dopasowanie, bez tworzenia
    assert not res.get("created")
    assert len(db.list_persons(_cid(tok))) == 1                             # tylko osoba z pierwszego utworzenia
    assert "person" not in res


def test_save_inquiry_never_creates_person():
    tok = _firm("Istniejaca Firma")
    n = len(db.list_persons(_cid(tok)))
    core.pseudonymize_mail("e@piec.example 605 000 005", [])
    iid = core.save_inquiry(tok, city="Krakow")["inquiry_id"]
    core.save_inquiry(tok, city="Gdansk", inquiry_id=iid)
    assert len(db.list_persons(_cid(tok))) == n


def test_cot_token_not_accepted_as_company():
    with pytest.raises(ToolInputError):
        core.parse_contact_token("COT1")


def test_pdf_uses_person_details_and_prefers_named_person():
    core.pseudonymize_mail("Hej, buba@pdf-firma.example, 605 777 888", [])
    res = core.create_contact("Pdf Firma", email_domain="pdf-firma.example", force_new=True)
    tok = res["contact_token"]
    offer = {"venue_id": "V-KRK-01", "guests_count": 80, "catering_tier": "standard", "tech_package": "basic",
             "discount": 0, "contact": tok, "event_name": "Test"}
    text = "\n".join(p.extract_text() for p in pypdf.PdfReader(documents.write_pdf(core.prepare_offer(offer))["path"]).pages)
    assert "buba@pdf-firma.example" in text and "605 777 888" in text
    db.create_person(_cid(tok), "Jan", "Nazwany", "606 000 111", "jan@pdf-firma.example")
    text2 = "\n".join(p.extract_text() for p in pypdf.PdfReader(documents.write_pdf(core.prepare_offer(offer))["path"]).pages)
    assert "Jan Nazwany" in text2 and "jan@pdf-firma.example" in text2


def test_same_mail_after_database_wipe_gets_fresh_pending_person():
    """Po zerowaniu bazy (bez restartu serwera) ten sam mail nie moze dostac starego tokenu przypisanego do usunietej firmy."""
    from contextlib import closing
    mail = "Prosze o oferte. Ola Test, ola@po-resecie.example, tel. +48 605 777 888"
    tok1 = core.pseudonymize_mail(mail, []).split("tel. ")[1].strip()
    first = core.create_contact("Przed Resetem Test", force_new=True, person=tok1)
    assert first["person"]["linked"] and not first["person"].get("empty")
    with closing(db._rw()) as con:                                   # jak reset_numbering.py --wipe-companies
        for t in ("approvals", "offers", "inquiries", "contact_persons", "contacts"):
            con.execute(f"DELETE FROM {t}")
        con.commit()
    out = core.pseudonymize_mail(mail, [])
    tok2 = out.split("tel. ")[1].strip()
    assert tok2.startswith("COT") and tok2 != tok1
    second = core.create_contact("Po Resecie Test", force_new=True, person=tok2)
    cid = core.parse_contact_token(second["contact_token"])
    assert any(p["personal_email"] == "ola@po-resecie.example" for p in db.list_persons(cid))

