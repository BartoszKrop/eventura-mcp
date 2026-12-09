-- Rola dla uzytkownikow z ograniczonymi uprawnieniami (uruchom RAZ jako administrator, po scripts/seed_db.py --yes).
-- Haslo ustaw recznie i przekaz poza repozytorium (np. menedzer hasel); NIE wpisuj go do tego pliku.
--   ALTER ROLE eventura_app PASSWORD '<nowe-haslo>';
-- Klucz service_role Supabase nie jest potrzebny serwerowi MCP i nie moze trafic do repozytorium.

DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'eventura_app') THEN
    CREATE ROLE eventura_app LOGIN;
  END IF;
END $$;

GRANT USAGE ON SCHEMA public TO eventura_app;

-- odczyt: katalogi, ceny (w plikach), kontakty (dane osobowe potrzebne lokalnie przy PDF), zgody, kalendarz
GRANT SELECT ON venues, bookings, contacts, approvals, inquiries, offers, audit_log TO eventura_app;

-- zapis: zapytania, nowe kontakty (bez danych osobowych), rejestr ofert, log audytowy
GRANT INSERT, UPDATE ON inquiries TO eventura_app;
GRANT INSERT ON contacts, offers, audit_log, approvals TO eventura_app;
GRANT USAGE, SELECT ON SEQUENCE contacts_contact_id_seq, offers_id_seq, audit_log_id_seq, approvals_id_seq TO eventura_app;

-- zgody (approvals): agent rejestruje je narzedziem register_approval po oswiadczeniu handlowca (tylko INSERT, bez UPDATE/DELETE; wpis trafia tez do logu audytowego)
-- BRAK zapisu do: venues, bookings (kalendarzem zarzadza administrator)
-- BRAK UPDATE/DELETE na contacts: sprostowanie i usuniecie danych (RODO) wykonuje administrator skryptem gdpr_requests.py
