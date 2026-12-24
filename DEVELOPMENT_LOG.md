# CAREER PILOT — Development Log

## 2026-12-21 — Architecture Planning & Milestone 1

### Completed
- Inspected workspace and local Python installations; selected **Python 3.13.5** over Python 3.14.6 for broad ML/AI wheel compatibility and preinstalled Streamlit/LangGraph/Pandas support.
- Created project virtual environment `.venv` (`--system-site-packages`) and installed `pydantic-settings 2.16.4`, `SQLAlchemy 2.1.10`, and `pytest 9.2.0`.
- Designed full system architecture, threat/challenge mitigations, required API credential inventory, 9-milestone roadmap, and folder structure before writing code.
- Implemented Milestone 1 foundation:
  - `.gitignore`, `.env.example`, `.streamlit/config.toml`, `requirements.txt`
  - `app/utils/security.py` — secret masking, regex/explicit secret redaction, URL normalization, safe HTTP link check, deterministic SHA-256 deduplication hashing
  - `app/config/settings.py` & `app/config/defaults.py` — typed env config and initial VIT-AP / GENESIS / May–June 2027 user profile
  - `app/database/` — SQLAlchemy 2.0 base, session manager (SQLite WAL + `foreign_keys=ON`, PostgreSQL-portable URL), 17 tables (16 core domain tables + `system_state`), and typed repositories (`profile_repo`, `activity_repo`, `overview_repo`)
  - `app/logging_system/` — secret-redacting rotating file logger, `ActivityLogger`, and factual Daily/Weekly/Monthly report generators using timezone-aware UTC bounds (`Asia/Kolkata` local calendar dates)
  - `app/agents/` — metadata registry for Career Manager + 10 specialized agents and persistent pause check
  - `app/dashboard/` — modern SaaS multipage Streamlit dashboard (all 13 required pages; live Overview, Activity History & Approvals, Reports, and Settings/Profile)
  - `main.py` — unified CLI entry point (`init-db`, `status`, `report`, `dashboard`)
- Added Pytest suite covering config, security, database schema/constraints/dedup/restart persistence, activity logging/reporting/approvals, and dashboard smoke test.

### Verification Results
- `pytest` (15 core tests): **15 passed** (1.72s).
- `main.py init-db`: Created & verified all **17 tables**, seeded default profile & flags, logged execution record.
- `main.py status` & `main.py report`: Verified strictly factual DB-backed KPIs and exact `CAREER PILOT — DAILY REPORT` output.
- Dashboard smoke test (`tests/test_dashboard_smoke.py`): **1 passed** (9.16s, zero runtime exceptions).
- Live Streamlit HTTP server probe (`/_stcore/health` on `127.0.0.1:8509`): **HTTP 200 `ok`**.

### Next Steps
- Milestone 2: Internship Discovery Engine (official career page search, extraction, eligibility verification, weighted relevance scoring, deduplication).

## 2026-12-21 — Milestone 2: Internship Discovery Engine

### Completed
- Built modular `app/services/discovery/` package without altering Milestone 1 database schema:
  - `schemas.py` — Pydantic v2 models (`SearchResult`, `CareerPageCandidate`, `ExtractedOpportunity`, `EligibilityEvaluation`, `ScoreBreakdown`, `FreshnessAssessment`, `ProcessedOpportunity`, `DiscoveryRunResult`)
  - `http_utils.py` — Thread-safe `RateLimiter`, bounded `retry_with_backoff` (respecting `Retry-After`), restricted-domain blocklist (LinkedIn/Instagram/Facebook/X), and cached `robots.txt` checker
  - `tavily_client.py` — Tavily REST API client (`httpx`), secret-redacted errors, explicit `MissingCredentialError`
  - `career_page_finder.py` — Classifies government research, academic institutions, official ATS/company pages, verified portals, and noise; finds official career pages via Tavily
  - `nvidia_extractor.py` — NVIDIA API (OpenAI-compatible) structured JSON extractor with strict anti-fabrication prompt, URL provenance guard (rejects hallucinated apply URLs), unparseable-date handling, and conservative heuristic fallback on malformed JSON
  - `eligibility.py` — Conservative 3-state eligibility check (`eligible`, `ineligible`, `needs_verification`); never assumes eligibility
  - `scoring.py` — Weighted 0–100 relevance scoring across all 7 required criteria (technical 30, eligibility 15, duration 15, location 15, stipend 10, career growth 10, deadline 5)
  - `deduplication.py` — Canonical URL normalization, SHA-256 `dedup_key`, and noise-stripped token Jaccard near-duplicate detection
  - `freshness.py` — Deadline expiry & verification staleness detector (`active`, `expiring_soon`, `expired`, `stale`, `unknown_deadline`)
  - `mock_provider.py` — Clearly labeled `[MOCK TEST DATA]` offline fixtures on `example.test` domains
  - `pipeline.py` — `InternshipDiscoveryEngine` coordinating pause check, search, extraction, evaluation, dedup, DB save, and `ActivityLogger` audit trail (strictly zero silent fallback from live to mock)
- Added `app/database/repositories/opportunity_repo.py` for deduplicated insert, filtering, sorting, pagination, status updates, and deletion.
- Added minimal additive discovery tuning settings in `app/config/settings.py` and `.env.example`, and marked `internship_discovery` as `Active (M2)` in `app/agents/registry.py`.
- Upgraded `app/dashboard/pages/opportunities.py` into a full live discovery & verification workspace (KPIs, Live/Mock discovery runner, filters, score breakdown, source/apply links, uncertainty notes, status editing, delete).
- Added `python main.py discover [--mock] [--query ...] [--max-results N]` CLI subcommand.
- Bug caught & fixed during testing: `is_probable_duplicate()` in `deduplication.py` now strips generic title noise (`2027`, `Noida`, etc.) before computing Jaccard similarity.

