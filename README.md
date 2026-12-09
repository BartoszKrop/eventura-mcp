# Eventura MCP

Serwer MCP (Python) dla fikcyjnej firmy Eventura Sp. z o.o. Agent w Claude Desktop pomaga handlowcowi wycenić event B2B i wygenerować ofertę PDF. Rabaty i niską marżę zatwierdza człowiek. Wszystkie dane są fikcyjne.

Projekt zaliczeniowy „Budowa i wykorzystanie systemów AI” (224390).

## Wymagania

- Claude Desktop: https://claude.com/download
- `uv` (instaluje też Pythona 3.10+): https://docs.astral.sh/uv/getting-started/installation/
- `git`

## Uruchomienie (lokalna baza SQLite, bez żadnych kluczy)

1. Pobierz projekt i zainstaluj zależności:
   ```
   git clone https://github.com/BartoszKrop/eventura-mcp
   cd eventura-mcp
   uv sync
   ```
2. Utwórz bazę z danymi demo (`data/eventura.db`):
   ```
   uv run python scripts/seed_db.py
   ```
3. Sprawdź serwer bez Claude Desktop (testy i klient MCP):
   ```
   uv run --group dev pytest
   uv run python scripts/demo_client.py
   ```
   Oczekiwany wynik testów: `263 passed`.
4. W Claude Desktop otwórz *Settings → Developer → Edit Config* i dodaj (ścieżkę podmień na własną, backslashe w JSON podwójnie; plik wzorcowy: `claude_desktop_config.example.json`):
   ```json
   "mcpServers": {
     "eventura": {
       "command": "uv",
       "args": ["--directory", "C:\\sciezka\\do\\eventura-mcp", "run", "server.py"]
     }
   },
   ```
   Na Macu w `command` wpisz pełną ścieżkę z `which uv`.
5. Zamknij Claude Desktop całkiem (Windows: ikona w zasobniku → Quit, Mac: Cmd+Q) i uruchom ponownie.
6. W nowym czacie wpisz: `Przygotuj ofertę dla Acme Software`. Serwer `eventura` jest pod „+” przy polu czatu (nie w „Plugins”). PDF-y trafiają do `output/`.

Zgoda managera (po odmowie eksportu przy rabacie > 10% lub marży < 20%):
```
uv run python scripts/approve_offer.py OFR-XXXXXXXXXXXX --role manager --by imie.nazwisko
```

## Wspólna baza Supabase (opcjonalnie, dla zespołu)

1. Skopiuj `.env.example` do `.env` i odkomentuj `DATABASE_URL` z adresem poolera Supabase (region UE). `.env` nie trafia do repozytorium.
2. Administrator raz zakłada schemat i dane: `uv run python scripts/seed_db.py --yes` (kasuje tabele we wspólnej bazie), potem w SQL Editorze wykonuje `scripts/supabase_roles.sql`.
3. Sprawdź połączenie: `uv run python scripts/check_db.py` (ma wypisać `Baza: postgres` i `OK`).
4. Gdy projekt Supabase jest uśpiony, narzędzia zwracają `DATA_UNAVAILABLE`: wznów go w panelu.

Zespół może zamiast kroku 4 z instrukcji powyżej użyć `uv run python scripts/setup.py` (zapisze `.env` i doda serwer do konfiguracji Claude Desktop). Instrukcja dla Windows i Maca z rozwiązywaniem problemów: [INSTRUKCJA_URUCHOMIENIA.md](INSTRUKCJA_URUCHOMIENIA.md).

## CRM: podgląd i edycja bazy w przeglądarce

Strona `docs/crm/index.html` (zakładki: Zapytania, Firmy, Sale, Osoby) czyta i zapisuje we wspólnej bazie Supabase przez REST API. Działa tylko z bazą Supabase, nie z lokalnym SQLite.

- Adres: https://bartoszkrop.github.io/eventura-mcp/crm/ (hasło dostępu: `1234`)
- Własna kopia:
  1. W Supabase SQL Editorze wykonaj kolejno `docs/crm/create_contact_persons.sql`, `docs/crm/grant_anon.sql`, `docs/crm/fix_rls_policies.sql` (opcjonalnie dane testowe: `docs/crm/seed_test_data.sql`).
  2. W `docs/crm/index.html` wpisz własne `SUPABASE_URL` i `SUPABASE_KEY` (klucz *publishable*).
  3. Na GitHubie: *Settings → Pages → Branch `main`, folder `/docs`*. Strona będzie pod `https://<użytkownik>.github.io/<repo>/crm/`.

Aktualne dane (sale, firmy, zapytania, oferty) są we wspólnej bazie online w Supabase i można je tu przeglądać bez instalowania czegokolwiek. Baza została wypełniona przykładowymi danymi z `scripts/seed_db.py`.

Dane osobowe osób kontaktowych są tylko w tabeli `contact_persons` dostępnej z CRM. Serwer MCP jej nie czyta, więc model ich nie widzi.

## Struktura repozytorium

```
server.py               serwer MCP (14 narzędzi, 6 zasobów, 6 promptów)
eventura/               logika, baza (SQLite/Postgres), PDF/CSV, bezpieczeństwo
data/                   pricing.json, policy_rules.json, policy.md, terms.md, golden_set.csv
scripts/                seed_db, check_db, setup, approve_offer, book_venue, gdpr_requests, evaluate, demo_client
tests/                  263 testy (logika, zbiór złoty, red teaming, protokół MCP, baza)
docs/crm/               strona CRM i skrypty SQL
docs/                   SPECYFIKACJA_MCP.md, ARCHITEKTURA_CHMUROWA.md, OPIS_ROZWIAZANIA.md
requirements.txt        zależności (alternatywa dla uv: python -m venv .venv, pip install -r requirements.txt)
```
