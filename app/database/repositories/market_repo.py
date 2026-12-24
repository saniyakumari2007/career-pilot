"""Repository for MarketObservation and MarketReport records."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.database.models import MarketObservation, MarketReport


def create_market_observation(
    session: Session,
    *,
    source_type: str,
    source_url: str,
    observed_date: date,
    company_name: str,
    role_category: str,
    location: str = "",
    duration: str = "",
    stipend_text: str = "",
    skills_mentioned: list[str] | None = None,
    confidence: str = "medium",
    is_mock: bool = False,
) -> MarketObservation:
    row = MarketObservation(
        source_type=source_type,
        source_url=source_url,
        observed_date=observed_date,
        company_name=company_name,
        role_category=role_category,
        location=location,
        duration=duration,
        stipend_text=stipend_text,
        skills_mentioned=list(skills_mentioned or []),
        confidence=confidence,
        is_mock=is_mock,
    )
    session.add(row)
    session.flush()
    return row


def list_market_observations(session: Session, *, limit: int = 300) -> list[MarketObservation]:
    stmt = select(MarketObservation).order_by(desc(MarketObservation.observed_date)).limit(limit)
    return list(session.scalars(stmt).all())


def save_market_report(
    session: Session,
    *,
    report_type: str,
    period_label: str,
    sample_size: int,
    is_sufficient_sample: bool,
    summary_text: str,
    metrics: dict[str, Any],
    recommendations: list[dict[str, str]],
) -> MarketReport:
    row = MarketReport(
        report_type=report_type,
        period_label=period_label,
        sample_size=sample_size,
        is_sufficient_sample=is_sufficient_sample,
        summary_text=summary_text,
        metrics=metrics,
        recommendations=recommendations,
    )
    session.add(row)
    session.flush()
    return row


def list_market_reports(
    session: Session,
    *,
    report_type: str | None = None,
    limit: int = 50,
) -> list[MarketReport]:
    stmt = select(MarketReport).order_by(desc(MarketReport.created_at))
    if report_type:
        stmt = stmt.where(MarketReport.report_type == report_type)
    return list(session.scalars(stmt.limit(limit)).all())
