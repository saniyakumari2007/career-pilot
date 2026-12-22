"""Grounded, evidence-based email draft generator (NVIDIA API + deterministic fallback).

Never fabricates qualifications, projects, previous conversations, or recipient emails.
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from app.services.discovery.http_utils import RateLimiter, retry_with_backoff
from app.services.discovery.tavily_client import DiscoveryClientError
from app.services.email_outreach.schemas import EmailCategory, GeneratedEmailDraft
from app.utils.security import redact_secrets

_SYSTEM_PROMPT = """You are drafting a concise, natural, human-sounding internship outreach email
for a B.Tech CSE student at VIT-AP University.
STRICT RULES:
1. Use ONLY the verified facts provided in the context (academic background, GENESIS project,
   leadership, skills, company details, recruiter role, and opportunity).
2. NEVER invent previous conversations, personal connections, certifications, or experience.
3. Avoid excessive flattery, clichés ("I hope this email finds you well"), and generic filler.
4. Keep the email body under 170 words.
5. Output ONLY valid JSON:
{"subject": "string", "body": "string"}"""


def _strip_code_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def generate_template_email(
    *,
    email_type: EmailCategory,
    profile: dict[str, Any],
    company: dict[str, Any] | None = None,
    recruiter: dict[str, Any] | None = None,
    opportunity: dict[str, Any] | None = None,
    recipient_email: str = "",
    recipient_source: str = "",
    incoming_context: str = "",
) -> GeneratedEmailDraft:
    """Deterministic, zero-fabrication email draft grounded in stored DB facts."""
    missing: list[str] = []
    student_name = str(profile.get("full_name") or "Saniya Kumari").strip()
    degree = str(profile.get("degree") or "B.Tech Computer Science Engineering").strip()
    university = str(profile.get("university") or "VIT-AP University").strip()
    academic_year = str(profile.get("academic_year") or "Second year").strip()
    cgpa = profile.get("cgpa")
    cgpa_str = f" (CGPA: {cgpa:.1f})" if isinstance(cgpa, (int, float)) and cgpa > 0 else ""
    flagship = str(profile.get("flagship_project") or "").strip()
    interests = [str(i) for i in (profile.get("primary_interests") or [])][:4]
    target_window = str(profile.get("target_window") or "May–June 2027").strip()
    duration = str(profile.get("preferred_duration") or "two months").strip()
    github = str(profile.get("github_url") or "").strip()

    comp_name = str((company or {}).get("name") or (opportunity or {}).get("company_name") or "[Company Name]").strip()
    if comp_name == "[Company Name]":
        missing.append("company_name")

    rec_name = str((recruiter or {}).get("name") or "").strip()
    rec_role = str((recruiter or {}).get("role") or "").strip()
    greeting = f"Dear {rec_name}," if rec_name else "Hello,"
    if not rec_name:
        missing.append("recruiter_name")

    pos_title = str((opportunity or {}).get("position") or "").strip()
    if not pos_title and email_type in ("internship_inquiry", "application_follow_up"):
        missing.append("opportunity_position")

    if not recipient_email:
        missing.append("verified_recipient_email")

    ai_work = str((company or {}).get("ai_ml_activities") or (company or {}).get("research_activities") or "").strip()
    company_ref = f" regarding {comp_name}'s work in {ai_work[:120]}" if ai_work else f" at {comp_name}"

    if email_type == "application_follow_up":
        role_label = pos_title or "the Summer 2027 internship"
        subject = f"Follow-up: {role_label} application — {student_name}"
        body = (
            f"{greeting}\n\n"
            f"I am following up on my application for {role_label} at {comp_name} for {target_window}. "
            f"I am a {academic_year} {degree} student at {university}{cgpa_str}, focusing on "
            f"{', '.join(interests[:3]) or 'Generative AI and Python development'}.\n\n"
            f"If there is any additional information I can provide, please let me know.\n\n"
            f"Sincerely,\n{student_name}"
        )
    elif email_type == "recruiter_reply":
        subject = f"Re: {pos_title or 'Internship Inquiry'} — {student_name}"
        ctx_note = f"Thank you for your note ({incoming_context[:80]})." if incoming_context else "Thank you for your response."
        body = (
            f"{greeting}\n\n"
            f"{ctx_note} I remain very interested in {pos_title or 'a technical internship'} at {comp_name} "
            f"for {target_window} ({duration.lower()}).\n\n"
            f"Please let me know the next steps.\n\n"
            f"Best regards,\n{student_name}"
        )
    elif email_type == "research_internship_inquiry":
        subject = f"Summer Research Internship Inquiry ({target_window}) — {student_name}, {university}"
        body = (
            f"{greeting}\n\n"
            f"I am a {academic_year} {degree} student at {university}{cgpa_str} writing to inquire about "
            f"research internship opportunities{company_ref} for {target_window} ({duration.lower()}).\n\n"
            f"My primary focus is {', '.join(interests) or 'Generative AI, Agentic AI, and RAG systems'}. "
            + (f"Currently, I am building {flagship}\n\n" if flagship else "\n")
            + (f"GitHub: {github}\n\n" if github else "")
            + f"Thank you for your time.\n\nSincerely,\n{student_name}"
        )
    else:
        role_phrase = pos_title or (
            "Generative AI / Python Software Engineering internships"
            if email_type == "technical_internship_interest"
            else "Summer 2027 technical internship opportunities"
        )
        subject = f"Internship Inquiry: {role_phrase} ({target_window}) — {student_name}"
        role_intro = f"Given your role as {rec_role} at {comp_name}, " if rec_role else ""
        body = (
            f"{greeting}\n\n"
            f"{role_intro}I am reaching out to express interest in {role_phrase} at {comp_name} "
            f"for {target_window} ({duration.lower()}).\n\n"
            f"I am a {academic_year} {degree} student at {university}{cgpa_str} working on "
            f"{', '.join(interests) or 'Generative AI, Agentic AI, LLMs, and Python'}. "
            + (f"My flagship project is {flagship}\n\n" if flagship else "\n")
            + (f"GitHub: {github}\n\n" if github else "")
            + f"I would appreciate any guidance on upcoming openings or the application process.\n\n"
            f"Best regards,\n{student_name}"
        )

    return GeneratedEmailDraft(
        email_type=email_type,
        recipient=recipient_email,
        recipient_source=recipient_source,
        subject=subject,
        body=body,
        missing_fields=missing,
        generation_method="template_fallback",
    )


class NvidiaEmailGenerator:
    """Optional NVIDIA NIM email polisher grounded strictly in verified DB context."""

    def __init__(
        self,
        api_key: str | None,
        *,
        base_url: str = "https://integrate.api.nvidia.com/v1",
        model: str = "meta/llama-3.3-70b-instruct",
        timeout_sec: float = 25.0,
        max_retries: int = 2,
        min_interval_sec: float = 0.5,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._api_key = (api_key or "").strip()
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout_sec = timeout_sec
        self._max_retries = max_retries
        self._rate_limiter = RateLimiter(min_interval_sec=min_interval_sec)
        self._external_client = http_client

    def generate(
        self,
        *,
        email_type: EmailCategory,
        profile: dict[str, Any],
        company: dict[str, Any] | None = None,
        recruiter: dict[str, Any] | None = None,
        opportunity: dict[str, Any] | None = None,
        recipient_email: str = "",
        recipient_source: str = "",
        incoming_context: str = "",
    ) -> GeneratedEmailDraft:
        # Always compute deterministic baseline first (captures missing_fields accurately)
        baseline = generate_template_email(
            email_type=email_type,
            profile=profile,
            company=company,
            recruiter=recruiter,
            opportunity=opportunity,
            recipient_email=recipient_email,
            recipient_source=recipient_source,
            incoming_context=incoming_context,
        )
        if not self._api_key:
            return baseline

        context_payload = {
            "email_category": email_type,
            "student_profile": {
                "name": profile.get("full_name"),
                "degree": profile.get("degree"),
                "university": profile.get("university"),
                "academic_year": profile.get("academic_year"),
                "cgpa": profile.get("cgpa"),
                "interests": profile.get("primary_interests"),
                "flagship_project": profile.get("flagship_project"),
                "leadership": profile.get("leadership_roles"),
                "target_window": profile.get("target_window"),
                "preferred_duration": profile.get("preferred_duration"),
                "github_url": profile.get("github_url"),
            },
            "company": {
                "name": (company or {}).get("name"),
                "ai_ml_activities": (company or {}).get("ai_ml_activities"),
                "research_activities": (company or {}).get("research_activities"),
            },
            "recruiter": {
                "name": (recruiter or {}).get("name"),
                "role": (recruiter or {}).get("role"),
            },
            "opportunity": {
                "position": (opportunity or {}).get("position"),
                "required_skills": (opportunity or {}).get("required_skills"),
            },
            "incoming_context": incoming_context,
        }

        payload = {
            "model": self._model,
            "temperature": 0.2,
            "max_tokens": 600,
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(context_payload)},
            ],
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        endpoint = f"{self._base_url}/chat/completions"

        def _do_request() -> httpx.Response:
            self._rate_limiter.wait()
            if self._external_client is not None:
                resp = self._external_client.post(
                    endpoint, headers=headers, json=payload, timeout=self._timeout_sec
                )
            else:
                with httpx.Client(timeout=self._timeout_sec) as client:
                    resp = client.post(endpoint, headers=headers, json=payload)
            resp.raise_for_status()
            return resp

        try:
            resp = retry_with_backoff(_do_request, max_retries=self._max_retries)
            raw = resp.json()["choices"][0]["message"]["content"]
            parsed = json.loads(_strip_code_fences(str(raw)))
            subj = str(parsed.get("subject") or "").strip()
            body = str(parsed.get("body") or "").strip()
            if not subj or not body:
                return baseline
            return GeneratedEmailDraft(
                email_type=email_type,
                recipient=recipient_email,
                recipient_source=recipient_source,
                subject=subj,
                body=body,
                missing_fields=baseline.missing_fields,
                generation_method="nvidia_llm",
            )
        except httpx.HTTPStatusError as exc:
            raise DiscoveryClientError(
                redact_secrets(f"NVIDIA email generation failed (HTTP {exc.response.status_code}).", (self._api_key,))
            ) from exc
        except (json.JSONDecodeError, KeyError, IndexError, ValueError, httpx.HTTPError):
            return baseline
