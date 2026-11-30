-- Server-only theme permissions and per-account choice. Additive, no existing rows changed.
CREATE TABLE public.user_theme_preferences (
 user_id uuid PRIMARY KEY REFERENCES public.profiles(id) ON DELETE CASCADE,
 available_themes text[] NOT NULL DEFAULT ARRAY[]::text[],
 selected_theme text NOT NULL DEFAULT 'base',
 revision bigint NOT NULL DEFAULT 0 CHECK (revision BETWEEN 0 AND 9007199254740991),
 CHECK (available_themes IN (ARRAY[]::text[], ARRAY['winter']::text[])),
 CHECK (selected_theme = 'base' OR selected_theme = ANY(available_themes))
);
ALTER TABLE public.user_theme_preferences ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.user_theme_preferences FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.user_theme_preferences TO shursh_backend;
CREATE POLICY shursh_backend_only ON public.user_theme_preferences
 FOR ALL TO shursh_backend USING (true) WITH CHECK (true);
