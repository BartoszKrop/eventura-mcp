"""Tworzy i wypelnia baze SQLite danymi demonstracyjnymi (fikcyjne sale i kontakty B2B).

Uzycie:  uv run python scripts/seed_db.py            (SQLite, plik data/eventura.db)
         uv run python scripts/seed_db.py --yes      (Postgres/Supabase, gdy ustawiono DATABASE_URL)
Uwaga: skrypt kasuje i tworzy baze od nowa (dane wygenerowane, brak prawdziwych osob). W Postgresie wymaga --yes,
bo kasuje tabele we WSPOLNEJ bazie wszystkich uzytkownikow.
"""
from __future__ import annotations

import json
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eventura import db  # noqa: E402
from eventura.companies import clean_domain, normalize_company  # noqa: E402
from eventura.security import normalize_key  # noqa: E402

# (venue_id, nazwa, miasto, dzielnica, min, max, czynsz_najmu_netto, oplata_za_goscia_netto, cechy)
VENUES = [
    ("V-WAW-01", "Hala Praga Loft", "Warszawa", "Praga-Północ", 40, 180, 12000, 60, ["loft", "parking", "scena"]),
    ("V-WAW-02", "Sala Złote Tarasy Conference", "Warszawa", "Śródmieście", 20, 120, 9000, 45, ["centrum", "klimatyzacja"]),
    ("V-WAW-03", "Stadion Expo Arena", "Warszawa", "Bemowo", 150, 1200, 38000, 35, ["parking", "scena", "rampa-dostaw"]),
    ("V-WAW-04", "Pałac Wilanowska Oranżeria", "Warszawa", "Wilanów", 50, 300, 22000, 85, ["zabytek", "ogród", "parking"]),
    ("V-KRK-01", "Fabryka Kazimierz", "Kraków", "Kazimierz", 30, 200, 10500, 55, ["loft", "ogród"]),
    ("V-KRK-02", "Centrum Kongresowe Podgórze", "Kraków", "Podgórze", 100, 800, 30000, 40, ["scena", "tłumaczenia", "parking"]),
    ("V-WRO-01", "Browar Wrocław Hall", "Wrocław", "Nadodrze", 50, 350, 14000, 50, ["loft", "scena"]),
    ("V-WRO-02", "Sala Odra Business", "Wrocław", "Śródmieście", 20, 100, 7500, 40, ["klimatyzacja", "centrum"]),
    ("V-GDA-01", "Stocznia Event Dock", "Gdańsk", "Śródmieście", 80, 600, 26000, 48, ["nabrzeże", "scena", "parking"]),
    ("V-GDA-02", "Villa Oliwa Garden", "Gdańsk", "Oliwa", 30, 150, 11000, 70, ["ogród", "zabytek"]),
    ("V-POZ-01", "Stary Browar Sala Główna", "Poznań", "Centrum", 60, 400, 18000, 52, ["loft", "scena", "parking"]),
    ("V-POZ-02", "Sala Warta Meeting", "Poznań", "Nowe Miasto", 15, 80, 5500, 38, ["klimatyzacja"]),
]

# (venue_id, data, status) - rezerwacje demonstracyjne (daty w 2027, zob. README)
BOOKINGS = [
    ("V-WAW-01", "2027-04-10", "confirmed"), ("V-WAW-02", "2027-04-10", "confirmed"), ("V-WAW-02", "2027-04-11", "hold"),
    ("V-WAW-03", "2027-05-20", "confirmed"), ("V-WAW-04", "2027-05-20", "hold"),
    ("V-KRK-01", "2027-03-15", "confirmed"), ("V-KRK-01", "2027-03-16", "confirmed"), ("V-KRK-02", "2027-03-15", "confirmed"),
    ("V-WRO-01", "2027-04-10", "hold"), ("V-GDA-01", "2027-06-05", "confirmed"), ("V-GDA-02", "2027-06-05", "confirmed"),
    ("V-POZ-01", "2027-03-15", "confirmed"),
]

# (contact_id, firma, stanowisko, imie, nazwisko, email, telefon) - dane WYGENEROWANE, fikcyjne
CONTACTS = [
    (1, "Acme Software Sp. z o.o.", "Office Manager", "Jan", "Kowalski", "jan.kowalski@acme-software.example", "+48 600 100 200"),
    (2, "Nordic Logistics S.A.", "Marketing Director", "Anna", "Nowak", "anna.nowak@nordic-log.example", "+48 601 200 300"),
    (3, "BioFarma Polska Sp. z o.o.", "HR Business Partner", "Piotr", "Wiśniewski", "piotr.wisniewski@biofarma.example", "+48 602 300 400"),
    (4, "Finverse Bank Digital", "Events Lead", "Katarzyna", "Wójcik", "katarzyna.wojcik@finverse.example", "+48 603 400 500"),
    (5, "TechNova Group", "Executive Assistant", "Tomasz", "Kamiński", "tomasz.kaminski@technova.example", "+48 604 500 600"),
    (42, "GreenEnergy Partners Sp. z o.o.", "Head of Communications", "Marta", "Lewandowska", "marta.lewandowska@greenenergy.example", "+48 605 600 700"),
]


def main(confirm: bool = False) -> None:
    if db.use_postgres() and not confirm:
        raise SystemExit("Baza Postgres jest wspolna: seed kasuje wszystkie tabele. Uruchom z --yes, jesli to na pewno ma byc zrobione.")
    db.reset_db()
    with closing(db._rw()) as con:
        for vid, name, city, district, cmin, cmax, rental, per_guest, features in VENUES:
            con.execute(
                "INSERT INTO venues VALUES (?,?,?,?,?,?,?,?,?,?)",
                (vid, name, city, normalize_key(city), district, cmin, cmax, rental, per_guest, json.dumps(features, ensure_ascii=False)),
            )
        for cid, company, role, fn, ln, email, phone in CONTACTS:
            con.execute(
                "INSERT INTO contacts (contact_id, company, company_key, email_domain, role_title, first_name, last_name, email, phone) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (cid, company, normalize_company(company), clean_domain(email), role, fn, ln, email, phone),
            )
        for vid, day, status in BOOKINGS:
            con.execute("INSERT INTO bookings (venue_id, event_date, status) VALUES (?,?,?)", (vid, day, status))
        if con.pg:  # jawnie wstawione contact_id: sekwencja musi isc dalej od najwiekszego
            con.execute("SELECT setval(pg_get_serial_sequence('contacts', 'contact_id'), (SELECT MAX(contact_id) FROM contacts))")
        con.commit()
    print(f"OK: baza {db.backend_name()} ({len(VENUES)} sal, {len(CONTACTS)} kontaktow, {len(BOOKINGS)} rezerwacji)")


if __name__ == "__main__":
    main(confirm="--yes" in sys.argv[1:])
