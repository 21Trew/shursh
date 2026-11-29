# Incremental rendering: identity-first pass (2026-11-29)

Base Production: 9d561d15aec0ae43665da92c3b4a163caea0c1b7. Scope: browser application only; no Auth architecture, backend, database, new runtime dependencies or deployment.

## Implemented
- Auth screen transitions: stable dialog, header, close button, scroller, toast rail and footer wrapper. Replace the form and submit controls deliberately; old passwords and submit callbacks must not survive a change of screen.
- Gift gallery: retain controls, media slots, copy, price, arrows and counter; move matching decoded images, with same-slot priority and duplicate URL handling. Keep existing gestures, keyboard behavior and animation.
- Calendar: patch month/day labels and attributes; retain toolbar and clear/today controls; unchanged content is a no-op.
- Own profile: patch only the existing page for the same UID and session epoch. Key session rows by session identifier. Preserve form handlers, unsaved values, and header badge. Different identities/sessions do not reuse the previous profile. Update the header avatar independently of the shell signature.
- Santa exclusions, preference summary, photo panel, wishlist import choices and toast geometry: replace data rather than entire static structures; use keys for rows with bound controls.

## Local diagnostic (Chromium, isolated DOM fixture)
Exact existing patcher fingerprint 947185705; new gallery helper 4171526137, modal helpers 527209409, profile helper 2200391465 (FNV-1a, UTF-16 code units). Synthetic fixture at widths 320/390/760/1440, 16 RED/GREEN area pairs. Original gallery/region operations and baseline full-replacement shapes tested against candidate helper functions. Not full application, no hosted calls.

| Area | Detached old elements RED -> GREEN | Created elements RED -> GREEN | MutationObserver records RED -> GREEN |
| --- | ---: | ---: | ---: |
| Gallery | 15 -> 0 | 18 -> 3 | 7 -> 11 |
| Auth | 13 -> 7 | 14 -> 8 | 9 -> 9 |
| Calendar | 44 -> 0 | 47 -> 3 | 1 -> 32 |
| Profile session removal | 22 -> 3 | 19 -> 0 | 1 -> 1 |

Repeated identical gallery/calendar/profile markup: zero mutation records in GREEN. This is DOM identity, not browser paint counts or actual-device FPS. A single whole-subtree removal can produce fewer MutationObserver records than narrow attribute writes.

## Coverage and limits
Reviewed assignments in app.js, social-ui.js, santa-ui.js, pwa-navigation.js, pwa.js. Existing owner cache revalidation, notification rows, chat polling, mobile navigation mode switch, toasts and session clearing have distinct lifecycles; do not indiscriminately morph all pages. New routes and explicit new dialogs can mount new trees. Search, admin audit/details, password suggestion visibility and other structural render paths remain follow-up candidates. No claim of exhaustive optimization or full application timing. Existing browser acceptance tests now require identity retention for Auth regions, gallery controls, profile/session refresh and calendar controls. Full Chromium/WebKit CI and physical iOS PWA verification pending.
