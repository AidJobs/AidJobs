"""Browse-sector map: 32 fine impact domains → 10 public Sector filter labels.

Sector coverage plan §4. Fine domains stay for classification and pane detail;
browse labels drive the Sector filter and primary chips.
"""
from __future__ import annotations

from typing import Optional

from core.sector_classifier import CANONICAL_IMPACT_DOMAINS

# Fixed public order for filters and coverage reports.
BROWSE_SECTORS: tuple[str, ...] = (
    "Health",
    "Education",
    "Protection",
    "WASH & water",
    "Food & agriculture",
    "Climate & nature",
    "Humanitarian",
    "Peace & governance",
    "Economic opportunity",
    "Evidence & learning",
)

FINE_TO_BROWSE: dict[str, str] = {
    "Public Health & Primary Health Care": "Health",
    "Disease Control & Epidemiology": "Health",
    "Sexual & Reproductive Health (SRH)": "Health",
    "Mental Health & Psychosocial Support (MHPSS)": "Health",
    "Education (Access & Quality)": "Education",
    "Education in Emergencies": "Education",
    "Child Protection & Early Childhood Development": "Protection",
    "Gender-Based Violence (GBV) Prevention & Response": "Protection",
    "Gender Equality & Women's Empowerment": "Protection",
    "Human Rights & Advocacy": "Protection",
    "Disability Inclusion & Accessibility": "Protection",
    "Indigenous Peoples & Cultural Rights": "Protection",
    "Water, Sanitation & Hygiene (WASH)": "WASH & water",
    "Water Resource Management & Irrigation": "WASH & water",
    "Food Security & Nutrition": "Food & agriculture",
    "Agriculture & Livelihoods": "Food & agriculture",
    "Climate & Environment": "Climate & nature",
    "Climate Adaptation & Resilience": "Climate & nature",
    "Disaster Risk Reduction & Preparedness": "Climate & nature",
    "Natural Resource Management & Biodiversity": "Climate & nature",
    "Energy Access & Renewable Energy": "Climate & nature",
    "Humanitarian Response & Emergency Operations": "Humanitarian",
    "Shelter & CCCM": "Humanitarian",
    "Migration, Refugees & Displacement": "Humanitarian",
    "Peacebuilding, Governance & Rule of Law": "Peace & governance",
    "Anti-Corruption & Transparency": "Peace & governance",
    "Social Protection & Safety Nets": "Peace & governance",
    "Economic Recovery & Jobs / Livelihoods": "Economic opportunity",
    "Urban Resilience & Sustainable Cities": "Economic opportunity",
    "Digital Development & Data for Development": "Economic opportunity",
    "Monitoring, Evaluation, Accountability & Learning (MEAL)": "Evidence & learning",
    # Innovation defaults to Evidence & learning (plan §4); Economic opportunity
    # only when job text clearly places it there — merge uses this default map.
    "Innovation & Human-Centred Design": "Evidence & learning",
}

# Org library may store browse labels directly (multi-mandate / diversified).
BROWSE_SECTOR_SET: frozenset[str] = frozenset(BROWSE_SECTORS)

assert set(FINE_TO_BROWSE) == set(CANONICAL_IMPACT_DOMAINS), (
    "FINE_TO_BROWSE must cover every canonical impact domain"
)
assert set(FINE_TO_BROWSE.values()) <= BROWSE_SECTOR_SET


def browse_of_fine(domain: str) -> Optional[str]:
    """Map one fine domain to its browse sector, or None if unknown."""
    return FINE_TO_BROWSE.get(domain)


def normalise_sector_token(token: str) -> Optional[str]:
    """Accept a fine domain or browse label; return the browse label."""
    if token in BROWSE_SECTOR_SET:
        return token
    return FINE_TO_BROWSE.get(token)
