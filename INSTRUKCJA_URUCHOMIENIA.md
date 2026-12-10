# Eventura MCP: instrukcja uruchomienia od zera (Windows i Mac)

Serwer MCP uruchamia się **lokalnie na Twoim komputerze** (przez Claude Desktop), a kod pobierasz z GitHuba.
Wszyscy w zespole korzystają z **jednej wspólnej bazy** online (Supabase), więc widzą te same sale, firmy i zapytania.

Potrzebujesz:
- komputera z Windowsem 10/11 albo Makiem,
- konta Claude (aplikacja Claude Desktop),
- **adresu wspólnej bazy** od administratora projektu (długi tekst zaczynający się od `postgresql://`). Nie ma go w repozytorium, dostajesz go prywatnie.

Czas: około 10 minut. Przejdź kroki po kolei dla swojego systemu.

---

## Windows

### 1. Claude Desktop
Pobierz z https://claude.com/download, zainstaluj i zaloguj się.

### 2. Okno poleceń
Naciśnij klawisz Windows, wpisz `PowerShell` i naciśnij Enter. Poniższe komendy wklejaj po kolei, każdą zatwierdzaj Enterem.

### 3. Git
```
git --version
```
Jeśli pojawi się informacja, że polecenie nie jest rozpoznane, zainstaluj Git:
```
winget install --id Git.Git -e
```
Potem **zamknij okno PowerShell i otwórz je na nowo**. (Alternatywa: instalator ze strony https://git-scm.com/download/win, same kliknięcia „Next”.)

### 4. uv (zarządza też Pythonem, więc Pythona instalować nie trzeba)
```
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```
Potem znów **zamknij i otwórz PowerShell**. Sprawdź: `uv --version`.

### 5. Pobranie projektu
```
cd $HOME\Desktop
git clone https://github.com/BartoszKrop/eventura-mcp
cd eventura-mcp
uv sync
```

### 6. Konfiguracja jednym poleceniem
```
uv run python scripts/setup.py
```
Skrypt poprosi o adres bazy: wklej go (od administratora) i naciśnij Enter. Sam zapisze plik `.env`, doda serwer `eventura` do konfiguracji Claude Desktop (zachowa Twoje inne serwery) i sprawdzi połączenie. Na końcu ma wypisać `GOTOWE`.
Jeśli wypisze błąd, przejdź do sekcji „Konfiguracja ręczna” na końcu tej instrukcji.

### 7. Restart i test
Zamknij Claude Desktop **całkiem**: kliknij jego ikonę w zasobniku systemowym obok zegara (może być pod strzałką ^) i wybierz **Quit**. Uruchom aplikację ponownie z menu Start.
W nowym czacie wpisz: `Przygotuj ofertę dla Acme Software`.

Serwer `eventura` **nie pojawia się w „Plugins” ani w katalogu konektorów** (to lokalny serwer z pliku konfiguracji). Szukaj go w „+” przy polu wpisywania w czacie albo w Settings → Developer.

---

## Mac

### 1. Claude Desktop
Pobierz z https://claude.com/download, zainstaluj i zaloguj się.

### 2. Terminal
Naciśnij Cmd+Spacja, wpisz `Terminal`, Enter. Poniższe komendy wklejaj po kolei.

### 3. uv
```
curl -LsSf https://astral.sh/uv/install.sh | sh
```
Potem **zamknij Terminal i otwórz go na nowo**.

### 4. Git
```
git --version
```
Jeśli Mac zapyta o „command line developer tools”, kliknij **Zainstaluj**, poczekaj kilka minut i powtórz komendę.

### 5. Pobranie projektu
```
cd ~/Desktop
git clone https://github.com/BartoszKrop/eventura-mcp
cd eventura-mcp
uv sync
```

### 6. Konfiguracja jednym poleceniem
```
uv run python scripts/setup.py
```
Skrypt poprosi o adres bazy: wklej go (od administratora) i naciśnij Enter. Sam zapisze plik `.env`, doda serwer `eventura` do konfiguracji Claude Desktop (z pełną ścieżką do `uv`, której Mac wymaga; zachowa Twoje inne serwery) i sprawdzi połączenie. Na końcu ma wypisać `GOTOWE`.
Jeśli wypisze błąd, przejdź do sekcji „Konfiguracja ręczna” na końcu tej instrukcji.

### 7. Restart i test
Zamknij Claude Desktop całkiem (Cmd+Q) i uruchom ponownie. W nowym czacie wpisz: `Przygotuj ofertę dla Acme Software`.

Serwer `eventura` **nie pojawia się w „Plugins” ani w katalogu konektorów** (to lokalny serwer z pliku konfiguracji). Szukaj go w „+” przy polu wpisywania w czacie albo w Settings → Developer.

---

## Co wpisać w czacie na próbę

- `Zapisz zapytanie dla Acme Software: 80 osób w Krakowie, standard, technika basic`
- `Przygotuj ofertę dla Acme Software` (agent sam znajdzie zapytanie tej firmy; gdy jest ich kilka, zapyta, o które chodzi)
- `Ile rabatu mogę dać?` (agent użyje reguł regulaminu)
- `Jakie formalności są potrzebne przy evencie na 350 osób w budynku?`

Wygenerowane oferty i umowy (PDF) zapisują się w folderze `output` w projekcie na Twoim komputerze.

## Gdy coś nie działa

| Objaw | Co zrobić |
|---|---|
| W Claude Desktop nie ma narzędzi `eventura` | Zamknij aplikację całkiem (Windows: ikona w zasobniku → Quit, Mac: Cmd+Q) i uruchom ponownie. Sprawdź logi (ścieżki niżej). |
| Skrypt skończył się `GOTOWE`, ale `eventura` nie ma w „+” w czacie | 1) Zrób pełny restart (ikona w zasobniku → Quit, Mac: Cmd+Q). 2) Zrób `git pull` i uruchom krok 6 jeszcze raz: starsza wersja skryptu zapisywała tylko w jednym pliku konfiguracji, a nowsze instalacje Windowsa czytają plik z `%LOCALAPPDATA%\Claude-Data`. 3) Nie szukaj w „Plugins”. |
| `setup.py` pisze, że nie znalazł `uv` | Zamknij i otwórz okno poleceń na nowo (krok 4 / 3), potem powtórz krok 6. |
| `setup.py` pisze błąd połączenia | Sprawdź adres od administratora (cały w jednej linii, bez spacji i nawiasów `[...]`). Projekt Supabase może być uśpiony: poproś administratora o jego wznowienie. |
| Narzędzia zwracają `DATA_UNAVAILABLE` | Baza jest nieosiągalna (uśpiony projekt Supabase albo brak internetu). |
| Chcesz pracować bez wspólnej bazy | W `.env` zostaw `DATABASE_URL=` bez wartości (albo bez pliku `.env`) i uruchom raz `uv run python scripts/seed_db.py`: serwer użyje lokalnej bazy SQLite. |
| Aktualizacja kodu | W folderze projektu: `git pull`, potem `uv sync`, potem pełny restart Claude Desktop (Windows: ikona w zasobniku → Quit, Mac: Cmd+Q). Gdy `git pull` zgłasza lokalne zmiany: `git stash`, potem ponownie `git pull`. Ponowne `setup.py` zwykle niepotrzebne. |

