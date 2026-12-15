# The Ledger

The Ledger is a Flask, HTMX, and SQLite expense tracker for personal and business finances. It combines Plaid transaction sync, CSV/PDF statement import, vendor-order matching, categorization, reporting, cash-flow planning, and installable PWA behavior in one server-rendered application.

- Production: [ledger-oak.fly.dev](https://ledger-oak.fly.dev)
- Demo: [ledger-oak-demo.fly.dev](https://ledger-oak-demo.fly.dev)
- Runtime: Flask + Gunicorn on Fly.io
- UI: Jinja templates + HTMX, with responsive desktop/mobile layouts
- Storage: one SQLite database per entity on the configured `DATA_DIR`

## Entity isolation

Production has three entities. The selected entity is stored in a browser cookie, and each entity uses its own database and category configuration.

| Display name | Database | Notes |
| --- | --- | --- |
| Personal | `personal.sqlite` | Personal spending, cash flow, planning, and debt tracking |
| BFM | `company.sqlite` | Company expenses, payroll, budgets, and surplus waterfall inputs |
| LL | `luxelegacy.sqlite` | Luxe Legacy business transactions and reporting |

The demo overrides this map with `ENTITIES=Personal:personal,Business:company` and uses a separate Fly app and volume.

## Core capabilities

- Plaid account connection, transaction sync, account balances, and credit-card liabilities
- CSV and PDF bank-statement import with reusable source profiles and deterministic deduplication
- Amazon CSV and Henry Schein XLSX order import, transaction matching, line-item breakdown, and categorization
- Merchant aliases, keyword suggestions, category/subcategory budgets, transaction splits, and review queues
- Dashboard analysis, transaction filtering, saved views, subscriptions, cash flow, and monthly reports
- Long-term planning, short-term goals and budgets, weekly check-ins, and BFM-to-Personal waterfall planning
- BFM employee roster and Phoenix/CyberPayroll import
- Optional OpenRouter-powered Ask Opus explanations with active-entity page summaries, plus category suggestions, subscription tips, and dashboard analysis
- PWA manifest, static/offline-only service-worker caching, data-free offline fallback, mobile navigation, and dark/light themes
- Standalone mobile-oriented dashboard at `/k/`; it uses the main session gate when authentication is configured

## Architecture

```text
Browser / installed PWA
        |
        v
Flask routes + Jinja templates + HTMX
        |
        v
Core import, categorization, reporting, planning, and sync modules
        |
        +--> personal.sqlite
        +--> company.sqlite
        +--> luxelegacy.sqlite
        |
        +--> Plaid API (optional)
        +--> OpenRouter API (optional)
        +--> Luxe Legacy downstream mirror (optional, LL sync only)
```

`web/` owns HTTP and UI behavior. `core/` owns database migrations and business logic. SQLite databases use WAL mode and are initialized or migrated when an entity is accessed. `categories.md` is the domain source of truth for category and subcategory definitions.

## Local development

Use Python 3.12 when possible to match the production container.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Generate a local Flask secret:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Replace the placeholder `FLASK_SECRET` in `.env` with the generated value, then start the app:

```bash
python run.py
```

Open [http://127.0.0.1:8501](http://127.0.0.1:8501). `run.py` loads the project-root `.env` file and starts Flask on port 8501. Local data defaults to `./local_state/`.

**Check `DATA_DIR` before ordinary startup.** If it is unset, the application uses `./local_state/`. Starting the app and opening normal pages can create the data directory and SQLite WAL/SHM sidecars, initialize entity databases, apply pending additive migrations, and synchronize category metadata. Do not use `python run.py` merely to inspect recovered or otherwise protected databases. Use the synthetic suites below for ordinary verification; any access to real or recovered data requires a separately approved target-specific block.

### Synthetic smoke test

```bash
.venv/bin/python scripts/smoke_test.py
```

The smoke suite creates a temporary `DATA_DIR` and uses synthetic fixtures. It does not need a live server, production credentials, or real financial data.

### Pull-request synthetic CI

The `Synthetic CI` workflow is designed only for pull requests targeting `main`. It grants read-only repository contents, persists no checkout credentials, receives no secrets, and uses Python 3.12 with official actions pinned to full verified Node 24-compatible commits.

The core job installs `requirements.txt` and runs the maintained smoke, safety, syntax, JSON, dashboard-currentness/health, and whitespace checks. After core success, a separate Ubuntu 24.04 job verifies the runner's installed Google Chrome, installs tracked `requirements-dev.txt`, and runs the isolated browser suite. Both jobs use synthetic temporary data and never run Plaid, Fly, production/demo, downstream, real databases, uploads, or financial rows. The exact fail-closed contract is maintained in `command-center/synthetic-ci-safety-contract.md` and checked locally with:

```bash
.venv/bin/python scripts/ci_safety_check.py
node command-center/scripts/refresh-dashboard.js --check
node command-center/scripts/health-check.js --ci
```

Publishing changes, creating a test PR, executing or rerunning the workflow, merging, and deploying are separate authorization gates.

### Focused browser regression checks

Install the separate local development dependencies and run the maintained mobile-drawer browser check with the installed Google Chrome channel:

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python scripts/mobile_drawer_browser_test.py
```

The browser check starts the Flask app on an ephemeral localhost port with temporary synthetic Personal, BFM, and Luxe Legacy databases. It blocks non-localhost browser requests and verifies the mobile drawer's closed/open semantics, focus placement and containment, Escape and scrim closing, scroll lock, route and entity navigation, breakpoint cleanup, console health, and exact temporary-data cleanup. Browser dependencies are not installed in production.

## Configuration

Never place real secret values in tracked files, documentation, test fixtures, command-center artifacts, or issue/PR text.

| Variable | Required | Purpose |
| --- | --- | --- |
| `FLASK_SECRET` | Yes | Flask session signing and the key source for encrypted Plaid access tokens |
| `DATA_DIR` | No | Database, upload, and backup root; defaults to `./local_state` and is `/data` on Fly |
| `FLASK_DEBUG` | No | Enables local Flask debug mode when truthy |
| `ENTITIES` | No | Overrides the display-name/database map, primarily for the demo app |
| `APP_PASSWORD_HASH` | Production gate | Enables the server-rendered login and authenticated session; accepts the legacy raw SHA-256 digest or a Werkzeug password hash, while unset disables the gate |
| `PLAID_CLIENT_ID` | Plaid only | Plaid application identifier |
| `PLAID_SECRET` | Plaid only | Plaid environment secret |
| `PLAID_ENV` | Plaid only | `sandbox` or `production`; defaults to `sandbox` |
| `SYNC_SECRET` | Scheduled sync only | Bearer secret protecting `/plaid/sync-all` |
| `OPENROUTER_API_KEY` | AI only | Enables optional AI features |
| `LUXURY_SUPABASE_URL` | LL mirror only | Optional downstream Luxe Legacy endpoint |
| `LUXURY_SUPABASE_SERVICE_KEY` | LL mirror only | Optional downstream Luxe Legacy service credential |

When `APP_PASSWORD_HASH` is configured, Flask redirects unauthenticated full-page requests to a standalone login before entity setup or protected-page rendering. Password verification occurs only on the server; the browser receives an authenticated session, not the configured digest. The session cookie is explicitly HttpOnly and SameSite Lax in every environment; Fly runtimes are detected through the infrastructure-provided `FLY_APP_NAME` value and additionally require the Secure attribute, while ordinary local HTTP remains usable. The cookie remains host-only, application-root scoped, and non-permanent. The standalone `/k/` dashboard uses this same session gate but remains outside global entity setup because it manages Personal and Luxe Legacy contexts itself. Static assets, health/offline surfaces, login, and the bearer-protected scheduled-sync endpoint follow explicit exemptions in `web/__init__.py`. The service worker caches only static assets, the exact offline controller, and the data-free offline page, never protected or entity-specific responses. The offline Retry control checks the same-origin network-only `/health` endpoint on demand, reports whether the connection is still unavailable, and reloads the originally requested page only after health succeeds. Authentication changes remain controlled work and should not be treated as a routine documentation or deployment edit.

Every HTML response, including directly navigated fragments and error documents, carries the strict core Content Security Policy. Successfully rendered Plaid Link documents use a response-scoped variant with one fresh nonce on the exact Plaid initializer plus only the selected sandbox or production Link origins; redirects, authentication responses, and render failures remain on the strict policy. Static assets, the manifest, and `/sw.js` do not receive an HTML document policy, while the service worker adds the strict header to its emergency HTML fallback. Maintained tests exercise this behavior with temporary synthetic databases, a mocked initializer, and denied non-localhost networking. A real Plaid Link open and any publication remain separately authorized operational checkpoints.

Ask Opus is optional and sends nothing when its modal opens. Submission sends one fresh, active-entity, page-specific summary and the current question through OpenRouter to Claude Opus. The application does not send prior questions, store a server-side conversation transcript, silently combine Personal and BFM, or fall back from an unknown page to broader data. Ask requests require zero-data-retention routing and reject data-collecting providers; OpenRouter may retain request metadata, and mutable account settings require separate operator verification before production retention claims. Weekly and Waterfall do not expose Ask until they have dedicated minimum-data contracts. Other optional AI features have separate request shapes and are not covered by this Ask Opus contract.

## Data layout and handling

With the default local configuration:

```text
local_state/
├── personal.sqlite
├── company.sqlite
├── luxelegacy.sqlite
├── uploads/
└── backups/
```

Real databases, WAL/SHM files, `.env`, uploads, backups, statements, exports, and temporary financial payloads are ignored and must remain outside Git history. Parsed upload intermediates use temporary directories so Flask's cookie session stays below its size limit. Ask Opus keeps only the visible browser thread and writes no server-side transcript.

Transaction IDs are deterministic, so importing the same normalized bank transaction again does not create a duplicate. Reporting uses centralized exclusion rules and replaces a split parent transaction with its categorized split pieces when splits exist.

## Main application surfaces

| Surface | Route | Purpose |
| --- | --- | --- |
| Dashboard | `/` | KPI comparisons, trends, insights, recurring items, and review status |
| To Do | `/todo/` | Review queues, recurring work, tasks, cut list, and workflow entry points |
| Transactions | `/transactions/` | Filtering, saved views, inline edits, rules, suggestions, and splits |
| Recurring Review | `/subscriptions/` | Review cadence-based recurring-charge detections and track selected charges, account notes, and cancellation progress without claiming complete coverage |
| Cash Flow | `/cashflow/` | Manual/Plaid balances, liabilities, and upcoming recurring charges |
| Short-Term Planning | `/planning/short-term` | Goals, budgets, action items, progress, and plan locking |
| Long-Term Planning | `/planning/` | Asset/liability projections and milestone planning |
| Payroll | `/payroll/` | BFM employee roster, pay history, and Phoenix/CyberPayroll imports |
| Weekly | `/weekly/` | Weekly scorecard, bills, pace, and credit-card paydown tracking |
| Waterfall | `/waterfall/` | BFM surplus and Personal debt-paydown scenarios |
| Reports | `/reports/` | Monthly detail, category drill-downs, exports, and CSS spending trends |
| Connected Accounts | `/plaid/` | Plaid Link, reconnect, sync alerts, per-item sync, account visibility, rename, and disconnect |
| Data Sources | `/data-sources/` | Vendor-order imports and supported vendor-account connections |
| Import | `/upload/` | CSV/PDF statement sources, profiles, preview, confirmation, and undo |
| Match/Categorize | `/match/`, `/categorize-vendors/`, `/categorize/` | Vendor matching and remaining categorization workflow |
| Focused dashboard | `/k/` | Standalone mobile-oriented Personal and Luxe Legacy view using the configured session gate |

## Imports and synchronization

Plaid is the primary bank-transaction integration when configured. Users can connect and sync accounts from `/plaid/`. GitHub Actions also calls the bearer-protected `/plaid/sync-all` endpoint on the configured daily schedule. The application does not perform a Plaid sync merely because the server starts.

CSV/PDF bank statements remain available as a fallback. Vendor imports support Amazon order CSVs and Henry Schein XLSX exports. Vendor data can be matched to bank transactions to replace generic charge descriptions with actual product/order context and to create categorized transaction splits.

On Connected Accounts, Reconnect starts Plaid update mode for an existing institution in the selected ledger. Keep all originally enabled accounts selected. After success, a targeted sync verifies the selection before advancing the cursor. If the bank reports no accounts, reconnect allows account selection. A mismatch requires review. Avoid disconnecting or creating a duplicate connection. In-app warnings indicate an error, no successful sync, or a last success older than 36 hours. Times display in US Central time. Run `python -m scripts.plaid_reconnect_test` for isolated checks.

After a successful LL Plaid sync, an optional bridge can upsert eligible transactions to the configured Luxe Legacy downstream service. The bridge is a no-op when either environment variable is absent. It accepts only non-empty Plaid transaction IDs that are already free of surrounding whitespace, withholds every row in an ambiguous duplicate-key group while continuing unrelated valid rows, and explicitly uses `plaid_transaction_id` as the downstream conflict target. It never changes the Ledger databases' source-of-truth role.

## Deployment and operations

Production uses `fly.toml`, a persistent `/data` volume, and Gunicorn on internal port 8080. The demo uses `fly.demo.toml`, its own app and volume, a separate entity override, and synthetic seed data. `scripts/seed_demo_data.py` reads the maintained Personal and BFM category domains from `categories.md`, produces deterministic same-day synthetic reseeds, and gives the Personal demo one debt-payoff goal plus one savings goal; it does not seed Luxe Legacy.

GitHub Actions currently owns two operational workflows:

- `Fly Deploy`: a push to `main` deploys the production Fly app. It uses explicit Ubuntu 24.04, read-only repository permission, non-persistent checkout credentials, immutable Node 24-compatible checkout and Fly setup action commits, pinned Fly CLI `0.4.74`, one reviewed remote-only deploy command, and a 20-minute timeout. It can also be dispatched manually.
- `Daily Plaid Sync`: runs at 09:17 UTC and calls the protected all-entity sync endpoint. It can also be dispatched manually.

Feature-branch pushes and draft PRs do not match the production deploy trigger. Merging to `main`, manually dispatching either workflow, changing Fly secrets, and invoking a Plaid sync are live side effects and require an explicitly approved work block.

The exact production deployment contract is maintained in `command-center/fly-deploy-safety-contract.md`. The standard-library checker validates both the PR-only Synthetic CI workflow and Fly Deploy workflow:

```bash
.venv/bin/python scripts/ci_safety_check.py
```

A passing safety check proves only tracked workflow structure. It does not read the Fly token or authorize a push, deployment, manual workflow action, or production access.

The application exposes `/health` for a minimal health check. The production and demo roots may also be checked by HTTP status when a confirmed verification block allows external reads.

## Operating boundaries

Safe default development and verification work uses only source code, synthetic fixtures, temporary test databases, and sanitized project-control metadata.

The following actions require explicit target-specific authorization before execution:

- Plaid link, sync, disconnect, or account changes
- GitHub Actions enable, disable, dispatch, or rerun
- Fly deploy, secret, SSH, console, restart, or production database operations
- Local/production database transfers, data cleanup, migration, or destructive demo reseeding
- Downstream Luxe Legacy writes
- Authentication, encryption, CSRF, credential, or public-route behavior changes
- Inspection or disclosure of row-level financial, payroll, credential, or upload data

When one of these boundaries is reached, stop at the exact gate and request direction. Do not work around missing credentials or broaden a documentation/testing task into a live operational action.

## Repository map

```text
web/                    Flask application, routes, templates, static assets, PWA
core/                   Database migrations and financial business logic
scripts/                Synthetic tests, demo seeding, and controlled utilities
fixtures/               Synthetic import fixtures
.github/workflows/      Production deploy and scheduled Plaid sync
command-center/         Canonical project direction, state, decisions, and dashboard
categories.md           Category/subcategory domain source of truth
run.py                  Local Flask entry point
Dockerfile              Production Gunicorn image
fly.toml                Production Fly configuration
fly.demo.toml           Demo Fly configuration
requirements.txt        Python dependencies
```

## Project control and documentation

Runway OS in `command-center/` is the source of truth for active phases, tasks, decisions, safety rules, and verified closeouts:

- `command-center/now.md` — current phase, work block, owner, blocker, and next action
- `command-center/roadmap.md` — phases and numbered task inventory
- `command-center/decisions.md` — accepted and pending direction choices
- `command-center/operating-rules.md` — durable privacy and side-effect boundaries
- `command-center/state.json` — machine-readable dashboard state
- `command-center/index.html` — generated dashboard view, not a source file

`AGENTS.md` is the canonical agent and contributor instruction source. `CLAUDE.md` is a compatibility entry point that directs Claude-based tools to the same maintained guidance. `PROJECT_KNOWLEDGE.md` and `plan.md` are concise historical notices whose full former contents remain available through Git history.

After changing command-center state, refresh and verify it with:

```bash
node command-center/scripts/refresh-dashboard.js
node command-center/scripts/health-check.js
```
