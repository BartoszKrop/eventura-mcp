"""Konfiguracja stanowiska jednym poleceniem (Windows i Mac).

  uv run python scripts/setup.py                      # zapyta o adres bazy
  uv run python scripts/setup.py "postgresql://..."   # adres jako argument
Jesli w folderze projektu jest plik .env.team lub env_team.txt (jedna linia DATABASE_URL=...), zostanie uzyty bez pytania.

Robi: (1) zapisuje .env z DATABASE_URL, (2) dodaje wpis "eventura" do claude_desktop_config.json
(zachowuje inne serwery, robi kopie .bak), (3) sprawdza polaczenie z baza.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def config_candidates() -> list[Path]:
    """Wszystkie znane miejsca pliku konfiguracji (rozne wersje Claude Desktop trzymaja go w roznych folderach)."""
    if sys.platform == "win32":
        out = []
        appdata = os.environ.get("APPDATA")
        if appdata:
            out.append(Path(appdata) / "Claude" / "claude_desktop_config.json")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            # instalacja ze sklepu Microsoft i nowsze instalatory (Claude-Data)
            out.extend(Path(local).glob("Packages/Claude_*/LocalCache/Roaming/Claude/claude_desktop_config.json"))
            out.extend(Path(local).glob("Claude-Data/**/claude_desktop_config.json"))
        return out
    if sys.platform == "darwin":
        return [Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"]
    return [Path.home() / ".config" / "Claude" / "claude_desktop_config.json"]


def get_url() -> str:
    if len(sys.argv) > 1 and sys.argv[1].strip():
        return sys.argv[1].strip()
    for name in (".env.team", "env_team.txt"):
        team = ROOT / name
        if team.exists():
            for line in team.read_text(encoding="utf-8-sig").splitlines():
                if line.strip().startswith("DATABASE_URL="):
                    print(f"Uzywam adresu bazy z pliku {name}")
                    return line.split("=", 1)[1].strip()
    shared = ROOT / "data" / "shared_db_url.txt"
    if shared.exists():
        for line in shared.read_text(encoding="utf-8-sig").splitlines():
            if line.strip().startswith(("postgresql://", "postgres://")):
                print("Uzywam wspolnej bazy online z pliku data/shared_db_url.txt")
                return line.strip()
    print("Brak adresu wspolnej bazy: uzywam lokalnej bazy SQLite (dane demo).")
    return ""


def main() -> int:
    url = get_url().strip().strip('"').strip("'")
    if url.startswith("DATABASE_URL="):
        url = url.split("=", 1)[1]
    local = not url
    if not local and (not url.startswith(("postgresql://", "postgres://")) or "[YOUR" in url or " " in url):
        print("BLAD: to nie wyglada na adres bazy (postgresql://...). Popros administratora o poprawny.")
        return 1

    (ROOT / ".env").write_text(f"DATABASE_URL={url}\n", encoding="utf-8")
    print("OK: zapisano .env" + (" (tryb lokalny SQLite)" if local else ""))

    uv = shutil.which("uv")
    if not uv:
        for p in (Path.home() / ".local" / "bin" / "uv", Path.home() / ".cargo" / "bin" / "uv"):
            if p.exists():
                uv = str(p)
                break
    if not uv:
        print("BLAD: nie znaleziono programu uv. Zainstaluj go wg instrukcji i uruchom skrypt ponownie.")
        return 1

    cands = config_candidates()
    existing = [c for c in cands if c.exists()]
    targets = existing or cands[:1]
    if not targets:
        print("BLAD: nieznany system; dopisz serwer recznie wg INSTRUKCJA_URUCHOMIENIA.md")
        return 1
    entry = {"command": uv, "args": ["--directory", str(ROOT), "run", "server.py"]}
    for cfg_path in targets:
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg: dict = {}
        if cfg_path.exists() and cfg_path.read_text(encoding="utf-8-sig").strip():
            try:
                cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                print(f"BLAD: {cfg_path} nie jest poprawnym JSON. Napraw lub usun plik i uruchom skrypt ponownie.")
                return 1
            shutil.copy2(cfg_path, cfg_path.with_name(cfg_path.name + ".bak"))
        cfg.setdefault("mcpServers", {})["eventura"] = entry
        cfg_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"OK: dodano serwer eventura do {cfg_path}")

    if local:
        print("Tworze lokalna baze demo...")
        if subprocess.run([uv, "run", "python", str(ROOT / "scripts" / "seed_db.py")], cwd=ROOT).returncode != 0:
            print("BLAD: nie udalo sie utworzyc bazy lokalnej.")
            return 1
    print("Sprawdzam polaczenie z baza...")
    r = subprocess.run([uv, "run", "python", str(ROOT / "scripts" / "check_db.py")], cwd=ROOT)
    if r.returncode != 0:
        print("BLAD: polaczenie z baza nie dziala (sprawdz adres w .env).")
        return 1
    print("\nGOTOWE. Zamknij Claude Desktop calkiem (Windows: ikona w zasobniku -> Quit; Mac: Cmd+Q) i uruchom ponownie.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