### Verification Results
- Full Pytest suite (`tests/test_discovery_unit.py`, `tests/test_discovery_pipeline.py`, plus all M1 tests & dashboard smoke tests): **37 passed**.
- Note: Live Tavily and NVIDIA API endpoints have **not** been called against real credentials yet; HTTP interactions were tested via `httpx.MockTransport` and explicit `--mock` fixtures.

## 2026-12-22 — Milestone 3, Phase 2: Database Foundation for Company Intelligence & Recruiter Research

### Completed
- Created verified pre-migration SQLite backup at `data/backups/career_pilot_pre_m3_20261222.db` (`PRAGMA integrity_check` → `ok`) and added `data/backups/` to `.gitignore`.
- Extended `app/database/models.py`:
  - Added 15 additive columns to `companies` (`organization_category`, `locations`, `headquarters_location`, `research_activities`, `technical_domains`, `internship_availability`, `internship_information`, `internship_last_checked_at`, `company_priority_score`, `company_score_breakdown`, `company_score_explanation`, `company_score_updated_at`, `research_status`, `research_last_error`, `research_version`).
  - Added 5 additive columns to `recruiters` (`source_url`, `verification_status`, `relevance_score`, `last_researched_at`, `research_notes`).
  - Added `company_research_history` table (`CompanyResearchHistory`, `crh_...`, FK `companies.id` `ON DELETE SET NULL`, `metadata` JSON column mapped to `research_metadata`).
  - Added controlled validation tuples (`ORGANIZATION_CATEGORIES`, `INTERNSHIP_AVAILABILITY_STATUSES`, `RESEARCH_STATUSES`, `RECRUITER_CONTACT_STATUSES`).
- Implemented `app/database/migrations.py` (`ensure_m3_columns(engine)` and `backup_sqlite_database()`):
  - Inspects existing tables/columns/indexes, adds only missing columns and indexes, uses SQLite `SAVEPOINT` for atomic DDL rollback on error, and creates `company_research_history` idempotently.
  - Wired `ensure_m3_columns(engine)` into `app/database/session.py` inside `init_db()`.
- Implemented repositories under `app/database/repositories/`:
  - `company_repo.py` — CRUD, domain normalization, dedup checks, search/filter/pagination, score & research status updates, safe opportunity linking.
  - `recruiter_repo.py` — CRUD, company/opportunity lookups, dedup checks, search/filter/pagination, verification & contact status updates, FK/score/URL validation.
  - `company_research_repo.py` — Save research history, query by company/run, recent research filtering, latest successful research, pagination.
- Added comprehensive tests in `tests/test_m3_migrations.py` and `tests/test_m3_repositories.py`.

### Verification Results
- Full Pytest suite: **47 passed, 0 failed, 0 skipped** (37 existing M1/M2 tests + 10 new M3 Phase 2 tests).
- CLI & Live DB check: `python main.py init-db` (run twice for idempotency) upgraded `data/career_pilot.db` to **18 tables** (`companies`: 31 columns, `recruiters`: 20 columns, `PRAGMA integrity_check`: `ok`), preserving all existing rows (`user_profiles`: 1, `system_state`: 3).
- M2 regression check: `python main.py discover --mock` succeeded on isolated temp DB (5 saved, 1 duplicate skipped, 1 expired flagged).
- Note: Live Company Intelligence & Recruiter Research agents are intentionally deferred to M3 Phases 3–7.

## 2026-12-22 — Milestone 3, Phase 3: Company Intelligence Agent

### Completed
- Implemented `app/services/company_intelligence/`:
  - `schemas.py` — Pydantic v2 models (`SourceVerificationResult`, `ExtractedCompanyInfo`, `CompanyResearchRunResult`).
  - `company_classifier.py` — Evidence-based `classify_organization()` supporting all 9 `ORGANIZATION_CATEGORIES`; defaults to `unknown` when evidence is insufficient.
  - `source_verifier.py` — `verify_company_sources()` reusing M2 `classify_career_source`, `extract_domain`, `is_restricted_domain`, and `is_safe_http_url`; detects conflicting domains and never auto-verifies institutional domains without careers-page & source confirmation.
  - `company_extractor.py` — `NvidiaCompanyExtractor` reusing M2 `RateLimiter`, `retry_with_backoff`, and `redact_secrets` with strict anti-fabrication prompt, URL provenance guard, conservative internship availability, and `heuristic_extract_company()` fallback on malformed JSON.
  - `mock_provider.py` — Clearly labeled `[MOCK TEST DATA]` fixtures on `example.test` domains.
  - `pipeline.py` — `CompanyIntelligenceEngine` coordinating `is_system_paused`, `last_researched_at` freshness caching, live/mock separation, data-preserving merges on refresh, `link_opportunity_to_company()`, `CompanyResearchHistory`, and `ActivityLogger`.
- Marked `company_intelligence` as `Active (M3)` in `app/agents/registry.py`.
- Added 12 unit & pipeline tests in `tests/test_company_intelligence_unit.py` and `tests/test_company_intelligence_pipeline.py`.

### Verification Results
- Full Pytest suite: **59 passed, 0 failed, 0 skipped** (47 existing + 12 new M3 Phase 3 tests).
- Verified `main.py status` and `PRAGMA integrity_check` (`ok`) on `data/career_pilot.db`.
- Note: Live Tavily and NVIDIA API calls have **not** been tested against real credentials yet (`.env` absent).

## 2026-12-22 — Milestone 3, Phase 4: Company Priority Scoring & Verification

