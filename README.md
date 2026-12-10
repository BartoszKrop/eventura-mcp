# Eventura MCP

Serwer MCP (Python) dla fikcyjnej firmy Eventura Sp. z o.o. Agent w Claude Desktop pomaga handlowcowi wycenić event B2B i wygenerować ofertę PDF. Rabaty i niską marżę zatwierdza człowiek. Wszystkie dane są fikcyjne.

Projekt zaliczeniowy „Budowa i wykorzystanie systemów AI” (224390).

## Wymagania

- Claude Desktop (konto Claude): https://claude.com/download
- `uv` (instaluje też Pythona 3.10+): Windows `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`, Mac `curl -LsSf https://astral.sh/uv/install.sh | sh` (po instalacji zamknij i otwórz terminal)
- `git` (Windows: `winget install --id Git.Git -e`, Mac: zainstaluje się po pierwszym użyciu)

## Uruchomienie (4 kroki, wszystko konfiguruje się samo)

1. Pobierz projekt:
   ```
   git clone https://github.com/BartoszKrop/eventura-mcp
   cd eventura-mcp
   ```
2. Zainstaluj zależności:
   ```
   uv sync
   ```
3. Skonfiguruj wszystko jednym poleceniem:
   ```
   uv run python scripts/setup.py
   ```
   Skrypt sam: zapisze `.env` z adresem wspólnej bazy online (Supabase) z pliku `data/shared_db_url.txt`, doda serwer `eventura` do konfiguracji Claude Desktop (zachowa inne serwery) i sprawdzi połączenie. Na końcu wypisze `GOTOWE`. Gdy w pliku nie ma adresu bazy, skrypt utworzy lokalną bazę SQLite z danymi demo i też zadziała.
4. Zamknij Claude Desktop całkiem (Windows: ikona w zasobniku → Quit, Mac: Cmd+Q) i uruchom ponownie. W nowym czacie wpisz: `Przygotuj ofertę dla Acme Software`. Serwer `eventura` jest pod „+” przy polu czatu (nie w „Plugins”). PDF-y trafiają do `output/`.

Opcjonalnie sprawdź kod bez Claude Desktop: `uv run --group dev pytest` (oczekiwane `325 passed`) i `uv run python scripts/demo_client.py`.

### Dostępy

| Co | Wartość |
|---|---|
| Wspólna baza online (Supabase) | adres z hasłem w `data/shared_db_url.txt` (rola administratora: pełne uprawnienia, także zgody managera; baza demo, usunięta po obronie) |
| CRM (przeglądarka) | https://bartoszkrop.github.io/eventura-mcp/crm/, hasło `1234` |

Zgody (manager przy rabacie > 10% lub marży < 20%, dział prawny przy umowie powyżej 100 000 PLN netto, klient) rejestruje agent, gdy napiszesz w czacie, że ktoś je wydał, np. „szef to zatwierdził” albo „prawnik ok”. Zgoda dotyczy dokładnie jednej oferty (`OFR-…`), więc zmiana rabatu, sali lub liczby gości ją unieważnia. Każdy wpis trafia do logu audytowego. Zgodę można też zapisać ręcznie:
```
uv run python scripts/approve_offer.py OFR-XXXXXXXXXXXX --role manager --by imie.nazwisko
```
(role: `manager`, `legal`, `client`).

## Aktualizacja do nowej wersji

Jeśli masz już zainstalowaną starszą wersję, w folderze projektu (`eventura-mcp`) wykonaj:
```
git pull
uv sync
```
Potem zamknij Claude Desktop całkiem (Windows: ikona w zasobniku → Quit, Mac: Cmd+Q) i uruchom ponownie. Ponowne `setup.py` nie jest potrzebne, chyba że zmieniał się adres bazy. Gdy `git pull` zgłosi lokalne zmiany w plikach, odłóż je poleceniem `git stash` i powtórz `git pull` (plik `.env` jest poza repozytorium, więc zostaje).

## Prompty (w kolejności pracy)

W Claude Desktop pod „+” przy polu czatu, w sekcji serwera `eventura`:

| Prompt | Do czego |
|---|---|
| `zapytanie_z_maila` | mail od klienta: ustala firmę, wyciąga dane, zapisuje zapytanie |
| `alternatywna_sala` | inne opcje sali lub terminu z uzasadnieniem (także gdy obecna sala jest wolna; opcjonalne pole `wymagania`: czego szuka klient) |
| `weryfikacja_formalnosci` | wymogi formalne, zgodność z regulaminem, ocena rabatu i gotowy mail do managera |
| `przygotuj_oferte` | oferta PDF: wariant rekomendowany, do 2 alternatyw, spersonalizowany opis |
| `przygotuj_umowe` | projekt umowy do podpisu (zablokowany do zgody managera i działu prawnego, gdy są wymagane) |
| `utworz_rezerwacje` | potwierdzenie rezerwacji sali po podpisie umowy (umowa zakłada wstępną blokadę, potwierdzenie zmienia ją na pełną rezerwację) |