Logi serwera: Windows `%APPDATA%\Claude\logs\mcp-server-eventura.log`, Mac `~/Library/Logs/Claude/mcp-server-eventura.log`.

## Konfiguracja ręczna (tylko gdy `setup.py` zgłosił błąd)

**a) Plik `.env`.** W folderze `eventura-mcp`: Windows `copy .env.example .env` i `notepad .env`, Mac `cp .env.example .env` i `open -e .env`. Usuń znak `#` z początku linii `DATABASE_URL=` i wklej po `=` adres od administratora (bez spacji i cudzysłowów). Zapisz.

**b) Test połączenia:** `uv run python scripts/check_db.py` ma wypisać `Baza: postgres`, kilka liczb i `OK: polaczenie dziala.`

**c) Plik konfiguracji Claude Desktop** (`claude_desktop_config.json`). W niektórych wersjach aplikacji nie ma go w ustawieniach, wtedy:
- Windows: naciśnij Win+R, wpisz `%APPDATA%\Claude` i Enter (albo wpisz nazwę pliku w wyszukiwarce Windows).
- Mac: w Finderze Cmd+Shift+G, wpisz `~/Library/Application Support/Claude` i Enter (albo wyszukaj nazwę pliku przez Cmd+Spacja).
- W nowszych instalacjach Windowsa plik leży w `%LOCALAPPDATA%\Claude-Data\...` (podfolder o losowej nazwie). Znajdziesz go komendą `Get-ChildItem -Path $env:APPDATA, $env:LOCALAPPDATA -Recurse -Filter claude_desktop_config.json -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName }`. Jeśli plików jest kilka, wpisz konfigurację do wszystkich.
- Jeśli pliku nie ma, utwórz go w tym folderze.

