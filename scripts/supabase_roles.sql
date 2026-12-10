-- Rola dla uzytkownikow z ograniczonymi uprawnieniami (uruchom RAZ jako administrator, po scripts/seed_db.py --yes).
-- Haslo ustaw recznie i przekaz poza repozytorium (np. menedzer hasel); NIE wpisuj go do tego pliku.
--   ALTER ROLE eventura_app PASSWORD '<nowe-haslo>';
-- Klucz service_role Supabase nie jest potrzebny serwerowi MCP i nie moze trafic do repozytorium.

DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'eventura_app') THEN
    CREATE ROLE eventura_app LOGIN;
  END IF;
END $$;

-- sala z umowy (potrzebna do create_booking); dla bazy zalozonej przed ta zmiana. Seed od zera tworzy kolumne sam.
ALTER TABLE offers ADD COLUMN IF NOT EXISTS venue_id TEXT;
-- czyja to rezerwacja (wstepna blokada z umowy, potem potwierdzenie po podpisie)
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS inquiry_id TEXT;

GRANT USAGE ON SCHEMA public TO eventura_app;

-- odczyt: katalogi, ceny (w plikach), kontakty (dane osobowe potrzebne lokalnie przy PDF), zgody, kalendarz
GRANT SELECT ON venues, bookings, contacts, approvals, inquiries, offers, audit_log TO eventura_app;

-- osoby kontaktowe (CRM): odczyt do pseudonimizacji maila i PDF (model ich nie dostaje) oraz INSERT osoby bez imienia i nazwiska zakladanej automatycznie z maila (e-mail i telefon); policy RLS z fix_rls_policies.sql dotyczy wszystkich rol
DO $$ BEGIN
  IF to_regclass('public.contact_persons') IS NOT NULL THEN
    EXECUTE 'GRANT SELECT, INSERT ON public.contact_persons TO eventura_app';
    EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE %s TO eventura_app', pg_get_serial_sequence('public.contact_persons', 'id'));
  END IF;
END $$;

-- zapis: zapytania, nowe kontakty (bez danych osobowych), rejestr ofert, log audytowy
GRANT INSERT, UPDATE ON inquiries TO eventura_app;
GRANT INSERT ON contacts, offers, audit_log, approvals TO eventura_app;
-- rezerwacje sal: INSERT i UPDATE (wstepna blokada przy umowie, potwierdzenie przez create_booking); kod zmienia tylko wlasne wpisy zapytania, bez DELETE
GRANT INSERT, UPDATE ON bookings TO eventura_app;
GRANT USAGE, SELECT ON SEQUENCE contacts_contact_id_seq, offers_id_seq, audit_log_id_seq, approvals_id_seq, bookings_id_seq TO eventura_app;

-- zgody (approvals): agent rejestruje je narzedziem register_approval po oswiadczeniu handlowca (tylko INSERT, bez UPDATE/DELETE; wpis trafia tez do logu audytowego)
-- BRAK zapisu do: venues; usuwanie rezerwacji i reczne zmiany tylko administrator (scripts/book_venue.py)
-- BRAK UPDATE/DELETE na contacts: sprostowanie i usuniecie danych (RODO) wykonuje administrator skryptem gdpr_requests.py