### Completed
- Implemented deterministic `app/services/company_scoring/` package (zero LLM calls, zero schema migrations):
  - `schemas.py` — `FactorEvaluation` (`verified_evidence`, `partial_evidence`, `missing`, `confirmed_mismatch`), `ConfidenceAssessment` (`high`, `medium`, `low`, `insufficient_evidence`), `LinkedOpportunityFitSummary` (kept strictly separate from company priority), `CompanyScoreResult`, and `ScoringRunResult`.
  - `factor_evaluators.py` — 7 organization-level evaluators (`technical_relevance` 30%, `internship_track_record` 15%, `academic_alignment` 15%, `location_suitability` 15%, `compensation_and_paid_potential` 10%, `career_growth_potential` 10%, `source_and_research_recency` 5%) with marketing-buzzword guard and verification damping.
  - `confidence.py` — Independent confidence assessment based on verification status, evidence coverage, source credibility, domain conflicts, and research freshness.
  - `scoring_engine.py` — Weighted normalization over observed factors (`coverage_factor = 0.5 + 0.5 * W_obs / 100`), separate M2 `LinkedOpportunityFitSummary`, deterministic `compute_dependency_fingerprint()`, and human-readable explanations + recommendations.
  - `pipeline.py` — `CompanyScoringPipeline` integrating `is_system_paused`, `profile_repo`, `company_repo.update_company_score()`, `ActivityLogger`, and dependency-fingerprint skip logic.
- Updated `company_repo.update_company_score()` to accept JSON-safe `dict[str, Any]` breakdown payloads (preserving backward compatibility).
- Added 11 unit, evidence, and pipeline tests in `tests/test_company_scoring_unit.py` and `tests/test_company_scoring_pipeline.py`.

### Verification Results
- Full Pytest suite: **70 passed, 0 failed, 0 skipped** (59 existing + 11 new M3 Phase 4 tests).
- Verified `main.py status` and `PRAGMA integrity_check` (`ok`) on `data/career_pilot.db`.

## 2026-12-22 — Milestone 3, Phase 4 Mathematical Correction (Approach B)

### Completed
- Switched `CompanyPriorityScoring` from coverage-discounted suitability (`normalized_observed_score * coverage_factor`) to **Approach B: Pure Suitability with Independent Evidence Confidence** (`company_priority_score = normalized_observed_score`, `0.0` when `observed_weight == 0`).
- Removed `coverage_factor` from `CompanyScoreResult` and `company_score_breakdown` in `app/services/company_scoring/schemas.py` and `scoring_engine.py`.
- Updated `_build_explanation_and_recommendations()` to state `evidence_coverage_pct`, `confidence_level`, missing factors (not penalized in suitability), and confirmed mismatches clearly.
- Updated and expanded `tests/test_company_scoring_unit.py` (equal observed suitability with differing coverage produces equal priority scores and distinct confidence assessments).

### Verification Results
- Full Pytest suite: **71 passed, 0 failed, 0 skipped** (7.24s).
- Verified `main.py status` and `PRAGMA integrity_check` (`ok`) on `data/career_pilot.db`.

## 2026-12-22 — Milestone 3, Phase 5: Recruiter Research Agent

### Completed
- Implemented `app/services/recruiter_research/` (zero schema migrations, zero new dependencies):
  - `schemas.py` — Pydantic v2 models (`ExtractedRecruiterContact`, `RecruiterVerificationResult`, `RecruiterRelevanceResult`, `RecruiterResearchRunResult`).
  - `verification.py` — Exact normalized-domain matching (`is_exact_or_subdomain` blocking suffix spoofing), outdated-bio detection, conflicting-affiliation detection, and restricted-platform handling (records snippet-present LinkedIn URLs without ever scraping or accessing LinkedIn).
  - `role_and_relevance.py` — Deterministic role classification (`technical_recruiter`, `talent_acquisition`, `university_coordinator`, `ai_ml_lead`, `engineering_manager`, `researcher`, `hr_professional`, `other`, `unknown`) and bounded 0–100 relevance scoring (never equating seniority alone with hiring authority).
  - `recruiter_extractor.py` — `NvidiaRecruiterExtractor` with strict verbatim-only `public_email` guard (never guesses emails), URL provenance checks, and conservative `heuristic_extract_contacts()` fallback.
  - `mock_provider.py` — Clearly labeled `[MOCK TEST DATA]` fixtures on `example.test` domains.
  - `pipeline.py` — `RecruiterResearchEngine` with pause check, per-company freshness window (`recruiter_research` in `company_research_history`), collision-safe deduplication (never merges distinct same-name people), opportunity linking, and `ActivityLogger`.
- Marked `recruiter_research` as `Active (M3)` in `app/agents/registry.py`.
- Added 9 unit & pipeline tests in `tests/test_recruiter_research_unit.py` and `tests/test_recruiter_research_pipeline.py`.

### Verification Results
- Full Pytest suite: **80 passed, 0 failed, 0 skipped** (71 existing + 9 new M3 Phase 5 tests).
- Verified `main.py status` and `PRAGMA integrity_check` (`ok`) on `data/career_pilot.db`.
- Note: Live Tavily and NVIDIA API calls remain unverified against real credentials (`.env` absent).

## 2026-12-22 — Milestone 3, Phase 6: Recruiter-Company Relationships & Opportunity Mapping

### Completed
- Added `RecruiterOpportunityLink` (`recruiter_opportunity_links`, 19th table) in `app/database/models.py` with:
  - Unique `(recruiter_id, opportunity_id)` pair constraint + `dedup_key`, `CheckConstraint` (`0 <= match_score <= 100`), `ON DELETE CASCADE` for `recruiter_id`/`opportunity_id`, and `ON DELETE SET NULL` for `company_id`.
  - Controlled `RELATIONSHIP_TYPES` (`explicit_role_contact`, `department_or_domain_match`, `university_hiring_match`, `general_company_contact`, `needs_verification`) and `RELATIONSHIP_CONFIDENCE_LEVELS` (`high`, `medium`, `low`).
