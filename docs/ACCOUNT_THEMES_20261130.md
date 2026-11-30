# Account-managed seasonal themes

Approved visual direction: Winter Evening Magic, winter Shurshik. The existing
CSS artwork in PR #62 is a **temporary rejected prototype**, not final visual
design. This change only implements account theme access and selection; final
artwork integration and visual acceptance remain required before release.

Server-only user_theme_preferences: grants are admin-owned, active selection is
account-owned. First grant activates winter; revocation resets base; repeated
grant does not overwrite an existing preference. Revision prevents stale writes
and late HTTP responses restoring revoked permission. The existing authenticated
API responses carry a viewer-bound theme state, with no added poll or timer.
Inactive tabs update at the next successful authenticated response; offline tabs
cannot know revocation until reconnect. Guests never receive permission.
The profile appearance section is hidden without a grant. No public guest toggle.
No new services/dependencies. Migration is additive, server-only RLS, no hosted
database changes. Apply migration before deploying code only with separate
approval, then verify both domains. The old deployment ignores the new table.

Tests: authorization, optimistic concurrency, idempotency, privacy, audit,
database grants, admin modal, profile toggle, reload, revoked permission, stale
header, reduced motion, geometry and valid PNG decode in existing CI.
