"""Srodowisko testowe: osobna baza SQLite i katalog output w katalogu tymczasowym, stala data referencyjna.
Zmienne srodowiskowe musza byc ustawione PRZED importem pakietu eventura."""
import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="eventura-tests-"))
os.environ["EVENTURA_DB"] = str(_TMP / "test.db")
os.environ["EVENTURA_OUTPUT"] = str(_TMP / "output")
os.environ["EVENTURA_AS_OF"] = "2026-11-22"
# testy domyslnie na SQLite (pusta wartosc blokuje tez wczytanie DATABASE_URL z .env); na Postgresie: EVENTURA_TEST_DATABASE_URL
os.environ["DATABASE_URL"] = os.environ.get("EVENTURA_TEST_DATABASE_URL", "")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import pytest  # noqa: E402

import seed_db  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    seed_db.main(confirm=True)  # kazdy test dostaje swieza baze (male dane, kilka milisekund)
    from eventura import core
    core._pending_persons.clear()   # osoby oczekujace z maili (pamiec serwera) nie przechodza miedzy testami
    yield


@pytest.fixture
def output_dir() -> Path:
    return Path(os.environ["EVENTURA_OUTPUT"])
