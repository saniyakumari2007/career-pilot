"""Milestone 6 Intelligent Application Assistant."""

from app.services.application_assistant.deadline_monitor import (
    local_today,
    monitor_application_deadlines,
)
from app.services.application_assistant.eligibility import assess_application_eligibility
from app.services.application_assistant.pipeline import (
    ApplicationAssistantEngine,
    get_application_research_context,
)
from app.services.application_assistant.preparation import (
    build_default_document_checklist,
    map_application_form_fields,
    prepare_application_package,
)
from app.services.application_assistant.resume_matcher import match_resume_to_opportunity
from app.services.application_assistant.schemas import (
    ApplicationEligibilityResult,
    ApplicationWorkflowResult,
    DeadlineAlert,
    DeadlineMonitorResult,
    DocumentRequirement,
    FormFieldMapping,
    PreparationPackage,
    ResumeMatchResult,
)

__all__ = [
    "ApplicationAssistantEngine",
    "ApplicationEligibilityResult",
    "ApplicationWorkflowResult",
    "DeadlineAlert",
    "DeadlineMonitorResult",
    "DocumentRequirement",
    "FormFieldMapping",
    "PreparationPackage",
    "ResumeMatchResult",
    "assess_application_eligibility",
    "build_default_document_checklist",
    "get_application_research_context",
    "local_today",
    "map_application_form_fields",
    "match_resume_to_opportunity",
    "monitor_application_deadlines",
    "prepare_application_package",
]
