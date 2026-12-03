-- Additive visual preferences; existing profiles keep a red hat on the left.
-- The existing profiles RLS and grants remain unchanged.
ALTER TABLE public.profiles
 ADD COLUMN hat_color text NOT NULL DEFAULT 'red' CHECK (hat_color IN ('red','green','cream')),
 ADD COLUMN hat_position text NOT NULL DEFAULT 'left' CHECK (hat_position IN ('left','center','right','none'));