- Added idempotent `ensure_m3_phase6_tables(engine)` in `app/database/migrations.py`, wired into `init_db()` in `app/database/session.py`.
- Implemented `app/database/repositories/relationship_repo.py` (`upsert_relationship_link`, `get_link_by_pair`, `list_links_for_opportunity`, `list_links_for_recruiter`, `list_links_for_company`) with cross-company rejection.
- Implemented `app/services/relationship_mapping/` (`schemas.py`, `matcher.py`, `pipeline.py`, `__init__.py`):
  - Exact normalized-domain and exact normalized-company-name backfill (`backfill_opportunity_company_links`) rejecting ambiguous or partial-substring matches.
  - Deterministic recruiter-opportunity matching excluding non-hiring roles, outdated bios, and unrelated technical specializations, while preserving per-opportunity scores and provenance.
- Added 5 comprehensive test suites in `tests/test_relationship_mapping.py`.

### Verification Results
- Full Pytest suite: **85 passed, 0 failed, 0 skipped** (80 existing + 5 new M3 Phase 6 tests).
- Verified `main.py init-db` (run twice) upgraded `data/career_pilot.db` to **19 tables** (`PRAGMA integrity_check` → `ok`) and `main.py status` succeeded.

## 2026-12-22 — Milestone 3, Phase 7: Streamlit Dashboard Integration & Relationship Hardening

### Completed
- Upgraded `app/dashboard/pages/companies.py`:
  - KPI strip (`Companies Researched`, `Verified`, `Confirmed Internships`, `High Priority >=70`).
  - Live/Mock `CompanyIntelligenceEngine` + `CompanyScoringPipeline` runner with `Force refresh` and `Recalculate All Scores`.
  - Search, category/verification/internship/location/min-score filters, sorting, pagination, factor score breakdown, confidence & coverage display, single-company `Refresh Research` / `Rescore`, linked internship opportunities, and `CompanyResearchHistory` table.
- Upgraded `app/dashboard/pages/recruiters.py`:
  - KPI strip (`Recruiters Researched`, `Verified Contacts`, `Confirmed Links`, `Potential Links`).
  - Live/Mock `RecruiterResearchEngine` + `RelationshipMappingEngine` runner with company multi-select and compliance notice.
  - Search, company/verification/contact-status/min-relevance filters, sorting, pagination, optional company-based grouping, public profile & source evidence links, contact status updates, and mapped opportunities clearly distinguishing `Confirmed Contact` vs `Potential Match`.
- Hardened relationship integrity:
  - Set `RecruiterOpportunityLink.company_id` to `ondelete="CASCADE"` in `app/database/models.py`, added `cleanup_orphaned_company_links()`, and protected confirmed links from unconfirmed overwrites in `app/database/repositories/relationship_repo.py`.
- Updated `app/dashboard/main.py` sidebar label to `Milestone 3`.
- Added dashboard & integrity tests in `tests/test_dashboard_smoke.py` and `tests/test_relationship_mapping.py`.

### Verification Results
- Full Pytest suite: **87 passed, 0 failed, 0 skipped** (9.28s).
- CLI `main.py status` & `main.py report`: succeeded; `PRAGMA integrity_check`: `ok`.
- Live Streamlit `/_stcore/health` on `127.0.0.1:8511`: **HTTP 200 `ok`**.

## 2026-12-22 — Milestone 4: Gmail OAuth 2.0 & Intelligent Email Outreach System

### Completed
- Installed official `google-api-python-client 2.204.1` and `google-auth-oauthlib 1.6.0` into `.venv` and updated `requirements.txt`.
- Extended `EmailRecord` in `app/database/models.py` with M4 tracking fields (`parent_email_id`, `follow_up_eligible`, `follow_up_due_at`, `reply_received_at`, `recipient_source`, `notes`, `is_mock`) + `EMAIL_OUTREACH_CATEGORIES` & `EMAIL_STATUSES`, plus idempotent `ensure_m4_columns(engine)` in `app/database/migrations.py` wired into `init_db()`.
- Implemented `app/database/repositories/email_repo.py` (`create_email_record`, `list_email_records`, `update_email_record`, `mark_email_sent_with_evidence`, `list_follow_up_candidates`, `delete_email_record`) and updated `overview_repo.py` draft counting.
- Implemented `app/services/email_outreach/`:
  - `schemas.py` — Pydantic v2 models (`GmailConnectionStatus`, `GmailDraftData`, `GmailThreadMessage`, `GeneratedEmailDraft`, `EmailOutreachRunResult`).
  - `gmail_oauth.py` — `GmailOAuthManager` enforcing minimum scopes (`gmail.readonly` + `gmail.compose`, rejecting `gmail.send`), token refresh, expiry/revocation handling, disconnect, and zero raw token exposure.
  - `gmail_client.py` — `GmailClient` with `RateLimiter`, `retry_with_backoff`, draft CRUD (explicit confirmation required to delete), and read-only thread/message inspection (no `send_message` method).
  - `email_generator.py` — Grounded `generate_template_email()` and `NvidiaEmailGenerator` supporting all 6 categories without fabricating projects, relationships, or emails.
  - `follow_up.py` — `sync_thread_replies()` and `prepare_follow_up_draft()` (prevents duplicate follow-ups, respects interval, skips when reply arrived).
  - `pipeline.py` — `EmailOutreachEngine` integrating pause checks, dedup, `ApprovalRequest`, optional Gmail draft sync, and `ActivityLogger`.
