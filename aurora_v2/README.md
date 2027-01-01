# AURORA — institutional decision, suitability, risk and audit layer (in progress)

[![ci](https://github.com/blindmoon2020/AURORA_PROJECT/actions/workflows/ci.yml/badge.svg?branch=aurora-v2)](https://github.com/blindmoon2020/AURORA_PROJECT/actions/workflows/ci.yml)

AURORA is an in-progress Python platform for explainable, auditable investment decisions. It combines a multi-asset market/analysis core, named allocation models, risk gates, suitability/psychometrics governance, a client web/API surface and hash-chained evidence ledgers.

It is **not** a production SaaS, a licensed investment adviser, a custodian or a proven-profitable trading system. The canonical status, numbers and gap register live in [`docs/FULL_AUDIT_2026-12-30.md`](docs/FULL_AUDIT_2026-12-30.md).

**Snapshot basis:** branch `aurora-v2` at commit `03ffa4d` (30 December 2026); audit and README reconciliation published 31 December 2026.

## Status at a glance

| | |
| --- | --- |
| CI on Linux / Python 3.10, 3.11, 3.12 | **green** — run `52689462558` on `03ffa4d` (`unittest discover` + two smoke/guard backtests) |
| Local run on Windows / Python 3.15.2 | **base snapshot 03ffa4d: 1,306 tests with 2 failures, 13 errors, 3 skipped; this docs branch: 1,307 tests with the same outcome** — annotation rendering mismatch (`Optional` vs `|`) in the committed contract, `0o600` mode assertion on Windows, SQLite temp-file locks in teardown, and missing `bash` for one mobile build test. Do not claim "green everywhere" until these are fixed |
| Executable engineering progress (weighted audit rubric) | **56.5%** |
| Production readiness (weighted audit rubric) | **26.9%** |
| Gate V1 (proven edge) | **0 of 7 conditions** — no strategy has a proven edge |
| Real capital at risk | **zero** — paper/manual-ticket only; no live broker connection |
| Runtime dependencies | core is stdlib-only (`requirements.txt` is intentionally empty); optional `cryptography` is required only for the AES vault and is **not** installed by the default image |
| License file in repository | **none** — the previous README's MIT claim was not backed by a `LICENSE` file; legal status needs owner sign-off |

### Seven-domain scorecard (30 December 2026 audit)

| Domain | Weight | Engineering progress | Production readiness | One-line verdict |
| --- | ---: | ---: | ---: | --- |
| Software engineering | 20% | 70% | 35% | Modular, tested core; docs debt, dead code, no E2E/load tests |
| Web & mobile app | 12% | 57% | 28% | Real PWA/portal; no native app, WCAG or browser tests |
| Computer infrastructure | 14% | 48% | 20% | Good Docker/CI; single-node SQLite, no backup/restore/scale/alerting |
| Data security & customer privacy | 16% | 49% | 22% | Good code controls; encryption-at-rest not wired to primary storage |
| Authentication | 10% | 59% | 38% | PBKDF2, durable sessions, real TOTP; no Passkey/SSO/recovery or real KYC |
| Psychology | 8% | 58% | 20% | 24-item/6-dimension instrument with consent and review gate; zero statistical validation |
| Wealth / investment management | 20% | 53% | 24% | Models, risk and backtests exist; no proven edge, licensed data or live broker |

The rubric, per-criterion weights and honest limitations are in [`docs/FULL_AUDIT_2026-12-30.md`](docs/FULL_AUDIT_2026-12-30.md). These percentages are expert judgement against explicit criteria, not a legal-compliance or profitability measure.

## What is actually in this snapshot

- **201** Python files in `aurora/` (24,598 lines); **95** test files, **269** test classes, **1,306** test methods at snapshot `03ffa4d` (**1,307** after this PR's regression test); **48** Markdown docs; **37** scripts; **38,870** total Python lines across package/tests/scripts.
- **57** contract modules and **265** protected members committed in `docs/core_contract.json` (live public surface has 268 members — three permitted additions not yet written back to the contract file).
- **335** instruments across **12** asset classes and **25** venues; **11** UI locales; **7** allocation models in **9** input currencies; **6** review cadences.
- **Psychometrics v2.1:** 24 canonical items in 6 dimensions plus 12 life items in 4 dimensions; the 12 life items are not yet wired into the canonical assessment/proposal path. Five pre-declared segments; output is always `validated=False`.
- **41** reference platforms in the internal self-assessment matrix (6 adopted, 12 partial, 6 planned, 10 access-dependent, 7 rejected) — an internal capability map, not independent market research.
- **Recent merged work:** PR #1 psychometrics hardening (`36396b91`), PR #2 suitability governance (`26f048e2`), PR #3 onboarding suitability precheck API (`80cf6f51`), PR #4 durable append-only SQLite suitability ledger with fail-closed HTTP wiring (`03ffa4d8`).

## Start here

| Document | What it answers |
| --- | --- |
| [`docs/FULL_AUDIT_2026-12-30.md`](docs/FULL_AUDIT_2026-12-30.md) | Full audit: method, counts, seven-domain scores, gaps, remaining work, roadmap and stop rules (Persian) |
| [`docs/STATUS.md`](docs/STATUS.md) | Generated snapshot numbers: discovered tests, instruments, venues, locales, models, references |
| [`docs/PROGRESS.md`](docs/PROGRESS.md) | Symbol-existence checklist (14 of 15 = 93.3%); it measures symbol presence only, **not** security or production readiness |
| [`docs/SUITABILITY_GOVERNANCE.md`](docs/SUITABILITY_GOVERNANCE.md) | Suitability policy/consent/evidence gate and durable append-only ledger; explicit limitations |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Security policy and reconciled current status of controls |
| [`docs/DONOR_PROVENANCE.md`](docs/DONOR_PROVENANCE.md) | Donor repositories, permission records and provenance rules |
| [`docs/DECISIONS_LOG.md`](docs/DECISIONS_LOG.md) · [`docs/BENCHMARK_41.md`](docs/BENCHMARK_41.md) | Recorded decisions and the internal 41-reference self-assessment |

## Verify it yourself

Python 3.10+ is required; CI runs 3.10, 3.11 and 3.12. No third-party package is needed for the core.

```bash
cd aurora_v2

# Full stdlib test suite (1,307 tests on this PR branch; snapshot 03ffa4d had 1,306)
python -m unittest discover -s tests -t . -v

# The two backtests CI runs
python scripts/run_backtest.py --data synthetic --candles 5000 --seed 7
python scripts/run_backtest.py --candles 3000 --seed 3 --dna strategies/ema_cross_eurusd.json

# Core contract check (green on Python 3.10-3.12; Python 3.15 renders Optional[X] as X | None)
python -m aurora.core_contract

# Local server: SQLite at aurora.db, durability ledger beside it
python -m aurora.web.server --port 8000
```

On Python 3.10–3.12 (the CI matrix) the suite and contract check are green. On Python 3.15/Windows the suite reports the 2 failures and 13 errors listed above; see the audit for the exact test names and causes.

### Docker

```bash
cd aurora_v2
docker build -t aurora .
docker run --rm -p 8000:8000 -v aurora_data:/data aurora
```

The image runs as non-root UID 10001, exposes `/healthz`, and stores SQLite under `/data` (`AURORA_DB`). It does **not** include `cryptography`, so `aurora.saas.vault` fails closed by design. Render's free blueprint stores data in `/tmp` and is demo-only; Render paid and `fly.toml` mount a persistent disk. Automated backup, restore drills, HA, KMS and alerting are not implemented.

## Architecture

```
data → analysis → decision/advice → risk → execution → ledger/audit
  │        │             │            │         │            │
  │        │             │            │         │            └─ decision journal, hash-chained suitability ledger
  │        │             │            │         └─ PaperBroker, ManualTicketBroker, order state/reconciliation
  │        │             │            └─ unified gate, historical VaR/ES, crisis scenarios, brakes, position caps
  │        │             └─ psychometrics + suitability + named allocation models + periodic review
  │        └─ technical, fundamental, macro, factors, composite weighting
  └─ data adapters (Yahoo/FRED/EDGAR/CSV/…) with SQLite cache and validation
```

| Area | Modules under `aurora/` | Status notes |
| --- | --- | --- |
| Core & contracts | `core/`, `core_contract.py`, `governance/` | Backtest, stats, model cards, status/progress/benchmark reports |
| Data & analysis | `data/`, `analysis/`, `signals/`, `research/`, `validation/` | 19 data modules; free adapters and CSV; no licensed survivorship-free panel |
| Advice, portfolio & risk | `advice/`, `portfolio/`, `risk/`, `advisory/` | 7 models, balance sheet, review cadences, historical VaR/ES, scenarios, brakes |
| Execution & journal | `execution/`, `journal/`, `monitoring/` | Paper/manual tickets and reconciliation only; no live broker wiring |
| Suitability & governance | `institutional/suitability_governance.py`, `institutional/suitability_store.py`, `saas/kyc.py` | Durable SQLite append-only ledger per `(tenant, assessment_id)`; precheck required only at `/api/suitability/precheck` |
| SaaS & security | `saas/auth_store.py`, `saas/auth.py`, `saas/customer_data.py`, `privacy.py`, `security.py`, `saas/vault.py` | `AuthStore` is durable production path; `auth.py` is the legacy in-memory service; AES vault is optional and not wired to the primary DB |
| Web & mobile | `web/`, `../site/`, `../mobile/capacitor/` | Pure router `app.handle`, thin `server.py`, portal/dashboard/journal, PWA assets; Capacitor shell only, no built/signed APK/IPA |
| Jurisdiction | `jurisdiction/` | Iran + global calendars, Decimal money, identifiers, market regimes |

**Valid server entry point:** `python -m aurora.web.server` from `aurora_v2/` (or `python main.py` from the repository root). The old prototypes `run_aurora.py` and `aurora_v2/main.py` are stale/broken and must not be used; archiving them is open P0-03 work.

## Security and data-protection posture

Implemented and tested in code:

- PBKDF2-HMAC-SHA256 password hashing (260,000 rounds, per-user salt, constant-time comparison) and uniform failure response for unknown user/wrong password.
- Durable SQLite sessions storing only SHA-256 hashes of random tokens, with expiry, revocation, rotation, and HttpOnly / SameSite=Strict cookies (Secure on HTTPS).
- TOTP (6 digits, 30 s, ±1 step, replay-step rejection) enforced at login by `AuthStore`; account lock after 5 failures for 15 minutes.
- Security headers (CSP, X-Frame-Options, nosniff, Referrer-Policy, Permissions-Policy, no-store), 64 KB body cap before parsing, 60 req/min in-process rate limiter.
- Redaction and HMAC pseudonymisation (fail-closed without key), field classification (unknown fields treated as confidential), hash-chained audit journal.
- Fail-closed suitability precheck at `POST /api/suitability/precheck` and a durable append-only SQLite ledger with hash chain, `BEFORE UPDATE/DELETE` triggers, checkpoints and HTTP 409/503 on conflict/corruption.
- Optional AES-256-GCM field vault (`saas/vault.py`) that refuses to operate without `cryptography` and a valid `AURORA_VAULT_KEY`.

Open gaps (do not claim these as done):

- Primary SQLite database and `users.totp_secret` are plaintext; the AES vault is not wired into the main store or backups.
- No Postgres/RLS, no real multi-tenancy in the primary DB; SQLite has a single writer.
- `/api/proposal` and allocation are not yet forced through the suitability gate; ledger has no digital signature, trusted timestamp, external anchor or authenticated reviewer identity.
- KYC is deterministic checks only (national-ID checksum, card Luhn, IBAN shape, age, document expiry); sanctions/PEP/document/liveness providers are not connected and screening returns `unavailable`, never green.
- No Passkey/WebAuthn, SSO/OIDC/SAML, recovery codes, admin RBAC or admin MFA enforcement; legacy in-memory `AuthService` still exists alongside `AuthStore`.
- No DSAR export/delete workflow, automated retention, DPIA, SIEM/alerting, on-call runbook, independent penetration test, SAST/DAST or dependency/image scanning. Rate limiting is in-process only.
- Known code/docs debt: OpenAPI diverges from the router; `saas/db_security_bridge.py` imports a non-existent module; duplicate legacy psychology/auth paths remain.

## Client journey and HTTP surface

- Canonical assessment: `GET /api/assessment` (24 items / 6 dimensions, consent required, complete answers only, `validated=False`), `POST /api/assess`.
- Identity precheck: `POST /api/identity` (deterministic checks only).
- Suitability precheck: `POST /api/suitability/precheck` (gate + durable ledger; 409 conflict, 503 corrupted ledger).
- Proposal: `POST /api/proposal` (7 models, 9 currencies, 335 instruments; **not yet gated by suitability**).
- Risk/reporting: `POST /api/risk`, `POST /api/report`, `POST /api/balance-sheet`, `GET /api/model-cards`, `POST /api/order`, `POST /api/drift`.
- Accounts/MFA: `/api/register`, `/api/login`, `/api/logout`, `/api/mfa/enroll|confirm|disable`; portal `/app` requires the HttpOnly cookie.
- Legacy/retired: `/api/questionnaire` returns `410`; `/api/onboard` and `/api/rebalance` are deprecated with `Deprecation` headers and are not the canonical journey. The 12 life items are not yet wired to the canonical API.
- `openapi.json` declares 18 routes but has known divergences (`/api/languages` auth, `/api/portfolio`, `/api/i18n`).

## Remaining work and roadmap (summary)

Priority order: **(1) cybersecurity, customer/data protection and authentication; (2) psychology-aligned risk and portfolio design; (3) best technical/fundamental analysis on licensed, trustworthy data.**

| Step | Scope | Exit gate |
| --- | --- | --- |
| 0. Truth & hygiene (1–2 weeks) | Reconcile README/STATUS/PROGRESS/SECURITY (this docs PR starts it), add `LICENSE`/ownership decision, remove dead code and parallel legacy paths, fix Python 3.15/Windows test issues | No conflicting numbers, one entry point, owner-approved license file, CI green |
| 1. Mandatory suitability + real crypto + reviewer identity (2–4 weeks) | Force `/api/proposal` and allocation through the gate; AES at rest for primary DB/TOTP secret/ledger/backups; key rotation; external anchor + trusted timestamp; RBAC/SSO/MFA for reviewers | Negative tests: no proposal without policy/consent/verified evidence; no plaintext PII; tamper/truncation detected with external anchor |
| 2. Production data platform (3–5 weeks) | Postgres + RLS, real multi-tenancy, distributed rate limiting, backup/restore drill, metrics/alerting/SIEM, on-call runbook, independent pentest, SAST/DAST/dependency/image scanning | Tenant-isolation tests, successful restore drill, alert fired on test event, pentest report with zero P0, 100+ user load test |
| 3. Web/mobile maturity (3–4 weeks; parallel) | Playwright E2E, WCAG 2.2 AA/contrast/keyboard/screen-reader checks, signed native app only after pilot demand | E2E + accessibility report in CI, installable signed build with device tests |
| 4. Psychometric validation (8–16+ weeks; parallel research) | Wire 12 life items; reliability (α/ω), test–retest, factor structure, Persian norms, convergent validity; retire legacy tools | Published validation report with adequate N; `validated=True` only after publication |
| 5. Licensed data + broker pilot + Gate V1/V2 (8–24+ weeks; external/budget) | Licensed survivorship-free panel, data-rights gate, temporal integrity; paper/broker pilot with measured slippage and statement reconciliation; pre-registered edge research | V1: OOS PF≥1.3, ≥300 OOS trades, ≥20 symbols, ≥10 years clean data, DSR≥0.95, PBO≤0.1, MinBTL satisfied; V2: 90 days or 200 paper trades with reconciled TCA |
| 6. V3/V4 only after V1+V2+legal+security | Small real capital under strict limits, then scale | Separate gate review; never before V1, V2, license and security gates |

**Stop rules:** no real capital before V1+V2+license+security; no real customer data before encryption/RLS/monitoring/backup; no `validated=True` or clinical/regulatory use before psychometric validation; until legal review/license, AURORA is a research/analytics tool only. Full details are in [`docs/FULL_AUDIT_2026-12-30.md`](docs/FULL_AUDIT_2026-12-30.md) sections 5–6.

## Provenance, license and disclaimer
## Run it on your own data

```bash
python scripts/run_backtest.py --data csv --csv path/to/EURUSD_M5.csv \
    --dna strategies/ema_cross_eurusd.json --out runs/eurusd/decisions.jsonl
```

The CSV adapter accepts `ts,open,high,low,close[,volume]` with common header
aliases and epoch or ISO timestamps.

## Add a strategy without touching the engine

Write a JSON DNA file: type, parameters, risk limits. The loader validates it,
`DnaError` explains exactly what is wrong, and the same walk-forward machinery
applies without code changes. That is the "strategy as data" idea AURORA always
claimed and did not have.

## Repository layout

```
aurora_v2/
  aurora/            the package (see Architecture)
  strategies/        DNA files; adding a variant is a JSON file
  scripts/           run_backtest.py, research.py, equity_svg.py
  tests/             64 stdlib tests
  docs/              vision, review, research reports, positioning, broker setup
  datasets/          pinned cleaned series so results are reproducible
  results/           OOS trades, equity curves, SVG charts
.github/workflows/   CI: 3 Python versions, tests, two smoke backtests
```

## Roadmap, in order, no skipping

1. swap/financing in the cost model, then a portfolio layer with correlation-aware exposure
2. a premise with an economic reason (carry, session liquidity, volatility premium), pre-registered before touching data
3. multi-symbol, 10+ year walk-forward with the trial count declared up front
4. paper execution with an order state machine and measured TCA
5. small live capital only after V1 and V2 both clear

## What is deliberately not here

No multi-agent "AI council", no self-improving architecture, no microservices, no
dashboard, no cloud. Each would add surface area without adding expectancy. The
conditions for revisiting any of them are written down in the vision document.

## For a buyer or investor

What you can verify today: the code, the tests, the two research reports, and the
fact that the system reports "no edge" about its own strategy. What does not exist
yet: a track record, live execution, measured transaction costs. Anyone pricing
this as a profitable bot today is pricing something that is not in the repository.

## Requirements and contribution

Python 3.10+. No runtime dependencies, by design: `requirements.txt` is empty and
the measured core must stay reproducible. Tests use stdlib `unittest`; CI runs them
on 3.10, 3.11 and 3.12. Architecture changes to `core`, `risk` or `execution` need
a short ADR: decision, alternatives, effect on results, rollback.

## Disclaimer

Research software. Nothing here is investment advice, and the measured results
show no proven edge. Trading foreign exchange with leverage can lose more than
the account holds.

## Decision record

Every decision taken so far, with its reason and its revision, is consolidated in
[`docs/DECISIONS_LOG.md`](docs/DECISIONS_LOG.md): asset scope (206 instruments across
9 classes), free versus keyed data sources, the verdict on each third-party site, the
LLM router policy, the security doctrine, the real cost model, the gates, and the four
core contracts nothing is allowed to break.


## پیشرفت مهندسی و ممیزی یازده‌نفره (۱ ژانویه ۲۰۲۷)

**پیشرفت مهندسی: ۷۹٪** با روش وزن‌دار و شاهد برای هر امتیاز در `docs/PROGRESS_SCORE.md`.
ممیزی یازده‌نفره و مقایسه رقابتی در `docs/PANEL_REVIEW_v2.md`.

از مخزن NEXORA سه الگوی زیرساختی پذیرفته و پیاده شد:

| الگو | فایل | تست |
| --- | --- | --- |
| Outbox تراکنشی با لیز و قرنطینه | `aurora/core/outbox.py` | ۶ تست |
| دسترسی point-in-time با `LookaheadError` | `aurora/data/point_in_time.py` | ۴ تست |
| مجوز داده، منطقه و نگهداشت | `aurora/data/entitlements.py` | ۵ تست |

| سطح تست | زمان |
| --- | --- |
| دموی زنده مشتری | اکنون |
| تست عملیاتی با داده واقعی | ۲ تا ۳ هفته |
| اجرای واقعی با پول کم | ۸ تا ۱۲ هفته، مشروط به دروازه لبه |

## ممیزی پنل هفت‌نفره (۵ دسامبر ۲۰۲۶)

ویرایش ۱.۰ در `docs/PANEL_REVIEW_v1.md`: هفت نقش حرفه‌ای، ۱۸ قابلیت مقایسه‌شده با پلتفرم‌های مرجع،
۱۵ ضعف ثبت‌شده با شاهد، و ۱۰ مرحله باقی‌مانده با گیت خروج.

| مرحله | عنوان | وضعیت |
| --- | --- | --- |
| M1 | TOTP و رمزنگاری فیلدهای حساس | بعدی |
| M2 | VaR تاریخی و سناریوهای بحران | صف |
| M3 | گزارش PDF و کارمزد واقعی | صف |
| M4 | اعتبارسنجی پرسشنامه (کرونباخ) | صف |
| M5 | دسترس‌پذیری و اپ بومی | صف |
| M6 | Postgres و میزبان پایدار | نیازمند تصمیم |
| M7 | پایش و هشدار | صف |
| M8 | اجرای واقعی سفارش | نیازمند دسترسی |
| M9 | لبه اثبات‌شده | در جریان (شبانه) |
| M10 | مجوز و امانت‌داری | بیرونی |

سایت زنده دمو: https://aurora-d70y.onrender.com

- `AURORA_PROJECT` is the sole product repository; `NEXORA` and `aurora-quant-platform` are donors only. Adaptations require a provenance row in [`docs/DONOR_PROVENANCE.md`](docs/DONOR_PROVENANCE.md), tests, and a separate PR. NEXORA's owner permission is recorded; no NEXORA code has been copied so far — only patterns re-implemented. `aurora-quant-platform` is MIT-licensed.
- **License:** no `LICENSE` file exists in this repository. The old README's MIT claim was unsupported; do not treat the code as MIT-licensed or commercially usable until the owner resolves ownership and adds a license file.
- **Disclaimer:** research software in progress. Nothing here is investment, legal or tax advice, a solicitation, or a guarantee of returns. Investing can lose principal. No real customer data or real capital has been processed.
