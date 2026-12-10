-- Tabela danych osobowych kontaktów
-- Zapis tylko przez CRM (GitHub Pages). Serwer MCP czyta ją wyłącznie lokalnie (rola eventura_app: SELECT):
-- do pseudonimizacji maila (imię i nazwisko -> token COn) i do wstawiania danych osoby do PDF. Modelowi nie zwraca jej żadne narzędzie.
-- Serwer dopisuje tu też osobę BEZ imienia i nazwiska (tylko e-mail i telefon z maila), gdy firma jest już znana; imię i nazwisko uzupełniasz w CRM.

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

-- WAŻNE: nie dodawać do żadnego narzędzia MCP zwracania tej tabeli!
-- Model AI widzi wyłącznie contacts.contact_id (token firmy CUn), contacts.company i tokeny osób COn (id z tej tabeli) w pseudonimizowanym tekście.
