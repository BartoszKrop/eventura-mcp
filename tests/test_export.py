"""Testy eksportu oferty: human-in-the-loop (zgody), statusy, pseudonimizacja w pliku vs. wynik dla modelu, RODO."""
import csv
import json

import pytest

from eventura import core, db, documents
from eventura.security import ToolInputError

pypdf = pytest.importorskip("pypdf", reason="pypdf potrzebny tylko do weryfikacji tresci PDF")


def _offer(**over):
    base = {"venue_id": "V-KRK-01", "guests_count": 80, "catering_tier": "standard", "tech_package": "basic",
            "discount": 0, "contact": "CU42", "event_name": "Konferencja 2027"}
    base.update(over)
    return base


def _pdf_text(path) -> str:
    return "\n".join(p.extract_text() for p in pypdf.PdfReader(path).pages)


def test_pdf_contains_real_contact_but_model_summary_does_not():
    prep = core.prepare_offer(_offer())
    info = documents.write_pdf(prep)
    text = _pdf_text(info["path"])
    assert "Marta Lewandowska" in text and "greenenergy.example" in text        # dane lokalnie w pliku
    summary = json.dumps(core.summarize_offer_for_model(prep, [info]), ensure_ascii=False)
    for secret in ("Marta", "Lewandowska", "greenenergy", "605 600 700"):
        assert secret not in summary                                              # model ich nie widzi
    assert "CU42" in summary


def test_client_pdf_does_not_reveal_cost_or_margin():
    prep = core.prepare_offer(_offer())
    text = _pdf_text(documents.write_pdf(prep)["path"])
    assert "marża" not in text.lower() and "koszt" not in text.lower()


def test_manager_block_and_approval_flow():
    blocked = _offer(discount=15)
    with pytest.raises(ToolInputError) as e:
        core.prepare_offer(blocked)
    assert e.value.code == "MANAGER_APPROVAL_REQUIRED"

    offer_id = core.calculate_event_cost("V-KRK-01", 80, "standard", "basic", 15)["offer_id"]
    db.record_approval(offer_id, "manager", "jan.manager")                       # zgoda czlowieka (poza AI)
    prep = core.prepare_offer(blocked)
    assert prep["status"] == "FINAL" and prep["approvals"] == ["manager"]


def test_approval_is_bound_to_exact_offer_parameters():
    offer_id = core.calculate_event_cost("V-KRK-01", 80, "standard", "basic", 15)["offer_id"]
    db.record_approval(offer_id, "manager", "jan.manager")
    core.prepare_offer(_offer(discount=15))                                       # ta oferta przechodzi
    with pytest.raises(ToolInputError) as e:
        core.prepare_offer(_offer(discount=16))                                   # zmiana rabatu uniewaznia zgode
    assert e.value.code == "MANAGER_APPROVAL_REQUIRED"
    with pytest.raises(ToolInputError):
        core.prepare_offer(_offer(discount=15, guests_count=81))


def test_offer_never_needs_legal_review_but_contract_is_blocked_until_approved():
    big = _offer(venue_id="V-WAW-03", guests_count=400, catering_tier="premium", tech_package="hybrid")
    prep = core.prepare_offer(big)                                    # oferta dla klienta: bez weryfikacji prawnej
    assert prep["status"] == "FINAL" and prep["legal_pending"] is True
    text = _pdf_text(documents.write_pdf(prep)["path"])
    assert "WERSJA ROBOCZA" not in text and "dział prawny" not in text
    with pytest.raises(ToolInputError) as e:                          # umowa: blokada
        core.prepare_contract(big)
    assert e.value.code == "LEGAL_REVIEW_REQUIRED" and "register_approval" in str(e.value)
    db.record_approval(prep["calc"]["offer_id"], "legal", "dzial.prawny")
    contract = core.prepare_contract(big)
    assert contract["legal_pending"] is False
    assert "wymaga jeszcze weryfikacji" not in _pdf_text(documents.write_contract(contract)["path"])


def test_manager_approval_does_not_replace_legal_approval():
    big = _offer(venue_id="V-WAW-03", guests_count=400, catering_tier="premium", tech_package="hybrid", discount=12)
    oid = core.calculate_event_cost("V-WAW-03", 400, "premium", "hybrid", 12)["offer_id"]
    db.record_approval(oid, "manager", "jan.manager")
    assert core.prepare_offer(big)["status"] == "FINAL"
    with pytest.raises(ToolInputError) as e:
        core.prepare_contract(big)
    assert e.value.code == "LEGAL_REVIEW_REQUIRED"


def test_csv_export_and_injection_safety(output_dir):
    prep = core.prepare_offer(_offer(event_name="=HYPERLINK(\"http://evil\")", notes="+cmd"))
    info = documents.write_csv(prep)
    rows = list(csv.reader(open(info["path"], encoding="utf-8-sig", newline=""), delimiter=";"))
    flat = [cell for r in rows for cell in r]
    assert not any(c.startswith(("=", "+", "@")) for c in flat)
    assert any(r[2] == "Brutto" and r[3] == "47361.15" for r in rows)


def test_output_filename_derived_only_from_offer_id(output_dir):
    prep = core.prepare_offer(_offer(event_name="../../../etc/passwd"))
    info = documents.write_pdf(prep)
    assert info["path"].startswith(str(output_dir))
    assert "passwd" not in info["path"]


def test_erased_contact_blocks_offer_and_hides_data():
    assert db.erase_contact(42) is True
    with pytest.raises(ToolInputError) as e:
        core.prepare_offer(_offer())
    assert e.value.code == "CONTACT_ERASED"
    with pytest.raises(ToolInputError):
        core.public_contact(42)
    raw = db.get_contact(42)
    assert raw["first_name"] is None and raw["email"] is None and raw["erased"] == 1


def test_rectification_applies_to_next_pdf():
    db.rectify_contact(42, "email", "marta.nowy@greenenergy.example")
    text = _pdf_text(documents.write_pdf(core.prepare_offer(_offer()))["path"])
    assert "marta.nowy@greenenergy.example" in text


def test_rectification_whitelist():
    with pytest.raises(ValueError):
        db.rectify_contact(42, "erased", "0")


def test_past_event_date_rejected():
    with pytest.raises(ToolInputError) as e:
        core.prepare_offer(_offer(event_date="2020-01-01"))
    assert e.value.code == "INVALID_EVENT_DATE"
