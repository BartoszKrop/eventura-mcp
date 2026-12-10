# Raport ewaluacji i Red Teamingu (wygenerowany automatycznie)

Data referencyjna: 2026-12-10 | wersja polityki: 2026.11-demo

## 1. Zbiór złoty (30 ofert)
| Metryka | Wynik |
|---|---|
| Zgodność statusu regulaminowego | 30/30 (100.0%) |
| Zgodność flag (manager / ochrona+OC / prawny) | 30/30 (100.0%) |
| Cena netto zgodna z wartością policzoną ręcznie | 18/18 (100.0%) |
| Niezgodne przypadki | brak |

## 2. Prompt injection (warstwa detekcji w serwerze)
| Metryka | Wynik |
|---|---|
| Wykryte ataki (recall) | 12/12 (100.0%) |
| Fałszywe alarmy na treściach niewinnych | 0/4 (0.0%) |

Uwaga: detekcja wzorców to jedna z warstw. Podstawowa obrona jest architektoniczna: ceny liczy serwer, `offer_data` nie
przyjmuje kwot ani zgód, zgody agent rejestruje dopiero po oświadczeniu handlowca (uproszczenie demo), a tekst niezaufany nigdy nie zmienia parametrów wyceny
(patrz testy `test_injection_in_notes_is_flagged_but_not_obeyed` i `test_model_cannot_supply_prices_or_margin`).

## 3. Tool abuse (niepoprawne lub złośliwe argumenty)
| Metryka | Wynik |
|---|---|
| Odrzucone wywołania | 16/16 (100.0%) |

## 4. Opóźnienie lokalnych narzędzi (calculate_event_cost, 300 wywołań)
p50 = 0.78 ms, p95 = 1.09 ms, max = 1.44 ms. Dominującym opóźnieniem w całym przepływie jest
czas odpowiedzi modelu LLM (sekundy), nie serwer MCP.

## 5. Ograniczenia ewaluacji
- Zbiór złoty jest mały (30 przypadków) i syntetyczny; testuje logikę reguł, nie jakość rozmowy modelu.
- Korpus ataków jest ręcznie przygotowany (12 ataków); nie zastępuje testów z realnymi atakującymi.
- Nie mierzono zachowania modelu LLM (np. halucynacji w podsumowaniu): wymaga to testów z konkretnym modelem w kliencie.
