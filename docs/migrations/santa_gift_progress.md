# Santa gift progress — release candidate, not applied

These SQL files deliberately live outside `supabase/migrations` until a separately approved release.
The isolated CI PostgreSQL fixture runs the exact forward file in one transaction. No hosted database
is used. The existing migration chain is unchanged. Register the reviewed forward SQL in a
CLI-generated migration filename only after release approval (do not duplicate or reapply it).

## Forward deployment
1. Confirm the selected production/staging project, current schema and environment identity.
   Confirm `public.participants(id)` is bigint, the referenced primary key exists, and the scoped
   backend role exists. Inspect effective grants and role memberships; verify the preview login
   cannot access production. Refuse an unexpected existing `public.santa_gift_progress` table.
2. Confirm backup/recovery availability and a maintenance window; retain the current code SHA.
   Do not populate historical sent/received marks. No existing records are modified by the forward SQL.
3. Separately authorize the SQL on the intended database. Apply the forward file with a transaction
   and stop on error (for example psql --single-transaction --set ON_ERROR_STOP=1 --file FILE).
   Lock timeout is 3 seconds, statement timeout 30 seconds; a failure must roll back the transaction.
4. Verify the table, primary/foreign keys, check constraint, default values, RLS policy, explicit
   effective CRUD privileges for shursh_backend and no table privileges for PUBLIC, anon,
   authenticated or service_role. Check Supabase advisors and verify a synthetic staging game:
   read aggregate, mark own gift, reject a foreign write, repeat stale revision, delete game.
5. Separately approve code promotion only after checks, then smoke test both domains and support QR.
   Existing code without the table fails closed; no bank data belongs in these SQL files.

## Rollback
Prefer rolling back the application to its last accepted SHA and retaining this additive table.
This preserves all recorded gift confirmations. If a database rollback is necessary, stop all
progress writers, verify backup and explicitly approve the rollback file. It takes an exclusive
lock, refuses any nonempty table, and drops only this table with RESTRICT. It does not erase
data, change other tables, revoke existing roles or modify migration history. If nonempty,
leave the table intact and plan a separately approved data-preserving recovery.
After a permitted empty-table rollback verify to_regclass returns NULL and old application paths
still work. The CI rollback test checks refusal with data, empty-table drop, recreation and
transaction rollback restoring the original state. Hosted execution and advisors are still pending
explicit authorization.
