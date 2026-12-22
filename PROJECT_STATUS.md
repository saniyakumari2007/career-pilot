# CAREER PILOT — Project Status

Last Updated: 2026-12-22

## Milestone Overview

| Milestone | Status | Summary |
| --- | --- | --- |
| **M1: Foundation & Core Dashboard** | Complete | Project structure, `.venv` (Python 3.13.5), Pydantic config, SQLite (17 tables, Postgres-ready), activity logger, real-event reports, 13-page Streamlit UI, CLI entry point, Pytest suite |
| **M2: Internship Discovery Engine** | Complete | Tavily REST client, career-page classifier, NVIDIA structured extractor (anti-hallucination URL guard), Pydantic schemas, 3-state eligibility, 7-factor weighted scoring, URL/title dedup, freshness/expiry detection, mock mode, dashboard & CLI integration, 37 passing tests |
| **M3: Company & Recruiter Intelligence** | Complete | All M3 phases complete: DB foundation (19 tables), Company Intelligence Agent, Company Priority Scoring (Approach B), Recruiter Research Agent, Recruiter-Opportunity Relationship Mapping, and Streamlit Dashboard UI for Companies & Recruiters; 87/87 tests passing |
| **M4: Gmail OAuth & Email Outreach** | Pending | Official Gmail API OAuth 2.0, draft-only outreach, reply tracking, approval gate |
| **M5: LinkedIn Networking Assistant** | Pending | Public profile records, personalized draft notes, no-scraping compliance |
| **M6: Applications, Resume & Skill Gap** | Pending | Application prep/tracking, PDF resume parsing/versioning/ATS review, skill demand reports |
| **M7: Interview Prep & Market Intelligence** | Pending | Role-specific technical Q&A/mock tracking, monthly verified-vs-predicted reports |
| **M8: LangGraph & Background Scheduler** | Pending | Career Manager orchestration across all 10 agents, APScheduler, retry/recovery |
| **M9: Full QA, Security & Cloud Prep** | Pending | End-to-end tests, security audit, Docker/PostgreSQL deployment guide |

## Live Verification Snapshot (Milestone 3 Complete)
- Database tables verified: **19 / 19** (`PRAGMA integrity_check`: `ok`)
- Automated tests: **87 / 87 passed** (including empty & populated Streamlit `AppTest` checks for Overview, Opportunities, Companies, and Recruiters)
- Dashboard pages active: **7 / 13** (Overview, Internship Opportunities, Company Intelligence, Recruiter Database, Activity History, Reports, Settings) + 6 M4–M7 milestone pages
- Live external API status: **Not yet verified against real external Tavily/NVIDIA endpoints** (`.env` absent; mocked HTTP & offline fixtures used)
- Next milestone: **Milestone 4 (Gmail OAuth & Email Outreach)**
