# Security review

Checked on 26 November 2026, and again on 1 December 2026, against the OWASP Top 10 (2021) and the OWASP ASVS 4.0 level 1 areas that apply to this app. Each line says what the code does and where; "found" lists what this pass changed, "open" what is still a known gap.

## Found and fixed in this pass

| Finding | Fix |
|---|---|
| The API key was built into the browser bundle (`NEXT_PUBLIC_API_KEY`) | The browser calls the web app's own server, which proxies `/api/v1/*` and adds the key from its environment (`web/app/api/v1/[...path]/route.ts`). Proof that the key is not in the production bundle: `docs/evidence/bundle-secret-search.txt` |
| No security headers on pages or API | Web: CSP (`default-src 'self'`, `frame-ancestors 'none'`, `object-src 'none'`), `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`, `Permissions-Policy` (`web/next.config.mjs`). API: `default-src 'none'` CSP, `nosniff`, `no-referrer`, `DENY` (`backend/app/main.py`) |
| CORS allowed every method and header | Methods and headers listed one by one; origins from `CORS_ORIGINS` |
| Sign-in had only the general 600 a minute limit | `LOGIN_RATE_LIMIT`, 10 tries a minute per visitor (ASVS 2.2.1) |
| Rate limits counted the proxy, not the visitor, once the proxy was added | The proxy passes the visitor's address in `X-Client-IP`; the API trusts it only on a request that also carries the API key (`backend/app/core/ratelimit.py`) |
| No dependency audit | `pip-audit` and `npm audit --omit=dev --audit-level=high` in CI. `npm audit` today: 0 vulnerabilities (`docs/evidence/npm-audit.txt`). On 1 December 2026 `pip-audit -r backend/requirements.txt` in a clean Python 3.12 container: no known vulnerabilities |

## Found and fixed on 1 December 2026

Each line has a test in `backend/tests/integration/test_hardening.py` unless it says otherwise.

| Finding | Fix |
|---|---|
| Reading needed only the API key, which the proxy adds, so anyone who could reach the web app could read invoices and bank accounts | Every route needs a signed-in reviewer except sign-in, `/system` and health; a test walks the whole OpenAPI list |
| The session token sat in `localStorage` | It is in an `HttpOnly`, `SameSite=Strict` cookie set by the web server, `Secure` behind HTTPS; a change from another site is refused (`web/tests/cookie.test.ts`) |
| A password change did not end open sessions, and nobody could change their own password | Each session carries a stamp of the password hash; the Account page changes the password |
| Approval steps survived a later correction | Any change withdraws every step, logged, and all of them are given again |
| A hand-made statement could confirm payments, also by whoever made the bank file | The maker's own upload, and any statement whose balances do not add up, only suggest; another approver accepts |
| An unapproved or twice-read credit note lowered a payment | Only an approved credit note counts, a copy never does, one waiting for approval holds the bank file, a spent one is locked |
| Reading a file again deleted approved invoices and their history | Refused once an invoice is approved, planned or has a payment |
| `/demo/load` created an admin with a known password, for any signed-in person | Off in production and in the public demo, needs `DEMO_USERS`, and never sets a password anyone knows |
| Any clerk could change a supplier's withholding, so the net paid | Approvers only, written to the audit log |
| Events cut off the end of the payment history kept the hash chain intact | Verification also checks that each payment stands where its last event left it |
| Production accepted `REQUIRE_LOGIN=false`, an open `/metrics` and the demo payer account | It refuses to start |
| The development ports were open to the network | Bound to 127.0.0.1 (`docker-compose.yml`) |

## OWASP Top 10 (2021)

| Risk | What the app does |
|---|---|
| A01 Broken access control | Every API route needs the API key and a signed-in reviewer (`deps.get_actor`). Roles clerk, approver and admin; approval limit per person; four eyes (whoever changed the amounts on a large invoice cannot approve it); admin-only routes for people, approval rules and exchange rates. Tests assert the 403s |
| A02 Cryptographic failures | Passwords hashed with scrypt and a per-user salt (`core/auth.py`); session tokens signed with HMAC-SHA256 and expire after `TOKEN_HOURS`. A weak or default `AUTH_SECRET` is refused: a random secret is used instead and sessions end on restart. HTTPS is the reverse proxy's job (see `docs/deployment.md`) |
| A03 Injection | SQL only through SQLAlchemy with bound parameters. Ask the ledger never builds SQL from a question. CSV and audit exports quote cells that start like a formula. Statement XML with a DOCTYPE or ENTITY is refused before parsing. Text in documents that reads like an instruction is flagged and the invoice goes to review |
| A04 Insecure design | The model never decides money: every value must be found on its page, payments count as paid only when the bank confirms, and reconciliation never guesses |
| A05 Security misconfiguration | Headers above; `.env.example` ships no real secrets; the API docs page (`/docs`) is public on the API port, so production should keep the API port private and expose only the web app |
| A06 Vulnerable components | Dependency audits in CI (above); images pinned by tag |
| A07 Identification and authentication failures | Constant-time comparisons for the key, tokens and passwords; an unknown user takes as long as a wrong password; disabled accounts are refused; sign-in tries are limited per visitor, and wrong passwords per account (10 in 15 minutes, `core/ratelimit.py`) |
| A08 Software and data integrity failures | Payment history is append-only (a database trigger refuses UPDATE, DELETE and TRUNCATE) and chained with SHA-256; `/payment-events/verify` walks the chain. No pickle or other unsafe deserialisation of uploads |
| A09 Logging and monitoring failures | JSON logs with a request id and job id on every line and only whitelisted keys, so document text, values, bank accounts and secrets are not logged (`core/logging.py`). Prometheus metrics and alert rules in `ops/prometheus` |
| A10 Server-side request forgery | The app fetches no URL taken from user input. The mailbox host comes from the environment only |

## Uploads (ASVS 12)

Size cap (`MAX_UPLOAD_MB`, 60), files per request (50), pages per document (1,500), image pixels (60 million), spreadsheet rows (200,000), file type checked by magic bytes, encrypted, broken, empty, macro-enabled and zip-bomb files refused with an error code, files stored under UUID names outside the web root, and an upload rate limit per visitor.

## Open

- A clerk may upload bank statements, as clerks do, so a clerk could upload a made-up one. It can only confirm payments the team really put in a bank file, it is logged with their name, and it never confirms for the maker; compare the statement list with the bank's own from time to time.
- `script-src` allows `'unsafe-inline'` because Next.js hydration needs inline scripts; a nonce-based CSP would be stricter.
