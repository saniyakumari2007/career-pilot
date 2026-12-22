# CAREER PILOT

**Autonomous AI-Powered Personal Career Management System**

CAREER PILOT is a persistent, multi-agent personal career assistant built around a human-in-the-loop safety model. It is designed to help manage internship discovery, company research, networking preparation, application tracking, resume analysis, skill gap intelligence, and interview preparation.

> **Current Stage:** Milestone 3 Complete (Company Intelligence, Priority Scoring, Recruiter Research, Relationship Mapping & Streamlit Dashboard Integration)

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

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## Architecture Summary
- **Configuration:** `app/config/settings.py` (Pydantic Settings, `.env` loading, secret masking) & `app/config/defaults.py`
- **Database:** `app/database/` (SQLAlchemy 2.0, SQLite with WAL + `PRAGMA foreign_keys=ON`, clean PostgreSQL migration path via `DATABASE_URL`). Contains **18 tables** (`company_research_history` added in M3 Phase 2) with idempotent additive migrations in `app/database/migrations.py` (`ensure_m3_columns(engine)` invoked automatically by `python main.py init-db`). Backups are stored in gitignored `data/backups/`.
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
