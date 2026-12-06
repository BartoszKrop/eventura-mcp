-- =============================================================
-- Eventura — dane testowe
-- Uruchom w Supabase SQL Editor (lub psql)
-- Wstawia: 5 firm, 10 osób kontaktowych (2 na firmę), ~15 inquiry
-- =============================================================

-- ---- 1. FIRMY (contacts) ----------------------------------------
-- Używamy INSERT ... ON CONFLICT DO NOTHING żeby nie tworzyć duplikatów

INSERT INTO contacts (company, company_key, domain)
VALUES
  ('TechVision Sp. z o.o.',    'techvision',         'techvision.pl'),
  ('Nexus Events Polska S.A.', 'nexus events polska', 'nexus-events.pl'),
  ('BlueStar Group Sp. k.',    'bluestar group',     'bluestar.com.pl'),
  ('Prestige Catering Sp. z o.o.', 'prestige catering', 'prestige-catering.pl'),
  ('Delta Consulting S.A.',    'delta consulting',   'deltaconsulting.pl')
ON CONFLICT (company_key) DO NOTHING;

-- ---- 2. OSOBY KONTAKTOWE (contact_persons) ----------------------
-- 2 osoby na każdą firmę; szukamy contact_id po company_key

INSERT INTO contact_persons (contact_id, first_name, last_name, email, phone, role, notes)
SELECT c.contact_id, p.first_name, p.last_name, p.email, p.phone, p.role, p.notes
FROM contacts c
JOIN (VALUES
  -- TechVision
  ('techvision',         'Marta',    'Kowalczyk',  'm.kowalczyk@techvision.pl',       '+48 601 234 567', 'Head of Marketing',      'Odpowiada za eventy korporacyjne'),
  ('techvision',         'Piotr',    'Wiśniewski', 'p.wisniewski@techvision.pl',       '+48 605 345 678', 'Asystent zarządu',       'Kontakt ws. umów i faktur'),
  -- Nexus Events
  ('nexus events polska','Katarzyna','Nowak',       'k.nowak@nexus-events.pl',         '+48 609 456 789', 'Event Manager',          'Specjalizuje się w eventach 150+ osób'),
  ('nexus events polska','Tomasz',   'Jabłoński',   't.jablonski@nexus-events.pl',     '+48 603 567 890', 'Dyrektor operacyjny',    NULL),
  -- BlueStar
  ('bluestar group',     'Anna',     'Zielińska',   'a.zielinska@bluestar.com.pl',     '+48 697 678 901', 'Office Manager',         'Preferuje kontakt przez e-mail'),
  ('bluestar group',     'Marcin',   'Lewandowski', 'm.lewandowski@bluestar.com.pl',   '+48 691 789 012', 'CEO',                    'Decyzje budżetowe — tylko z nim'),
  -- Prestige Catering
  ('prestige catering',  'Zofia',    'Dąbrowska',   'z.dabrowska@prestige-catering.pl','+48 512 890 123', 'Kierownik projektów',    'Eventowa strona techniczna'),
  ('prestige catering',  'Rafał',    'Szymański',   'r.szymanski@prestige-catering.pl','+48 516 901 234', 'Dyrektor handlowy',      'Negocjacje cenowe i rabaty'),
  -- Delta Consulting
  ('delta consulting',   'Iwona',    'Wróbel',      'i.wrobel@deltaconsulting.pl',     '+48 787 012 345', 'HR Business Partner',    'Odpowiada za szkolenia i team-buildingi'),
  ('delta consulting',   'Krzysztof','Kowalski',    'k.kowalski@deltaconsulting.pl',   '+48 783 123 456', 'CFO',                    'Wymaga pro-formy przed podpisaniem umowy')
) AS p(company_key, first_name, last_name, email, phone, role, notes)
  ON c.company_key = p.company_key;

-- ---- 3. ZAPYTANIA (inquiries) ------------------------------------
-- inquiry_id format: C{contact_id}_{seq}  — generujemy per firma
-- Używamy CTE żeby znać contact_id bez hardkodowania

WITH cids AS (
  SELECT contact_id, company_key FROM contacts
  WHERE company_key IN ('techvision','nexus events polska','bluestar group','prestige catering','delta consulting')
),
tech    AS (SELECT contact_id FROM cids WHERE company_key = 'techvision'),
nexus   AS (SELECT contact_id FROM cids WHERE company_key = 'nexus events polska'),
blue    AS (SELECT contact_id FROM cids WHERE company_key = 'bluestar group'),
prest   AS (SELECT contact_id FROM cids WHERE company_key = 'prestige catering'),
delta   AS (SELECT contact_id FROM cids WHERE company_key = 'delta consulting')

