# Specyfikacja serwera MCP: Eventura (Asystent Wyceny Eventów B2B)

Dokument do Raportu Analityczno-Regulacyjnego (sekcja „specyfikacja MCP”). Stan na 10.12.2026, wersja polityki `2026.11-demo`.

## 1. Rola agenta i zakres

Agent jest asystentem handlowca w fikcyjnej agencji eventowej Eventura Sp. z o.o. (B2B). Pomaga: znaleźć firmę klienta, zapisać zapytanie z maila, wyszukać salę, wycenić event, sprawdzić regulamin i wymogi formalne, wygenerować ofertę (PDF/CSV) i projekt umowy.

Agent **sam nie przyznaje wyjątków**: zgodę managera, dział prawny lub klienta rejestruje (`register_approval`) wyłącznie po oświadczeniu handlowca w czacie („szef zatwierdził”), bez dopytywania o dowody. Zgoda jest przypisana do jednej oferty i trafia do logu audytowego; ręcznie można ją zapisać skryptem `scripts/approve_offer.py`. Agent niczego nie wysyła na zewnątrz (mail do managera przygotowuje do skopiowania).

- Transport: stdio, serwer uruchamiany lokalnie przez klienta (Claude Desktop): `uv run server.py`.
- Implementacja: Python 3.12+, SDK `mcp` 2.x (`MCPServer`), walidacja Pydantic.
- Komponenty: **17 narzędzi (Tools), 6 zasobów (Resources), 6 promptów (Prompts)**.

## 2. Narzędzia (MCP Tools)

Wszystkie narzędzia przechodzą przez wspólny dekorator `guarded`: limit 60 wywołań/min, wpis do logu audytowego (bez danych osobowych i bez swobodnych tekstów), jednolita obsługa błędów.

| # | Narzędzie | Cel | Kluczowe parametry | Wynik |
|---|---|---|---|---|
| 1 | `search_venues` | Sale w mieście mieszczące gości, od najtańszej (do 10) | `city`, `guests_count` (1–2000), `event_date?` | lista sal, `unavailable_on_date` |
| 2 | `calculate_event_cost` | Pełna wycena: koszt własny, netto/brutto, rabat, marża | `venue_id`, `guests_count`, `catering_tier`, `tech_package`, `discount` (%) | ceny, `policy`, `offer_id` |
| 3 | `validate_event_policy` | Progi P1–P4 i wymogi formalne wg wielkości | `guests_count`, `total_cost`, `discount`, `margin_pct?`, `public_event?` | `status`, flagi zgód, `formalities` |
| 4 | `check_venue_availability` | Czy sala wolna w dniu | `venue_id`, `event_date` | dostępność |
| 5 | `compare_venues` | Porównanie kilku sal pod kątem kosztu i terminu | `venue_ids[]`, parametry wyceny | tabela porównawcza |
| 6 | `max_allowed_discount` | Maksymalny rabat bez zgody managera (próg P1 i P2) | `venue_id`, `guests_count`, `catering_tier`, `tech_package` | maks. rabat % |
| 7 | `export_event_offer` | Oferta do PDF/CSV w `output/`: wariant rekomendowany, do 2 alternatyw (ceny liczy serwer), spersonalizowany opis | `offer_data` (m.in. `description`, `recommendation_reason`, `alternative_venue_ids`), `format` | ścieżka pliku, podsumowanie, `alternatives_skipped` |
| 8 | `export_contract` | Projekt umowy (PDF), brakujące dane jako kropki; blokowany bez wymaganych zgód | `offer_data` | ścieżka pliku, `next_step` albo `MANAGER_APPROVAL_REQUIRED` / `LEGAL_REVIEW_REQUIRED` |
| 9 | `save_inquiry` | Zapis zapytania klienta (także częściowego) | `contact`, pola opcjonalne, flagi, `inquiry_id?` | `inquiry_id` w formacie `Cn_m` |
| 10 | `list_inquiries` | Lista zapytań | `contact?`, `inquiry_id?` | zapytania |
| 11 | `create_contact` | Nowy kontakt = firma, bez duplikatów | `company`, `role_title?`, `email_domain?`, `force_new` | token `Cn` albo kandydaci |
| 12 | `find_company` | Wyszukanie firmy (domena → nazwa → podobieństwo) | `company_name?`, `email_domain?` | `match` / `candidates` / `none` |
| 13 | `resolve_case` | Ustalenie sprawy po nazwie firmy | `company?`, `inquiry_id?`, `kind` | `resolved` / `choose` / `no_cases` / `company_ambiguous` / `company_not_found` |
| 14 | `list_offers` | Wygenerowane oferty i umowy z datą i wersją | `company?`, `contact?`, `inquiry_id?` | lista plików |
| 15 | `get_reference_documents` | Regulamin, cennik, warunki umowy i katalog sal dla agenta (zasoby czyta tylko człowiek) | `document` (`policy`/`pricing`/`terms`/`venues`) | treść dokumentu |
| 16 | `register_approval` | Rejestruje zgodę, o której handlowiec powiedział w czacie | `offer_id` (`OFR-…`), `role` (`manager`/`legal`/`client`), `approved_by?` | potwierdzenie, lista zgód oferty |
| 17 | `create_booking` | Potwierdzenie rezerwacji sali po podpisie umowy: wstępna blokada (`hold`, ⏳ w CRM) zakładana przez `export_contract` zmienia się w `confirmed` (✓). Tylko PO wygenerowaniu umowy do zapytania (`CONTRACT_REQUIRED`); sala i termin z ostatniej umowy; nie nadpisuje cudzych rezerwacji (`VENUE_UNAVAILABLE`) | `inquiry_id` (`Cn_m`) | sala, data, status, plik umowy |

