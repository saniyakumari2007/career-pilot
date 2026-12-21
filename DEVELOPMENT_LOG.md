# CAREER PILOT — Development Log

## 2026-12-21 — Architecture Planning & Milestone 1

### Completed
- Inspected workspace and local Python installations; selected **Python 3.13.5** over Python 3.14.6 for broad ML/AI wheel compatibility and preinstalled Streamlit/LangGraph/Pandas support.
- Created project virtual environment `.venv` (`--system-site-packages`) and installed `pydantic-settings 2.16.4`, `SQLAlchemy 2.1.10`, and `pytest 9.2.0`.
- Designed full system architecture, threat/challenge mitigations, required API credential inventory, 9-milestone roadmap, and folder structure before writing code.
- Implemented Milestone 1 foundation:
  - `.gitignore`, `.env.example`, `.streamlit/config.toml`, `requirements.txt`
  - `app/utils/security.py` — secret masking, regex/explicit secret redaction, URL normalization, safe HTTP link check, deterministic SHA-256 deduplication hashing
  - `app/config/settings.py` & `app/config/defaults.py` — typed env config and initial VIT-AP / GENESIS / May–June 2027 user profile
  - `app/database/` — SQLAlchemy 2.0 base, session manager (SQLite WAL + `foreign_keys=ON`, PostgreSQL-portable URL), 17 tables (16 core domain tables + `system_state`), and typed repositories (`profile_repo`, `activity_repo`, `overview_repo`)
  - `app/logging_system/` — secret-redacting rotating file logger, `ActivityLogger`, and factual Daily/Weekly/Monthly report generators using timezone-aware UTC bounds (`Asia/Kolkata` local calendar dates)
  - `app/agents/` — metadata registry for Career Manager + 10 specialized agents and persistent pause check
  - `app/dashboard/` — modern SaaS multipage Streamlit dashboard (all 13 required pages; live Overview, Activity History & Approvals, Reports, and Settings/Profile)
  - `main.py` — unified CLI entry point (`init-db`, `status`, `report`, `dashboard`)
- Added Pytest suite covering config, security, database schema/constraints/dedup/restart persistence, activity logging/reporting/approvals, and dashboard smoke test.

### Verification Results
- `pytest` (15 core tests): **15 passed** (1.72s).
- `main.py init-db`: Created & verified all **17 tables**, seeded default profile & flags, logged execution record.
- `main.py status` & `main.py report`: Verified strictly factual DB-backed KPIs and exact `CAREER PILOT — DAILY REPORT` output.
- Dashboard smoke test (`tests/test_dashboard_smoke.py`): **1 passed** (9.16s, zero runtime exceptions).
- Live Streamlit HTTP server probe (`/_stcore/health` on `127.0.0.1:8509`): **HTTP 200 `ok`**.

### Next Steps
- Milestone 2: Internship Discovery Engine (official career page search, extraction, eligibility verification, weighted relevance scoring, deduplication).

## 2026-12-21 — Milestone 2: Internship Discovery Engine

### Completed
- Built modular `app/services/discovery/` package without altering Milestone 1 database schema:
  - `schemas.py` — Pydantic v2 models (`SearchResult`, `CareerPageCandidate`, `ExtractedOpportunity`, `EligibilityEvaluation`, `ScoreBreakdown`, `FreshnessAssessment`, `ProcessedOpportunity`, `DiscoveryRunResult`)
  - `http_utils.py` — Thread-safe `RateLimiter`, bounded `retry_with_backoff` (respecting `Retry-After`), restricted-domain blocklist (LinkedIn/Instagram/Facebook/X), and cached `robots.txt` checker
  - `tavily_client.py` — Tavily REST API client (`httpx`), secret-redacted errors, explicit `MissingCredentialError`
  - `career_page_finder.py` — Classifies government research, academic institutions, official ATS/company pages, verified portals, and noise; finds official career pages via Tavily
  - `nvidia_extractor.py` — NVIDIA API (OpenAI-compatible) structured JSON extractor with strict anti-fabrication prompt, URL provenance guard (rejects hallucinated apply URLs), unparseable-date handling, and conservative heuristic fallback on malformed JSON
  - `eligibility.py` — Conservative 3-state eligibility check (`eligible`, `ineligible`, `needs_verification`); never assumes eligibility
  - `scoring.py` — Weighted 0–100 relevance scoring across all 7 required criteria (technical 30, eligibility 15, duration 15, location 15, stipend 10, career growth 10, deadline 5)
  - `deduplication.py` — Canonical URL normalization, SHA-256 `dedup_key`, and noise-stripped token Jaccard near-duplicate detection
  - `freshness.py` — Deadline expiry & verification staleness detector (`active`, `expiring_soon`, `expired`, `stale`, `unknown_deadline`)
  - `mock_provider.py` — Clearly labeled `[MOCK TEST DATA]` offline fixtures on `example.test` domains
  - `pipeline.py` — `InternshipDiscoveryEngine` coordinating pause check, search, extraction, evaluation, dedup, DB save, and `ActivityLogger` audit trail (strictly zero silent fallback from live to mock)
- Added `app/database/repositories/opportunity_repo.py` for deduplicated insert, filtering, sorting, pagination, status updates, and deletion.
- Added minimal additive discovery tuning settings in `app/config/settings.py` and `.env.example`, and marked `internship_discovery` as `Active (M2)` in `app/agents/registry.py`.
- Upgraded `app/dashboard/pages/opportunities.py` into a full live discovery & verification workspace (KPIs, Live/Mock discovery runner, filters, score breakdown, source/apply links, uncertainty notes, status editing, delete).
- Added `python main.py discover [--mock] [--query ...] [--max-results N]` CLI subcommand.
- Bug caught & fixed during testing: `is_probable_duplicate()` in `deduplication.py` now strips generic title noise (`2027`, `Noida`, etc.) before computing Jaccard similarity.

### Verification Results
- Full Pytest suite (`tests/test_discovery_unit.py`, `tests/test_discovery_pipeline.py`, plus all M1 tests & dashboard smoke tests): **37 passed**.
- Note: Live Tavily and NVIDIA API endpoints have **not** been called against real credentials yet; HTTP interactions were tested via `httpx.MockTransport` and explicit `--mock` fixtures.
