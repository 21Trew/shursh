-- Explicit opt-in; previously assigned cosmetic defaults are not consent.
ALTER TABLE public.profiles
 ADD COLUMN hat_enabled boolean NOT NULL DEFAULT false,
 ADD COLUMN hat_transform jsonb;
ALTER TABLE public.profiles ADD CONSTRAINT profiles_hat_transform_valid CHECK (
 hat_transform IS NULL OR ((
  jsonb_typeof(hat_transform) = 'object'
  AND hat_transform ?& ARRAY['x','y','angle']
  AND (hat_transform - ARRAY['x','y','angle']) = '{}'::jsonb
  AND jsonb_typeof(hat_transform->'x') = 'number'
  AND jsonb_typeof(hat_transform->'y') = 'number'
  AND jsonb_typeof(hat_transform->'angle') = 'number'
  AND (hat_transform->>'x') ~ '^-?[0-9]{1,3}$'
  AND (hat_transform->>'y') ~ '^-?[0-9]{1,3}$'
  AND (hat_transform->>'angle') ~ '^-?[0-9]{1,3}$'
  AND (hat_transform->>'x')::numeric BETWEEN -20 AND 62
  AND (hat_transform->>'y')::numeric BETWEEN -40 AND 62
  AND (hat_transform->>'angle')::numeric BETWEEN -180 AND 180
  AND hat_position <> 'none'
 ) IS TRUE)
);