- Built full `app/dashboard/pages/email_drafts.py` (`Outreach Assistant`, `Email Drafts`, `Gmail Connection`, `Follow-Up Assistant`, `Activity History`) and marked `email_outreach` as `Active (M4)` in `app/agents/registry.py`.
- Added 11 tests in `tests/test_email_outreach_unit.py`, `tests/test_email_outreach_pipeline.py`, and `tests/test_dashboard_smoke.py`.

### Verification Results
- Full Pytest suite: **98 passed, 0 failed, 0 skipped** (15.71s).
- CLI `init-db` (2x), `status`, `report`, and `PRAGMA integrity_check` (`ok`): `email_records` upgraded to **25 columns**.
- Live Streamlit `/_stcore/health` on `127.0.0.1:8512`: **HTTP 200 `ok`**.
- Note: Live Google Gmail OAuth consent & API calls have **not** been tested against a real Google Cloud OAuth client JSON yet (`.secrets/gmail_credentials.json` is absent); Gmail API interactions were verified with mocked Google API responses.

## 2026-12-24 — Milestone 5: LinkedIn Networking & Professional Relationship Assistant

### Completed
- Extended `NetworkingHistory` in `app/database/models.py` with M5 tracking fields (`dedup_key`, `company_id`, `parent_networking_id`, `public_profile_url`, `follow_up_eligible`, `follow_up_due_at`, `manually_sent_at`, `reply_received_at`, `evidence_sources`, `is_mock`), `NETWORKING_CATEGORIES` & `NETWORKING_STATUSES`, plus idempotent `ensure_m5_columns(engine)` in `app/database/migrations.py` wired into `init_db()`.
- Added configurable M5 limits in `app/config/settings.py` and `.env.example` (`LINKEDIN_CONNECTION_NOTE_MAX_CHARS=300`, `LINKEDIN_MESSAGE_MAX_CHARS=1200`, `LINKEDIN_FOLLOWUP_INTERVAL_DAYS=7`).
- Implemented `app/database/repositories/networking_repo.py` (`create_networking_record`, `list_networking_records`, `approve_networking_record`, `mark_manually_sent`, `mark_connected`, `mark_replied`, `list_follow_up_candidates`, `delete_networking_record`) with cross-company validation and duplicate prevention, and updated `overview_repo.py` draft counts.
- Implemented `app/services/linkedin_networking/`:
  - `schemas.py` — Pydantic v2 models (`NetworkingRelevanceResult`, `LinkedInMessageRequest`, `GeneratedLinkedInMessage`, `LinkedInDiscoveryResult`, `FollowUpCheckResult`).
  - `relevance.py` — Deterministic 0–100 `score_networking_relevance()` evaluating technical interests, internship recruitment, company & research alignment, role relevance (never rewards seniority alone), and evidence/freshness, kept separate from Company Priority and Opportunity Fit scores.
  - `message_generator.py` — `LinkedInMessageGenerator` (NVIDIA LLM + deterministic grounded fallback) supporting all 5 message categories (`connection_request`, `recruiter_networking`, `technical_networking`, `research_networking`, `follow_up`) grounded in `UserProfile` (VIT-AP, GENESIS, May–June 2027) with configurable character limits.
  - `follow_up.py` — `prepare_due_follow_ups()` preventing duplicate follow-ups and respecting configurable waiting intervals.
  - `mock_provider.py` & `pipeline.py` — `run_linkedin_discovery_pipeline()` (strict `live` vs `mock` separation, reuses `RecruiterResearchEngine` & `RelationshipMappingEngine`, zero LinkedIn scraping/login/automation) and `generate_and_save_networking_message()`, integrated with `is_system_paused()` and `ActivityLogger`.
- Upgraded `app/dashboard/pages/linkedin_networking.py` (`Networking Overview` KPIs, `Professional Discovery`, `Professional Profiles`, `Message Assistant`, `Networking Tracker`), updated `app/dashboard/main.py` subtitle to `Milestone 5`, and marked `linkedin_networking` as `Active (M5)` in `app/agents/registry.py`.
- Added 8 new tests in `tests/test_linkedin_networking_unit.py`, `tests/test_linkedin_networking_pipeline.py`, and `tests/test_dashboard_smoke.py`.

### Verification Results
- Full Pytest suite: **106 passed, 0 failed, 0 skipped** (13.65s).
- CLI `init-db` (2x), `status`, `report`, and `PRAGMA integrity_check` (`ok`): `networking_history` upgraded to **22 columns** across 19 tables.
- Note: Live Tavily/NVIDIA calls were not executed against external endpoints (`.env` absent; mock/offline fixtures used). LinkedIn scraping/automation is intentionally excluded by design.

## 2026-12-24 — Milestone 6: Intelligent Application Assistant

### Completed
- Extended `Application` in `app/database/models.py` with M6 fields (`source_url`, `source_type`, `approval_status`, `eligibility_status`, `eligibility_details`, `resume_match_score`, `resume_match_details`, `cover_letter_draft`, `preparation_package`, `documents_checklist`, `reminder_sent_offsets`, `is_mock`), expanded `APPLICATION_STATUSES` (`Saved`, `Researching`, `Preparing`, `Ready for Review`, `Offer`, `Expired` alongside M1 statuses), and added `ApplicationStatusHistory` (`application_status_history` table).
- Added idempotent `ensure_m6_columns(engine)` in `app/database/migrations.py` wired into `init_db()` and `APPLICATION_REMINDER_DAYS=7,3,1,0` in `app/config/settings.py` / `.env.example`.
- Implemented `app/database/repositories/application_repo.py` (`create_application_from_opportunity`, `create_manual_application`, `transition_application_status` with validated transitions and `Submitted` explicit-confirmation + `approval_status == "approved"` guard, `list_status_history`, `approve_application_for_submission`, `delete_application`).
- Implemented `app/services/application_assistant/`:
  - `schemas.py`, `eligibility.py` (conservative 3-state `assess_application_eligibility` reusing M2 `evaluate_eligibility`), `resume_matcher.py` (`match_resume_to_opportunity` separating suitability from confidence and flagging `Limited` JDs), `preparation.py` (grounded cover letter, form field mapping, document checklist), `deadline_monitor.py` (`Asia/Kolkata` timezone + deduplicated reminders + `Expired` transitions), and `pipeline.py` (`ApplicationAssistantEngine` + `get_application_research_context`).