Pola promptów mają polskie nazwy i opisy: `id_zapytania` (albo `firma`), `id_sali`, `data_wydarzenia` (dd-mm-rrrr), `liczba_gosci`, `miasto`, `catering` (podstawowy / standardowy / premium), `wsparcie_techniczne` (brak / podstawowe / pełne / hybrydowe), `rabat`, `mail`.

Narzędzie `get_reference_documents` pozwala agentowi czytać regulamin, cennik, warunki umowy i katalog sal (zasoby `policy://…` są dla człowieka).

Gdy projekt Supabase jest uśpiony, narzędzia zwracają `DATA_UNAVAILABLE`: wznów projekt w panelu Supabase.

## Na próbę (przykładowe polecenia w czacie)

- `Zapisz zapytanie dla Acme Software: 80 osób w Krakowie, standard, technika basic`
- `Przygotuj ofertę dla Acme Software` (agent sam znajdzie zapytanie firmy; gdy jest ich kilka, zapyta, o które chodzi)
- `Ile rabatu mogę dać?`
- `Jakie formalności są potrzebne przy evencie na 350 osób w budynku?`

Oferty i umowy (PDF) zapisują się w folderze `output/` w projekcie.

## Gdy coś nie działa

| Objaw | Co zrobić |
|---|---|
| W „+” w czacie nie ma `eventura` | Zamknij Claude Desktop całkiem (Windows: ikona w zasobniku → Quit, Mac: Cmd+Q) i uruchom ponownie; nie szukaj w „Plugins”. Po `git pull` uruchom `setup.py` jeszcze raz: nowsze instalacje Windowsa czytają konfigurację z `%LOCALAPPDATA%\Claude-Data`. Logi: Windows `%APPDATA%\Claude\logs\mcp-server-eventura.log`, Mac `~/Library/Logs/Claude/mcp-server-eventura.log`. |
| `setup.py` nie znalazł `uv` | Zamknij i otwórz terminal na nowo (po instalacji `uv` i `git` trzeba to zrobić), powtórz krok 3. |
| `setup.py`: błąd połączenia | Adres bazy musi być w jednej linii, bez spacji i nawiasów. Projekt Supabase może być uśpiony: wznów go w panelu. |
| `git pull` zgłasza lokalne zmiany | `git stash`, potem ponownie `git pull`. |

## CRM: podgląd i edycja bazy w przeglądarce

Strona `docs/crm/index.html` (zakładki: Zapytania, Firmy, Sale, Osoby) czyta i zapisuje we wspólnej bazie Supabase przez REST API. Działa tylko z bazą Supabase, nie z lokalnym SQLite.

- Adres: https://bartoszkrop.github.io/eventura-mcp/crm/ (hasło dostępu: `1234`)
- Własna kopia:
  1. W Supabase SQL Editorze wykonaj kolejno `docs/crm/create_contact_persons.sql`, `docs/crm/grant_anon.sql`, `docs/crm/fix_rls_policies.sql` (opcjonalnie dane testowe: `docs/crm/seed_test_data.sql`).
  2. W `docs/crm/index.html` wpisz własne `SUPABASE_URL` i `SUPABASE_KEY` (klucz *publishable*).
  3. Na GitHubie: *Settings → Pages → Branch `main`, folder `/docs`*. Strona będzie pod `https://<użytkownik>.github.io/<repo>/crm/`.

Aktualne dane (sale, firmy, zapytania, oferty) są we wspólnej bazie online w Supabase i można je tu przeglądać bez instalowania czegokolwiek. Baza została wypełniona przykładowymi danymi z `scripts/seed_db.py`.

Identyfikatory: firma (Customer) = `Cn` (zapytanie `Cn_m`), osoba kontaktowa (Contact) = `COn`, gdzie n to `contact_persons.id`. Dane osoby (imię, nazwisko, telefon, e-mail) leżą w `contact_persons` i są używane wyłącznie po stronie serwera: (1) pseudonimizacja maila zamienia znane dane osoby na `COn`, zanim tekst trafi do modelu; (2) generowanie oferty i umowy wstawia dane pierwszej osoby firmy do PDF, a bez osoby w CRM zostają kropki. Model nigdy nie dostaje tych danych, a żadne narzędzie nie przyjmuje tokenu `COn`. Gdy w mailu jest e-mail lub telefon nieznanej osoby, serwer wycina je z tekstu, zanim zobaczy go model (zostaje token `COTn`), i trzyma tymczasowo w pamięci. Nowa firma (`create_contact`, `created: true`) ZAWSZE dostaje osobę kontaktową: z tymi danymi (e-mail, telefon), a bez nich pustą, tylko z przypisaną firmą; imię i nazwisko uzupełnia handlowiec w CRM. Token model przekazuje parametrem `person`, a jeśli go pominie, serwer sam użyje jedynej osoby z maila wklejonego w ostatnich 15 minutach (przy kilku oczekujących nie zgaduje i zakłada pustą). Dla firmy, która już istnieje, nic się nie tworzy, a `save_inquiry` nigdy nie zakłada osób. Samo imię i nazwisko nieznanej osoby nie jest rozpoznawane.

