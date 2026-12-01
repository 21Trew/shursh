-- Optional, server-only singleton. No seeded row and no existing data changed.
CREATE TABLE public.site_support_settings (
 singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
 enabled boolean NOT NULL DEFAULT false,
 provider text NOT NULL DEFAULT '' CHECK (char_length(provider)<=60),
 url text NOT NULL DEFAULT '' CHECK (char_length(url)<=200),
 revision bigint NOT NULL DEFAULT 0 CHECK (revision BETWEEN 0 AND 9007199254740991),
 CHECK (NOT enabled OR (provider<>'' AND url<>''))
);
ALTER TABLE public.site_support_settings ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.site_support_settings FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.site_support_settings TO shursh_backend;
CREATE POLICY shursh_backend_only ON public.site_support_settings FOR ALL TO shursh_backend USING (true) WITH CHECK (true);