- Built full 5-tab `app/dashboard/pages/applications.py`, updated `app/dashboard/main.py` subtitle to `Milestone 6`, and marked `application_assistant` as `Active (M6)` in `app/agents/registry.py`.
- Added 8 new tests in `tests/test_application_assistant_unit.py`, `tests/test_application_assistant_pipeline.py`, and `tests/test_dashboard_smoke.py`.

### Verification Results
- Full Pytest suite: **114 passed, 0 failed, 0 skipped** (9.86s).
- CLI `init-db` (2x), `status`, `report`, and `PRAGMA integrity_check` (`ok`): **20 tables** (`application_status_history` added; `applications` extended).
- Note: Live external API calls (Tavily/NVIDIA/Gmail) remain untested against real credentials (`.env` absent; offline/mocked fixtures used).

## 2026-12-24 — Milestone 7: Resume Intelligence & Skill Gap Analysis

### Completed
- Installed `pypdf 7.4.2` in `.venv` and added `pypdf>=5.0,<8.0` to `requirements.txt`.
- Extended `ResumeVersion` and `Skill` in `app/database/models.py`, added `ResumeAnalysisHistory` (`resume_analysis_history` table, bringing schema to **21 tables**), and added idempotent `ensure_m7_columns(engine)` in `app/database/migrations.py` wired into `init_db()`.
- Implemented `app/database/repositories/resume_repo.py` and `app/database/repositories/skill_repo.py` (enforcing user-provided evidence before marking any skill `demonstrated`).
- Implemented `app/services/resume_intelligence/`:
  - `pdf_parser.py` — Multi-page `pypdf` extraction, scanned/empty PDF detection, invalid PDF handling, and structured section extraction (`education`, `skills`, `projects`, `experience`, `certifications`, `achievements`).
  - `analyzer.py` — 10-dimension `analyze_resume_quality()` (separate from job suitability) and transparent heuristic `analyze_ats_compatibility()` with explicit disclaimer.
  - `pipeline.py` — `ResumeIntelligenceEngine` (safe storage in gitignored `data/resumes/`, version comparison, manual correction, and M6 `reassess_application_with_resume()` preserving historical assessments).
- Implemented `app/services/skill_gap/` (`schemas.py`, `analyzer.py`): `SkillGapEngine` classifying skills (`demonstrated`, `listed_not_demonstrated`, `partially_aligned`, `missing`, `needs_verification`) across discovered opportunities and active resume, plus prioritized learning roadmaps.
- Built full `app/dashboard/pages/resume_intelligence.py` and `app/dashboard/pages/skill_gap.py`, updated `app/dashboard/main.py` subtitle to `Milestone 7`, and marked `resume_intelligence` and `skill_gap_analysis` as `Active (M7)` in `app/agents/registry.py`.
- Added 5 tests in `tests/test_resume_and_skill_gap.py` and `tests/test_dashboard_smoke.py`.

### Verification Results
- Full Pytest suite: **119 passed, 0 failed, 0 skipped** (25.11s).
- CLI `init-db` (2x), `status`, `report`, and `PRAGMA integrity_check` (`ok`): **21 tables** (`resume_analysis_history` added; `resume_versions` & `skills` extended).
- Live Streamlit `/_stcore/health`: **HTTP 200 `ok`**.

## 2026-12-24 — Milestone 10: Production Readiness, Security, Cloud Deployment & E2E Validation

### Completed
- Added PBKDF2-HMAC-SHA256 authentication (`app/utils/auth.py`) and optional login gate in `app/dashboard/main.py` (`DASHBOARD_AUTH_ENABLED`, `DASHBOARD_USERNAME`, `DASHBOARD_PASSWORD_HASH`).
- Added PDF upload validation & path-traversal guard (`app/utils/upload_guard.py`) wired into `ResumeIntelligenceEngine.upload_and_parse_pdf()`.
- Added free-tier API usage & quota protection (`app/services/quota_tracker.py`), verified SQLite backup/restore with retention (`app/services/backup_service.py`), and centralized `collect_system_health()` (`app/services/health_service.py`) integrated into `app/dashboard/pages/settings.py`.
- Added standalone background worker `worker.py` and Docker/Compose deployment artifacts (`Dockerfile`, `docker-compose.yml`, `.dockerignore`).
- Created 6 guides: `DEPLOYMENT_GUIDE.md`, `SECURITY_AND_PRIVACY.md`, `API_SETUP_GUIDE.md`, `BACKUP_AND_RECOVERY.md`, `OPERATIONS_GUIDE.md`, `COST_AND_FREE_TIER_GUIDE.md`.
- Added 6 M10 tests (`tests/test_m10_production_and_e2e.py`) covering auth, upload guard, quota limits, backup/restore, standalone worker, system health, and full M1–M10 E2E pipeline.

### Verification Results
- Full Pytest suite: **135 passed, 0 failed, 0 skipped** (32.05s).
- `PRAGMA integrity_check`: `ok` across **31 tables**; Live Streamlit `/_stcore/health`: **HTTP 200 `ok`**.

