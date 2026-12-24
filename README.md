# CAREER PILOT

**Autonomous AI-Powered Personal Career Management System**

CAREER PILOT is a persistent, multi-agent personal career assistant built around a human-in-the-loop safety model. It is designed to help manage internship discovery, company research, networking preparation, application tracking, resume analysis, skill gap intelligence, and interview preparation.

> **Current Stage:** Milestone 10 Complete — Production Readiness, Security, Docker/PostgreSQL Deployment & End-to-End Validation

## Target User Profile (Editable via Dashboard)
- **Degree / University:** B.Tech Computer Science Engineering, VIT-AP University
- **Academic Year:** Second year (progressing towards third year) · CGPA 9.0 (first-year)
- **Primary Interests:** Generative AI, Agentic AI, ML, LLMs, RAG, NLP, Python, Software Engineering
- **Flagship Project:** GENESIS (multi-agent scientific discovery and research auditing system)
- **Leadership:** Co-Lead of Generative AI in a university club
- **Internship Target:** May–June 2027 (exactly 2 months preferred)
- **Location Priority:** Noida → Delhi NCR → Remote within India → High-value Indian locations

## Quick Start (Windows PowerShell)

```powershell
# 1. Activate the virtual environment
.\.venv\Scripts\Activate.ps1

# 2. (Optional) Copy environment template
Copy-Item .env.example .env

# 3. Initialize the SQLite database & seed default profile
python main.py init-db

# 4. Check live system status
python main.py status

# 5. Generate & persist today's daily activity report
python main.py report

# 6. Run internship discovery (mock mode requires no API keys)
python main.py discover --mock

# 7. Run live discovery (requires TAVILY_API_KEY and NVIDIA_API_KEY in .env)
python main.py discover --query "Generative AI internship Noida May June 2027" --max-results 5

# 8. Launch the Streamlit dashboard
python main.py dashboard
```

## Milestone 2 API Configuration (`.env`)
```env
TAVILY_API_KEY=tvly-...
NVIDIA_API_KEY=nvapi-...
NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1
NVIDIA_MODEL=meta/llama-3.3-70b-instruct
```
Live discovery fails explicitly without fabricating data when keys are missing. Use `--mock` (or Mock Mode in the dashboard) for clearly labeled offline test fixtures on `example.test` domains.

## Milestone 4: Gmail OAuth 2.0 Setup (Google Cloud Console)
1. Open Google Cloud Console → create/select a project → enable the **Gmail API**.
2. Configure **OAuth consent screen** (External / Testing, add your Gmail address as a Test User) with minimum scopes:
   - `https://www.googleapis.com/auth/gmail.readonly`
   - `https://www.googleapis.com/auth/gmail.compose`
   *(CAREER PILOT intentionally never requests `gmail.send` and never sends emails automatically.)*
3. Create **OAuth 2.0 Client ID** (Application type: **Desktop app**) and download the JSON file to `.secrets/gmail_credentials.json` (gitignored).
4. Set in `.env` (optional if using default `.secrets/` paths):
   ```env
   GMAIL_CREDENTIALS_FILE=.secrets/gmail_credentials.json
   GMAIL_TOKEN_FILE=.secrets/gmail_token.json
   ```
5. Launch `python main.py dashboard`, open **Email Drafts → Gmail Connection**, and click **Connect Gmail (OAuth 2.0)**. Token refreshes and disconnects are handled safely without exposing tokens in logs or the UI.

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## Architecture Summary
- **Configuration:** `app/config/settings.py` (Pydantic Settings, `.env` loading, secret masking) & `app/config/defaults.py`
- **Database:** `app/database/` (SQLAlchemy 2.0, SQLite with WAL + `PRAGMA foreign_keys=ON`, clean PostgreSQL migration path via `DATABASE_URL`). Contains **31 tables** (`workflow_executions`, `workflow_node_executions`, `scheduler_jobs`, `scheduler_execution_history` added in M9) with idempotent additive migrations in `app/database/migrations.py` (`ensure_m3_columns` through `ensure_m9_tables` invoked automatically by `python main.py init-db`). Backups and uploaded resumes are stored in gitignored `data/backups/` and `data/resumes/`.
- **LangGraph & APScheduler (Milestone 9):** `app/agents/langgraph_manager.py` & `app/services/scheduler_service.py` — `CareerManagerGraph` (`StateGraph` coordinating M2–M8 services with durable checkpoints, conditional routing, pause/resume/cancel/retry, and approval gating) and singleton `CareerPilotScheduler` (`Asia/Kolkata` timezone, 7 configurable cron jobs).

