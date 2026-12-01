# Voluntary support (VTB PAYMO)

Default OFF. Configure only in the server environment: SHURSH_SUPPORT_ENABLED=1 and SHURSH_SUPPORT_URL=<verified VTB PAYMO UUID link>. No real payment identifiers in Git, CI or logs. With the flag disabled or invalid URL, no entry points, metadata or QR are emitted. The QR endpoint is uncached and bound to the hash of the configured URL. The same validated URL generates the 41-module raster QR and supplies the external link. Four-module quiet zone; integer display scaling. No redirects via Shursh, no payment processing, no new dependencies or database migrations.

The approved original WebP is included as a versioned artwork asset, byte-identical to the approved file. UI reuses the shared modal, theme and animation system. Entry points are footer and own profile. No fixed amount or bank-name line. The recipient's real QR URL is provisioned separately only after privacy, expiry, reuse and bank-page behavior are verified. No Production or Preview deployment is authorized by this change; branch auto-deployment is disabled.

CI uses a synthetic UUID and tests both browser engines; it does not navigate to the bank. This does not certify the bank page or real transfer behavior.

## Sber compatibility
Strictly accept the documented personal Sber QR URL as a second format. Unlike PAYMO, its query contains the recipient phone; activating it deliberately makes the number public. No live identifier in source or CI. Both formats use the same validated link and raster QR, with HTML escaping for the ampersand. No new dependency or migration.
