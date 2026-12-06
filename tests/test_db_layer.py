"""Warstwa bazy: tlumaczenie znacznikow dla Postgresa, przelacznik backendu, ochrona przed uzyciem produkcyjnej bazy w testach."""
import pytest

from eventura import db


class FakeRaw:
    def __init__(self):
        self.calls = []

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        return self


def test_postgres_conn_translates_placeholders():
    raw = FakeRaw()
    db._Conn(raw, True).execute("SELECT * FROM t WHERE a = ? AND b = ?", [1, "x"])
    assert raw.calls == [("SELECT * FROM t WHERE a = %s AND b = %s", (1, "x"))]


def test_sqlite_conn_keeps_placeholders():
    raw = FakeRaw()
    db._Conn(raw, False).execute("SELECT ? ", [1])
    assert raw.calls[0][0] == "SELECT ? "


def test_tests_run_on_sqlite():
    assert db.backend_name() == "sqlite"


def test_backend_switch_follows_database_url(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost:5432/x")
    assert db.use_postgres() and db.backend_name() == "postgres"
    monkeypatch.setenv("DATABASE_URL", "")
    assert not db.use_postgres()


def test_unreachable_postgres_gives_clear_error(monkeypatch):
    pytest.importorskip("psycopg")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:1/x?connect_timeout=1")
    with pytest.raises(db.DatabaseUnavailable) as e:
        db.list_venues()
    assert "p@" not in str(e.value) and ":p" not in str(e.value)    # haslo nigdy w komunikacie


def test_schema_postgres_uses_serial_and_double_precision():
    assert "BIGSERIAL" in db.SCHEMA_PG and "SERIAL PRIMARY KEY" in db.SCHEMA_PG and "DOUBLE PRECISION" in db.SCHEMA_PG
    assert "AUTOINCREMENT" not in db.SCHEMA_PG and "AUTOINCREMENT" in db.SCHEMA
    assert "{" not in db.SCHEMA and "{" not in db.SCHEMA_PG
