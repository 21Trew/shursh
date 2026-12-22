# Application security observations — P0

Open **Administration → Security**. The API requires a fresh authenticated site-admin session through CloudRequest.is_site_admin; unauthenticated/ordinary accounts cannot read it. The route and data are never indexed or cached.

## Coverage and limitations

The dashboard displays **recorded samples**, not requests total, people, AI agents, unique attacks or estimated prevalence. It records coarse API/upload outcomes only when the application has already leased an idle database connection. Static/CDN/WAF traffic, unauthenticated bootstrap and requests that fail before leasing a connection are not measured. No additional connection checkout, no new access denials, rate-limit rules, DNS changes, honeypot, challenge or paid service are introduced. Existing application controls remain unchanged. The Vercel WAF is a separate source, not connected to this dashboard.

The process-local sample gate permits one ordinary outcome per 60 seconds and one signal per 10 seconds. Samples can be lost when workers terminate, when a concurrent transaction is active or when storage fails. Do not extrapolate or compute ratios using these unequal samples. 429 is an actual rate-limit refusal by the app; 401/403 is an actual refusal, not proof of bot behavior; 404 is an observation only. The native login redirect retains the underlying error status for classification.

The sole data fields are UTC hour, fixed route class, fixed category, count and hour-ring slot. The dashboard shows at most 168 current hourly groups per dimension and 100 most recent non-ordinary groups. The database table is physically bounded by 168 slots × 5 route classes × 5 kinds = 4,200 rows. Old observations are excluded immediately after the seven-day window, deleted on the next sampled write and overwritten as the ring advances. No client identity, request paths, user IDs, secrets, cookies, IP addresses, bodies, query strings, user-agent content or IP fingerprints are stored. No periodic task needed. A table existing with no visible samples is not evidence that no attacks occurred.

The best-effort short transaction reuses the already-retained idle connection after the actual operation, runs as shursh_backend with 100 ms statement timeout and 50 ms lock timeout, and does not take the global advisory application lock. Failure only emits a fixed warning, with no exception details and no retries; the actual HTTP outcome is untouched.

## Release procedure (manual, no GitHub Actions)

1. Verify the approved base and diff, verify production and Vercel target, and confirm the existing migration history. Run target tests against a fresh local/staging database only. Verify grants and role for the new table.
2. Apply only the reviewed additive migration `20261222134500_security_observations.sql` to the intended database with the existing authorized migration path. No access to existing users or business tables is needed. It enables RLS, revokes all access from PUBLIC/anon/authenticated, grants SELECT/INSERT/UPDATE/DELETE only to the backend role and adds its role-specific RLS policy. No privileged function or view.
3. Publish the exact reviewed application candidate to the normal production branch by the already-established release path, without Actions. Verify both domains, admin access, anon/member denial, noindex/no-store, public SEO, existing recovery/invitation flows. Review latest observed timestamp and warning logs. If app code arrives first, admin UI explicitly says collection unavailable and original operations continue.
4. Start baseline observation for 48–72 hours minimum, wait for enough representative legitimate flows and concrete signals. No new automatic blocking follows from the samples alone.
5. Rollback: restore prior application commit; this independent table is ignored by old code. No destructive SQL rollback is required or automatic. Removing the table later is a separate authorized operation.

The isolated test fixture initializes a fresh localhost database named shursh_ci and refuses hosted databases. External Auth transport is stubbed by existing integration fixtures. Production WAF, real Supabase network latency, delivery of Auth emails, and real bot fingerprinting are not established by these tests.
