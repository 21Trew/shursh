# Christmas mode (opt-in)

Base Production: 88da603e951cfc417ac07fe7d4b3394f2745c7a7. Scope: device-local visual preference; no database, account data, API or dependency changes. Default off. Toggle in shared footer (native button, aria-pressed, minimum 44px). Stored as on/off in localStorage; storage access failures leave an in-memory preference. Synchronize across tabs. No automatic date or account-based activation.

Snow uses one CSS pseudo-element, edge-only mask, transform animation, no pointer events; hidden while any modal is open and for prefers-reduced-motion. Static decorations: header/footer snowdrifts, hero icicles, red/green SVG hats on existing page avatars, stocking background on own Santa wishlist cards, retaining photo/placeholder, title and controls. SVGs embedded in CSS, no added network assets. No changes to QR canvases or modal DOM. Ordinary mode retains existing render paths.

Local isolated Chromium fixture (320,390,1440): toggle, storage event, keyboard, reduced motion, modal suppression, no child-list mutations, no width/height change. Exact theme JS and CSS FNV-1a fingerprints 1005508544 and 341766441. JS snippet syntax checked. Actual application integration, WebKit and screenshots require CI. Added browser test in existing sharded suite (not a separate workflow); no existing test removed. No merge or deployment.
