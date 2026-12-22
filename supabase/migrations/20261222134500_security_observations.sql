-- Coarse, sampled application telemetry. No identity, raw URL or request data.
CREATE TABLE public.security_observations (
 slot smallint NOT NULL CHECK (slot BETWEEN 0 AND 167),
 hour bigint NOT NULL CHECK (hour >= 0 AND slot = hour % 168),
 route_class text NOT NULL CHECK (route_class IN ('auth','admin','invitation','images','api')),
 kind text NOT NULL CHECK (kind IN ('ordinary','rate_block','auth_denied','denied','not_found')),
 hits integer NOT NULL CHECK (hits BETWEEN 1 AND 1000000000),
 PRIMARY KEY (slot,route_class,kind)
);
CREATE INDEX security_observations_hour_idx ON public.security_observations(hour);
ALTER TABLE public.security_observations ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.security_observations FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.security_observations TO shursh_backend;
CREATE POLICY security_observations_backend_only ON public.security_observations
 FOR ALL TO shursh_backend USING (true) WITH CHECK (true);
