# Security review

Checked on 26 November 2026 against the OWASP Top 10 (2021) and the OWASP ASVS 4.0 level 1 areas that apply to this app. Each line says what the code does and where; "found" lists what this pass changed, "open" what is still a known gap.

## Found and fixed in this pass

| Finding | Fix |
|---|---|
| The API key was built into the browser bundle (`NEXT_PUBLIC_API_KEY`) | The browser calls the web app's own server, which proxies `/api/v1/*` and adds the key from its environment (`web/app/api/v1/[...path]/route.ts`). Proof that the key is not in the production bundle: `docs/evidence/bundle-secret-search.txt` |
| No security headers on pages or API | Web: CSP (`default-src 'self'`, `frame-ancestors 'none'`, `object-src 'none'`), `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`, `Permissions-Policy` (`web/next.config.mjs`). API: `default-src 'none'` CSP, `nosniff`, `no-referrer`, `DENY` (`backend/app/main.py`) |
| CORS allowed every method and header | Methods and headers listed one by one; origins from `CORS_ORIGINS` |
| Sign-in had only the general 600 a minute limit | `LOGIN_RATE_LIMIT`, 10 tries a minute per visitor (ASVS 2.2.1) |
| Rate limits counted the proxy, not the visitor, once the proxy was added | The proxy passes the visitor's address in `X-Client-IP`; the API trusts it only on a request that also carries the API key (`backend/app/core/ratelimit.py`) |
| No dependency audit | `pip-audit` and `npm audit --omit=dev --audit-level=high` in CI. `npm audit` today: 0 vulnerabilities (`docs/evidence/npm-audit.txt`). `pip-audit` was not run on this machine because it is not installed here; CI runs it |

## OWASP Top 10 (2021)

| Risk | What the app does |
|---|---|
| A01 Broken access control | Every API route needs the API key; changes and approvals need a signed-in reviewer (`deps.get_actor`). Roles clerk, approver and admin; approval limit per person; four eyes (whoever changed the amounts on a large invoice cannot approve it); admin-only routes for people, approval rules and exchange rates. Tests assert the 403s |
| A02 Cryptographic failures | Passwords hashed with scrypt and a per-user salt (`core/auth.py`); session tokens signed with HMAC-SHA256 and expire after `TOKEN_HOURS`. A weak or default `AUTH_SECRET` is refused: a random secret is used instead and sessions end on restart. HTTPS is the reverse proxy's job (see `docs/deployment.md`) |
| A03 Injection | SQL only through SQLAlchemy with bound parameters. Ask the ledger never builds SQL from a question. CSV and audit exports quote cells that start like a formula. Statement XML with a DOCTYPE or ENTITY is refused before parsing. Text in documents that reads like an instruction is flagged and the invoice goes to review |
| A04 Insecure design | The model never decides money: every value must be found on its page, payments count as paid only when the bank confirms, and reconciliation never guesses |
| A05 Security misconfiguration | Headers above; `.env.example` ships no real secrets; the API docs page (`/docs`) is public on the API port, so production should keep the API port private and expose only the web app |
| A06 Vulnerable components | Dependency audits in CI (above); images pinned by tag |
| A07 Identification and authentication failures | Constant-time comparisons for the key, tokens and passwords; an unknown user takes as long as a wrong password; disabled accounts are refused; sign-in tries are limited |
| A08 Software and data integrity failures | Payment history is append-only (a database trigger refuses UPDATE, DELETE and TRUNCATE) and chained with SHA-256; `/payment-events/verify` walks the chain. No pickle or other unsafe deserialisation of uploads |
| A09 Logging and monitoring failures | JSON logs with a request id and job id on every line and only whitelisted keys, so document text, values, bank accounts and secrets are not logged (`core/logging.py`). Prometheus metrics and alert rules in `ops/prometheus` |
| A10 Server-side request forgery | The app fetches no URL taken from user input. The mailbox host comes from the environment only |

## Uploads (ASVS 12)

Size cap (`MAX_UPLOAD_MB`, 60), files per request (50), pages per document (1,500), image pixels (60 million), spreadsheet rows (200,000), file type checked by magic bytes, encrypted, broken, empty, macro-enabled and zip-bomb files refused with an error code, files stored under UUID names outside the web root, and an upload rate limit per visitor.

## Open

- The sign-in token is kept in the browser's `localStorage`, where a script injected into the page could read it. The CSP lowers that risk; an `HttpOnly` cookie set by the web server would remove it.
- `script-src` allows `'unsafe-inline'` because Next.js hydration needs inline scripts; a nonce-based CSP would be stricter.
- Read-only API routes need the API key but not a session, and the proxy adds the key, so anyone who can reach the web app can read invoices without signing in. This was already true before the proxy, when the key sat in the bundle. Changes and approvals do need a session. The fix is a session cookie set at sign-in (page images and the progress stream are loaded by the browser without an `Authorization` header, so a header alone is not enough) and a session check on every proxied read. Until then, put the web app behind the company network or a reverse proxy with its own sign-in.
- `pip-audit` has not been run on this machine.
