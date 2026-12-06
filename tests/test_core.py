"""Testy logiki biznesowej: wyszukiwanie, kalkulacja (wartosci policzone recznie), progi regulaminowe."""
import pytest

from eventura import core
from eventura.security import ToolInputError


def test_search_venues_filters_city_and_capacity_sorted_by_cost():
    r = core.search_venues("Warszawa", 120)
    ids = [v["venue_id"] for v in r["venues"]]
    assert ids == ["V-WAW-02", "V-WAW-01", "V-WAW-04"]  # od najtanszej; V-WAW-03 (min 150) odpada
    costs = [v["indicative_venue_cost_net"] for v in r["venues"]]
    assert costs == sorted(costs)


def test_search_venues_ignores_diacritics_and_case():
    assert core.search_venues("krakow", 100)["count"] == core.search_venues("Kraków", 100)["count"] > 0
    assert core.search_venues("WROCŁAW", 50)["count"] > 0


def test_search_venues_no_results():
    assert core.search_venues("Szczecin", 100)["count"] == 0


def test_cost_hand_calculated_baseline():
    c = core.calculate_event_cost("V-WAW-01", 100, "standard", "basic", 0)
    # koszt: 12000+60*100=18000 ; 130*100=13000 ; 3000 => 34000
    assert c["cost_net_total"] == 34000.00
    # cena: 18000*1.25=22500 ; 13000*1.45=18850 ; 3000*1.6=4800 => 46150
    assert c["price_net_before_discount"] == 46150.00
    assert c["net_price"] == 46150.00
    assert c["vat_amount"] == 10614.50
    assert c["gross_price"] == 56764.50
    assert c["margin_pct"] == 26.33
    assert c["security_and_oc_included"] is False


def test_cost_with_discount():
    c = core.calculate_event_cost("V-WAW-01", 100, "standard", "basic", 10)
    assert c["discount_amount"] == 4615.00
    assert c["net_price"] == 41535.00
    assert c["margin_pct"] == 18.14


def test_security_and_oc_added_above_150_guests():
    c = core.calculate_event_cost("V-WAW-03", 400, "premium", "hybrid", 0)
    codes = {i["code"]: i for i in c["line_items"]}
    assert codes["SECURITY"]["cost_net"] == 9600.00 and codes["SECURITY"]["mandatory"]  # ceil(400/50)=8 osob
    assert codes["OC"]["cost_net"] == 3500.00 and codes["OC"]["mandatory"]  # 1500 + 5*400
    assert c["net_price"] == 225880.00
    assert c["security_and_oc_included"] is True


def test_exactly_150_guests_has_no_security_151_has():
    assert core.calculate_event_cost("V-KRK-01", 150, "basic", "none", 0)["security_and_oc_included"] is False
    c = core.calculate_event_cost("V-KRK-01", 151, "basic", "none", 0)
    assert c["security_and_oc_included"] is True
    sec = next(i for i in c["line_items"] if i["code"] == "SECURITY")
    assert sec["cost_net"] == 4800.00  # ceil(151/50)=4 osoby


def test_guests_must_fit_venue_capacity():
    with pytest.raises(ToolInputError) as e:
        core.calculate_event_cost("V-WAW-02", 121, "basic", "none", 0)  # max 120
    assert e.value.code == "GUESTS_OUT_OF_CAPACITY"


def test_unknown_venue():
    with pytest.raises(ToolInputError) as e:
        core.calculate_event_cost("V-XXX-99", 50, "basic", "none", 0)
    assert e.value.code == "VENUE_NOT_FOUND"


@pytest.mark.parametrize("discount,margin,manager", [
    (10, 25, False),      # dokladnie 10% jest dozwolone
    (10.01, 25, True),    # >10% blokuje
    (0, 20, False),       # marza dokladnie 20% jest dozwolona
    (0, 19.99, True),     # <20% blokuje
    (5, None, False),     # brak marzy: P2 nieoceniony
])
def test_policy_boundaries_manager(discount, margin, manager):
    p = core.validate_event_policy(100, 50000, discount, margin)
    assert p["requires_manager_approval"] is manager


def test_policy_legal_threshold_and_security_threshold():
    assert core.validate_event_policy(100, 100000, 0, 25)["requires_legal_review"] is False
    assert core.validate_event_policy(100, 100000.01, 0, 25)["requires_legal_review"] is True
    assert core.validate_event_policy(150, 1000, 0, 25)["requires_security_and_oc"] is False
    assert core.validate_event_policy(151, 1000, 0, 25)["requires_security_and_oc"] is True


def test_policy_status_precedence_manager_over_legal():
    p = core.validate_event_policy(400, 200000, 12, 30)
    assert p["status"] == "BLOKADA_WYMAGANA_ZGODA_MANAGERA"
    assert p["requires_legal_review"] is True


def test_policy_without_margin_is_flagged_incomplete():
    assert core.validate_event_policy(50, 20000, 3, None)["status"] == "NIEKOMPLETNA_OCENA_BRAK_MARZY"
