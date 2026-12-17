-- Base and dark are ordinary choices, not seasonal grants. Keep the existing
-- grant allowlist, row-level permissions, revisions and previous selections.
ALTER TABLE public.user_theme_preferences
 ADD CONSTRAINT user_theme_preferences_selected_theme_v2_check
 CHECK (selected_theme IN ('base','dark') OR selected_theme = ANY(available_themes)) NOT VALID;
ALTER TABLE public.user_theme_preferences VALIDATE CONSTRAINT user_theme_preferences_selected_theme_v2_check;
ALTER TABLE public.user_theme_preferences DROP CONSTRAINT user_theme_preferences_check;