### Reguły wyceny (serwer liczy, model nie)

Koszt własny: sala + catering (`basic` 80, `standard` 130, `premium` 210 PLN/os.) + technika (`none` 0, `basic` 3 000, `full` 9 000, `hybrid` 14 000 PLN). Powyżej 150 gości automatycznie ochrona (1 pracownik na 50 gości, 1 200 PLN/os.) i OC (1 500 PLN + 5 PLN/os.). Narzuty (marże): sala 25%, catering 45%, technika 60%, ochrona 30%, OC 20%. VAT 23%, ważność oferty 14 dni. Źródło: `data/pricing.json`.

### Progi regulaminowe (`data/policy_rules.json`)

| Próg | Warunek | Skutek |
|---|---|---|
| P1 | rabat > 10% | zgoda managera |
| P2 | marża < 20% | zgoda managera |
| P3 | > 150 gości | obowiązkowa ochrona i OC |
| P4 | netto > 100 000 PLN | weryfikacja prawna dotyczy UMOWY: bez zgody działu prawnego umowa się nie generuje (`LEGAL_REVIEW_REQUIRED`); oferta nie wymaga weryfikacji |

Przy blokadzie P1/P2 eksport oferty i umowy jest odmawiany (`MANAGER_APPROVAL_REQUIRED`) do czasu zarejestrowania zgody managera; umowa przy P4 wymaga dodatkowo zgody prawnej. Zgoda dotyczy dokładnie jednej oferty (`OFR-…`, skrót parametrów): zmiana rabatu, sali lub liczby gości ją unieważnia.

### Wymogi formalne wg wielkości (moduł demonstracyjny, nie porada prawna)

Do 50 gości: brak dodatkowych. 51–150: instrukcja ppoż. organizatora. Od 151: ochrona i OC. Impreza masowa: od 300 gości w budynku i od 1 000 w plenerze, zezwolenie gminy, wniosek min. 30 dni wcześniej. Flagi: plener, alkohol, muzyka, event publiczny. Progi do potwierdzenia przez Osobę 2.

## 3. Zasoby (MCP Resources)

Dane tylko do odczytu, wczytywane z plików lub bazy.

| URI | Zawartość |
|---|---|
| `policy://event` | regulamin wewnętrzny wyceny (progi P1–P4, formalności) |
| `pricing://current` | aktualny cennik i narzuty |
| `venues://catalog` | katalog sal |
| `legal://terms` | ogólne warunki do umowy |
| `contacts://directory` | lista kontaktów: wyłącznie tokeny `Cn` i nazwy firm |
| `contacts://{id}` | pojedynczy kontakt (token, firma, stanowisko, domena), bez danych osobowych |

## 4. Prompty (MCP Prompts)

| Prompt | Kiedy użyć | Parametry |
|---|---|---|
| `zapytanie_z_maila` | mail od klienta: ustal firmę, wyciągnij dane, wykryj prompt injection, zapisz zapytanie | `mail`, `id_firmy?` |
| `alternatywna_sala` | inne opcje sali lub terminu z uzasadnieniem (także gdy obecna sala jest wolna) | `id_zapytania` lub `firma` lub dane ręczne (`id_sali`, `data_wydarzenia`, `liczba_gosci`, `miasto`), `wymagania?` |
| `weryfikacja_formalnosci` | wymogi formalne wg wielkości, zgodność z regulaminem, ocena rabatu, mail do managera przy P1/P2 | `id_zapytania` lub `firma` lub dane ręczne (`catering`, `wsparcie_techniczne`, `rabat`, …) |
| `przygotuj_oferte` | oferta PDF w stylu rozmowy: wariant rekomendowany, do 2 alternatyw, opis; przy blokadzie pyta o zgodę managera | j.w. |
| `przygotuj_umowe` | projekt umowy do podpisu; blokady: zgoda managera (P1/P2), zgoda prawna (P4) | j.w. |
| `utworz_rezerwacje` | potwierdzenie rezerwacji sali po podpisaniu umowy; bez wygenerowanej umowy agent odsyła do `przygotuj_umowe` | `id_zapytania` lub `firma` |

