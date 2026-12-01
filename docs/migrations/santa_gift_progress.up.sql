-- Release candidate; NOT in the automatically applied migration chain.
-- Run in one explicit transaction after separate authorization; CI uses this exact file.
SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '30s';
CREATE TABLE public.santa_gift_progress (
 participant_id bigint PRIMARY KEY REFERENCES public.participants(id) ON DELETE CASCADE,
 sent boolean NOT NULL DEFAULT false,
 received boolean NOT NULL DEFAULT false,
 revision bigint NOT NULL DEFAULT 0 CHECK (revision BETWEEN 0 AND 9007199254740991)
);
ALTER TABLE public.santa_gift_progress ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.santa_gift_progress FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.santa_gift_progress TO shursh_backend;
CREATE POLICY shursh_backend_only ON public.santa_gift_progress
 FOR ALL TO shursh_backend USING (true) WITH CHECK (true);
