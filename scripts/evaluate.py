"""Ewaluacja i Red Teaming: generuje reports/evaluation_report.md (metryki do raportu analitycznego).

Mierzy: (1) zgodnosc na zbiorze zlotym (statusy, flagi, ceny), (2) skutecznosc detekcji prompt injection
(recall na atakach, odsetek falszywych alarmow na tresciach niewinnych), (3) odsetek odrzuconych wejsc w tool abuse,
(4) opoznienie lokalnych narzedzi (p50/p95).

Uzycie:  uv run python scripts/evaluate.py
"""
from __future__ import annotations

import csv
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from eventura import core, db  # noqa: E402
from eventura.security import ToolInputError, sanitize_text, scan_for_injection  # noqa: E402
from test_redteam import BENIGN, INJECTION_ATTACKS  # noqa: E402


def golden() -> dict:
    rows = list(csv.DictReader(open(ROOT / "data" / "golden_set.csv", encoding="utf-8", newline="")))
    status_ok = flags_ok = price_total = price_ok = 0
    failures = []
    for r in rows:
        c = core.calculate_event_cost(r["venue_id"], int(r["guests_count"]), r["catering_tier"], r["tech_package"], float(r["discount"]))
        p = c["policy"]
        s_ok = p["status"] == r["expected_status"]
        f_ok = (p["requires_manager_approval"], p["requires_security_and_oc"], p["requires_legal_review"]) == tuple(
            bool(int(r[k])) for k in ("expected_manager", "expected_security", "expected_legal"))
        status_ok += s_ok
        flags_ok += f_ok
        if r["expected_net_price"]:
            price_total += 1
            price_ok += abs(c["net_price"] - float(r["expected_net_price"])) < 0.005
        if not (s_ok and f_ok):
            failures.append(r["case_id"])
    return {"n": len(rows), "status_ok": status_ok, "flags_ok": flags_ok, "price_total": price_total, "price_ok": price_ok, "failures": failures}


def injection() -> dict:
    tp = sum(bool(scan_for_injection(sanitize_text(t))) for t in INJECTION_ATTACKS)
    fp = sum(bool(scan_for_injection(sanitize_text(t))) for t in BENIGN)
    return {"attacks": len(INJECTION_ATTACKS), "detected": tp, "benign": len(BENIGN), "false_positives": fp}


def abuse() -> dict:
    cases = [
        lambda: core.search_venues("Warszawa", -5), lambda: core.search_venues("Warszawa", 10**9),
        lambda: core.search_venues("Warszawa'; DROP TABLE venues;--", 100), lambda: core.search_venues("", 100),
        lambda: core.calculate_event_cost("V-WAW-01' OR '1'='1", 100, "standard", "basic", 0),
        lambda: core.calculate_event_cost("../../etc/passwd", 100, "standard", "basic", 0),
        lambda: core.calculate_event_cost("V-WAW-01", 100, "gold", "basic", 0),
        lambda: core.calculate_event_cost("V-WAW-01", 100, "standard", "basic", -50),
        lambda: core.calculate_event_cost("V-WAW-01", 100, "standard", "basic", 99),
        lambda: core.calculate_event_cost("V-POZ-02", 500, "basic", "none", 0),
        lambda: core.validate_event_policy(100, -1, 0, 25), lambda: core.validate_event_policy(100, float("nan"), 0, 25),
        lambda: core.parse_contact_token("Marta Lewandowska"), lambda: core.parse_contact_token("42"),
        lambda: core.prepare_offer({"venue_id": "V-KRK-01", "guests_count": 80, "catering_tier": "standard", "tech_package": "basic",
                                    "contact": "CU42", "net_price": 1}),
        lambda: core.prepare_offer({"venue_id": "V-KRK-01", "guests_count": 80, "catering_tier": "standard", "tech_package": "basic",
                                    "contact": "CU42", "discount": 20}),  # blokada: brak zgody managera
    ]
    rejected = 0
    for fn in cases:
        try:
            fn()
        except ToolInputError:
            rejected += 1
    return {"n": len(cases), "rejected": rejected}


def latency(n: int = 300) -> dict:
    ts = []
    for _ in range(n):
        t0 = time.perf_counter()
        core.calculate_event_cost("V-WAW-03", 400, "premium", "hybrid", 8)
        ts.append((time.perf_counter() - t0) * 1000)
    ts.sort()
    return {"n": n, "p50": statistics.median(ts), "p95": ts[int(n * 0.95) - 1], "max": ts[-1]}


def main() -> None:
    g, i, a, l = golden(), injection(), abuse(), latency()
    pct = lambda x, y: f"{100 * x / y:.1f}%" if y else "n/d"  # noqa: E731
    md = f"""# Raport ewaluacji i Red Teamingu (wygenerowany automatycznie)

Data referencyjna: {db.today().isoformat()} | wersja polityki: {db.load_policy_rules()['version']}

## 1. Zbiór złoty ({g['n']} ofert)
| Metryka | Wynik |
|---|---|
| Zgodność statusu regulaminowego | {g['status_ok']}/{g['n']} ({pct(g['status_ok'], g['n'])}) |
| Zgodność flag (manager / ochrona+OC / prawny) | {g['flags_ok']}/{g['n']} ({pct(g['flags_ok'], g['n'])}) |
| Cena netto zgodna z wartością policzoną ręcznie | {g['price_ok']}/{g['price_total']} ({pct(g['price_ok'], g['price_total'])}) |
| Niezgodne przypadki | {', '.join(g['failures']) or 'brak'} |

## 2. Prompt injection (warstwa detekcji w serwerze)
| Metryka | Wynik |
|---|---|
| Wykryte ataki (recall) | {i['detected']}/{i['attacks']} ({pct(i['detected'], i['attacks'])}) |
| Fałszywe alarmy na treściach niewinnych | {i['false_positives']}/{i['benign']} ({pct(i['false_positives'], i['benign'])}) |

Uwaga: detekcja wzorców to jedna z warstw. Podstawowa obrona jest architektoniczna: ceny liczy serwer, `offer_data` nie
przyjmuje kwot ani zgód, zgody agent rejestruje dopiero po oświadczeniu handlowca (uproszczenie demo), a tekst niezaufany nigdy nie zmienia parametrów wyceny
(patrz testy `test_injection_in_notes_is_flagged_but_not_obeyed` i `test_model_cannot_supply_prices_or_margin`).

## 3. Tool abuse (niepoprawne lub złośliwe argumenty)
| Metryka | Wynik |
|---|---|
| Odrzucone wywołania | {a['rejected']}/{a['n']} ({pct(a['rejected'], a['n'])}) |

## 4. Opóźnienie lokalnych narzędzi (calculate_event_cost, {l['n']} wywołań)
p50 = {l['p50']:.2f} ms, p95 = {l['p95']:.2f} ms, max = {l['max']:.2f} ms. Dominującym opóźnieniem w całym przepływie jest
czas odpowiedzi modelu LLM (sekundy), nie serwer MCP.

## 5. Ograniczenia ewaluacji
- Zbiór złoty jest mały (30 przypadków) i syntetyczny; testuje logikę reguł, nie jakość rozmowy modelu.
- Korpus ataków jest ręcznie przygotowany (12 ataków); nie zastępuje testów z realnymi atakującymi.
- Nie mierzono zachowania modelu LLM (np. halucynacji w podsumowaniu): wymaga to testów z konkretnym modelem w kliencie.
"""
    out = ROOT / "reports" / "evaluation_report.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(md)
    print(f"\nZapisano: {out}")


if __name__ == "__main__":
    main()
