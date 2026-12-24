# CAREER PILOT — API Setup Guide

## 1. Tavily Search API (`TAVILY_API_KEY`)
- Sign up at Tavily and copy your API key into `.env` (`TAVILY_API_KEY=tvly-...`).
- Monthly quota guard: `TAVILY_MONTHLY_QUOTA=1000`.

## 2. NVIDIA API (`NVIDIA_API_KEY`)
- Obtain an NVIDIA NIM / API key and set `NVIDIA_API_KEY=nvapi-...` in `.env`.
- Daily call guard: `NVIDIA_DAILY_CALL_LIMIT=200`.

## 3. Gmail OAuth 2.0
1. Open Google Cloud Console, enable **Gmail API**, and configure OAuth consent (External / Testing, add your Gmail as Test User).
2. Request minimum scopes only: `gmail.readonly` and `gmail.compose` (never `gmail.send`).
3. Download Desktop App OAuth JSON to `.secrets/gmail_credentials.json`.

> **Current Verification Status:** Live Tavily, NVIDIA, and Gmail OAuth calls are **IMPLEMENTED BUT NOT LIVE-VERIFIED** because `.env` and `.secrets/` are not yet configured in this workspace.
