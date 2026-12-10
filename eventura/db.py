"""Dostep do danych: SQLite (domyslnie) albo Postgres/Supabase (gdy ustawiono DATABASE_URL) oraz pliki z data/.

Zasady:
- zapytania parametryzowane (brak sklejania SQL = brak SQL injection); w kodzie piszemy `?`, dla Postgresa
  zamieniane na `%s`,
- dane biznesowe i kontakty czytane przez polaczenie TYLKO DO ODCZYTU (SQLite: mode=ro, Postgres: read_only),
- zapis z poziomu serwera MCP: log audytowy, zapytania, kontakty (bez danych osobowych), rejestr wygenerowanych
  dokumentow, zgody (register_approval) i rezerwacje sal (wstepna blokada przy umowie, potwierdzenie przez create_booking).

Przelacznik: DATABASE_URL ustawione (zmienna srodowiskowa albo plik .env) -> Postgres; brak -> SQLite w data/eventura.db.
Haslo do bazy jest tylko w .env / konfiguracji Claude Desktop, nigdy w repozytorium.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

from .companies import clean_domain, normalize_company, similarity

ROOT = Path(os.environ.get("EVENTURA_HOME", Path(__file__).resolve().parent.parent))
DATA_DIR = ROOT / "data"
OUTPUT_DIR = Path(os.environ.get("EVENTURA_OUTPUT", ROOT / "output"))
DB_PATH = Path(os.environ.get("EVENTURA_DB", DATA_DIR / "eventura.db"))


def _load_dotenv() -> None:
    """Minimalny wczytywacz .env (KLUCZ=wartosc); nie nadpisuje zmiennych juz ustawionych (takze pustych)."""
    f = ROOT / ".env"
    if not f.is_file():
        return
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


def today() -> date:
    """Data biezaca; do testow mozna ja ustalic zmienna EVENTURA_AS_OF=RRRR-MM-DD."""
    v = os.environ.get("EVENTURA_AS_OF")
    return date.fromisoformat(v) if v else date.today()


def database_url() -> str | None:
    return os.environ.get("DATABASE_URL") or None


def use_postgres() -> bool:
    return database_url() is not None


def backend_name() -> str:
    return "postgres" if use_postgres() else "sqlite"


class DatabaseUnavailable(RuntimeError):
    """Baza nieosiagalna (np. uspiony projekt Supabase, brak sieci, zle haslo)."""


# --- Schemat ------------------------------------------------------------------------------------

_TABLES = """
CREATE TABLE IF NOT EXISTS venues (
    venue_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL,
    city_norm TEXT NOT NULL,
    district TEXT,
    capacity_min INTEGER NOT NULL,
    capacity_max INTEGER NOT NULL,
    rental_fee {REAL} NOT NULL,
    per_guest_fee {REAL} NOT NULL,
    features TEXT
);
CREATE TABLE IF NOT EXISTS bookings (
    id {AUTO},
    venue_id TEXT NOT NULL,
    event_date TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('confirmed', 'hold')),
    inquiry_id TEXT,
    UNIQUE (venue_id, event_date)
);
CREATE TABLE IF NOT EXISTS contacts (
    contact_id {CONTACT_PK},
    company TEXT NOT NULL,
    company_key TEXT,
    email_domain TEXT,
    role_title TEXT,
    first_name TEXT, last_name TEXT, email TEXT, phone TEXT,
    erased INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS contact_persons (
    id {AUTO},
    contact_id INTEGER NOT NULL,
    first_name TEXT NOT NULL, last_name TEXT NOT NULL,
    phone TEXT, personal_email TEXT, notes TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS approvals (
    id {AUTO},
    offer_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('manager', 'legal', 'client')),
    approved_by TEXT NOT NULL,
    ts TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id {AUTO},
    ts TEXT NOT NULL, tool TEXT NOT NULL,
    args_json TEXT, status TEXT NOT NULL, detail TEXT
);
CREATE TABLE IF NOT EXISTS inquiries (
    inquiry_id TEXT PRIMARY KEY,
    contact_id INTEGER NOT NULL,
    city TEXT,
    guests_count INTEGER,
    catering_tier TEXT,
    tech_package TEXT,
    discount {REAL},
    event_date TEXT,
    created_at TEXT NOT NULL,
    suggested_venue_id TEXT,
    outdoor INTEGER,
    sells_alcohol INTEGER,
    music INTEGER
);
CREATE TABLE IF NOT EXISTS offers (
    id {AUTO},
    offer_id TEXT NOT NULL,
    inquiry_id TEXT,
    contact_id INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('offer', 'contract')),
    version INTEGER NOT NULL,
    file_name TEXT NOT NULL,
    status TEXT,
    net_price {REAL},
    guests_count INTEGER,
    event_date TEXT,
    venue_id TEXT,
    created_at TEXT NOT NULL
);
"""

SCHEMA = _TABLES.format(REAL="REAL", AUTO="INTEGER PRIMARY KEY AUTOINCREMENT", CONTACT_PK="INTEGER PRIMARY KEY")
SCHEMA_PG = _TABLES.format(REAL="DOUBLE PRECISION", AUTO="BIGSERIAL PRIMARY KEY", CONTACT_PK="SERIAL PRIMARY KEY")

TABLE_NAMES = ["offers", "inquiries", "audit_log", "approvals", "contacts", "bookings", "venues"]  # kolejnosc usuwania

_INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_contacts_company_key ON contacts (company_key)",
    "CREATE INDEX IF NOT EXISTS idx_contacts_email_domain ON contacts (email_domain)",
    "CREATE INDEX IF NOT EXISTS idx_inquiries_contact ON inquiries (contact_id)",
    "CREATE INDEX IF NOT EXISTS idx_offers_contact ON offers (contact_id, inquiry_id)",
]
_INDEX_TRGM = "CREATE INDEX IF NOT EXISTS idx_contacts_company_key_trgm ON contacts USING gin (company_key gin_trgm_ops)"


# --- Polaczenia ---------------------------------------------------------------------------------

class _Conn:
    """Cienka warstwa nad sqlite3 / psycopg: te same metody i `?` jako znacznik parametru, wiersze jako slowniki."""

    def __init__(self, raw, pg: bool):
        self.raw, self.pg = raw, pg

    def execute(self, sql: str, params=()):
        return self.raw.execute(sql.replace("?", "%s") if self.pg else sql, tuple(params))

    def rows(self, sql: str, params=()) -> list[dict]:
        return [dict(r) for r in self.execute(sql, params).fetchall()]

    def row(self, sql: str, params=()) -> dict | None:
        r = self.execute(sql, params).fetchone()
        return dict(r) if r else None

    def scalar(self, sql: str, params=()):
        r = self.row(sql, params)
        return next(iter(r.values())) if r else None

    def insert_id(self, sql: str, params, pk: str) -> int:
        """INSERT zwracajacy nowy klucz glowny (SQLite: lastrowid, Postgres: RETURNING)."""
        if self.pg:
            return self.execute(sql + f" RETURNING {pk}", params).fetchone()[pk]
        return self.execute(sql, params).lastrowid

    def script(self, statements: str) -> None:
        if self.pg:
            for st in (s.strip() for s in statements.split(";")):
                if st:
                    self.raw.execute(st)
        else:
            self.raw.executescript(statements)

    def commit(self) -> None:
        self.raw.commit()

    def close(self) -> None:
        self.raw.close()


def _pg_connect(read_only: bool) -> _Conn:
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as e:  # pragma: no cover
        raise DatabaseUnavailable("brak pakietu psycopg (uv sync --extra postgres)") from e
    try:
        # prepare_threshold=None: poolery Supabase (tryb transakcyjny) nie wspieraja prepared statements
        raw = psycopg.connect(database_url(), row_factory=dict_row, connect_timeout=10, prepare_threshold=None)
    except Exception as e:
        raise DatabaseUnavailable(f"nie mozna polaczyc z baza Postgres ({type(e).__name__})") from None
    if read_only:
        raw.read_only = True
    return _Conn(raw, True)


def _sqlite_needs_migration(con: sqlite3.Connection) -> bool:
    def cols(t: str) -> dict:
        return {r[1]: r for r in con.execute(f"PRAGMA table_info({t})")}
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not {"contacts", "inquiries", "approvals", "offers"} <= tables:
        return True
    if not {"company_key", "email_domain"} <= set(cols("contacts")):
        return True
    if "venue_id" not in cols("offers") or "inquiry_id" not in cols("bookings"):
        return True
    inq = cols("inquiries")
    if not {"suggested_venue_id", "outdoor", "sells_alcohol", "music"} <= set(inq):
        return True
    if inq["discount"][3]:
        return True
    return "'client'" not in con.execute("SELECT sql FROM sqlite_master WHERE name = 'approvals'").fetchone()[0]


def _migrate_sqlite(con: sqlite3.Connection) -> None:
    """Starsza baza SQLite dostaje brakujace tabele i kolumny bez ponownego zasiewu (dane zostaja)."""
    con.executescript(SCHEMA)  # tylko brakujace tabele
    cols = lambda t: {r[1]: r for r in con.execute(f"PRAGMA table_info({t})")}  # noqa: E731

    c = cols("contacts")
    backfill = "company_key" not in c
    for name in ("company_key", "email_domain"):
        if name not in c:
            con.execute(f"ALTER TABLE contacts ADD COLUMN {name} TEXT")
    if backfill:
        for cid, company in con.execute("SELECT contact_id, company FROM contacts").fetchall():
            con.execute("UPDATE contacts SET company_key = ? WHERE contact_id = ?", (normalize_company(company), cid))

    if "venue_id" not in cols("offers"):  # sala z umowy: potrzebna do utworzenia rezerwacji (create_booking)
        con.execute("ALTER TABLE offers ADD COLUMN venue_id TEXT")
    if "inquiry_id" not in cols("bookings"):  # czyja to rezerwacja (wstepna blokada z umowy, potem potwierdzenie)
        con.execute("ALTER TABLE bookings ADD COLUMN inquiry_id TEXT")

    inq = cols("inquiries")
    for name, typ in (("suggested_venue_id", "TEXT"), ("outdoor", "INTEGER"), ("sells_alcohol", "INTEGER"), ("music", "INTEGER")):
        if name not in inq:
            con.execute(f"ALTER TABLE inquiries ADD COLUMN {name} {typ}")
    # starsza baza wymuszala rabat (NOT NULL DEFAULT 0): przebudowa tabeli, zeby "brak" nie oznaczal 0
    if cols("inquiries")["discount"][3]:
        old_cols = list(cols("inquiries"))
        con.execute("ALTER TABLE inquiries RENAME TO inquiries_old")
        con.executescript(SCHEMA)
        common = ", ".join(k for k in old_cols if k in cols("inquiries"))
        con.execute(f"INSERT INTO inquiries ({common}) SELECT {common} FROM inquiries_old")
        con.execute("DROP TABLE inquiries_old")

    # starsza baza nie znala roli 'client': przebudowa tabeli bez utraty zgod
    if "'client'" not in con.execute("SELECT sql FROM sqlite_master WHERE name = 'approvals'").fetchone()[0]:
        con.execute("ALTER TABLE approvals RENAME TO approvals_old")
        con.executescript(SCHEMA)
        con.execute("INSERT INTO approvals SELECT * FROM approvals_old")
        con.execute("DROP TABLE approvals_old")

    for ix in _INDEXES:
        con.execute(ix)
    con.commit()


def _sqlite_connect(read_only: bool) -> _Conn:
    if not DB_PATH.exists():
        raise FileNotFoundError(f"Brak bazy danych {DB_PATH}. Uruchom: uv run python scripts/seed_db.py")
    with closing(sqlite3.connect(DB_PATH)) as probe:   # migracja schematu (tez przed odczytem starszej bazy)
        if _sqlite_needs_migration(probe):
            _migrate_sqlite(probe)
    if read_only:
        raw = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    else:
        raw = sqlite3.connect(DB_PATH)
    raw.row_factory = sqlite3.Row
    return _Conn(raw, False)


def _ro() -> _Conn:
    return _pg_connect(True) if use_postgres() else _sqlite_connect(True)


def _rw() -> _Conn:
    return _pg_connect(False) if use_postgres() else _sqlite_connect(False)


def init_db(path: Path | None = None) -> None:
    """Tworzy tabele (jesli ich nie ma). Dla Postgresa wlacza tez pg_trgm (podobienstwo nazw firm)."""
    if use_postgres():
        con = _pg_connect(False)
        try:
            con.script(SCHEMA_PG)
            for ix in _INDEXES:
                con.execute(ix)
            con.commit()
            try:
                con.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
                con.execute(_INDEX_TRGM)
                con.commit()
            except Exception:  # brak uprawnien do rozszerzen: dopasowanie nazw dziala dalej bez trgm
                con.raw.rollback()
        finally:
            con.close()
        return
    path = path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as con:
        con.executescript(SCHEMA)
        for ix in _INDEXES:
            con.execute(ix)
        con.commit()


def reset_db() -> None:
    """Kasuje WSZYSTKIE dane i tworzy schemat od nowa (uzywa seed_db.py)."""
    if use_postgres():
        con = _pg_connect(False)
        try:
            for t in TABLE_NAMES:
                con.execute(f"DROP TABLE IF EXISTS {t} CASCADE")
            con.commit()
        finally:
            con.close()
    elif DB_PATH.exists():
        DB_PATH.unlink()
    init_db()


# --- Sale ----------------------------------------------------------------------------------

def _venue_row(r: dict) -> dict:
    d = dict(r)
    d["features"] = json.loads(d["features"]) if d.get("features") else []
    return d


def find_venues(city_norm: str, guests: int) -> list[dict]:
    with closing(_ro()) as con:
        rows = con.rows(
            "SELECT * FROM venues WHERE city_norm = ? AND capacity_min <= ? AND capacity_max >= ? "
            "ORDER BY (rental_fee + per_guest_fee * ?) ASC, venue_id ASC LIMIT 10",
            (city_norm, guests, guests, guests),
        )
    return [_venue_row(r) for r in rows]


def get_venue(venue_id: str) -> dict | None:
    with closing(_ro()) as con:
        r = con.row("SELECT * FROM venues WHERE venue_id = ?", (venue_id,))
    return _venue_row(r) if r else None


def list_venues() -> list[dict]:
    with closing(_ro()) as con:
        rows = con.rows("SELECT * FROM venues ORDER BY venue_id")
    return [_venue_row(r) for r in rows]


# --- Kalendarz dostepnosci (rezerwacje sal) ----------------------------------------------------

def booking_status(venue_id: str, day: str) -> str | None:
    """'confirmed' / 'hold' jesli sala zajeta tego dnia, None jesli wolna."""
    with closing(_ro()) as con:
        return con.scalar("SELECT status FROM bookings WHERE venue_id = ? AND event_date = ?", (venue_id, day))


def booked_dates(venue_id: str, start: str, end: str) -> set[str]:
    with closing(_ro()) as con:
        rows = con.rows(
            "SELECT event_date FROM bookings WHERE venue_id = ? AND event_date BETWEEN ? AND ?", (venue_id, start, end)
        )
    return {r["event_date"] for r in rows}


def add_booking(venue_id: str, day: str, status: str = "confirmed") -> None:
    """Operacja administracyjna (scripts/book_venue.py): nadpisuje status istniejacego wpisu. Agent uzywa hold_booking
    (przy umowie) i confirm_booking (narzedzie create_booking), ktore nigdy nie nadpisuja cudzych wpisow."""
    with closing(_rw()) as con:
        con.execute(
            "INSERT INTO bookings (venue_id, event_date, status) VALUES (?,?,?) "
            "ON CONFLICT (venue_id, event_date) DO UPDATE SET status = excluded.status",
            (venue_id, day, status),
        )
        con.commit()


def booking_owner(venue_id: str, day: str) -> str | None:
    """Numer zapytania, ktore zajelo sale w tym dniu (None: wolna, wpis reczny administratora albo starsza baza bez kolumny)."""
    try:
        with closing(_ro()) as con:
            return con.scalar("SELECT inquiry_id FROM bookings WHERE venue_id = ? AND event_date = ?", (venue_id, day))
    except DatabaseUnavailable:
        raise
    except Exception:  # starsza wspolna baza bez kolumny inquiry_id: dostepnosc dziala dalej, tylko bez rozpoznania wlasciciela
        return None


def hold_booking(venue_id: str, day: str, inquiry_id: str) -> str:
    """Wstepna blokada sali (status hold) dla zapytania, do ktorego powstala umowa (czeka na podpis klienta).
    Zwraca: 'created' (nowy wpis), 'moved' (wczesniejsza wstepna blokada tego zapytania przeniesiona na nowa sale/date),
    'kept' (to zapytanie juz ma ten termin: hold lub potwierdzony) albo 'unavailable' (zajmuje go kto inny; nic nie zmieniono)."""
    with closing(_rw()) as con:
        slot = con.row("SELECT status, inquiry_id FROM bookings WHERE venue_id = ? AND event_date = ?", (venue_id, day))
        if slot is not None:
            return "kept" if slot["inquiry_id"] == inquiry_id else "unavailable"
        own = con.row("SELECT venue_id, event_date FROM bookings WHERE inquiry_id = ? AND status = 'hold'", (inquiry_id,))
        if own is not None:   # tylko wlasna wstepna blokada: potwierdzonych i cudzych wpisow nie ruszamy
            cur = con.execute(
                "UPDATE bookings SET venue_id = ?, event_date = ? WHERE inquiry_id = ? AND status = 'hold' AND venue_id = ? AND event_date = ?",
                (venue_id, day, inquiry_id, own["venue_id"], own["event_date"]),
            )
            con.commit()
            return "moved" if cur.rowcount > 0 else "unavailable"
        cur = con.execute(
            "INSERT INTO bookings (venue_id, event_date, status, inquiry_id) VALUES (?,?,'hold',?) ON CONFLICT (venue_id, event_date) DO NOTHING",
            (venue_id, day, inquiry_id),
        )
        con.commit()
        return "created" if cur.rowcount > 0 else "unavailable"


def confirm_booking(venue_id: str, day: str, inquiry_id: str) -> str:
    """Potwierdza rezerwacje (status confirmed) po podpisaniu umowy. Zwraca: 'confirmed' (wstepna blokada tego zapytania
    zamieniona na potwierdzona albo nowy wpis), 'already_confirmed' albo 'unavailable' (termin zajmuje kto inny).
    Nigdy nie nadpisuje cudzych ani recznych wpisow."""
    with closing(_rw()) as con:
        slot = con.row("SELECT status, inquiry_id FROM bookings WHERE venue_id = ? AND event_date = ?", (venue_id, day))
        if slot is not None:
            if slot["inquiry_id"] != inquiry_id:
                return "unavailable"
            if slot["status"] == "confirmed":
                return "already_confirmed"
            con.execute(
                "UPDATE bookings SET status = 'confirmed' WHERE venue_id = ? AND event_date = ? AND inquiry_id = ? AND status = 'hold'",
                (venue_id, day, inquiry_id),
            )
            con.commit()
            return "confirmed"
        cur = con.execute(
            "INSERT INTO bookings (venue_id, event_date, status, inquiry_id) VALUES (?,?,'confirmed',?) ON CONFLICT (venue_id, event_date) DO NOTHING",
            (venue_id, day, inquiry_id),
        )
        con.commit()
        return "confirmed" if cur.rowcount > 0 else "unavailable"


def remove_booking(venue_id: str, day: str) -> bool:
    with closing(_rw()) as con:
        cur = con.execute("DELETE FROM bookings WHERE venue_id = ? AND event_date = ?", (venue_id, day))
        con.commit()
        return cur.rowcount > 0


def list_bookings() -> list[dict]:
    with closing(_ro()) as con:
        return con.rows("SELECT venue_id, event_date, status FROM bookings ORDER BY event_date, venue_id")


# --- Kontakty = firmy (dane osobowe tylko wewnatrz serwera) ------------------------------------

def get_contact(contact_id: int) -> dict | None:
    """Pelny rekord kontaktu z danymi osobowymi. NIE zwracac modelowi; uzywac tylko przy generowaniu PDF."""
    with closing(_ro()) as con:
        return con.row("SELECT * FROM contacts WHERE contact_id = ?", (contact_id,))


def create_contact(company: str, role_title: str | None, email_domain: str | None = None) -> int:
    """Tworzy nowy kontakt (firme) bez danych osobowych (imie, nazwisko, e-mail, telefon zostaja puste,
    do uzupelnienia pozniej recznie). Zapisuje klucz nazwy (company_key) i domene. Zwraca nowy contact_id."""
    with closing(_rw()) as con:
        cid = con.insert_id(
            "INSERT INTO contacts (company, company_key, email_domain, role_title) VALUES (?, ?, ?, ?)",
            (company, normalize_company(company), clean_domain(email_domain), role_title), "contact_id",
        )
        con.commit()
        return cid


def list_contacts_public() -> list[dict]:
    """Tylko pola nieosobowe: ID, firma, stanowisko."""
    with closing(_ro()) as con:
        return con.rows("SELECT contact_id, company, role_title FROM contacts WHERE erased = 0 ORDER BY contact_id")


def find_contacts_by_key(company_key: str) -> list[dict]:
    with closing(_ro()) as con:
        return con.rows(
            "SELECT contact_id, company, company_key, email_domain FROM contacts WHERE erased = 0 AND company_key = ? "
            "ORDER BY contact_id", (company_key,))


def find_contacts_by_domain(domain: str) -> list[dict]:
    with closing(_ro()) as con:
        return con.rows(
            "SELECT contact_id, company, company_key, email_domain FROM contacts WHERE erased = 0 AND email_domain = ? "
            "ORDER BY contact_id", (domain,))


# prog podobienstwa, od ktorego firma trafia na liste "podobnych" (agent pyta handlowca, nie zgaduje)
SIMILAR_THRESHOLD = 0.75


def similar_companies(company_key: str, limit: int = 5) -> list[tuple[dict, float]]:
    """Firmy o podobnej nazwie (bez dokladnych dopasowan). Postgres: wstepny wybor przez pg_trgm, SQLite: wszystkie
    kontakty; ocena ta sama (companies.similarity) w obu bazach."""
    with closing(_ro()) as con:
        rows = None
        if con.pg:
            try:
                rows = con.rows(
                    "SELECT contact_id, company, company_key, email_domain FROM contacts WHERE erased = 0 "
                    "AND similarity(company_key, ?) > 0.2", (company_key,))
            except Exception:  # brak pg_trgm: liczymy w Pythonie
                con.raw.rollback()
        if rows is None:
            rows = con.rows("SELECT contact_id, company, company_key, email_domain FROM contacts WHERE erased = 0")
    scored = [(r, similarity(company_key, r["company_key"] or normalize_company(r["company"]))) for r in rows]
    scored = [(r, s) for r, s in scored if s >= SIMILAR_THRESHOLD and (r["company_key"] or "") != company_key]
    return sorted(scored, key=lambda x: (-x[1], x[0]["contact_id"]))[:limit]


def all_contact_identifiers() -> list[tuple[int, list[str]]]:
    """Do pseudonimizacji tekstu: (contact_id, [imie nazwisko, nazwisko, email, telefon])."""
    out = []
    with closing(_ro()) as con:
        for r in con.rows("SELECT * FROM contacts WHERE erased = 0"):
            ids = [
                f"{r['first_name']} {r['last_name']}",
                r["last_name"],
                r["email"],
                r["phone"],
            ]
            out.append((r["contact_id"], [i for i in ids if i]))
    return out


def _persons_query(sql: str, params=()) -> list[dict]:
    """Zapytanie do contact_persons. Gdy tabeli nie ma (np. starsza baza bez CRM), zwraca pusta liste."""
    with closing(_ro()) as con:
        try:
            return con.rows(sql, params)
        except Exception:
            if con.pg:
                con.raw.rollback()
            return []


def list_persons(contact_id: int) -> list[dict]:
    """Osoby kontaktowe firmy z tabeli contact_persons (dane osobowe: tylko do PDF i pseudonimizacji, NIE dla modelu)."""
    return _persons_query(
        "SELECT id, contact_id, first_name, last_name, phone, personal_email FROM contact_persons "
        "WHERE contact_id = ? ORDER BY id", (contact_id,))


def create_person(contact_id: int, first_name: str, last_name: str, phone: str | None, personal_email: str | None,
                  notes: str | None = None) -> int:
    """Dodaje osobe kontaktowa do firmy (uzywane tylko do osoby bez imienia i nazwiska, zalozonej automatycznie z maila)."""
    with closing(_rw()) as con:
        pid = con.insert_id(
            "INSERT INTO contact_persons (contact_id, first_name, last_name, phone, personal_email, notes) "
            "VALUES (?, ?, ?, ?, ?, ?)", (contact_id, first_name, last_name, phone, personal_email, notes), "id")
        con.commit()
        return pid


def find_person_by_details(contact_id: int, email: str | None, phone: str | None) -> int | None:
    """Id osoby firmy o tym samym e-mailu (bez rozrozniania wielkosci liter) albo telefonie (ostatnie 9 cyfr)."""
    digits = lambda v: "".join(ch for ch in (v or "") if ch.isdigit())[-9:]  # noqa: E731
    for p in list_persons(contact_id):
        if email and (p["personal_email"] or "").strip().lower() == email.strip().lower():
            return p["id"]
        if phone and len(digits(phone)) == 9 and digits(p["phone"]) == digits(phone):
            return p["id"]
    return None


def get_person_contact_id(person_id: int) -> int | None:
    rows = _persons_query("SELECT contact_id FROM contact_persons WHERE id = ?", (person_id,))
    return rows[0]["contact_id"] if rows else None


def get_contact_with_person(contact_id: int) -> dict | None:
    """Rekord firmy do generowania PDF: dane osoby bierze z contact_persons (pierwsza osoba firmy wg id).
    Gdy firma nie ma osoby w CRM, zostaja puste pola (w dokumencie kropki do reczniego uzupelnienia).
    Wynik zawiera dane osobowe: NIE zwracac modelowi."""
    c = get_contact(contact_id)
    if c is None:
        return None
    persons = list_persons(contact_id)
    if persons:
        # osoba z imieniem i nazwiskiem ma pierwszenstwo; osoba bez imienia (z maila) daje przynajmniej e-mail i telefon
        p = next((x for x in persons if (x["first_name"] or "").strip() or (x["last_name"] or "").strip()), persons[0])
        c = {**c, "first_name": p["first_name"], "last_name": p["last_name"], "email": p["personal_email"],
             "phone": p["phone"], "person_id": p["id"]}
    return c


def all_person_identifiers() -> list[tuple[int, list[str]]]:
    """Do pseudonimizacji tekstu: (person_id, [imie nazwisko, nazwisko imie, nazwisko, imie (tylko gdy jedyne), e-mail,
    telefon]) dla osob z contact_persons. Osoby firm usunietych (erased) pomijane."""
    persons = _persons_query(
        "SELECT p.id, p.first_name, p.last_name, p.phone, p.personal_email FROM contact_persons p "
        "JOIN contacts c ON c.contact_id = p.contact_id WHERE c.erased = 0 ORDER BY p.id")
    firsts: dict[str, int] = {}
    for p in persons:
        k = (p["first_name"] or "").strip().lower()
        firsts[k] = firsts.get(k, 0) + 1
    out = []
    for p in persons:
        fn, ln = (p["first_name"] or "").strip(), (p["last_name"] or "").strip()
        ids = [f"{fn} {ln}", f"{ln} {fn}", ln, p["personal_email"], p["phone"]]
        if fn and firsts.get(fn.lower()) == 1:      # samo imie tylko wtedy, gdy nie powtarza sie u innej osoby
            ids.append(fn)
        out.append((p["id"], [i.strip() for i in ids if i and i.strip()]))
    return out


def erase_contact(contact_id: int) -> bool:
    """Prawo do usuniecia (RODO art. 17): anonimizacja danych osoby. Operacja administracyjna, NIE narzedzie MCP.
    Usuwa tez osoby kontaktowe firmy z contact_persons."""
    with closing(_rw()) as con2:
        try:
            con2.execute("DELETE FROM contact_persons WHERE contact_id = ?", (contact_id,))
            con2.commit()
        except Exception:   # brak tabeli (starsza baza) albo brak uprawnien: nic do usuniecia tym kanalem
            pass
    with closing(_rw()) as con:
        cur = con.execute(
            "UPDATE contacts SET first_name=NULL, last_name=NULL, email=NULL, phone=NULL, erased=1 WHERE contact_id=?",
            (contact_id,),
        )
        con.commit()
        return cur.rowcount > 0


RECTIFIABLE = {"first_name", "last_name", "email", "phone", "role_title", "company"}


def rectify_contact(contact_id: int, field: str, value: str) -> bool:
    """Sprostowanie danych (RODO art. 16). Dozwolona jest tylko biala lista pol."""
    if field not in RECTIFIABLE:
        raise ValueError(f"Pole {field!r} nie podlega sprostowaniu. Dozwolone: {sorted(RECTIFIABLE)}")
    with closing(_rw()) as con:
        cur = con.execute(f"UPDATE contacts SET {field} = ? WHERE contact_id = ? AND erased = 0", (value, contact_id))
        if cur.rowcount and field == "company":
            con.execute("UPDATE contacts SET company_key = ? WHERE contact_id = ?", (normalize_company(value), contact_id))
        if cur.rowcount and field == "email":   # w bazie zostaje tylko domena sluzbowa do dopasowania firmy
            try:
                domain = clean_domain(value)
            except Exception:
                domain = None
            if domain:
                con.execute("UPDATE contacts SET email_domain = ? WHERE contact_id = ?", (domain, contact_id))
        con.commit()
        return cur.rowcount > 0


# --- Zapytania wstepne (inquiries): zapisane dane z maila/rozmowy, do pozniejszego uzycia ----------

_INQ_COLS = "inquiry_id, contact_id, city, guests_count, catering_tier, tech_package, discount, event_date, created_at, suggested_venue_id, outdoor, sells_alcohol, music"


def save_inquiry(contact_id: int, city: str | None, guests_count: int | None, catering_tier: str | None,
                  tech_package: str | None, discount: float | None, event_date: str | None,
                  suggested_venue_id: str | None = None, outdoor: bool | None = None,
                  sells_alcohol: bool | None = None, music: bool | None = None) -> str:
    """Zapisuje zapytanie pod czytelnym id w formacie CU<contact_id>_<numer kolejny dla tej firmy>,
    np. "CU43_1" dla pierwszego zapytania firmy CU43, "CU43_2" dla drugiego itd."""
    flag = lambda v: None if v is None else int(bool(v))  # noqa: E731
    for attempt in range(5):   # przy rownoleglym zapisie dwoch uzytkownikow kolidujacy numer losujemy ponownie
        with closing(_rw()) as con:
            seqs = [r["inquiry_id"] for r in con.rows("SELECT inquiry_id FROM inquiries WHERE contact_id = ?", (contact_id,))]
            seq = max([int(i.rsplit("_", 1)[1]) for i in seqs] + [0]) + 1
            inquiry_id = f"CU{contact_id}_{seq}"
            try:
                con.execute(
                    f"INSERT INTO inquiries ({_INQ_COLS}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (inquiry_id, contact_id, city, guests_count, catering_tier, tech_package, discount, event_date,
                     datetime.now(timezone.utc).isoformat(timespec="seconds"), suggested_venue_id,
                     flag(outdoor), flag(sells_alcohol), flag(music)),
                )
                con.commit()
                return inquiry_id
            except Exception as e:
                if "unique" not in (type(e).__name__ + str(e)).lower() or attempt == 4:
                    raise
    raise RuntimeError("unreachable")  # pragma: no cover


def update_inquiry(inquiry_id: str, values: dict) -> None:
    """Uzupelnia zapisane zapytanie; nadpisuje tylko podane (niepuste) pola z bialej listy."""
    allowed = ("city", "guests_count", "catering_tier", "tech_package", "discount", "event_date", "suggested_venue_id",
               "outdoor", "sells_alcohol", "music")
    cols = [k for k in allowed if values.get(k) is not None]
    if not cols:
        return
    vals = [int(values[k]) if k in ("outdoor", "sells_alcohol", "music") else values[k] for k in cols]
    with closing(_rw()) as con:
        con.execute(f"UPDATE inquiries SET {', '.join(k + ' = ?' for k in cols)} WHERE inquiry_id = ?", vals + [inquiry_id])
        con.commit()


def list_inquiries(contact_id: int | None = None, inquiry_id: str | None = None, limit: int = 20) -> list[dict]:
    q = "SELECT * FROM inquiries WHERE 1=1"
    params: list = []
    if contact_id is not None:
        q += " AND contact_id = ?"
        params.append(contact_id)
    if inquiry_id is not None:
        q += " AND inquiry_id = ?"
        params.append(inquiry_id)
    q += " ORDER BY created_at DESC, inquiry_id DESC LIMIT ?"
    params.append(limit)
    with closing(_ro()) as con:
        return con.rows(q, params)


# --- Rejestr wygenerowanych dokumentow (oferty, umowy) ---------------------------------------------

def record_offer(offer_id: str, inquiry_id: str | None, contact_id: int, kind: str, version: int, file_name: str,
                 status: str | None, net_price: float | None, guests_count: int | None, event_date: str | None,
                 venue_id: str | None = None) -> None:
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    base = (offer_id, inquiry_id, contact_id, kind, version, file_name, status, net_price, guests_count, event_date)
    with closing(_rw()) as con:
        try:
            con.execute(
                "INSERT INTO offers (offer_id, inquiry_id, contact_id, kind, version, file_name, status, net_price, "
                "guests_count, event_date, venue_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                base + (venue_id, ts),
            )
        except Exception:
            if not con.pg:
                raise
            # wspolna baza Postgres sprzed dodania kolumny venue_id (admin jeszcze nie wykonal scripts/supabase_roles.sql):
            # dokument nadal trafia do rejestru, tylko bez sali (create_booking poprosi wtedy o aktualizacje bazy)
            con.raw.rollback()
            con.execute(
                "INSERT INTO offers (offer_id, inquiry_id, contact_id, kind, version, file_name, status, net_price, "
                "guests_count, event_date, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                base + (ts,),
            )
        con.commit()


def list_offers(contact_id: int | None = None, inquiry_id: str | None = None, kind: str | None = None,
                limit: int = 50) -> list[dict]:
    q, params = "SELECT * FROM offers WHERE 1=1", []
    for col, val in (("contact_id", contact_id), ("inquiry_id", inquiry_id), ("kind", kind)):
        if val is not None:
            q += f" AND {col} = ?"
            params.append(val)
    q += " ORDER BY created_at DESC, id DESC LIMIT ?"
    params.append(limit)
    with closing(_ro()) as con:
        return con.rows(q, params)


# --- Zgody (human-in-the-loop) ----------------------------------------------------------------

def get_approvals(offer_id: str) -> set[str]:
    with closing(_ro()) as con:
        rows = con.rows("SELECT DISTINCT role FROM approvals WHERE offer_id = ?", (offer_id,))
    return {r["role"] for r in rows}


def record_approval(offer_id: str, role: str, approved_by: str) -> None:
    """Wywolywane z narzedzia register_approval (po oswiadczeniu handlowca) i ze skryptu scripts/approve_offer.py."""
    with closing(_rw()) as con:
        con.execute(
            "INSERT INTO approvals (offer_id, role, approved_by, ts) VALUES (?,?,?,?)",
            (offer_id, role, approved_by, datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )
        con.commit()


# --- Log audytowy (bez danych osobowych) --------------------------------------------------------

def audit(tool: str, args: dict, status: str, detail: str = "") -> None:
    try:
        if not use_postgres() and not DB_PATH.exists():
            init_db()
        with closing(_rw()) as con:
            con.execute(
                "INSERT INTO audit_log (ts, tool, args_json, status, detail) VALUES (?,?,?,?,?)",
                (
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    tool,
                    json.dumps(args, ensure_ascii=False, default=str)[:2000],
                    status,
                    detail[:500],
                ),
            )
            con.commit()
    except Exception:  # awaria logu nie moze przewrocic narzedzia; sygnal idzie na stderr (nie na stdio MCP)
        print(f"[WARN] audit log write failed for tool={tool}", file=sys.stderr)


def read_audit_log(limit: int = 50) -> list[dict]:
    with closing(_ro()) as con:
        return con.rows("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))


# --- Pliki konfiguracyjne -------------------------------------------------------------------------

def load_pricing() -> dict:
    return json.loads((DATA_DIR / "pricing.json").read_text(encoding="utf-8"))


def load_policy_rules() -> dict:
    return json.loads((DATA_DIR / "policy_rules.json").read_text(encoding="utf-8"))