## 2026-12-24 — Milestone 9: LangGraph Multi-Agent Orchestration & Background Scheduler

### Completed
- Installed `apscheduler 3.11.4` (`tzlocal 5.4.5`) in `.venv` alongside preinstalled `langgraph`, and updated `requirements.txt`.
- Added 4 M9 tables in `app/database/models.py` (`workflow_executions`, `workflow_node_executions`, `scheduler_jobs`, `scheduler_execution_history` — **31 domain tables** total) and idempotent `ensure_m9_tables(engine)` in `app/database/migrations.py` wired into `init_db()`.
- Implemented `app/database/repositories/workflow_repo.py` and `app/agents/langgraph_manager.py` (`CareerManagerGraph` using `langgraph.graph.StateGraph` with typed `CareerManagerState`, idempotent node resumption, bounded retries, conditional routing, pause/cancel, and `ApprovalRequest` gating for external actions).
- Implemented `app/services/scheduler_service.py` (`CareerPilotScheduler` singleton using `APScheduler` in `Asia/Kolkata` timezone with duplicate-startup guard, misfire handling, pause/resume/stop, and 7 persisted scheduled jobs).
- Added CLI commands in `main.py` (`workflow-run`, `workflow-history`, `workflow-retry`, `scheduler-status`, `scheduler-start`, `scheduler-stop`) and `app/dashboard/pages/career_manager.py`, marking `career_manager` as `Active (M9)` in `app/agents/registry.py`.
- Added 5 tests in `tests/test_langgraph_and_scheduler.py` and `tests/test_dashboard_smoke.py`.

### Verification Results
- Full Pytest suite: **129 passed, 0 failed, 0 skipped** (26.34s).
- CLI `init-db` (2x), `status`, `scheduler-status`, `scheduler-start --seconds 1`, `workflow-run monthly`, `workflow-history`, and `PRAGMA integrity_check` (`ok`): **31 tables**.
- Live Streamlit `/_stcore/health`: **HTTP 200 `ok`**.

## 2026-12-24 — Milestone 10: Production Readiness, Security, Cloud Deployment & E2E Validation

### Completed
- Added PBKDF2-HMAC-SHA256 authentication (`app/utils/auth.py`) and optional login gate in `app/dashboard/main.py` (`DASHBOARD_AUTH_ENABLED`, `DASHBOARD_USERNAME`, `DASHBOARD_PASSWORD_HASH`).
- Added PDF upload validation & path-traversal guard (`app/utils/upload_guard.py`) wired into `ResumeIntelligenceEngine.upload_and_parse_pdf()`.
- Added free-tier API usage & quota protection (`app/services/quota_tracker.py`), verified SQLite backup/restore with retention (`app/services/backup_service.py`), and centralized `collect_system_health()` (`app/services/health_service.py`) integrated into `app/dashboard/pages/settings.py`.
- Added standalone background worker `worker.py` and Docker/Compose deployment artifacts (`Dockerfile`, `docker-compose.yml`, `.dockerignore`).
- Created 6 guides: `DEPLOYMENT_GUIDE.md`, `SECURITY_AND_PRIVACY.md`, `API_SETUP_GUIDE.md`, `BACKUP_AND_RECOVERY.md`, `OPERATIONS_GUIDE.md`, `COST_AND_FREE_TIER_GUIDE.md`.
- Added 6 M10 tests (`tests/test_m10_production_and_e2e.py`) covering auth, upload guard, quota limits, backup/restore, standalone worker, system health, and full M1–M10 E2E pipeline.

### Verification Results
- Full Pytest suite: **135 passed, 0 failed, 0 skipped** (32.05s).
- `PRAGMA integrity_check`: `ok` across **31 tables**; Live Streamlit `/_stcore/health`: **HTTP 200 `ok`**.

## 2026-12-24 — Milestone 8: Interview Preparation & Career Market Intelligence

### Completed
- Added 6 M8 tables in `app/database/models.py` (`interview_sessions`, `interview_questions`, `dsa_practice_records`, `prep_roadmap_tasks`, `market_observations`, `market_reports` — **27 domain tables** total) and idempotent `ensure_m8_tables(engine)` in `app/database/migrations.py` wired into `init_db()`.
- Implemented `app/database/repositories/interview_repo.py` and `app/database/repositories/market_repo.py`.
- Implemented `app/services/interview_prep/` (`schemas.py`, `question_generator.py`, `evaluator.py`, `dsa_bank.py`, `pipeline.py`):
  - Role-, resume-, and project-grounded question generation across 9 categories.
  - 13-topic Java DSA catalog with hints, complexity, test cases, and completion guard requiring solution notes.
  - Transparent 6-criterion text-based mock interview evaluator with explicit scope disclaimer.
  - Non-overloading daily/weekly personalized roadmap builder.
- Implemented `app/services/market_intelligence/` (`schemas.py`, `analyzer.py`): `MarketIntelligenceEngine` syncing `MarketObservation` rows from opportunities, enforcing sample-size honesty (`is_sufficient_sample`), generating weekly/monthly `MarketReport`s, and producing evidence-backed `CareerRecommendation`s.
- Built `app/dashboard/pages/interview_prep.py` and `app/dashboard/pages/market_intelligence.py`, wired `Market Intelligence` in `app/dashboard/main.py`, and marked `interview_preparation` and `career_market_intelligence` as `Active (M8)` in `app/agents/registry.py`.
- Added 5 tests in `tests/test_interview_and_market.py` and `tests/test_dashboard_smoke.py`.