## Struktura repozytorium

```
server.py               serwer MCP (17 narzędzi, 6 zasobów, 6 promptów)
eventura/               logika, baza (SQLite/Postgres), PDF/CSV, bezpieczeństwo
data/                   pricing.json, policy_rules.json, policy.md, terms.md, golden_set.csv
scripts/                seed_db, check_db, setup, approve_offer, book_venue, gdpr_requests, evaluate, demo_client
tests/                  325 testów (logika, zbiór złoty, red teaming, protokół MCP, baza)
docs/crm/               strona CRM i skrypty SQL
docs/                   SPECYFIKACJA_MCP.md, ARCHITEKTURA_CHMUROWA.md, OPIS_ROZWIAZANIA.md
requirements.txt        zależności (alternatywa dla uv: python -m venv .venv, pip install -r requirements.txt)
```

## Konfiguracja ręczna (tylko gdy `setup.py` zgłosi błąd)

1. **Baza.** Skopiuj `.env.example` do `.env` (Windows `copy`, Mac `cp`) i usuń `#` z początku linii `DATABASE_URL=`, wklejając po `=` adres z `data/shared_db_url.txt` (bez spacji i cudzysłowów). Bez wspólnej bazy zostaw linię zakomentowaną i uruchom `uv run python scripts/seed_db.py` (lokalna baza SQLite).
2. **Test połączenia:** `uv run python scripts/check_db.py` ma wypisać `Baza: postgres` (albo `sqlite`) i `OK: polaczenie dziala.`
3. **Claude Desktop:** *Settings → Developer → Edit Config* i dodaj do `claude_desktop_config.json` (wzór: `claude_desktop_config.example.json`; ścieżkę podmień na własną, w JSON backslashe podwójnie, na Macu w `command` pełna ścieżka z `which uv`):
   ```json
   "mcpServers": {
     "eventura": {
       "command": "uv",
       "args": ["--directory", "C:\\sciezka\\do\\eventura-mcp", "run", "server.py"]
     }
   },
   ```
   Gdy plik nie jest dostępny w ustawieniach: Windows `%APPDATA%\Claude` (nowsze instalacje także `%LOCALAPPDATA%\Claude-Data`), Mac `~/Library/Application Support/Claude`. Gdy nie wiesz, który plik jest używany, wyszukaj: `Get-ChildItem -Path $env:APPDATA, $env:LOCALAPPDATA -Recurse -Filter claude_desktop_config.json -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName }`; gdy plików jest kilka, wpisz konfigurację do wszystkich, a gdy nie ma żadnego, utwórz go.
4. Zrestartuj Claude Desktop (krok 4 wyżej). Logi serwera: Windows `%APPDATA%\Claude\logs\mcp-server-eventura.log`, Mac `~/Library/Logs/Claude/mcp-server-eventura.log`.
5. Nowa baza Supabase od zera (administrator): `uv run python scripts/seed_db.py --yes` (kasuje tabele), potem `scripts/supabase_roles.sql` w SQL Editorze.

## Dla administratora

- Rola zespołu (`eventura_app`) po ponownym wykonaniu `scripts/supabase_roles.sql` może zapisywać zgody oraz zakładać i potwierdzać rezerwacje (INSERT i UPDATE na `bookings`, bez DELETE); skrypt dodaje też kolumny `offers.venue_id` i `bookings.inquiry_id`. Administracyjny adres (`postgres...`) pozwala dodatkowo zmieniać i usuwać rezerwacje: `uv run python scripts/book_venue.py list|add|remove`.
- Zerowanie numeracji firm (następna firma dostaje C1): `uv run python scripts/reset_numbering.py` (podgląd), potem `--yes --wipe-companies`.
- Szybsza konfiguracja zespołu: plik `env_team.txt` (albo `.env.team`) z jedną linią `DATABASE_URL=...` w folderze projektu sprawia, że `setup.py` nie pyta o adres (plik jest w `.gitignore`).
