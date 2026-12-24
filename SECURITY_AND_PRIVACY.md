# CAREER PILOT — Security & Privacy Boundaries

## Data Classification
1. **Public Information:** Job postings, company pages, public recruiter bios.
2. **Personal Profile:** Name, VIT-AP University, CGPA, target window (`user_profiles`).
3. **Resume & Academic Docs:** Uploaded PDFs stored strictly in gitignored `data/resumes/`.
4. **Application History:** Statuses, drafts, and notes (`applications`).
5. **Email Data:** Gmail OAuth drafts/read-only threads (`.secrets/gmail_token.json`).
6. **Credentials & Tokens:** `.env` and `.secrets/` (gitignored, redacted in logs, never sent to LLMs).
7. **Workflow & System Data:** `workflow_executions`, `agent_executions`, `system_state`.

## Security Controls Implemented
- **Dashboard Auth:** Optional PBKDF2-HMAC-SHA256 login gate (`DASHBOARD_AUTH_ENABLED=true`).
- **Upload Guard:** `validate_pdf_upload()` enforces `.pdf` extension, `%PDF-` magic bytes, max MB limit, and path sanitization.
- **SQL Injection Prevention:** SQLAlchemy ORM parameterized queries.
- **No Unauthorized External Actions:** Emails, LinkedIn requests/messages, and application submissions require explicit human approval.
- **Deliberate Cloud Migration:** Local SQLite data is never uploaded automatically to cloud storage; users must explicitly export/migrate via `pg_dump` / Docker volumes.
