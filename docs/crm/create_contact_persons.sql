-- Tabela danych osobowych kontaktów
-- Dostępna WYŁĄCZNIE przez CRM (GitHub Pages).
-- Serwer MCP nie ma narzędzi ani zapytań dotykających tej tabeli.

CREATE TABLE IF NOT EXISTS contact_persons (
  id              SERIAL PRIMARY KEY,
  contact_id      INTEGER NOT NULL REFERENCES contacts(contact_id) ON DELETE CASCADE,
  first_name      TEXT NOT NULL,
  last_name       TEXT NOT NULL,
  phone           TEXT,
  personal_email  TEXT,
  notes           TEXT,
  created_at      TIMESTAMPTZ DEFAULT NOW()
);

-- Indeks po firmie
CREATE INDEX IF NOT EXISTS idx_contact_persons_contact_id ON contact_persons(contact_id);

-- RLS: włącz i zezwól na dostęp przez klucz publishable
ALTER TABLE contact_persons ENABLE ROW LEVEL SECURITY;

CREATE POLICY "crm_full_access" ON contact_persons
  FOR ALL
  USING (true)
  WITH CHECK (true);

-- WAŻNE: tej tabeli NIE dodawać do żadnego narzędzia MCP!
-- Model AI widzi wyłącznie contacts.contact_id (token Cn) i contacts.company.
