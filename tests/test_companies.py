"""Firmy (kontakt = firma): normalizacja nazwy, find_company, create_contact bez duplikatow, resolve_case, rejestr ofert."""
import sqlite3
from contextlib import closing

import pytest

from eventura import companies, core, db
from eventura.security import ToolInputError


# --- normalizacja ---------------------------------------------------------------------------------

@pytest.mark.parametrize("raw,key", [
    ("Acme Software Sp. z o.o.", "acme software"),
    ("ACME SOFTWARE sp. z o.o.", "acme software"),
    ("Nordic Logistics S.A.", "nordic logistics"),
    ("Łódzka Fabryka Żurawi sp.j.", "lodzka fabryka zurawi"),
    ("Firma XYZ Sp. z o.o. sp. k.", "firma xyz"),
    ("Smith & Sons GmbH", "smith sons"),
    ("Sp. z o.o.", "sp z o o"),                 # nic nie zostaje: wraca pelny klucz
])
def test_normalize_company(raw, key):
    assert companies.normalize_company(raw) == key


def test_clean_domain_keeps_only_domain_and_ignores_free_mail():
    assert companies.clean_domain("jan.kowalski@Acme-Software.PL") == "acme-software.pl"
    assert companies.clean_domain("jan@gmail.com") is None
    assert companies.clean_domain(None) is None
    with pytest.raises(ToolInputError):
        companies.clean_domain("to nie domena")


def test_extract_domains_skips_free_mail():
    assert companies.extract_domains("a@wp.pl, b@acme.pl, c@acme.pl, d@x-corp.com") == ["acme.pl", "x-corp.com"]


# --- find_company ------------------------------------------------------------------------------------

def test_find_company_exact_after_normalization():
    r = core.find_company("acme software SP Z O O")
    assert r["result"] == "match" and r["contact_token"] == "CU1"


def test_find_company_with_legal_form_and_diacritics():
    assert core.find_company("Nordic Logistics SA")["contact_token"] == "CU2"
    assert core.find_company("BIOFARMA POLSKA")["contact_token"] == "CU3"


def test_find_company_by_email_domain():
    r = core.find_company(email_domain="jan.nowak@technova.example")
    assert r["result"] == "match" and r["contact_token"] == "CU5" and r["matched_by"] == "email_domain"


def test_find_company_free_mail_domain_is_not_enough():
    with pytest.raises(ToolInputError):
        core.find_company(email_domain="ktos@gmail.com")


def test_find_company_typo_gives_candidates_not_match():
    r = core.find_company("Acme Sofware")
    assert r["result"] == "candidates" and r["candidates"][0]["contact_token"] == "CU1"


def test_find_company_short_name_contained_in_longer_is_candidate():
    r = core.find_company("Acme")
    assert r["result"] == "candidates" and r["candidates"][0]["contact_token"] == "CU1"


def test_find_company_unknown_is_none():
    assert core.find_company("Zupelnie Inna Spolka")["result"] == "none"


def test_find_company_two_similar_companies_ask():
    core.create_contact("Acme Logistics Sp. z o.o.")
    r = core.find_company("Acme")
    assert r["result"] == "candidates" and len(r["candidates"]) == 2


def test_find_company_domain_conflicting_with_name_asks():
    r = core.find_company("Nordic Logistics", "biofarma.example")
    assert r["result"] == "candidates"
    tokens = {c["contact_token"] for c in r["candidates"]}
    assert tokens == {"CU2", "CU3"}


def test_find_company_ignores_erased_contacts():
    db.erase_contact(1)
    assert core.find_company("Acme Software")["result"] == "none"


def test_find_company_result_has_no_personal_data():
    blob = str(core.find_company("Acme Software")) + str(core.find_company("Acme"))
    for secret in ("Jan", "Kowalski", "kowalski", "+48"):
        assert secret not in blob


# --- create_contact bez duplikatow ----------------------------------------------------------------------

def test_create_contact_returns_existing_company():
    r = core.create_contact("ACME Software sp. z o.o.")
    assert r["created"] is False and r["contact_token"] == "CU1"
    assert len(db.list_contacts_public()) == 6


def test_create_contact_new_company_stores_key_and_domain():
    r = core.create_contact("Nowa Firma S.A.", "CEO", email_domain="szef@nowa-firma.pl")
    assert r["created"] is True
    c = db.get_contact(int(r["contact_token"][2:]))
    assert c["company_key"] == "nowa firma" and c["email_domain"] == "nowa-firma.pl"
    assert core.find_company(email_domain="nowa-firma.pl")["contact_token"] == r["contact_token"]


def test_create_contact_similar_company_needs_confirmation():
    r = core.create_contact("Acme")
    assert r["created"] is False and r["candidates"]
    assert core.create_contact("Acme", force_new=True)["created"] is True


