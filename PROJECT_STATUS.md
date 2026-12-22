# CAREER PILOT — Project Status

Last Updated: 2026-12-22

## Milestone Overview

| Milestone | Status | Summary |
| --- | --- | --- |
| **M1: Foundation & Core Dashboard** | Complete | Project structure, `.venv` (Python 3.13.5), Pydantic config, SQLite (17 tables, Postgres-ready), activity logger, real-event reports, 13-page Streamlit UI, CLI entry point, Pytest suite |
| **M2: Internship Discovery Engine** | Complete | Tavily REST client, career-page classifier, NVIDIA structured extractor (anti-hallucination URL guard), Pydantic schemas, 3-state eligibility, 7-factor weighted scoring, URL/title dedup, freshness/expiry detection, mock mode, dashboard & CLI integration, 37 passing tests |
| **M3: Company & Recruiter Intelligence** | In Progress (Phase 2 Complete) | Phase 1 audit + Phase 2 DB foundation complete: additive `ensure_m3_columns()` migration, 18 tables (`company_research_history` added), `company_repo`, `recruiter_repo`, `company_research_repo`, 47/47 tests passing. Phases 3–7 (agents, scoring, UI) pending |
| **M4: Gmail OAuth & Email Outreach** | Pending | Official Gmail API OAuth 2.0, draft-only outreach, reply tracking, approval gate |
| **M5: LinkedIn Networking Assistant** | Pending | Public profile records, personalized draft notes, no-scraping compliance |
| **M6: Applications, Resume & Skill Gap** | Pending | Application prep/tracking, PDF resume parsing/versioning/ATS review, skill demand reports |
| **M7: Interview Prep & Market Intelligence** | Pending | Role-specific technical Q&A/mock tracking, monthly verified-vs-predicted reports |
| **M8: LangGraph & Background Scheduler** | Pending | Career Manager orchestration across all 10 agents, APScheduler, retry/recovery |
| **M9: Full QA, Security & Cloud Prep** | Pending | End-to-end tests, security audit, Docker/PostgreSQL deployment guide |

## Live Verification Snapshot (Milestone 3 — Phase 2)
- Database tables verified: **18 / 18** (`companies`: 31 cols, `recruiters`: 20 cols, plus `company_research_history`)
- Automated tests: **47 / 47 passed** (37 existing M1/M2 + 10 new M3 migration & repository tests)
- Dashboard pages active: **5 / 13** (Overview, Internship Opportunities, Activity History, Reports, Settings) + 8 M3–M7 pages (Companies & Recruiters UI scheduled for Phase 7)
- Live discovery/research status: **Not yet verified against real external Tavily/NVIDIA endpoints** (`.env` absent; mocked HTTP & offline fixtures used)
- Next step: **Milestone 3, Phase 3 (Company Intelligence Agent)**