```
User Dashboard -> Career Manager -> LangGraph StateGraph -> Existing Agents (M2-M8) -> SQLite/PostgreSQL & External Research -> Reports & Approvals
```
- **Interview Prep & Market Intelligence (Milestone 8):** `app/services/interview_prep/` & `app/services/market_intelligence/` — 9-category grounded question generation, 13-topic Java DSA catalog (with practice-note completion guard), 6-criterion text mock interview evaluation, realistic daily/weekly prep roadmaps, and sample-size-aware weekly/monthly market reports.
- **Resume Intelligence & Skill Gap (Milestone 7):** `app/services/resume_intelligence/` & `app/services/skill_gap/` — `pypdf` multi-page PDF parsing with scanned-PDF detection and manual correction, version history & comparison, 10-dimension quality review, transparent heuristic ATS checks (explicitly not a proprietary ATS algorithm), M6 application reassessment preserving historical snapshots, and evidence-based skill gap classification with learning roadmaps.
- **Application Assistant (Milestone 6):** `app/services/application_assistant/` & `app/database/repositories/application_repo.py` — conservative eligibility verification (`Eligible` / `Ineligible` / `Needs Verification`), resume-to-opportunity matching, grounded cover letter & form field preparation, document checklist, `Asia/Kolkata` deadline monitoring (`APPLICATION_REMINDER_DAYS=7,3,1,0`), and explicit approval/manual-submission safeguards.
- **LinkedIn Networking (Milestone 5):** `app/services/linkedin_networking/` & `app/database/repositories/networking_repo.py` — compliance-first public contact discovery (no LinkedIn scraping/login/CAPTCHA bypass), deterministic 0–100 relevance scoring (never rewards seniority alone), grounded message drafting (configurable `LINKEDIN_CONNECTION_NOTE_MAX_CHARS=300` & `LINKEDIN_MESSAGE_MAX_CHARS=1200`), and manual-send/follow-up tracking (`LINKEDIN_FOLLOWUP_INTERVAL_DAYS=7`).
- **Logging & Reports:** `app/logging_system/` (rotating file logger with secret redaction, `ActivityLogger`, factual Daily/Weekly/Monthly reports persisted in SQLite).
- **Dashboard:** `app/dashboard/` (13-page Streamlit multipage SaaS UI using `st.navigation`).
- **Multi-Agent Layer:** `app/agents/` (registry for Career Manager + 10 specialized agents; LangGraph orchestration lands in Milestone 8).

## Security & Safeguards
- No API keys hardcoded; all secrets load from environment variables and are redacted in logs and UI summaries.
- `OUTBOUND_ACTIONS_ENABLED=false` by default.
- Explicit user approval required for emails, LinkedIn drafts, applications, and resume modifications.
- Global persistent pause/stop switch in Overview Dashboard and Settings (`system_state.system_paused`).
- Zero LinkedIn scraping, zero CAPTCHA bypass, zero password storage.

## Documentation
- [DEVELOPMENT_LOG.md](DEVELOPMENT_LOG.md) — Chronological engineering log
- [PROJECT_STATUS.md](PROJECT_STATUS.md) — Live milestone checklist & remaining work
- [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md) — Local & Docker Compose (PostgreSQL + Dashboard + Worker) deployment
- [SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md) — Data boundaries, auth & upload protections
- [API_SETUP_GUIDE.md](API_SETUP_GUIDE.md) — Tavily, NVIDIA & Gmail OAuth 2.0 setup
- [BACKUP_AND_RECOVERY.md](BACKUP_AND_RECOVERY.md) — Verified SQLite & PostgreSQL backup/restore
- [OPERATIONS_GUIDE.md](OPERATIONS_GUIDE.md) — Daily CLI, workflow & worker operations
- [COST_AND_FREE_TIER_GUIDE.md](COST_AND_FREE_TIER_GUIDE.md) — ₹0 local-first & free-tier quota guardrails