INSERT INTO inquiries (
  inquiry_id, contact_id,
  event_date, guests, venue_id,
  tech_package, catering,
  notes, status, created_at
)
SELECT * FROM (

  -- TechVision — 3 zapytania
  SELECT
    'C' || (SELECT contact_id FROM tech) || '_1',
    (SELECT contact_id FROM tech),
    '2027-02-14'::date, 80, 'WAW_CONF_01',
    true, true,
    'Konferencja Q1 2027. Wymagany ekran LED min. 4m. Lunch w formie bufetu.',
    'nowe', NOW() - interval '12 days'
  UNION ALL SELECT
    'C' || (SELECT contact_id FROM tech) || '_2',
    (SELECT contact_id FROM tech),
    '2027-04-22'::date, 150, 'KRK_HALL_02',
    true, false,
    'Team building wiosenny + warsztaty tech. Catering we własnym zakresie.',
    'w trakcie', NOW() - interval '5 days'
  UNION ALL SELECT
    'C' || (SELECT contact_id FROM tech) || '_3',
    (SELECT contact_id FROM tech),
    '2027-06-10'::date, 220, NULL,
    true, true,
    'Duże wydarzenie — potrzebna sala na 200+. Elastyczny termin.',
    'nowe', NOW() - interval '1 day'

  UNION ALL

  -- Nexus Events — 3 zapytania
  SELECT
    'C' || (SELECT contact_id FROM nexus) || '_1',
    (SELECT contact_id FROM nexus),
    '2027-01-28'::date, 60, 'WAW_LOFT_03',
    false, true,
    'Kolacja biznesowa dla partnerów. Wymagana kuchnia na miejscu.',
    'potwierdzone', NOW() - interval '20 days'
  UNION ALL SELECT
    'C' || (SELECT contact_id FROM nexus) || '_2',
    (SELECT contact_id FROM nexus),
    '2027-03-15'::date, 120, 'WAW_CONF_01',
    true, true,
    'Szkolenie certyfikacyjne + egzamin. Potrzeba osobnych sal breakout.',
    'w trakcie', NOW() - interval '8 days'
  UNION ALL SELECT
    'C' || (SELECT contact_id FROM nexus) || '_3',
    (SELECT contact_id FROM nexus),
    '2027-05-20'::date, 300, NULL,
    true, true,
    'Gala roczna firmy. Wymagane: ochrona, OC, media.',
    'nowe', NOW() - interval '2 days'

  UNION ALL

  -- BlueStar — 2 zapytania
  SELECT
    'C' || (SELECT contact_id FROM blue) || '_1',
    (SELECT contact_id FROM blue),
    '2027-02-28'::date, 40, 'GDA_APART_01',
    false, true,
    'Zarząd + kluczowi klienci. Elegancka kolacja. Budżet do uzgodnienia.',
    'w trakcie', NOW() - interval '15 days'
  UNION ALL SELECT
    'C' || (SELECT contact_id FROM blue) || '_2',
    (SELECT contact_id FROM blue),
    '2027-04-05'::date, 95, 'KRK_HALL_02',
    true, true,
    'Konferencja półroczna. Pełny tech + catering. Wymagany projektor 4K.',
    'nowe', NOW() - interval '3 days'

  UNION ALL

  -- Prestige Catering — 3 zapytania
  SELECT
    'C' || (SELECT contact_id FROM prest) || '_1',
    (SELECT contact_id FROM prest),
    '2027-01-20'::date, 55, 'WAW_LOFT_03',
    false, false,
    'Prezentacja nowego menu dla 50 klientów B2B. Własny catering.',
    'potwierdzone', NOW() - interval '30 days'
  UNION ALL SELECT
    'C' || (SELECT contact_id FROM prest) || '_2',
    (SELECT contact_id FROM prest),
    '2027-03-08'::date, 70, 'WAW_CONF_01',
    true, false,
    'Warsztaty kulinarne połączone z team-buildingiem.',
    'w trakcie', NOW() - interval '10 days'
  UNION ALL SELECT
    'C' || (SELECT contact_id FROM prest) || '_3',
    (SELECT contact_id FROM prest),
    '2027-07-12'::date, 180, NULL,
    true, false,
    'Duże event plenerowy — potrzebna sala zapasowa na wypadek deszczu.',
    'nowe', NOW() - interval '1 day'

  UNION ALL

  -- Delta Consulting — 2 zapytania
  SELECT
    'C' || (SELECT contact_id FROM delta) || '_1',
    (SELECT contact_id FROM delta),
    '2027-02-10'::date, 25, 'WAW_CONF_01',
    true, true,
    'Szkolenie z zarządzania zmianą. Mała sala, pełne wyposażenie.',
    'potwierdzone', NOW() - interval '25 days'
  UNION ALL SELECT
    'C' || (SELECT contact_id FROM delta) || '_2',
    (SELECT contact_id FROM delta),
    '2027-05-30'::date, 110, 'KRK_HALL_02',
    true, true,
    'Forum HR — panel dyskusyjny + networking. Wymagane live streaming.',
    'nowe', NOW() - interval '4 days'

) AS rows
ON CONFLICT (inquiry_id) DO NOTHING;

-- ---- podsumowanie ------------------------------------------------
SELECT 'contacts' AS tabela, count(*) FROM contacts WHERE company_key IN ('techvision','nexus events polska','bluestar group','prestige catering','delta consulting')
UNION ALL
SELECT 'contact_persons', count(*) FROM contact_persons cp JOIN contacts c USING (contact_id) WHERE c.company_key IN ('techvision','nexus events polska','bluestar group','prestige catering','delta consulting')
UNION ALL
SELECT 'inquiries', count(*) FROM inquiries i JOIN contacts c USING (contact_id) WHERE c.company_key IN ('techvision','nexus events polska','bluestar group','prestige catering','delta consulting');