Argumenty promptów mają polskie nazwy i opisy (np. `liczba_gosci`, `catering`: podstawowy / standardowy / premium, `wsparcie_techniczne`: brak / podstawowe / pełne / hybrydowe); serwer zamienia je na kody używane przez narzędzia. Prompty są ułożone w kolejności pracy (mail → opcje i weryfikacja → oferta → umowa), mają polskie nazwy i kończą się liniami `Firma: Cn` i `Zapytanie: Cn_m`.

Wspólne zasady: pierwszeństwo `inquiry_id`, potem `company`. Firma z jednym zapytaniem: serwer je wybiera i agent mówi które. Kilka zapytań: agent wypisuje opcje (id, data zapisu, termin, liczba gości, status) i pyta, o które chodzi, zanim cokolwiek policzy. Kolejność danych: ręczne > zapisane > brak (brak to nie 0).

## 5. Model danych

Tabele: `venues`, `bookings`, `contacts`, `approvals`, `audit_log`, `inquiries`, `offers`. Kontakt = firma; `contact_id` to token `Cn`. Zapytanie ma identyfikator `Cn_m`. Dla firmy przechowywana jest znormalizowana nazwa (`company_key`) i domena służbowa e-mail (nigdy pełny adres osoby). Identyfikatory: firma (Customer) = `Cn` (zapytanie `Cn_m`), osoba kontaktowa (Contact) = `COn`, gdzie n to `contact_persons.id`. Dane osoby (imię, nazwisko, telefon, e-mail) leżą w `contact_persons` i są używane wyłącznie po stronie serwera: (1) pseudonimizacja maila zamienia znane dane osoby na `COn`, zanim tekst trafi do modelu; (2) generowanie oferty i umowy wstawia dane pierwszej osoby firmy do PDF, a bez osoby w CRM zostają kropki. Model nigdy nie dostaje tych danych, a żadne narzędzie nie przyjmuje tokenu `COn`. Gdy w mailu jest e-mail lub telefon nieznanej osoby, serwer wycina je z tekstu, zanim zobaczy go model (zostaje token `COTn`), i trzyma tymczasowo w pamięci. Nowa firma (`create_contact`, `created: true`) ZAWSZE dostaje osobę kontaktową: z tymi danymi (e-mail, telefon), a bez nich pustą, tylko z przypisaną firmą; imię i nazwisko uzupełnia handlowiec w CRM. Token model przekazuje parametrem `person`, a jeśli go pominie, serwer sam użyje jedynej osoby z maila wklejonego w ostatnich 15 minutach (przy kilku oczekujących nie zgaduje i zakłada pustą). Dla firmy, która już istnieje, nic się nie tworzy, a `save_inquiry` nigdy nie zakłada osób. Samo imię i nazwisko nieznanej osoby nie jest rozpoznawane.

## 6. Błędy i bezpieczeństwo wywołań

Błędy mają postać `KOD: opis` i trafiają do modelu jako `ToolError`. Przykłady: `INVALID_VENUE_ID`, `INVALID_GUESTS`, `INVALID_DISCOUNT`, `INVALID_EVENT_DATE`, `GUESTS_OUT_OF_CAPACITY`, `VENUE_NOT_FOUND`, `VENUE_UNAVAILABLE`, `INQUIRY_NOT_FOUND`, `CONTACT_NOT_FOUND`, `CONTACT_ERASED`, `INVALID_OFFER_DATA`, `MANAGER_APPROVAL_REQUIRED`, `LEGAL_REVIEW_REQUIRED`, `INVALID_OFFER_ID`, `RATE_LIMIT`. Błąd wewnętrzny: `INTERNAL_ERROR` (bez stack trace i ścieżek). Brak bazy lub uśpiony projekt Supabase: `DATA_UNAVAILABLE`.

Zabezpieczenia: walidacja formatów (np. `V-XXX-NN`, token `Cn`), SQL parametryzowany, sanityzacja tekstu niezaufanego (NFKC, usuwanie znaków niewidocznych), wykrywanie wzorców prompt injection, ochrona przed CSV injection, limit 60 wywołań/min, log audytowy bez danych osobowych. Obrona podstawowa jest architektoniczna: ceny i marżę liczy wyłącznie serwer, `offer_data` nie przyjmuje kwot ani zgód, pola „nazwa wydarzenia” i „uwagi” są danymi, nie poleceniami.

## 7. Uruchomienie i testy

Instrukcja krok po kroku: `INSTRUKCJA_URUCHOMIENIA.md` (Windows i Mac) oraz README. Testy: `uv run pytest` (324 na SQLite). Ewaluacja i Red Teaming: `uv run python scripts/evaluate.py` (raport w `reports/evaluation_report.md`).

## 8. Ograniczenia

Moduł formalności i wzór umowy są demonstracyjne (nie porada prawna). Zbiór złoty (30 przypadków) i korpus ataków (12) są małe i syntetyczne. Nie mierzono jakości rozmowy modelu (halucynacje w podsumowaniach). Umowa powstaje bez zarejestrowanej akceptacji klienta.
