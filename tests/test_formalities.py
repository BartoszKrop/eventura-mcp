"""Wymogi formalne wg wielkosci eventu: po jednym przypadku na kazdy prog (50/51, 150/151, 299/300, 999/1000)."""
import pytest

from eventura import core
from eventura.formalities import required_formalities


def codes(r, required=True):
    return {i["code"] for i in r["items"] if i["required"] is required}


def test_up_to_50_no_special_formalities():
    r = required_formalities(50, outdoor=False, sells_alcohol=False, music=False)
    assert r["size_class"] == "do_50" and codes(r) == set() and "F0" in codes(r, False)


def test_51_needs_fire_safety_only():
    r = required_formalities(51, outdoor=False, sells_alcohol=False, music=False)
    assert r["size_class"] == "51_150" and codes(r) == {"F1"}


def test_150_vs_151_security_and_oc():
    assert "F2" not in codes(required_formalities(150, outdoor=False))
    r151 = required_formalities(151, outdoor=False)
    assert "F2" in codes(r151) and r151["size_class"] == "od_151"


def test_building_mass_event_from_300():
    assert not required_formalities(299, outdoor=False)["mass_event"]
    r = required_formalities(300, outdoor=False)
    assert r["mass_event"] and r["size_class"] == "impreza_masowa"
    f3 = next(i for i in r["items"] if i["code"] == "F3")
    assert "30 dni" in f3["lead_time"]


def test_outdoor_mass_event_from_1000():
    assert not required_formalities(999, outdoor=True)["mass_event"]
    assert required_formalities(1000, outdoor=True)["mass_event"]
    assert required_formalities(500, outdoor=False)["mass_event"]       # w budynku juz impreza masowa
    assert not required_formalities(500, outdoor=True)["mass_event"]    # w plenerze jeszcze nie


def test_closed_company_event_is_not_mass_event_but_flagged():
    r = required_formalities(400, outdoor=False, public_event=False)
    assert not r["mass_event"] and any("prawn" in n for n in r["notes"])


def test_unknown_outdoor_is_not_mentioned():
    r = required_formalities(400)
    assert r["mass_event"] and not any("plener" in n.lower() for n in r["notes"])


def test_alcohol_and_music_flags():
    r = required_formalities(40, outdoor=False, sells_alcohol=True, music=True)
    assert {"F4", "F5"} <= codes(r)
    unknown = required_formalities(40, outdoor=False)
    assert not {"F4", "F5"} & {i["code"] for i in unknown["items"]}   # brak flagi nie tworzy pozycji "do ustalenia"


def test_formalities_wired_into_policy_for_every_size():
    small = core.validate_event_policy(30, 10000, 0, 30)
    assert small["formalities"]["size_class"] == "do_50"
    big = core.validate_event_policy(320, 90000, 0, 30, outdoor=False, public_event=True)
    assert big["formalities"]["mass_event"] and big["requires_security_and_oc"]
    # P3 (regulamin) i F2 (formalnosci) maja ten sam prog
    for g in (150, 151):
        p = core.validate_event_policy(g, 1000, 0, 30)
        assert p["requires_security_and_oc"] == ("F2" in codes(p["formalities"]))


def test_cost_result_contains_formalities():
    c = core.calculate_event_cost("V-KRK-01", 60, "basic", "none", 0)
    assert c["policy"]["formalities"]["size_class"] == "51_150"


def test_flags_must_be_boolean():
    with pytest.raises(core.ToolInputError):
        core.validate_event_policy(100, 1000, 0, 30, outdoor="tak")


def test_inquiry_stores_flags():
    r = core.save_inquiry("C42", guests_count=80, outdoor=True, sells_alcohol=False)
    assert r["outdoor"] is True and r["sells_alcohol"] is False and r["music"] is None
    row = core.list_inquiries(inquiry_id=r["inquiry_id"])["inquiries"][0]
    assert row["outdoor"] is True and row["sells_alcohol"] is False and row["music"] is None
    core.save_inquiry("C42", inquiry_id=r["inquiry_id"], music=True)
    row = core.list_inquiries(inquiry_id=r["inquiry_id"])["inquiries"][0]
    assert row["music"] is True and row["outdoor"] is True
