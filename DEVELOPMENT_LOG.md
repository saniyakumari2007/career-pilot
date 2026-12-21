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
