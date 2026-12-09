-- Polityki RLS dla CRM (GitHub Pages z kluczem publishable/anon)
-- Jeśli polityki już istnieją, najpierw je usuń (DROP), potem dodaj na nowo.

-- CONTACTS
ALTER TABLE contacts ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "crm_contacts_access" ON contacts;
CREATE POLICY "crm_contacts_access" ON contacts
  FOR ALL USING (true) WITH CHECK (true);

-- INQUIRIES
ALTER TABLE inquiries ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "crm_inquiries_access" ON inquiries;
CREATE POLICY "crm_inquiries_access" ON inquiries
  FOR ALL USING (true) WITH CHECK (true);

-- OFFERS
ALTER TABLE offers ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "crm_offers_access" ON offers;
CREATE POLICY "crm_offers_access" ON offers
  FOR ALL USING (true) WITH CHECK (true);

-- CONTACT_PERSONS
ALTER TABLE contact_persons ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "crm_persons_access" ON contact_persons;
CREATE POLICY "crm_persons_access" ON contact_persons
  FOR ALL USING (true) WITH CHECK (true);

-- VENUES
ALTER TABLE venues ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "crm_venues_access" ON venues;
CREATE POLICY "crm_venues_access" ON venues
  FOR ALL USING (true) WITH CHECK (true);

-- BOOKINGS
ALTER TABLE bookings ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "crm_bookings_access" ON bookings;
CREATE POLICY "crm_bookings_access" ON bookings
  FOR ALL USING (true) WITH CHECK (true);
