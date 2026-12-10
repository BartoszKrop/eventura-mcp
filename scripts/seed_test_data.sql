-- =====================================================================
-- Eventura — dane testowe (5 firm, 10 osób kontaktowych, 13 zapytań)
-- Uruchom w Supabase SQL Editor. Skrypt można uruchomić wielokrotnie
-- (nie tworzy duplikatów firm, osób ani zapytań).
--
-- Schemat zgodny z eventura/db.py i docs/crm/create_contact_persons.sql:
--   contacts(contact_id, company, company_key, email_domain, ...)
--   contact_persons(id, contact_id, first_name, last_name, phone, personal_email, notes)
--   inquiries(inquiry_id, contact_id, city, guests_count, catering_tier,
--             tech_package, discount, event_date, created_at, suggested_venue_id)
-- Dopuszczalne wartości: catering_tier = basic|standard|premium,
--                        tech_package  = none|basic|full|hybrid
-- =====================================================================

-- ---- 1. FIRMY ------------------------------------------------------
INSERT INTO contacts (company, company_key, email_domain)
SELECT v.company, v.company_key, v.email_domain
FROM (VALUES
  ('TechVision Sp. z o.o.',         'techvision',          'techvision.pl'),
  ('Nexus Events Polska S.A.',      'nexus events polska', 'nexus-events.pl'),
  ('BlueStar Group Sp. k.',         'bluestar group',      'bluestar.com.pl'),
  ('Prestige Catering Sp. z o.o.',  'prestige catering',   'prestige-catering.pl'),
  ('Delta Consulting S.A.',         'delta consulting',    'deltaconsulting.pl')
) AS v(company, company_key, email_domain)
WHERE NOT EXISTS (SELECT 1 FROM contacts c WHERE c.company_key = v.company_key);

-- ---- 2. OSOBY KONTAKTOWE (2 na firmę) -----------------------------
INSERT INTO contact_persons (contact_id, first_name, last_name, phone, personal_email, notes)
SELECT c.contact_id, p.first_name, p.last_name, p.phone, p.personal_email, p.notes
FROM (VALUES
  ('techvision',          'Marta',     'Kowalczyk',  '+48 601 234 567', 'm.kowalczyk@techvision.pl',        'Head of Marketing — odpowiada za eventy korporacyjne'),
  ('techvision',          'Piotr',     'Wiśniewski', '+48 605 345 678', 'p.wisniewski@techvision.pl',       'Asystent zarządu — umowy i faktury'),
  ('nexus events polska', 'Katarzyna', 'Nowak',      '+48 609 456 789', 'k.nowak@nexus-events.pl',          'Event Manager — wydarzenia 150+ osób'),
  ('nexus events polska', 'Tomasz',    'Jabłoński',  '+48 603 567 890', 't.jablonski@nexus-events.pl',      'Dyrektor operacyjny'),
  ('bluestar group',      'Anna',      'Zielińska',  '+48 697 678 901', 'a.zielinska@bluestar.com.pl',      'Office Manager — preferuje kontakt e-mail'),
  ('bluestar group',      'Marcin',    'Lewandowski','+48 691 789 012', 'm.lewandowski@bluestar.com.pl',    'CEO — decyzje budżetowe'),
  ('prestige catering',   'Zofia',     'Dąbrowska',  '+48 512 890 123', 'z.dabrowska@prestige-catering.pl', 'Kierownik projektów'),
  ('prestige catering',   'Rafał',     'Szymański',  '+48 516 901 234', 'r.szymanski@prestige-catering.pl', 'Dyrektor handlowy — negocjacje cenowe'),
  ('delta consulting',    'Iwona',     'Wróbel',     '+48 787 012 345', 'i.wrobel@deltaconsulting.pl',      'HR Business Partner — szkolenia i team-buildingi'),
  ('delta consulting',    'Krzysztof', 'Kowalski',   '+48 783 123 456', 'k.kowalski@deltaconsulting.pl',    'CFO — wymaga pro-formy przed umową')
) AS p(company_key, first_name, last_name, phone, personal_email, notes)
JOIN contacts c ON c.company_key = p.company_key
WHERE NOT EXISTS (
  SELECT 1 FROM contact_persons cp
  WHERE cp.contact_id = c.contact_id
    AND cp.first_name = p.first_name AND cp.last_name = p.last_name
);

