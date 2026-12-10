# Architektura chmurowa: Eventura MCP

Dokument do Raportu (sekcja „architektura chmurowa”). Stan na 6.12.2026.

## 1. Przegląd

Rozwiązanie jest hybrydowe: model językowy i wspólna baza działają w chmurze, a serwer MCP i generowanie dokumentów lokalnie na komputerze handlowca.

```
 Handlowiec
     |
 Claude Desktop (klient MCP) <------ HTTPS ------> LLM Claude (chmura Anthropic)
     |  stdio
 Serwer MCP (Python, lokalnie: uv run server.py)
     |            \
     | PostgreSQL  \  pliki lokalne
     | (TLS, pooler)\    output/*.pdf, *.csv
 Supabase Postgres (UE, Frankfurt)    - oferty, umowy z prawdziwymi danymi kontaktu
   tabele wspólne dla całego zespołu

 GitHub (repozytorium publiczne) --git clone/pull--> kod u każdego członka zespołu
```

## 2. Komponenty

| Komponent | Rola | Gdzie działa |
|---|---|---|
| Claude Desktop | interfejs agenta, klient MCP | komputer użytkownika |
| LLM (Claude) | rozumowanie, dobór narzędzi | chmura dostawcy modelu |
| Serwer MCP | narzędzia, zasoby, prompty, walidacja, polityka cen | komputer użytkownika (stdio) |
| Supabase (PostgreSQL) | wspólna baza: sale, firmy, zapytania, oferty, rezerwacje, zgody, log audytowy | chmura, region UE (Frankfurt) |
| GitHub | dystrybucja kodu, historia zmian | chmura |
| SQLite (`data/eventura.db`) | zapasowa baza lokalna, gdy brak `DATABASE_URL` | komputer użytkownika |

## 3. Przepływ danych i granice zaufania

1. Handlowiec pisze w Claude Desktop (np. wkleja mail klienta).
2. Model wywołuje narzędzia serwera MCP przez stdio. Model widzi tylko token `Cn` i nazwę firmy, nie dane osobowe osoby kontaktowej.
3. Serwer odpytuje wspólną bazę po TLS przez Session pooler Supabase (port 5432) i liczy ceny po stronie serwera.
4. PDF/CSV powstają lokalnie, a prawdziwe dane kontaktu są wstawiane do pliku tylko lokalnie.
5. Wygenerowanie umowy zakłada wstępną blokadę sali (`hold`, w CRM ⏳). Po podpisie klienta agent potwierdza rezerwację narzędziem `create_booking` (prompt `utworz_rezerwacje`, `confirmed`, w CRM ✓); sala i termin pochodzą z umowy, cudzej rezerwacji agent nie nadpisze. Usuwanie rezerwacji i ręczne zmiany wykonuje człowiek skryptem administratora (rola admin). Zgody (manager, dział prawny, klient) agent rejestruje narzędziem `register_approval` dopiero po oświadczeniu handlowca w czacie; zgoda jest przypisana do jednej oferty (`OFR-…`) i zapisywana w logu audytowym.

Granice zaufania: treść maili i pola tekstowe to dane niezaufane (sanityzacja, wykrywanie prompt injection). Dane wklejone ręcznie do czatu trafiają do dostawcy modelu (znana luka, w macierzy ryzyk).

## 4. Baza wspólna i uprawnienia

- Dwie role: **administrator** (`postgres.<ref>`, tylko osoba prowadząca bazę: rezerwacje, seed, RODO) i **`eventura_app`** (rola zespołu, uprawnienia ograniczone: zapis zgód tylko INSERT; rezerwacje INSERT i UPDATE własnych wpisów zapytania, bez DELETE; bez zapisu sal). Definicja: `scripts/supabase_roles.sql`.
- Połączenie przez `DATABASE_URL` z pliku `.env` (poza repozytorium, `.gitignore`). Wzór: `.env.example`.
- Dopasowanie nazw firm przez rozszerzenie `pg_trgm` (podobieństwo), poza tym normalizacja nazw w aplikacji.
- Sterownik `psycopg` 3 z `prepare_threshold=None` (wymóg poolera), połączenia tylko do odczytu tam, gdzie zapis nie jest potrzebny.

