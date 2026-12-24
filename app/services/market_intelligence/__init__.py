"""Milestone 8 Career Market Intelligence package."""

from app.services.market_intelligence.analyzer import MarketIntelligenceEngine
from app.services.market_intelligence.schemas import (
    CareerRecommendation,
    MarketIntelligenceSummary,
)

__all__ = [
    "CareerRecommendation",
    "MarketIntelligenceEngine",
    "MarketIntelligenceSummary",
]
