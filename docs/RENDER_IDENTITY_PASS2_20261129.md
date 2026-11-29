# Incremental rendering pass 2 (2026-11-29)

Base Production: 563b0694aa04be1a448efdbd334ccdb8c1caf286. Scope: UI only. No backend, database, dependency, Auth/session-architecture or production deployment changes.

## Decisions
- User search: keep previous rows while loading with explicit status; key by person ID; retain identity and handlers for surviving rows, reject stale replies, retain the protected search subtree during unrelated owner refresh. Failed current search shows the escaped error.
- Audit: key events by ID; patch list and pager, update only changed selection; guard account epoch/role. Paging controls use a weak in-flight lock rather than disabling then accidentally re-enabling a boundary control.
- Admin details: reuse only the existing dialog for the same user, category and session epoch; retain chrome and pager; preserve same-page scroll, reset scroll on intentional page changes. Discard out-of-order replies and replies after closing the dialog. Password-confirmation dialog is not reused.
- Feedback: patch the active same-account page with keyed rows; protect against stale response and repeat action, preserve other cards and focus. No force navigation for a status change.
- Password suggestions: retain the six buttons across mask/unmask, not old secrets on input change or hiding. Prevent obsolete ResizeObserver/font callbacks from mutating a newer render. No-op hidden-state writes removed. Santa empty-state and photo-error updates use the existing patcher.

## Local RED -> GREEN
Actual base fragments checked by FNV-1a UTF-16 fingerprints against GitHub: patcher 947185705, search 246932156, audit 328036775, password 2547095537, feedback 2297212835, details 1002327947. New fragment hashes: 273780900, 2310416907, 1644886425, 2340582735, 3347869368, 4010660287 (feedback fragment before adjoining WeakSet declaration). Chromium isolated DOM fixture, four widths 320/390/760/1440, five areas, 20/20 RED failures and 20/20 GREEN identity/behavior passes. Synthetic responses; no actual server/DB.

| Scenario | Detached old elements RED -> GREEN | Created RED -> GREEN |
| --- | ---: | ---: |
| Search reorder + relationship change | 8 -> 0 | 8 -> 0 |
| Audit remove one row | 16 -> 5 | 11 -> 0 |
| Password reveal/mask | 6 -> 0 | 6 -> 0 |
| Feedback status change | 31 -> 0 | 31 -> 0 |
| Admin details remove one row | 22 -> 3 | 19 -> 0 |

Counts of MutationObserver records are not paint counts; granular attribute/text updates sometimes produce more records. Verified stable focused controls and direct listeners, same-page modal scroll, stale search rejection, paging disabled state, masked secret removal, late reply after close. Full Chromium/WebKit integrated tests must pass before acceptance.

## Remaining render paths
Intentional: different route/account/privilege or new modal, loading/error page, chat room switch and empty-to-populated transition, navigation mode structural switch, toast replacement, inline editor, Auth form replacement and password secret clearing. Templates prepared in detached trees are not live DOM replacements. Existing owner cache and scoped chat, gift and roster patchers are retained. This is not exhaustive proof of all application rendering or device FPS. Browser profiling on physical iOS PWA and extended soak remain necessary.
