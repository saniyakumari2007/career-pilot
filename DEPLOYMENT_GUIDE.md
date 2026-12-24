# CAREER PILOT — Deployment Guide

## 1. Local Development (Recommended for Maximum Privacy)
```powershell
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
python main.py init-db
python main.py dashboard
```
To run the independent background scheduler alongside the dashboard:
```powershell
python worker.py
```

## 2. Docker & Docker Compose (Separated Frontend, Worker & PostgreSQL)
1. Copy `.env.example` to `.env` and set strong `POSTGRES_PASSWORD`, `DASHBOARD_AUTH_ENABLED=true`, and `DASHBOARD_PASSWORD_HASH`.
2. Build and start all services (`postgres`, `dashboard`, `worker`):
   ```bash
   docker compose up -d --build
   ```
3. Verify health:
   ```bash
   docker compose ps
   curl http://localhost:8501/_stcore/health
   ```
4. **Important Hosting Note:** Free static/serverless web hosts do not guarantee persistent background workers. Use a host supporting Docker containers + persistent volumes (or run `worker.py` locally).

## 3. Rollback Procedure
```bash
git checkout <previous-commit-hash>
docker compose up -d --build
```
Restore database backup before restarting if schema changed.
