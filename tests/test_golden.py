"""Zbior zlotego (golden set): 30 ofert z oczekiwanym wynikiem. Wartosci expected_net_price policzono recznie
(niezaleznie od kodu); puste pole = sprawdzane sa tylko statusy i flagi."""
import csv
from pathlib import Path

import pytest

from eventura import core

GOLDEN = Path(__file__).resolve().parent.parent / "data" / "golden_set.csv"
CASES = list(csv.DictReader(open(GOLDEN, encoding="utf-8", newline="")))


def test_golden_set_size():
    assert len(CASES) >= 30


@pytest.mark.parametrize("case", CASES, ids=[c["case_id"] for c in CASES])
def test_golden_case(case):
    c = core.calculate_event_cost(
        case["venue_id"], int(case["guests_count"]), case["catering_tier"], case["tech_package"], float(case["discount"])
    )
    p = c["policy"]
    assert p["status"] == case["expected_status"], case["comment"]
    assert p["requires_manager_approval"] == bool(int(case["expected_manager"]))
    assert p["requires_security_and_oc"] == bool(int(case["expected_security"]))
    assert p["requires_legal_review"] == bool(int(case["expected_legal"]))
    if case["expected_net_price"]:
        assert c["net_price"] == pytest.approx(float(case["expected_net_price"]), abs=0.005)
