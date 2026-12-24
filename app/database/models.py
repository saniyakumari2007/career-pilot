"""Relational schema for CAREER PILOT (16 core tables + persistent system_state).

Uses portable SQLAlchemy 2.0 types so migrating from SQLite to PostgreSQL
only requires changing `DATABASE_URL` and running schema migrations.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, new_id, utc_now

APPLICATION_STATUSES: tuple[str, ...] = (
    "Saved",
    "Researching",
    "Preparing",
    "Ready for Review",
    "Discovered",
    "Under Review",
    "Shortlisted",
    "Ready to Apply",
    "Submitted",
    "Assessment",
    "Interview",
    "Offer",
    "Selected",
    "Rejected",
    "Withdrawn",
    "Expired",
)

VERIFICATION_STATUSES: tuple[str, ...] = (
    "verified",
    "partially_verified",
    "needs_verification",
    "unverified",
)

ELIGIBILITY_STATUSES: tuple[str, ...] = (
    "eligible",
    "ineligible",
    "needs_verification",
)

ORGANIZATION_CATEGORIES: tuple[str, ...] = (
    "government",
    "research_lab",
    "university",
    "startup",
    "private_company",
    "public_company",
    "nonprofit",
    "other",
    "unknown",
)

INTERNSHIP_AVAILABILITY_STATUSES: tuple[str, ...] = (
    "confirmed_available",
    "no_current_opening_found",
    "historical_openings",
    "unknown",
    "needs_verification",
)

RESEARCH_STATUSES: tuple[str, ...] = (
    "pending",
    "in_progress",
    "completed",
    "failed",
    "needs_refresh",
)

RECRUITER_CONTACT_STATUSES: tuple[str, ...] = (
    "Identified",
    "Draft Prepared",
    "Approved",
    "Contacted",
    "Replied",
    "Archived",
)

RELATIONSHIP_TYPES: tuple[str, ...] = (
    "explicit_role_contact",
    "department_or_domain_match",
    "university_hiring_match",
    "general_company_contact",
    "needs_verification",
)

RELATIONSHIP_CONFIDENCE_LEVELS: tuple[str, ...] = (
    "high",
    "medium",
    "low",
)

EMAIL_OUTREACH_CATEGORIES: tuple[str, ...] = (
    "internship_inquiry",
    "recruiter_introduction",
    "technical_internship_interest",
    "research_internship_inquiry",
    "application_follow_up",
    "recruiter_reply",
    "enquiry",
)

EMAIL_STATUSES: tuple[str, ...] = (
    "Draft",
    "Draft Generated",
    "Draft Saved",
    "Approved",
    "Sent",
    "Replied",
    "Follow-up Due",
    "Closed",
    "Cancelled",
)

NETWORKING_CATEGORIES: tuple[str, ...] = (
    "connection_request",
    "recruiter_networking",
    "technical_networking",
    "research_networking",
    "follow_up",
)

NETWORKING_STATUSES: tuple[str, ...] = (
    "Identified",
    "Draft",
    "Message Generated",
    "Ready for Review",
    "Approved",
    "Manually Sent",
    "Connected",
    "Replied",
    "Follow-up Due",
    "Closed",
    "Archived",
)


class UserProfile(Base, TimestampMixin):
    """Persistent editable user profile and internship preferences."""

    __tablename__ = "user_profiles"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default="default")
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    degree: Mapped[str] = mapped_column(String(200), nullable=False)
    university: Mapped[str] = mapped_column(String(200), nullable=False)
    academic_year: Mapped[str] = mapped_column(String(120), nullable=False)
    cgpa: Mapped[float | None] = mapped_column(Float, nullable=True)
    cgpa_note: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    github_url: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    linkedin_url: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    email: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    primary_interests: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    flagship_project: Mapped[str] = mapped_column(Text, default="", nullable=False)
    leadership_roles: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    target_window: Mapped[str] = mapped_column(String(120), default="May–June 2027", nullable=False)
    preferred_duration: Mapped[str] = mapped_column(String(120), default="Exactly 2 months", nullable=False)
    location_priorities: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    preferred_opportunity_types: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    paid_preferred: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)


class Company(Base, TimestampMixin):
    """Permanent company intelligence record (prevents redundant research)."""

    __tablename__ = "companies"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("cmp"))
    dedup_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    website_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    careers_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    domain: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    primary_products: Mapped[str] = mapped_column(Text, default="", nullable=False)
    ai_ml_activities: Mapped[str] = mapped_column(Text, default="", nullable=False)
    relevant_departments: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    recruitment_info: Mapped[str] = mapped_column(Text, default="", nullable=False)
    hiring_signals: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(40), default="needs_verification", nullable=False
    )
    source_urls: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    last_researched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # M3 enhancements: classification, locations, research, internship availability, scoring, freshness
    organization_category: Mapped[str] = mapped_column(
        String(40), default="unknown", nullable=False, index=True
    )
    locations: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    headquarters_location: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    research_activities: Mapped[str] = mapped_column(Text, default="", nullable=False)
    technical_domains: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    internship_availability: Mapped[str] = mapped_column(
        String(40), default="unknown", nullable=False, index=True
    )
    internship_information: Mapped[str] = mapped_column(Text, default="", nullable=False)
    internship_last_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    company_priority_score: Mapped[float] = mapped_column(
        Float, default=0.0, nullable=False, index=True
    )
    company_score_breakdown: Mapped[dict[str, float]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    company_score_explanation: Mapped[str] = mapped_column(Text, default="", nullable=False)
    company_score_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    research_status: Mapped[str] = mapped_column(
        String(40), default="pending", nullable=False, index=True
    )
    research_last_error: Mapped[str] = mapped_column(Text, default="", nullable=False)
    research_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class CompanyResearchHistory(Base):
    """Auditable history of company research operations and source provenance."""

    __tablename__ = "company_research_history"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("crh"))
    company_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True
    )
    research_run_id: Mapped[str] = mapped_column(String(64), default="", nullable=False, index=True)
    research_type: Mapped[str] = mapped_column(String(60), default="general", nullable=False)
    research_status: Mapped[str] = mapped_column(
        String(40), default="completed", nullable=False, index=True
    )
    source_urls: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    findings_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(40), default="needs_verification", nullable=False
    )
    researched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    # Named `research_metadata` in Python to avoid clashing with SQLAlchemy's `Base.metadata`.
    research_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSON, default=dict, nullable=False
    )


class Opportunity(Base, TimestampMixin):
    """Discovered internship / research programme record."""

    __tablename__ = "opportunities"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("opp"))
    dedup_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    company_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True
    )
    company_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    position: Mapped[str] = mapped_column(String(250), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    official_apply_url: Mapped[str] = mapped_column(String(700), default="", nullable=False)
    source_url: Mapped[str] = mapped_column(String(700), default="", nullable=False)
    discovered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False, index=True
    )
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    duration: Mapped[str] = mapped_column(String(120), default="Unknown", nullable=False)
    stipend: Mapped[str] = mapped_column(String(120), default="Unknown", nullable=False)
    is_paid: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    location: Mapped[str] = mapped_column(String(200), default="Unknown", nullable=False)
    work_mode: Mapped[str] = mapped_column(String(60), default="Unknown", nullable=False)
    eligibility_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    eligibility_status: Mapped[str] = mapped_column(
        String(40), default="needs_verification", nullable=False, index=True
    )
    required_skills: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    relevance_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False, index=True)
    score_breakdown: Mapped[dict[str, float]] = mapped_column(JSON, default=dict, nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(40), default="needs_verification", nullable=False, index=True
    )
    application_status: Mapped[str] = mapped_column(
        String(40), default="Discovered", nullable=False, index=True
    )
    uncertainty_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)


class Recruiter(Base, TimestampMixin):
    """Publicly available recruiter / manager / researcher / alumni contact."""

    __tablename__ = "recruiters"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("rec"))
    dedup_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    company_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True
    )
    opportunity_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("opportunities.id", ondelete="SET NULL"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    company_name: Mapped[str] = mapped_column(String(200), default="", nullable=False, index=True)
    public_profile_url: Mapped[str] = mapped_column(String(700), default="", nullable=False)
    public_email: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    relevance_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    discovered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    contact_status: Mapped[str] = mapped_column(String(60), default="Identified", nullable=False)
    source_note: Mapped[str] = mapped_column(String(300), default="", nullable=False)

    # M3 enhancements: distinct source URL, verification, relevance score, freshness, notes
    source_url: Mapped[str] = mapped_column(String(700), default="", nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(40), default="needs_verification", nullable=False, index=True
    )
    relevance_score: Mapped[float] = mapped_column(
        Float, default=0.0, nullable=False, index=True
    )
    last_researched_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    research_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)


class RecruiterOpportunityLink(Base, TimestampMixin):
    """Many-to-many relationship mapping recruiters/contacts to specific opportunities."""

    __tablename__ = "recruiter_opportunity_links"
    __table_args__ = (
        UniqueConstraint("recruiter_id", "opportunity_id", name="uq_recruiter_opportunity_pair"),
        CheckConstraint("match_score >= 0.0 AND match_score <= 100.0", name="ck_rol_match_score_range"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("rol"))
    dedup_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    company_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("companies.id", ondelete="CASCADE"), nullable=True, index=True
    )
    recruiter_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("recruiters.id", ondelete="CASCADE"), nullable=False, index=True
    )
    opportunity_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=False, index=True
    )
    relationship_type: Mapped[str] = mapped_column(
        String(40), default="needs_verification", nullable=False, index=True
    )
    confidence_level: Mapped[str] = mapped_column(
        String(30), default="low", nullable=False, index=True
    )
    match_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False, index=True)
    verification_status: Mapped[str] = mapped_column(
        String(40), default="needs_verification", nullable=False
    )
    evidence_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    source_urls: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    is_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class NetworkingHistory(Base, TimestampMixin):
    """LinkedIn connection drafts, follow-up notes, and logged interactions."""

    __tablename__ = "networking_history"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("net"))
    dedup_key: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    company_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True
    )
    recruiter_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("recruiters.id", ondelete="SET NULL"), nullable=True, index=True
    )
    opportunity_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("opportunities.id", ondelete="SET NULL"), nullable=True, index=True
    )
    parent_networking_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("networking_history.id", ondelete="SET NULL"), nullable=True, index=True
    )
    platform: Mapped[str] = mapped_column(String(40), default="LinkedIn", nullable=False)
    message_type: Mapped[str] = mapped_column(String(60), default="connection_request", nullable=False)
    public_profile_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    draft_content: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="Draft", nullable=False, index=True)
    approval_status: Mapped[str] = mapped_column(String(40), default="pending", nullable=False)
    follow_up_eligible: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    follow_up_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    manually_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reply_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    interacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    evidence_sources: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Application(Base, TimestampMixin):
    """Tracked internship application (prevents duplicate submissions)."""

    __tablename__ = "applications"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("app"))
    dedup_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    opportunity_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("opportunities.id", ondelete="SET NULL"), nullable=True, index=True
    )
    company_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True
    )
    resume_version_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("resume_versions.id", ondelete="SET NULL"), nullable=True
    )
    company_name: Mapped[str] = mapped_column(String(200), nullable=False)
    position: Mapped[str] = mapped_column(String(250), nullable=False)
    status: Mapped[str] = mapped_column(
        String(40), default="Discovered", nullable=False, index=True
    )
    official_form_url: Mapped[str] = mapped_column(String(700), default="", nullable=False)
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    prepared_answers: Mapped[dict[str, str]] = mapped_column(JSON, default=dict, nullable=False)
    attached_documents: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    confirmation_details: Mapped[str] = mapped_column(Text, default="", nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    source_url: Mapped[str] = mapped_column(String(700), default="", nullable=False)
    source_type: Mapped[str] = mapped_column(String(60), default="manual", nullable=False)
    approval_status: Mapped[str] = mapped_column(String(40), default="pending", nullable=False)
    eligibility_status: Mapped[str] = mapped_column(String(40), default="needs_verification", nullable=False)
    eligibility_details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    resume_match_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    resume_match_details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    cover_letter_draft: Mapped[str] = mapped_column(Text, default="", nullable=False)
    preparation_package: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    documents_checklist: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    reminder_sent_offsets: Mapped[list[int]] = mapped_column(JSON, default=list, nullable=False)
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class ApplicationStatusHistory(Base):
    """Immutable audit trail of every Application status transition."""

    __tablename__ = "application_status_history"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("ash"))
    application_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_status: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    to_status: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    changed_by: Mapped[str] = mapped_column(String(80), default="system", nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class EmailRecord(Base, TimestampMixin):
    """Gmail drafts, sent emails, and reply threads linked to opportunities/contacts."""

    __tablename__ = "email_records"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("eml"))
    dedup_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    company_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True
    )
    opportunity_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("opportunities.id", ondelete="SET NULL"), nullable=True, index=True
    )
    recruiter_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("recruiters.id", ondelete="SET NULL"), nullable=True, index=True
    )
    gmail_draft_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    gmail_message_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    gmail_thread_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    direction: Mapped[str] = mapped_column(String(20), default="outbound", nullable=False)
    email_type: Mapped[str] = mapped_column(String(40), default="enquiry", nullable=False)
    recipient: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    subject: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="Draft Generated", nullable=False, index=True)
    approval_status: Mapped[str] = mapped_column(String(40), default="pending", nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # M4 enhancements: follow-up linkage, reply tracking, provenance, and notes
    parent_email_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("email_records.id", ondelete="SET NULL"), nullable=True, index=True
    )
    follow_up_eligible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    follow_up_due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reply_received_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    recipient_source: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class ResumeVersion(Base, TimestampMixin):
    """Versioned resume storage with ATS notes and approval state."""

    __tablename__ = "resume_versions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("res"))
    version_label: Mapped[str] = mapped_column(String(100), nullable=False)
    target_opportunity_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("opportunities.id", ondelete="SET NULL"), nullable=True
    )
    source_file_path: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    extracted_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    extracted_skills: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    extracted_projects: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    ats_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    suggestions: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    approval_status: Mapped[str] = mapped_column(String(40), default="pending", nullable=False)
    is_base: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    parse_status: Mapped[str] = mapped_column(String(40), default="pending", nullable=False)
    parse_warnings: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    extracted_sections: Mapped[dict[str, str]] = mapped_column(JSON, default=dict, nullable=False)
    extracted_certifications: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    extracted_achievements: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    quality_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    quality_report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    ats_report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class ResumeAnalysisHistory(Base):
    """Preserved historical quality, ATS, and opportunity-match assessments for resumes."""

    __tablename__ = "resume_analysis_history"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("rah"))
    resume_version_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("resume_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    opportunity_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("opportunities.id", ondelete="SET NULL"), nullable=True, index=True
    )
    application_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("applications.id", ondelete="SET NULL"), nullable=True, index=True
    )
    analysis_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Skill(Base, TimestampMixin):
    """Tracked technical skill with user proficiency and market demand metrics."""

    __tablename__ = "skills"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("skl"))
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(80), default="General", nullable=False)
    user_has_skill: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    proficiency_level: Mapped[str] = mapped_column(String(40), default="unknown", nullable=False)
    demand_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    priority: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    learning_recommendation: Mapped[str] = mapped_column(Text, default="", nullable=False)
    evidence_status: Mapped[str] = mapped_column(String(40), default="missing", nullable=False)
    learning_status: Mapped[str] = mapped_column(String(40), default="not_started", nullable=False)
    evidence_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    priority_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    roadmap_details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class Task(Base, TimestampMixin):
    """Scheduled or ad-hoc task managed by the Career Manager Agent."""

    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("tsk"))
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    agent_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="pending", nullable=False, index=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    related_company_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    related_opportunity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    last_error: Mapped[str] = mapped_column(Text, default="", nullable=False)


class AgentExecution(Base):
    """Immutable audit log of every agent action."""

    __tablename__ = "agent_executions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("exec"))
    agent_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    task_description: Mapped[str] = mapped_column(Text, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False, index=True
    )
    input_reference: Mapped[str] = mapped_column(Text, default="", nullable=False)
    output_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    execution_status: Mapped[str] = mapped_column(
        String(40), default="success", nullable=False, index=True
    )
    error_details: Mapped[str] = mapped_column(Text, default="", nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    related_company_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    related_opportunity_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    __table_args__ = (
        Index("ix_agent_executions_agent_ts", "agent_name", "timestamp"),
    )


class ErrorLog(Base):
    """Structured error log for failure tracking and recovery diagnostics."""

    __tablename__ = "error_logs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("err"))
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False, index=True
    )
    component: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(20), default="ERROR", nullable=False)
    error_type: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    traceback_excerpt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    execution_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("agent_executions.id", ondelete="SET NULL"), nullable=True
    )
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class DailyActivityLog(Base, TimestampMixin):
    """Persisted daily rollup computed strictly from real recorded database events."""

    __tablename__ = "daily_activity_logs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("day"))
    report_date: Mapped[date] = mapped_column(Date, unique=True, nullable=False, index=True)
    internships_discovered: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    relevant_opportunities: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    companies_researched: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    recruiters_identified: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    email_drafts_created: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    linkedin_messages_prepared: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    applications_submitted: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    errors_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pending_approvals: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    agent_executions_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    report_markdown: Mapped[str] = mapped_column(Text, default="", nullable=False)


class WeeklyReport(Base, TimestampMixin):
    """Persisted weekly summary report generated from real activity records."""

    __tablename__ = "weekly_reports"
    __table_args__ = (UniqueConstraint("week_start", "week_end", name="uq_weekly_range"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("wk"))
    week_start: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    week_end: Mapped[date] = mapped_column(Date, nullable=False)
    metrics: Mapped[dict[str, int]] = mapped_column(JSON, default=dict, nullable=False)
    highlights: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    report_markdown: Mapped[str] = mapped_column(Text, default="", nullable=False)


class MonthlyReport(Base, TimestampMixin):
    """Persisted monthly Career Market Intelligence & activity report."""

    __tablename__ = "monthly_reports"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("mo"))
    report_month: Mapped[str] = mapped_column(String(7), unique=True, nullable=False, index=True)
    metrics: Mapped[dict[str, int]] = mapped_column(JSON, default=dict, nullable=False)
    verified_findings: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    predictions: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    report_markdown: Mapped[str] = mapped_column(Text, default="", nullable=False)


class ApprovalRequest(Base, TimestampMixin):
    """Explicit human-in-the-loop approval queue for external or sensitive actions."""

    __tablename__ = "approval_requests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("apr"))
    action_type: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    agent_name: Mapped[str] = mapped_column(String(100), nullable=False)
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    payload_preview: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    target_table: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    target_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False, index=True)
    decision_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SystemState(Base, TimestampMixin):
    """Key-value store for persistent operational flags (pause/stop, last run, version)."""

    __tablename__ = "system_state"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="", nullable=False)


class InterviewSession(Base, TimestampMixin):
    """Persistent mock or structured interview preparation session."""

    __tablename__ = "interview_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("ivs"))
    opportunity_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("opportunities.id", ondelete="SET NULL"), nullable=True, index=True
    )
    application_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("applications.id", ondelete="SET NULL"), nullable=True, index=True
    )
    resume_version_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("resume_versions.id", ondelete="SET NULL"), nullable=True
    )
    category: Mapped[str] = mapped_column(String(80), default="mixed", nullable=False, index=True)
    difficulty: Mapped[str] = mapped_column(String(30), default="medium", nullable=False)
    target_role: Mapped[str] = mapped_column(String(200), default="AI/ML & GenAI Intern", nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="in_progress", nullable=False, index=True)
    overall_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    weak_topics: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class InterviewQuestion(Base):
    """Role-grounded interview question and answer evaluation record."""

    __tablename__ = "interview_questions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("ivq"))
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("interview_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    opportunity_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("opportunities.id", ondelete="SET NULL"), nullable=True, index=True
    )
    category: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    difficulty: Mapped[str] = mapped_column(String(30), default="medium", nullable=False)
    relevant_skill: Mapped[str] = mapped_column(String(120), default="General", nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    why_it_matters: Mapped[str] = mapped_column(Text, default="", nullable=False)
    expected_concepts: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    suggested_structure: Mapped[str] = mapped_column(Text, default="", nullable=False)
    user_project_ref: Mapped[str] = mapped_column(String(250), default="", nullable=False)
    source_evidence: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    user_answer: Mapped[str] = mapped_column(Text, default="", nullable=False)
    evaluation_status: Mapped[str] = mapped_column(String(40), default="pending", nullable=False, index=True)
    evaluation_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    missing_concepts: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    feedback: Mapped[str] = mapped_column(Text, default="", nullable=False)
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class DSAPracticeRecord(Base, TimestampMixin):
    """Structured DSA problem & practice history (Java primary)."""

    __tablename__ = "dsa_practice_records"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("dsa"))
    topic: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    problem_title: Mapped[str] = mapped_column(String(200), nullable=False)
    language: Mapped[str] = mapped_column(String(40), default="Java", nullable=False)
    difficulty: Mapped[str] = mapped_column(String(30), default="Medium", nullable=False)
    problem_statement: Mapped[str] = mapped_column(Text, default="", nullable=False)
    constraints_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    hints: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    expected_approach: Mapped[str] = mapped_column(Text, default="", nullable=False)
    time_complexity: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    space_complexity: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    test_cases: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="not_started", nullable=False, index=True)
    user_solution_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    last_practiced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PrepRoadmapTask(Base):
    """Realistic daily/weekly interview preparation task."""

    __tablename__ = "prep_roadmap_tasks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("prt"))
    opportunity_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("opportunities.id", ondelete="SET NULL"), nullable=True, index=True
    )
    cadence: Mapped[str] = mapped_column(String(20), default="daily", nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    topic: Mapped[str] = mapped_column(String(120), default="General", nullable=False)
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    priority: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False, index=True)
    rationale: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MarketObservation(Base):
    """Evidence-backed internship market observation with source provenance."""

    __tablename__ = "market_observations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("mob"))
    source_type: Mapped[str] = mapped_column(String(60), default="opportunity_db", nullable=False)
    source_url: Mapped[str] = mapped_column(String(700), default="", nullable=False)
    observed_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    company_name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    role_category: Mapped[str] = mapped_column(String(120), default="AI/ML", nullable=False, index=True)
    location: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    duration: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    stipend_text: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    skills_mentioned: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    confidence: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class MarketReport(Base):
    """Weekly or monthly Career Market Intelligence report."""

    __tablename__ = "market_reports"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("mktr"))
    report_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    period_label: Mapped[str] = mapped_column(String(60), nullable=False)
    sample_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_sufficient_sample: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    summary_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    recommendations: Mapped[list[dict[str, str]]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class WorkflowExecution(Base, TimestampMixin):
    """Persistent LangGraph Career Manager workflow execution & checkpoint record."""

    __tablename__ = "workflow_executions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("wfx"))
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    workflow_type: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    mode: Mapped[str] = mapped_column(String(20), default="mock", nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="pending", nullable=False, index=True)
    current_node: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    completed_nodes: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    failed_nodes: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    state_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    approval_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    error_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WorkflowNodeExecution(Base):
    """Node-level audit trail for a LangGraph workflow execution."""

    __tablename__ = "workflow_node_executions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("wfn"))
    workflow_execution_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workflow_executions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    node_name: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    error_details: Mapped[str] = mapped_column(Text, default="", nullable=False)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class SchedulerJobConfig(Base, TimestampMixin):
    """Persistent APScheduler job configuration and last/next execution status."""

    __tablename__ = "scheduler_jobs"

    job_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    job_name: Mapped[str] = mapped_column(String(160), nullable=False)
    workflow_type: Mapped[str] = mapped_column(String(60), nullable=False)
    schedule_spec: Mapped[str] = mapped_column(String(80), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_status: Mapped[str] = mapped_column(String(40), default="idle", nullable=False)


class SchedulerExecutionHistory(Base):
    """Audit history of APScheduler job runs."""

    __tablename__ = "scheduler_execution_history"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("sch"))
    job_id: Mapped[str] = mapped_column(
        String(80), ForeignKey("scheduler_jobs.job_id", ondelete="CASCADE"), nullable=False, index=True
    )
    workflow_execution_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_details: Mapped[str] = mapped_column(Text, default="", nullable=False)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