Wklej do niego (jeśli coś już jest, dopisz tylko blok `"eventura": { ... }` wewnątrz istniejącego `mcpServers`):

Windows (podmień `TWOJA_NAZWA`, backslashe podwójnie):
```json
{
  "mcpServers": {
    "eventura": {
      "command": "uv",
      "args": ["--directory", "C:\\Users\\TWOJA_NAZWA\\Desktop\\eventura-mcp", "run", "server.py"]
    }
  }
}
```

Mac (podmień ścieżki na wyniki komend `which uv` i `pwd` wykonanych w folderze projektu):
```json
{
  "mcpServers": {
    "eventura": {
      "command": "/Users/TWOJA_NAZWA/.local/bin/uv",
      "args": ["--directory", "/Users/TWOJA_NAZWA/Desktop/eventura-mcp", "run", "server.py"]
    }
  }
}
```

Potem restart Claude Desktop (krok 7).

## Dla administratora (nie dla zespołu)

- Zgody (manager, dział prawny, klient) rejestruje agent po Twoim zdaniu w czacie (np. „szef zatwierdził”); ręcznie: `uv run python scripts/approve_offer.py OFR-... --role manager|legal|client --by imie.nazwisko`
- Rezerwacje sal: umowa (`przygotuj_umowe`) sama zakłada wstępną blokadę sali (⏳ w CRM), a po podpisie klienta procedura `utworz_rezerwacje` (narzędzie `create_booking`) zmienia ją na potwierdzoną (✓); ręcznie (zmiana statusu, usunięcie): `uv run python scripts/book_venue.py list|add|remove`
- Rezerwacje sal wymagają w `.env` adresu bazy z rolą administratora (`postgres...`). Rola zespołu (`eventura_app...`) po ponownym wykonaniu `scripts/supabase_roles.sql` może też zapisywać zgody oraz zakładać i potwierdzać rezerwacje (INSERT i UPDATE na `bookings`, bez DELETE). Skrypt dodaje też kolumny `offers.venue_id` (sala z umowy) i `bookings.inquiry_id` (czyja rezerwacja).
- Nowa baza lub reset danych demo: `uv run python scripts/seed_db.py --yes` (**kasuje wspólne tabele**).
- Szybsza konfiguracja dla zespołu: plik `env_team.txt` (albo `.env.team`) z jedną linią `DATABASE_URL=...` włożony do folderu projektu przed krokiem 6 sprawia, że `setup.py` nie pyta o adres. Nie dodawaj go do repozytorium (jest publiczne); jest już w `.gitignore`.