# --- resolve_case ---------------------------------------------------------------------------------------

def test_resolve_case_inquiry_id_wins_without_questions():
    core.save_inquiry("CU1", guests_count=40)
    core.save_inquiry("CU1", guests_count=50)
    r = core.resolve_case(company="Acme", inquiry_id="CU1_2")
    assert r["result"] == "resolved" and r["inquiry"]["inquiry_id"] == "CU1_2"


def test_resolve_case_single_inquiry_is_taken():
    core.save_inquiry("CU1", guests_count=40, event_date="2027-01-14")
    r = core.resolve_case(company="Acme Software")
    assert r["result"] == "resolved" and r["inquiry"]["inquiry_id"] == "CU1_1"


def test_resolve_case_many_asks_with_dates():
    core.save_inquiry("CU1", guests_count=40, event_date="2027-01-14")
    core.save_inquiry("CU1", guests_count=80)
    r = core.resolve_case(company="Acme Software sp. z o.o.")
    assert r["result"] == "choose" and len(r["options"]) == 2
    assert all("zapisano" in o and "status:" in o for o in r["options"])
    assert any(o.startswith("CU1_1") and "14.01.2027" in o and "40 osób" in o for o in r["options"])
    assert "Nie licz" in r["instruction"]


def test_resolve_case_zero_cases_and_unknown_company():
    assert core.resolve_case(company="Acme Software")["result"] == "no_cases"
    assert core.resolve_case(company="Nie Ma Takiej")["result"] == "company_not_found"
    assert core.resolve_case(company="Acme")["result"] == "company_ambiguous"


def test_resolve_case_validates_input():
    with pytest.raises(ToolInputError):
        core.resolve_case()
    with pytest.raises(ToolInputError):
        core.resolve_case(company="Acme Software", kind="contract")
    with pytest.raises(ToolInputError):
        core.resolve_case(inquiry_id="CU1_99")


# --- rejestr ofert, wersje, statusy ------------------------------------------------------------------------

def _export(token_inquiry: tuple[str, str], fmt="pdf"):
    from eventura import documents
    token, iid = token_inquiry
    prep = core.prepare_offer({"venue_id": "V-WAW-01", "guests_count": 100, "catering_tier": "standard",
                               "tech_package": "basic", "contact": token, "inquiry_id": iid})
    info = documents.write_pdf(prep) if fmt == "pdf" else documents.write_csv(prep)
    core.record_export(prep, info, "offer")
    return info


def test_exports_are_listed_with_versions_and_dates():
    iid = core.save_inquiry("CU1", guests_count=100)["inquiry_id"]
    _export(("CU1", iid))
    _export(("CU1", iid))
    offers = core.list_offers(company="Acme Software")["offers"]
    assert {o["version"] for o in offers} == {1, 2}
    assert {o["file_name"] for o in offers} == {"CU1_1_oferta.pdf", "CU1_1_oferta_2.pdf"}
    assert all("zapisano" in o["label"] for o in offers)
    assert core.list_offers(inquiry_id=iid)["count"] == 2 and core.list_offers(contact="CU2")["count"] == 0


def test_inquiry_label_shows_offer_status():
    iid = core.save_inquiry("CU1", guests_count=100)["inquiry_id"]
    assert "bez oferty" in core.list_inquiries(inquiry_id=iid)["inquiries"][0]["label"]
    _export(("CU1", iid))
    assert "oferta wygenerowana" in core.list_inquiries(inquiry_id=iid)["inquiries"][0]["label"]


def test_resolve_case_offers():
    iid = core.save_inquiry("CU1", guests_count=100)["inquiry_id"]
    _export(("CU1", iid))
    assert core.resolve_case(company="Acme Software", kind="offer")["result"] == "resolved"
    _export(("CU1", iid))
    r = core.resolve_case(company="Acme Software", kind="offer")
    assert r["result"] == "choose" and len(r["options"]) == 2


def test_list_offers_unknown_company_does_not_leak_all():
    assert core.list_offers(company="Nie Ma Takiej")["count"] == 0


# --- migracja starej bazy ---------------------------------------------------------------------------------

def test_old_contacts_table_gets_company_key_backfilled():
    with closing(sqlite3.connect(db.DB_PATH)) as con:
        con.execute("DROP INDEX idx_contacts_company_key")
        con.execute("DROP INDEX idx_contacts_email_domain")
        con.execute("ALTER TABLE contacts DROP COLUMN company_key")
        con.execute("ALTER TABLE contacts DROP COLUMN email_domain")
        con.execute("DROP TABLE offers")
        con.commit()
    assert core.find_company("Acme Software")["contact_token"] == "CU1"
    assert core.list_offers()["count"] == 0
