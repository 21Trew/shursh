-- Expand only the existing permission constraint; preserve all rows, revisions,
-- RLS, ownership, grants, defaults and the selected-theme membership check.
ALTER TABLE public.user_theme_preferences
 ADD CONSTRAINT user_theme_preferences_available_themes_v2_check
 CHECK (available_themes IN (ARRAY[]::text[], ARRAY['winter']::text[],
                            ARRAY['wonderland']::text[], ARRAY['winter','wonderland']::text[])) NOT VALID;
ALTER TABLE public.user_theme_preferences VALIDATE CONSTRAINT user_theme_preferences_available_themes_v2_check;
ALTER TABLE public.user_theme_preferences DROP CONSTRAINT user_theme_preferences_available_themes_check;