-- ---- 3. ZAPYTANIA (inquiry_id = C<contact_id>_<nr>, jak w serwerze) --
INSERT INTO inquiries
  (inquiry_id, contact_id, city, guests_count, catering_tier, tech_package,
   discount, event_date, created_at, suggested_venue_id)
SELECT
  'CU' || c.contact_id || '_' || q.nr,
  c.contact_id,
  q.city, q.guests_count, q.catering_tier, q.tech_package, q.discount, q.event_date,
  to_char((NOW() - (q.days_ago || ' days')::interval) AT TIME ZONE 'UTC',
          'YYYY-MM-DD"T"HH24:MI:SS') || '+00:00',
  q.venue
FROM (VALUES
  -- company_key,           nr, miasto,       goście, catering,   tech,     rabat, data,         dni temu, sala
  ('techvision',            1, 'Warszawa',    80,  'standard', 'basic',  0,    '2027-02-14', 12, 'V-WAW-02'),
  ('techvision',            2, 'Warszawa',    150, 'basic',    'full',   5,    '2027-04-22',  5, 'V-WAW-01'),
  ('techvision',            3, 'Warszawa',    220, 'premium',  'hybrid', 12,   '2027-06-10',  1, 'V-WAW-04'),
  ('nexus events polska',   1, 'Kraków',      60,  'premium',  'none',   0,    '2027-01-28', 20, 'V-KRK-01'),
  ('nexus events polska',   2, 'Kraków',      120, 'standard', 'full',   8,    '2027-03-15',  8, 'V-KRK-01'),
  ('nexus events polska',   3, 'Kraków',      300, 'premium',  'hybrid', 0,    '2027-05-28',  2, 'V-KRK-02'),
  ('bluestar group',        1, 'Gdańsk',      40,  'premium',  'none',   0,    '2027-02-26', 15, 'V-GDA-02'),
  ('bluestar group',        2, 'Gdańsk',      95,  'standard', 'basic',  10,   '2027-04-16',  3, NULL),
  ('prestige catering',     1, 'Wrocław',     55,  'basic',    'none',   0,    '2027-01-21', 30, 'V-WRO-01'),
  ('prestige catering',     2, 'Wrocław',     70,  'standard', 'basic',  5,    '2027-03-09', 10, 'V-WRO-02'),
  ('prestige catering',     3, 'Wrocław',     180, 'standard', 'full',   0,    '2027-07-13',  1, NULL),
  ('delta consulting',      1, 'Poznań',      25,  'basic',    'basic',  0,    '2027-02-10', 25, 'V-POZ-02'),
  ('delta consulting',      2, 'Poznań',      110, 'standard', 'hybrid', 15,   '2027-05-27',  4, 'V-POZ-01')
) AS q(company_key, nr, city, guests_count, catering_tier, tech_package, discount, event_date, days_ago, venue)
JOIN contacts c ON c.company_key = q.company_key
ON CONFLICT (inquiry_id) DO NOTHING;

-- ---- Podsumowanie: oczekiwane 5 / 10 / 13 -------------------------
SELECT 'firmy' AS tabela, count(*) AS ile FROM contacts
  WHERE company_key IN ('techvision','nexus events polska','bluestar group','prestige catering','delta consulting')
UNION ALL
SELECT 'osoby kontaktowe', count(*) FROM contact_persons cp JOIN contacts c USING (contact_id)
  WHERE c.company_key IN ('techvision','nexus events polska','bluestar group','prestige catering','delta consulting')
UNION ALL
SELECT 'zapytania', count(*) FROM inquiries i JOIN contacts c USING (contact_id)
  WHERE c.company_key IN ('techvision','nexus events polska','bluestar group','prestige catering','delta consulting');
