-- Grant dostępu dla roli anon (klucz publishable) do tabel CRM

GRANT SELECT, INSERT, UPDATE, DELETE ON public.contacts TO anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.inquiries TO anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.offers TO anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.contact_persons TO anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.venues TO anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.bookings TO anon;

-- Sekwencje (potrzebne do INSERT z SERIAL)
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO anon;
