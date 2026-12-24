"""Grounded LinkedIn message & connection note generator (Milestone 5)."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config.settings import Settings, get_settings
from app.database.models import Company, Opportunity, Recruiter, UserProfile
from app.services.linkedin_networking.schemas import (
    GeneratedLinkedInMessage,
    NetworkingMessageType,
)

logger = logging.getLogger(__name__)


def _truncate_cleanly(text: str, max_chars: int) -> str:
    """Trim text to at most max_chars without cutting words awkwardly."""
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_chars:
        return cleaned
    if max_chars <= 3:
        return cleaned[:max_chars]
    sliced = cleaned[: max_chars - 3].rsplit(" ", 1)[0].rstrip(" ,;:-")
    if not sliced:
        sliced = cleaned[: max_chars - 3]
    return f"{sliced}..."


def _first_name(full_name: str | None) -> str:
    raw = (full_name or "").strip()
    if not raw:
        return "there"
    return raw.split()[0]


class LinkedInMessageGenerator:
    """Generate personalized, evidence-grounded LinkedIn drafts with length limits."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def max_chars_for_type(self, message_type: NetworkingMessageType) -> int:
        if message_type == "connection_request":
            return self.settings.linkedin_connection_note_max_chars
        return self.settings.linkedin_message_max_chars

    def generate(
        self,
        *,
        message_type: NetworkingMessageType,
        recruiter: Recruiter,
        company: Company | None = None,
        opportunity: Opportunity | None = None,
        profile: UserProfile | None = None,
        custom_focus: str = "",
        use_llm: bool = True,
        mock_mode: bool = False,
    ) -> GeneratedLinkedInMessage:
        max_chars = self.max_chars_for_type(message_type)
        evidence_used, missing_evidence, warnings = self._collect_context_summary(
            recruiter=recruiter,
            company=company,
            opportunity=opportunity,
            profile=profile,
        )

        if mock_mode:
            content = self._build_deterministic_message(
                message_type=message_type,
                recruiter=recruiter,
                company=company,
                opportunity=opportunity,
                profile=profile,
                custom_focus=custom_focus,
                max_chars=max_chars,
            )
            return GeneratedLinkedInMessage(
                message_type=message_type,
                content=content,
                char_count=len(content),
                max_chars=max_chars,
                generation_mode="mock",
                warnings=warnings,
                evidence_used=evidence_used,
                missing_evidence=missing_evidence,
            )

        if use_llm and self.settings.nvidia_api_key:
            llm_text = self._try_nvidia_generation(
                message_type=message_type,
                recruiter=recruiter,
                company=company,
                opportunity=opportunity,
                profile=profile,
                custom_focus=custom_focus,
                max_chars=max_chars,
            )
            if llm_text:
                bounded = _truncate_cleanly(llm_text, max_chars)
                if len(llm_text.strip()) > max_chars:
                    warnings.append(
                        f"LLM draft exceeded {max_chars} chars and was cleanly shortened."
                    )
                return GeneratedLinkedInMessage(
                    message_type=message_type,
                    content=bounded,
                    char_count=len(bounded),
                    max_chars=max_chars,
                    generation_mode="nvidia_llm",
                    warnings=warnings,
                    evidence_used=evidence_used,
                    missing_evidence=missing_evidence,
                )
            warnings.append("NVIDIA LLM unavailable or failed; used deterministic grounded template.")

        content = self._build_deterministic_message(
            message_type=message_type,
            recruiter=recruiter,
            company=company,
            opportunity=opportunity,
            profile=profile,
            custom_focus=custom_focus,
            max_chars=max_chars,
        )
        return GeneratedLinkedInMessage(
            message_type=message_type,
            content=content,
            char_count=len(content),
            max_chars=max_chars,
            generation_mode="deterministic_fallback",
            warnings=warnings,
            evidence_used=evidence_used,
            missing_evidence=missing_evidence,
        )

    def _collect_context_summary(
        self,
        *,
        recruiter: Recruiter,
        company: Company | None,
        opportunity: Opportunity | None,
        profile: UserProfile | None,
    ) -> tuple[list[str], list[str], list[str]]:
        evidence_used: list[str] = []
        missing_evidence: list[str] = []
        warnings: list[str] = []

        if recruiter.name:
            evidence_used.append(f"Contact: {recruiter.name}")
        if recruiter.role:
            evidence_used.append(f"Role: {recruiter.role}")
        else:
            missing_evidence.append("Contact's public role is unspecified.")

        if company and company.name:
            evidence_used.append(f"Company: {company.name}")
            if company.ai_ml_activities:
                evidence_used.append("Company AI/ML activities")
        elif recruiter.company_name:
            evidence_used.append(f"Company: {recruiter.company_name}")
        else:
            missing_evidence.append("Company name is missing.")

        if opportunity:
            evidence_used.append(f"Opportunity: {opportunity.position}")

        if profile:
            evidence_used.append(f"Profile: {profile.university} ({profile.academic_year})")
            if profile.flagship_project:
                evidence_used.append("Flagship project: GENESIS")

        if recruiter.verification_status in ("needs_verification", "unverified"):
            warnings.append(
                f"Contact verification status is '{recruiter.verification_status}'. Review public profile before sending."
            )
        return evidence_used, missing_evidence, warnings

    def _build_deterministic_message(
        self,
        *,
        message_type: NetworkingMessageType,
        recruiter: Recruiter,
        company: Company | None,
        opportunity: Opportunity | None,
        profile: UserProfile | None,
        custom_focus: str,
        max_chars: int,
    ) -> str:
        first = _first_name(recruiter.name)
        company_name = (company.name if company else recruiter.company_name) or "your team"
        role_phrase = recruiter.role.strip() if recruiter.role else "your work"
        university = profile.university if profile else "VIT-AP University"
        degree = profile.degree if profile else "B.Tech CSE"
        target_period = profile.target_window if profile else "May-June 2027"
        sender_name = profile.full_name if profile and profile.full_name else "Saniya"
        project_snippet = (
            "GENESIS (multi-agent research auditing)"
            if (profile and profile.flagship_project)
            else "multi-agent GenAI and RAG systems"
        )
        focus_note = f" {custom_focus.strip()}" if custom_focus.strip() else ""

        if message_type == "connection_request":
            if opportunity:
                raw = (
                    f"Hi {first}, I'm a {degree} student at {university} building {project_snippet}. "
                    f"I'm interested in {company_name}'s {opportunity.position} and {role_phrase}. "
                    f"Would love to connect ahead of {target_period} internships."
                )
            else:
                raw = (
                    f"Hi {first}, I'm a {degree} student at {university} working on {project_snippet}. "
                    f"I admire {company_name}'s AI work and your role as {role_phrase}. "
                    f"Would value connecting ahead of {target_period}."
                )
            return _truncate_cleanly(raw, max_chars)

        if message_type == "recruiter_networking":
            opp_line = (
                f"I recently came across the {opportunity.position} role at {company_name} and wanted to introduce myself."
                if opportunity
                else f"I am following {company_name}'s technical teams closely and wanted to introduce myself."
            )
            raw = (
                f"Hi {first},\n\n"
                f"I am a {degree} student at {university} (CGPA {profile.cgpa if profile else 9.0}), "
                f"currently Co-Lead of Generative AI in our university club and building {project_snippet}. "
                f"{opp_line} I am looking for a two-month technical internship in {target_period} "
                f"focused on Generative AI, Agentic AI, LLMs, RAG, or Python engineering.{focus_note}\n\n"
                f"Thank you for your time, and I would be glad to stay connected.\n"
                f"Best regards,\n{sender_name}"
            )
            return _truncate_cleanly(raw, max_chars)

        if message_type == "technical_networking":
            ai_context = (
                company.ai_ml_activities[:120].strip()
                if company and company.ai_ml_activities
                else f"applied AI and software engineering at {company_name}"
            )
            raw = (
                f"Hi {first},\n\n"
                f"Your work as {role_phrase} at {company_name}—especially around {ai_context}—caught my interest. "
                f"I am a {degree} student at {university} building {project_snippet} with Python, LangGraph, and RAG pipelines. "
                f"As I prepare for {target_period} technical internships, I would appreciate connecting and learning from your team's engineering work.{focus_note}\n\n"
                f"Best regards,\n{sender_name}"
            )
            return _truncate_cleanly(raw, max_chars)

        if message_type == "research_networking":
            research_context = (
                company.research_activities[:120].strip()
                if company and company.research_activities
                else f"AI and research initiatives at {company_name}"
            )
            raw = (
                f"Hi {first},\n\n"
                f"I am a {degree} student at {university} (CGPA {profile.cgpa if profile else 9.0}) "
                f"currently developing {project_snippet}. I have been reading about {research_context} "
                f"and your work as {role_phrase}. I am targeting a two-month research or AI/ML internship in {target_period} "
                f"and would be grateful to connect.{focus_note}\n\n"
                f"Warm regards,\n{sender_name}"
            )
            return _truncate_cleanly(raw, max_chars)

        # follow_up
        raw = (
            f"Hi {first},\n\n"
            f"Thank you for connecting earlier. I wanted to briefly follow up as I continue building {project_snippet} "
            f"at {university} ahead of {target_period} internships. If there are public updates or upcoming early-career "
            f"openings at {company_name} worth watching, I would appreciate any pointers.{focus_note}\n\n"
            f"Best regards,\n{sender_name}"
        )
        return _truncate_cleanly(raw, max_chars)

    def _try_nvidia_generation(
        self,
        *,
        message_type: NetworkingMessageType,
        recruiter: Recruiter,
        company: Company | None,
        opportunity: Opportunity | None,
        profile: UserProfile | None,
        custom_focus: str,
        max_chars: int,
    ) -> str | None:
        company_name = (company.name if company else recruiter.company_name) or "the organization"
        system_prompt = (
            "You write concise, respectful, truthful LinkedIn networking messages for an undergraduate CSE student. "
            "Rules: NEVER invent prior conversations, job openings, hiring authority, or credentials not in the provided facts. "
            f"Strictly stay under {max_chars} characters. Output only the message text."
        )
        facts: dict[str, Any] = {
            "message_type": message_type,
            "max_chars": max_chars,
            "contact_name": recruiter.name,
            "contact_role": recruiter.role,
            "company_name": company_name,
            "company_ai_ml": company.ai_ml_activities if company else "",
            "opportunity_position": opportunity.position if opportunity else "",
            "student_university": profile.university if profile else "VIT-AP University",
            "student_degree": profile.degree if profile else "B.Tech CSE",
            "student_project": profile.flagship_project if profile else "GENESIS multi-agent research auditing system",
            "target_period": profile.target_window if profile else "May-June 2027",
            "custom_focus": custom_focus,
        }
        url = f"{self.settings.nvidia_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.nvidia_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.settings.nvidia_model,
            "temperature": 0.3,
            "max_tokens": 350,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Draft a grounded LinkedIn message from these verified facts:\n{facts}"},
            ],
        }
        try:
            with httpx.Client(timeout=self.settings.discovery_timeout_sec) as client:
                resp = client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                return None
            content = str(choices[0].get("message", {}).get("content", "")).strip()
            return content or None
        except Exception as exc:
            logger.warning("NVIDIA LinkedIn message generation fallback triggered: %s", type(exc).__name__)
            return None
