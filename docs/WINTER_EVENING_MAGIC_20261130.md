# Winter Evening Magic — seasonal art implementation

Base: 6ae336deaaadd6e97e6f476633b7a98625de6909. This replaces only the rejected seasonal CSS in PR #62 and adds the actual approved artwork (cropped from the approved design sheets, with alpha cleanup and WebP compression). No changes to theme authorization, sessions, API mutations, user photos, navigation or base UI markup.

16 WebP assets, 113882 bytes total. Existing packaging glob covers all. New explicit asset allowlist participates in the existing UI release hash and cache policy; no new dependencies. Only active seasonal selectors load decorative images, except the winter preview tile for users granted the theme. Guest landing stays base. The seasonal landing screenshot is a test-only render of the real home() component under an already-authorized account; it is not an exposed seasonal guest route.

Local component fixture checks were performed before integration. Actual app screenshots, database-backed theme permission checks and Chromium/WebKit acceptance are required in existing CI. Preserve original authorization tests, photo decoding and card identity checks. Replace the old SVG/background assertions with WebP assertions. No release, migration application, or Vercel deployment.

Visual acceptance remains open until the original CI screenshots have been inspected.
