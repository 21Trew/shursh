-- PROPOSAL ONLY. Apply separately after reviewed staging/production authorization.
-- No direct client access; follows existing user_theme_preferences security pattern.
CREATE TABLE public.santa_gift_progress (
 participant_id bigint PRIMARY KEY REFERENCES public.participants(id) ON DELETE CASCADE,
 sent boolean NOT NULL DEFAULT false,
 received boolean NOT NULL DEFAULT false,
 revision bigint NOT NULL DEFAULT 0 CHECK (revision BETWEEN 0 AND 9007199254740991)
);
ALTER TABLE public.santa_gift_progress ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.santa_gift_progress FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.santa_gift_progress TO shursh_backend;
CREATE POLICY shursh_backend_only ON public.santa_gift_progress
 FOR ALL TO shursh_backend USING (true) WITH CHECK (true);
