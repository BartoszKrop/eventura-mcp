# Eventura MCP: instrukcja uruchomienia od zera (Windows i Mac)

Serwer MCP uruchamia się **lokalnie na Twoim komputerze** (przez Claude Desktop), a kod pobierasz z GitHuba.
Wszyscy w zespole korzystają z **jednej wspólnej bazy** online (Supabase), więc widzą te same sale, firmy i zapytania.

Potrzebujesz:
- komputera z Windowsem 10/11 albo Makiem,
- konta Claude (aplikacja Claude Desktop),
- **adresu wspólnej bazy** od administratora projektu (długi tekst zaczynający się od `postgresql://`). Nie ma go w repozytorium, dostajesz go prywatnie.

Czas: około 10–15 minut.

---

## Szybka ścieżka (zalecana): jedno polecenie zamiast kroków 6–8

Po pobraniu projektu i `uv sync` (Windows: kroki 1–5, Mac: kroki 1–5) uruchom w folderze `eventura-mcp`:

```
uv run python scripts/setup.py
```

Skrypt poprosi o adres bazy (wklej go od administratora i naciśnij Enter), sam zapisze `.env`, doda serwer `eventura` do konfiguracji Claude Desktop (z dobrą ścieżką do `uv`, także na Macu), zachowa Twoje inne serwery i sprawdzi połączenie. Na końcu zamknij Claude Desktop całkiem i uruchom go ponownie. Kroki ręczne poniżej są potrzebne tylko wtedy, gdy skrypt zgłosi błąd.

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

### 6. Adres bazy
```
copy .env.example .env
notepad .env
```
W Notatniku usuń znak `#` z początku linii zaczynającej się od `DATABASE_URL=` i wklej po znaku `=` adres od administratora (bez spacji i bez cudzysłowów). Zapisz (Ctrl+S) i zamknij.

### 7. Test połączenia
```
uv run python scripts/check_db.py
```
Ma wypisać `Baza: postgres`, kilka liczb i `OK: polaczenie dziala.`

### 8. Konfiguracja Claude Desktop
1. Znajdź plik `claude_desktop_config.json` (w niektórych wersjach aplikacji nie ma go w ustawieniach, wtedy działa to):
   - naciśnij klawisz Windows i wpisz w wyszukiwarkę `claude_desktop_config.json`, albo
   - naciśnij Win+R, wpisz `%APPDATA%\Claude` i Enter, plik jest w tym folderze.
   Jeśli pliku nie ma, utwórz w tym folderze nowy plik tekstowy o tej nazwie (uważaj, żeby nie został `.txt` na końcu).
2. Otwórz ten plik w Notatniku (prawy przycisk → Otwórz za pomocą → Notatnik) i wklej poniższą treść. Podmień `TWOJA_NAZWA` na nazwę swojego użytkownika Windows (komenda `echo $env:USERNAME` w PowerShellu ją pokaże). Backslashe w ścieżce zapisujemy podwójnie.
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
   Jeśli w pliku coś już jest, dopisz tylko blok `"eventura": { ... }` wewnątrz istniejącego `mcpServers`.
3. Zapisz plik.

### 9. Restart i test
Zamknij Claude Desktop **całkiem**: kliknij jego ikonę w zasobniku systemowym obok zegara (może być pod strzałką ^) i wybierz **Quit**. Uruchom aplikację ponownie z menu Start.
W nowym czacie wpisz: `Przygotuj ofertę dla Acme Software`.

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

### 6. Adres bazy
```
cp .env.example .env
open -e .env
```
W oknie usuń znak `#` z początku linii zaczynającej się od `DATABASE_URL=` i wklej po znaku `=` adres od administratora (bez spacji i bez cudzysłowów). Zapisz (Cmd+S) i zamknij.

### 7. Test połączenia
```
uv run python scripts/check_db.py
```
Ma wypisać `Baza: postgres`, kilka liczb i `OK: polaczenie dziala.`

### 8. Dwie ścieżki
```
which uv
pwd
```
Zapamiętaj wyniki. Claude Desktop na Macu nie widzi programu `uv` bez pełnej ścieżki, więc ten krok jest ważny.

### 9. Konfiguracja Claude Desktop
1. Znajdź plik `claude_desktop_config.json` (w niektórych wersjach aplikacji nie ma go w ustawieniach, wtedy działa to):
   - naciśnij Cmd+Spacja i wpisz `claude_desktop_config.json`, albo
   - w Finderze wybierz Idź → Przejdź do folderu (Cmd+Shift+G), wpisz `~/Library/Application Support/Claude` i Enter.
   Jeśli pliku nie ma, utwórz go w tym folderze (np. w TextEdit: Format → Utwórz zwykły tekst, zapisz pod tą nazwą).
2. Otwórz plik w TextEdit i wklej (podmień ścieżki na te z kroku 8):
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
   Jeśli w pliku coś już jest, dopisz tylko blok `"eventura": { ... }` wewnątrz istniejącego `mcpServers`.
3. Zapisz plik (Cmd+S).

### 10. Restart i test
Zamknij Claude Desktop całkiem (Cmd+Q) i uruchom ponownie. W nowym czacie wpisz: `Przygotuj ofertę dla Acme Software`.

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
| W Claude Desktop nie ma narzędzi `eventura` | Zamknij aplikację całkiem (ikona w zasobniku → Quit, Mac: Cmd+Q) i uruchom ponownie. Sprawdź w ustawieniach Claude Desktop (sekcja Developer, jeśli jest), czy serwer `eventura` ma status „running”, albo zajrzyj do logów poniżej. |
| Na Macu serwer się nie uruchamia | W `command` musi być pełna ścieżka do `uv` z kroku 8, a nie samo `uv`. |
| `check_db.py` pisze `Baza: sqlite` i błąd | Brakuje pliku `.env` albo linia `DATABASE_URL=` ma jeszcze `#` na początku. |
| `check_db.py` pisze błąd połączenia | Sprawdź adres w `.env` (cały w jednej linii, bez spacji i nawiasów `[...]`). Projekt Supabase może być uśpiony: poproś administratora o jego wznowienie. |
| Narzędzia zwracają `DATA_UNAVAILABLE` | Baza jest nieosiągalna (uśpiony projekt Supabase albo brak internetu). |
| Chcesz pracować bez wspólnej bazy | W `.env` zostaw `DATABASE_URL=` bez wartości (albo bez pliku `.env`) i uruchom raz `uv run python scripts/seed_db.py`: serwer użyje lokalnej bazy SQLite. |
| Aktualizacja kodu | W folderze projektu: `git pull`, potem `uv sync`, potem restart Claude Desktop. |

Logi serwera: Windows `%APPDATA%\Claude\logs\mcp-server-eventura.log`, Mac `~/Library/Logs/Claude/mcp-server-eventura.log`.

## Dla administratora (nie dla zespołu)

- Zgody managera: `uv run python scripts/approve_offer.py OFR-... --role manager --by imie.nazwisko`
- Rezerwacje sal: `uv run python scripts/book_venue.py list|add|remove`
- Obie komendy wymagają w `.env` adresu bazy z rolą administratora (`postgres...`), a nie użytkownika zespołu (`eventura_app...`).
- Nowa baza lub reset danych demo: `uv run python scripts/seed_db.py --yes` (**kasuje wspólne tabele**).
