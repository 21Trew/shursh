-- Additive, nullable fields. Existing releases continue generating QR from qr_url.
-- Bind the uploaded image to its decoded URL, even across a rollback/edit/redeploy.
ALTER TABLE public.site_support_settings
 ADD COLUMN qr_image bytea,
 ADD COLUMN qr_image_url text,
 ADD COLUMN qr_image_key text,
 ADD CONSTRAINT site_support_qr_image_check CHECK (
  (qr_image IS NULL AND qr_image_url IS NULL AND qr_image_key IS NULL)
  OR (qr_image IS NOT NULL AND octet_length(qr_image) BETWEEN 8 AND 1500000
      AND qr_image_url IS NOT NULL AND char_length(qr_image_url) BETWEEN 1 AND 200
      AND qr_image_key IS NOT NULL AND qr_image_key ~ '^[0-9a-f]{20}$')
 );