## 5. Wdrożenie i konfiguracja

- Dystrybucja: `git clone` + `uv sync` (uv zarządza Pythonem i zależnościami z `uv.lock`).
- Konfiguracja klienta: wpis `eventura` w `claude_desktop_config.json` (na Macu pełna ścieżka do `uv`).
- Aktualizacja: `git pull`, `uv sync`, pełny restart Claude Desktop. Przy roli `eventura_app` ponownie wykonaj `scripts/supabase_roles.sql` (zapis zgód).
- Pełna instrukcja: `README.md`.

## 6. Niezawodność i plany awaryjne

| Awaria | Zachowanie | Postępowanie |
|---|---|---|
| Baza niedostępna (np. uśpiony projekt Supabase na darmowym planie) | narzędzia zwracają `DATA_UNAVAILABLE`, agent informuje handlowca | obudzić projekt w panelu Supabase i powtórzyć |
| Brak internetu / brak `DATABASE_URL` | serwer używa lokalnej bazy SQLite (`seed_db.py`) | dane lokalne, niewspółdzielone: tryb zapasowy na demo |
| Awaria serwera MCP | narzędzia niedostępne w kliencie | restart Claude Desktop, logi w `%APPDATA%\Claude\logs` / `~/Library/Logs/Claude`; proces ręczny: wycena wg `policy.md` i cennika |
| Błąd wewnętrzny narzędzia | `INTERNAL_ERROR` bez szczegółów, szczegóły na stderr i w logu audytowym | zgłoszenie administratorowi |
| Wykrycie prompt injection | treść oznaczona jako dane, parametry wyceny nie zmieniają się | handlowiec informowany o próbie |

## 7. Bezpieczeństwo i RODO w chmurze

- Region UE dla bazy, TLS w transporcie. Do formalnego wdrożenia: umowa powierzenia (DPA) z dostawcą bazy i dostawcą modelu, ocena transferów poza EOG.
- Minimalizacja: w bazie tylko dane niezbędne do obsługi; prawo do usunięcia i sprostowania: `scripts/gdpr_requests.py` (anonimizacja rekordu kontaktu, tokeny w ofertach zostają bez możliwości identyfikacji).
- Sekrety: hasła i `DATABASE_URL` tylko w `.env` lokalnie, nie w repozytorium. Uwaga projektowa: w wersji demo adres bazy (z hasłem administratora) jest celowo w publicznym repozytorium (`data/shared_db_url.txt`), żeby projekt działał u prowadzącego bez konfiguracji; baza demo zostanie usunięta po obronie, w produkcji: osobne role i sekrety poza repozytorium.
- Log audytowy: nazwa narzędzia, argumenty bez swobodnych tekstów, wynik, czas.

## 8. Koszty i skalowanie (dane wejściowe dla Osoby 3)

Pozycje do TCO: licencje Claude dla handlowców, plan Supabase (darmowy plan usypia projekt po bezczynności, więc w produkcji potrzebny plan płatny), czas administratora, koszt tokenów modelu (dominujące opóźnienie to LLM, nie serwer: p50 ok. 0,3 ms lokalnych narzędzi). Ceny planów należy zweryfikować w cennikach dostawców w dniu przygotowania kosztorysu.

Skalowanie: baza współdzielona i serwer lokalny skalują się liniowo z liczbą handlowców (każdy ma własny proces). Przy dużej liczbie użytkowników zalecane przejście na serwer MCP hostowany centralnie (transport HTTP z uwierzytelnianiem) i oddzielne role per użytkownik.

## 9. Ograniczenia obecnego wdrożenia

Serwer lokalny wymaga instalacji u każdego użytkownika. Jedna wspólna rola zespołu (brak rozliczalności per osoba w bazie). Brak kopii zapasowych poza mechanizmami dostawcy. Dane testowe, fikcyjna firma.
