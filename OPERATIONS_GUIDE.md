# CAREER PILOT — Operations Guide

## Daily CLI Commands
- `python main.py init-db` — Idempotently verify all 31 tables and seed defaults.
- `python main.py status` — Print DB, pause state, and execution counts.
- `python main.py report` — Generate and persist today's factual daily report.
- `python main.py discover --mock` — Run offline mock discovery.
- `python main.py workflow-run daily` — Run the LangGraph daily workflow.
- `python main.py workflow-history` — View recent workflow executions.
- `python main.py scheduler-status` — Inspect APScheduler job definitions.
- `python worker.py` — Run the standalone background scheduler (`Asia/Kolkata`).
- `python main.py dashboard` — Launch the Streamlit web interface.
