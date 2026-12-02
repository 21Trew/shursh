-- Additive, preserving all prior settings and legacy fallback.
ALTER TABLE public.site_support_settings
 ADD COLUMN qr_url text NOT NULL DEFAULT '' CHECK (char_length(qr_url)<=200),
 ADD COLUMN modal_copy jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(modal_copy)='object');
