# CAREER PILOT — Project Status

Last Updated: 2026-12-21

## Milestone Overview

| Milestone | Status | Summary |
| --- | --- | --- |
| **M1: Foundation & Core Dashboard** | Complete | Project structure, `.venv` (Python 3.13.5), Pydantic config, SQLite (17 tables, Postgres-ready), activity logger, real-event reports, 13-page Streamlit UI, CLI entry point, Pytest suite |
| **M2: Internship Discovery Engine** | Pending | Web/portal search, JD/eligibility extraction, weighted scoring, deduplication |
| **M3: Company & Recruiter Intelligence** | Pending | Permanent company DB with freshness caching, public recruiter catalog, source verification |
| **M4: Gmail OAuth & Email Outreach** | Pending | Official Gmail API OAuth 2.0, draft-only outreach, reply tracking, approval gate |
| **M5: LinkedIn Networking Assistant** | Pending | Public profile records, personalized draft notes, no-scraping compliance |
| **M6: Applications, Resume & Skill Gap** | Pending | Application prep/tracking, PDF resume parsing/versioning/ATS review, skill demand reports |
| **M7: Interview Prep & Market Intelligence** | Pending | Role-specific technical Q&A/mock tracking, monthly verified-vs-predicted reports |
| **M8: LangGraph & Background Scheduler** | Pending | Career Manager orchestration across all 10 agents, APScheduler, retry/recovery |
| **M9: Full QA, Security & Cloud Prep** | Pending | End-to-end tests, security audit, Docker/PostgreSQL deployment guide |

## Live Verification Snapshot (Milestone 1)
- Database tables verified: **17 / 17** (`user_profiles`, `companies`, `opportunities`, `recruiters`, `networking_history`, `applications`, `email_records`, `resume_versions`, `skills`, `tasks`, `agent_executions`, `error_logs`, `daily_activity_logs`, `weekly_reports`, `monthly_reports`, `approval_requests`, `system_state`)
- Dashboard pages wired: **13 / 13** (4 live data pages + 9 honest milestone-ready pages with live table counts)
- Required API keys for M1: **None**
- Next API keys needed (M2): `NVIDIA_API_KEY` (primary), optional `GROQ_API_KEY`, and `TAVILY_API_KEY` or `SERPER_API_KEY` for live discovery.