### Verification Results
- Full Pytest suite: **124 passed, 0 failed, 0 skipped** (28.73s).
- CLI `init-db` (2x), `status`, `report`, and `PRAGMA integrity_check` (`ok`): **27 tables**.
- Live Streamlit `/_stcore/health`: **HTTP 200 `ok`**.

## 2026-12-24 — Milestone 10: Production Readiness, Security, Cloud Deployment & E2E Validation

### Completed
- Added PBKDF2-HMAC-SHA256 authentication (`app/utils/auth.py`) and optional login gate in `app/dashboard/main.py` (`DASHBOARD_AUTH_ENABLED`, `DASHBOARD_USERNAME`, `DASHBOARD_PASSWORD_HASH`).
- Added PDF upload validation & path-traversal guard (`app/utils/upload_guard.py`) wired into `ResumeIntelligenceEngine.upload_and_parse_pdf()`.
- Added free-tier API usage & quota protection (`app/services/quota_tracker.py`), verified SQLite backup/restore with retention (`app/services/backup_service.py`), and centralized `collect_system_health()` (`app/services/health_service.py`) integrated into `app/dashboard/pages/settings.py`.
- Added standalone background worker `worker.py` and Docker/Compose deployment artifacts (`Dockerfile`, `docker-compose.yml`, `.dockerignore`).
- Created 6 guides: `DEPLOYMENT_GUIDE.md`, `SECURITY_AND_PRIVACY.md`, `API_SETUP_GUIDE.md`, `BACKUP_AND_RECOVERY.md`, `OPERATIONS_GUIDE.md`, `COST_AND_FREE_TIER_GUIDE.md`.
- Added 6 M10 tests (`tests/test_m10_production_and_e2e.py`) covering auth, upload guard, quota limits, backup/restore, standalone worker, system health, and full M1–M10 E2E pipeline.

### Verification Results
- Full Pytest suite: **135 passed, 0 failed, 0 skipped** (32.05s).
- `PRAGMA integrity_check`: `ok` across **31 tables**; Live Streamlit `/_stcore/health`: **HTTP 200 `ok`**.

## 2026-12-24 — Milestone 9: LangGraph Multi-Agent Orchestration & Background Scheduler

### Completed
- Installed `apscheduler 3.11.4` (`tzlocal 5.4.5`) in `.venv` alongside preinstalled `langgraph`, and updated `requirements.txt`.
- Added 4 M9 tables in `app/database/models.py` (`workflow_executions`, `workflow_node_executions`, `scheduler_jobs`, `scheduler_execution_history` — **31 domain tables** total) and idempotent `ensure_m9_tables(engine)` in `app/database/migrations.py` wired into `init_db()`.
- Implemented `app/database/repositories/workflow_repo.py` and `app/agents/langgraph_manager.py` (`CareerManagerGraph` using `langgraph.graph.StateGraph` with typed `CareerManagerState`, idempotent node resumption, bounded retries, conditional routing, pause/cancel, and `ApprovalRequest` gating for external actions).
- Implemented `app/services/scheduler_service.py` (`CareerPilotScheduler` singleton using `APScheduler` in `Asia/Kolkata` timezone with duplicate-startup guard, misfire handling, pause/resume/stop, and 7 persisted scheduled jobs).
- Added CLI commands in `main.py` (`workflow-run`, `workflow-history`, `workflow-retry`, `scheduler-status`, `scheduler-start`, `scheduler-stop`) and `app/dashboard/pages/career_manager.py`, marking `career_manager` as `Active (M9)` in `app/agents/registry.py`.
- Added 5 tests in `tests/test_langgraph_and_scheduler.py` and `tests/test_dashboard_smoke.py`.

### Verification Results
- Full Pytest suite: **129 passed, 0 failed, 0 skipped** (26.34s).
- CLI `init-db` (2x), `status`, `scheduler-status`, `scheduler-start --seconds 1`, `workflow-run monthly`, `workflow-history`, and `PRAGMA integrity_check` (`ok`): **31 tables**.
- Live Streamlit `/_stcore/health`: **HTTP 200 `ok`**.

## 2026-12-24 — Milestone 10: Production Readiness, Security, Cloud Deployment & E2E Validation

### Completed
- Added PBKDF2-HMAC-SHA256 authentication (`app/utils/auth.py`) and optional login gate in `app/dashboard/main.py` (`DASHBOARD_AUTH_ENABLED`, `DASHBOARD_USERNAME`, `DASHBOARD_PASSWORD_HASH`).
- Added PDF upload validation & path-traversal guard (`app/utils/upload_guard.py`) wired into `ResumeIntelligenceEngine.upload_and_parse_pdf()`.
- Added free-tier API usage & quota protection (`app/services/quota_tracker.py`), verified SQLite backup/restore with retention (`app/services/backup_service.py`), and centralized `collect_system_health()` (`app/services/health_service.py`) integrated into `app/dashboard/pages/settings.py`.
- Added standalone background worker `worker.py` and Docker/Compose deployment artifacts (`Dockerfile`, `docker-compose.yml`, `.dockerignore`).
- Created 6 guides: `DEPLOYMENT_GUIDE.md`, `SECURITY_AND_PRIVACY.md`, `API_SETUP_GUIDE.md`, `BACKUP_AND_RECOVERY.md`, `OPERATIONS_GUIDE.md`, `COST_AND_FREE_TIER_GUIDE.md`.
- Added 6 M10 tests (`tests/test_m10_production_and_e2e.py`) covering auth, upload guard, quota limits, backup/restore, standalone worker, system health, and full M1–M10 E2E pipeline.

### Verification Results
- Full Pytest suite: **135 passed, 0 failed, 0 skipped** (32.05s).
- `PRAGMA integrity_check`: `ok` across **31 tables**; Live Streamlit `/_stcore/health`: **HTTP 200 `ok`**.
