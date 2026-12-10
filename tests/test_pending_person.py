"""Osoba z maila bez imienia: e-mail i telefon zapisywane przy firmie (COTn -> COn), bez udzialu modelu w danych."""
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


def test_known_domain_attaches_nameless_person_immediately():
    tok = _firm("Delta Test", "delta-test.example")
    mail = "Prosze o oferte. Kasia, kasia@delta-test.example, 603 333 444"
    out = core.pseudonymize_mail(mail, ["delta-test.example"])
    persons = db.list_persons(_cid(tok))
    assert len(persons) == 1 and persons[0]["first_name"] == "" and persons[0]["personal_email"] == "kasia@delta-test.example"
    assert f"CO{persons[0]['id']}" in out and "COT" not in out
    assert core.firms_in_text(out) == [tok]


def test_new_firm_gets_person_through_create_contact_and_no_duplicate():
    token = f"COT{core._register_pending('anna@nowa.example', '604 555 666')}"
    res = core.create_contact("Nowa Firma", email_domain="nowa.example", person=token)
    assert res["created"] and res["person"]["linked"] and res["person"]["created"]
    cid = _cid(res["contact_token"])
    assert [p["personal_email"] for p in db.list_persons(cid)] == ["anna@nowa.example"]
    again = core.save_inquiry(res["contact_token"], city="Krakow", person=token)    # ten sam token drugi raz
    assert again["person"]["linked"] and not again["person"]["created"] and len(db.list_persons(cid)) == 1


def test_same_email_pasted_twice_reuses_pending_and_person():
    t1 = core.pseudonymize_mail(MAIL, [])
    t2 = core.pseudonymize_mail(MAIL, [])
    assert t1 == t2


def test_unknown_or_invalid_person_token_is_soft_error():
    res = core.create_contact("Firma Bez Osoby", person="COT99999")
    assert res["created"] and res["person"]["linked"] is False and "CRM" in res["person"]["note"]
    res2 = core.create_contact("Inna Firma", person="Jan Kowalski")
    assert res2["created"] and res2["person"]["linked"] is False


def test_no_person_when_company_not_created():
    _firm("Acme Twin")
    res = core.create_contact("Acme Twin Software", person=f"COT{core._register_pending('a@b.example', None)}")
    if not res.get("created") and "contact_token" not in res:
        assert "person" not in res                     # kandydaci: brak firmy, wiec brak podpiecia


def test_cot_token_not_accepted_as_company():
    with pytest.raises(ToolInputError):
        core.parse_contact_token("COT1")


def test_pdf_uses_nameless_person_details_and_prefers_named_person():
    tok = _firm("Pdf Firma", "pdf-firma.example")
    core.pseudonymize_mail("Hej, buba@pdf-firma.example, 605 777 888", ["pdf-firma.example"])
    offer = {"venue_id": "V-KRK-01", "guests_count": 80, "catering_tier": "standard", "tech_package": "basic",
             "discount": 0, "contact": tok, "event_name": "Test"}
    text = "\n".join(p.extract_text() for p in pypdf.PdfReader(documents.write_pdf(core.prepare_offer(offer))["path"]).pages)
    assert "buba@pdf-firma.example" in text and "605 777 888" in text
    db.create_person(_cid(tok), "Jan", "Nazwany", "606 000 111", "jan@pdf-firma.example")
    text2 = "\n".join(p.extract_text() for p in pypdf.PdfReader(documents.write_pdf(core.prepare_offer(offer))["path"]).pages)
    assert "Jan Nazwany" in text2 and "jan@pdf-firma.example" in text2


def test_new_company_gets_person_even_if_model_omits_person_parameter():
    out = core.pseudonymize_mail(MAIL, ["nowa-firma.example"])
    assert "COT" in out
    res = core.create_contact("Firma Bez Parametru", email_domain="nowa-firma.example")      # bez person
    assert res["person"]["linked"] and res["person"]["auto"]
    persons = db.list_persons(_cid(res["contact_token"]))
    assert len(persons) == 1 and persons[0]["personal_email"] == "ewa@nowa-firma.example" and persons[0]["first_name"] == ""
    again = core.save_inquiry(res["contact_token"], city="Krakow")                          # ta sama osoba, bez duplikatu
    assert "person" not in again or not again["person"].get("created")
    assert len(db.list_persons(_cid(res["contact_token"]))) == 1


def test_auto_attach_skipped_when_ambiguous_or_stale():
    core.pseudonymize_mail("a@jeden.example 601 000 001", [])
    core.pseudonymize_mail("b@dwa.example 602 000 002", [])
    res = core.create_contact("Niejednoznaczna Firma")
    assert "person" not in res and db.list_persons(_cid(res["contact_token"])) == []         # dwie oczekujace: nie zgadujemy
    core._pending_persons.clear()
    core.pseudonymize_mail("c@trzy.example 603 000 003", [])
    for p in core._pending_persons.values():
        p["ts"] -= 3600                                                                       # mail sprzed godziny
    res2 = core.create_contact("Stara Firma")
    assert "person" not in res2


def test_no_auto_attach_when_updating_existing_inquiry():
    tok = _firm("Istniejaca Firma")
    core.pseudonymize_mail("d@cztery.example 604 000 004", [])
    iid = core.save_inquiry(tok, city="Krakow", person="x")["inquiry_id"]    # nieprawidlowy token: bez automatu
    core.save_inquiry(tok, city="Gdansk", inquiry_id=iid)
    assert db.list_persons(_cid(tok)) == []
