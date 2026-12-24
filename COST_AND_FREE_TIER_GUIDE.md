# CAREER PILOT — Cost & Free-Tier Guide

| Component | Tier Classification | Notes & Limits |
| --- | --- | --- |
| Local SQLite + Streamlit + Worker | **Free (₹0)** | Runs on your local machine with zero hosting cost. |
| Tavily Search API | **Free with restrictions** | Guarded by `TAVILY_MONTHLY_QUOTA=1000`; pauses/notifies at >=80% and stops at 100%. |
| NVIDIA API | **Free with restrictions** | Guarded by `NVIDIA_DAILY_CALL_LIMIT=200`; deterministic fallbacks avoid unnecessary LLM calls. |
| Gmail API (OAuth 2.0) | **Free with restrictions** | Google Cloud project required; `gmail.readonly` + `gmail.compose` only. |
| Cloud Docker Hosting + Managed Postgres | **Paid if usage exceeds free tier** | Do not expect unlimited free 24/7 background workers on serverless free tiers. |
