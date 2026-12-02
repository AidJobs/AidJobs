"""Deterministic sector and SDG classification from title and description.

No network, no database, no AI. Tier-1 only: weighted multilingual lexicon,
section-aware boilerplate stripping, and credibility guardrails that suppress
SDGs on non-programmatic roles. Organisation priors are intentionally omitted
until a measured dry-run gate passes.

Output shape matches the enrichment columns used later by apply_enrichment_rules:
impact_domain, impact_confidences, functional_role, functional_confidences,
sdgs, sdg_confidences, confidence_overall, low_confidence, low_confidence_reason,
matched_keywords, enrichment_version.
"""
from __future__ import annotations

import re
from typing import Any, Optional

# Keep in lockstep with app.enrichment.CANONICAL_IMPACT_DOMAINS (32 entries).
CANONICAL_IMPACT_DOMAINS: frozenset[str] = frozenset(
    {
        "Climate & Environment",
        "Climate Adaptation & Resilience",
        "Disaster Risk Reduction & Preparedness",
        "Natural Resource Management & Biodiversity",
        "Water, Sanitation & Hygiene (WASH)",
        "Food Security & Nutrition",
        "Agriculture & Livelihoods",
        "Public Health & Primary Health Care",
        "Disease Control & Epidemiology",
        "Sexual & Reproductive Health (SRH)",
        "Mental Health & Psychosocial Support (MHPSS)",
        "Education (Access & Quality)",
        "Education in Emergencies",
        "Gender Equality & Women's Empowerment",
        "Child Protection & Early Childhood Development",
        "Gender-Based Violence (GBV) Prevention & Response",
        "Shelter & CCCM",
        "Migration, Refugees & Displacement",
        "Humanitarian Response & Emergency Operations",
        "Peacebuilding, Governance & Rule of Law",
        "Social Protection & Safety Nets",
        "Economic Recovery & Jobs / Livelihoods",
        "Water Resource Management & Irrigation",
        "Urban Resilience & Sustainable Cities",
        "Digital Development & Data for Development",
        "Monitoring, Evaluation, Accountability & Learning (MEAL)",
        "Human Rights & Advocacy",
        "Anti-Corruption & Transparency",
        "Energy Access & Renewable Energy",
        "Disability Inclusion & Accessibility",
        "Indigenous Peoples & Cultural Rights",
        "Innovation & Human-Centred Design",
    }
)

# Primary SDG per domain. Domains with no single clear goal map to None.
DOMAIN_PRIMARY_SDG: dict[str, Optional[int]] = {
    "Climate & Environment": 13,
    "Climate Adaptation & Resilience": 13,
    "Disaster Risk Reduction & Preparedness": 13,
    "Natural Resource Management & Biodiversity": 15,
    "Water, Sanitation & Hygiene (WASH)": 6,
    "Food Security & Nutrition": 2,
    "Agriculture & Livelihoods": 2,
    "Public Health & Primary Health Care": 3,
    "Disease Control & Epidemiology": 3,
    "Sexual & Reproductive Health (SRH)": 3,
    "Mental Health & Psychosocial Support (MHPSS)": 3,
    "Education (Access & Quality)": 4,
    "Education in Emergencies": 4,
    "Gender Equality & Women's Empowerment": 5,
    "Child Protection & Early Childhood Development": 16,
    "Gender-Based Violence (GBV) Prevention & Response": 5,
    "Shelter & CCCM": 11,
    "Migration, Refugees & Displacement": 10,
    "Humanitarian Response & Emergency Operations": None,
    "Peacebuilding, Governance & Rule of Law": 16,
    "Social Protection & Safety Nets": 1,
    "Economic Recovery & Jobs / Livelihoods": 8,
    "Water Resource Management & Irrigation": 6,
    "Urban Resilience & Sustainable Cities": 11,
    "Digital Development & Data for Development": 9,
    "Monitoring, Evaluation, Accountability & Learning (MEAL)": None,
    "Human Rights & Advocacy": 16,
    "Anti-Corruption & Transparency": 16,
    "Energy Access & Renewable Energy": 7,
    "Disability Inclusion & Accessibility": 10,
    "Indigenous Peoples & Cultural Rights": 10,
    "Innovation & Human-Centred Design": None,
}

ENRICHMENT_VERSION = 6
_DOMAIN_MIN = 0.65
_SDG_MIN = 0.60
_MAX_DOMAINS = 2
_MAX_SDGS = 2
_TITLE_WEIGHT = 3.0
_BODY_WEIGHT = 1.0
_NEGATIVE_FACTOR = 0.35

# (domain, weight, pattern). Higher weight = stronger evidence.
_DOMAIN_TERMS: list[tuple[str, float, re.Pattern[str]]] = [
    (
        "Public Health & Primary Health Care",
        2.0,
        re.compile(
            r"\bpublic health\b|\bprimary health\b|\bhealth care\b|\bhealthcare\b|"
            r"\bnurs(?:e|ing)\b|\bmedical\b|\bmaternal\b|\bnewborn\b|\bmidwif|"
            r"sant[ée] (?:publique|communautaire)|\bsalud\b",
            re.I,
        ),
    ),
    (
        "Disease Control & Epidemiology",
        2.2,
        re.compile(
            r"\bepidemiolog|\bdisease control\b|\bmalaria\b|\bHIV\b|\btuberculosis\b|"
            r"\bTB\b|\bimmuni[sz]ation\b|\bvaccin|\bpolio\b|\boutbreak\b|"
            r"\bdeworm|\bNTD\b|neglected tropical",
            re.I,
        ),
    ),
    (
        "Sexual & Reproductive Health (SRH)",
        2.2,
        re.compile(
            r"\bSRH\b|sexual and reproductive|reproductive health|"
            r"family planning|\bcontracept",
            re.I,
        ),
    ),
    (
        "Mental Health & Psychosocial Support (MHPSS)",
        2.4,
        re.compile(
            r"\bMHPSS\b|mental health|psychosocial|\bPSS\b|psychological support",
            re.I,
        ),
    ),
    (
        "Food Security & Nutrition",
        2.0,
        re.compile(
            r"\bnutrition\b|\bmalnutrition\b|\bstunting\b|\bIYCF\b|\bBFHI\b|"
            r"food security|s[ée]curit[ée] alimentaire|\bseguridad alimentaria\b",
            re.I,
        ),
    ),
    (
        "Agriculture & Livelihoods",
        1.8,
        re.compile(
            # Not non-agricultural / non-crop / non-farming / off-farming.
            r"(?<!non-)(?<!non )\bagricultur|\bagronom|"
            r"(?<!non-)(?<!non )\bcrop\b|"
            r"\blivestock\b|"
            r"(?<!off-)(?<!off )(?<!non-)(?<!non )\bfarming\b|"
            r"\bagribusiness\b|\bseed system|"
            r"\bsiembra\b|\bcosecha\b|\bpoliniz|\bsemilla\b|\bma[ií]z\b|\btrigo\b|"
            r"ciencia agr[ií]cola",
            re.I,
        ),
    ),
    (
        "Water, Sanitation & Hygiene (WASH)",
        2.2,
        re.compile(
            r"\bWASH\b|\bsanitation\b|\bhygiene\b|"
            r"water,? sanitation|\beau et assainissement\b",
            re.I,
        ),
    ),
    (
        "Water Resource Management & Irrigation",
        2.0,
        re.compile(
            r"water resource|\birrigation\b|\bwatershed\b|integrated water",
            re.I,
        ),
    ),
    (
        "Education (Access & Quality)",
        1.8,
        re.compile(
            r"\beducation\b|[ée]ducation|educaci[oó]n|\bschool\b|\bcurricul|"
            r"early childhood|\bECD\b|\bteach(?:er|ing)\b|"
            r"\bTaRL\b|teaching at the right level|"
            # Bare "learning" invents Education on org-learning / KM roles.
            r"(?:school|classroom|student|pupil|teacher)\s+learning|"
            r"learning\s+(?:outcomes?|materials?|assessment|achievement)",
            re.I,
        ),
    ),
    (
        "Education in Emergencies",
        2.4,
        re.compile(
            r"education in emergenc|\bEiE\b|learning in (?:crisis|emergenc)",
            re.I,
        ),
    ),
    (
        "Child Protection & Early Childhood Development",
        2.2,
        re.compile(
            r"child protection|protecci[oó]n (?:de la )?ni[ñn]ez|"
            r"protection de l.enfant|juvenile justice|"
            r"violence against children|children on the move|"
            r"early childhood development",
            re.I,
        ),
    ),
    (
        "Gender-Based Violence (GBV) Prevention & Response",
        2.4,
        re.compile(
            r"\bGBV\b|gender-based violence|violence based? on gender|"
            r"violencia de g[eé]nero",
            re.I,
        ),
    ),
    (
        "Gender Equality & Women's Empowerment",
        1.8,
        re.compile(
            r"\bgender equality\b|women.?s empowerment|\bgender mainstream|"
            r"[ée]galit[ée] (?:des |de )?genre|igualdad de g[eé]nero",
            re.I,
        ),
    ),
    (
        "Climate & Environment",
        1.8,
        re.compile(
            # Bare "environment(al)" invents Climate on "enabling/policy environment".
            r"\bclimate change\b|\bclimate\b|"
            r"environmental (?:protection|management|degradation|impact|policy)|"
            r"natural environment|\benvironnement\b|\bbiodiversity\b|"
            r"\bcambio clim[aá]tico\b",
            re.I,
        ),
    ),
    (
        "Climate Adaptation & Resilience",
        2.2,
        re.compile(
            r"climate adaptation|climate resilience|adaptaci[oó]n clim[aá]tica",
            re.I,
        ),
    ),
    (
        "Disaster Risk Reduction & Preparedness",
        2.2,
        re.compile(
            r"\bDRR\b|\bDRM\b|disaster risk|disaster preparedness|"
            r"r[ée]duction des risques",
            re.I,
        ),
    ),
    (
        "Natural Resource Management & Biodiversity",
        2.0,
        re.compile(
            r"natural resource|biodiversity|\bconservation\b|\bforestry\b|"
            # Not bare "ecosystem" (philanthropic/innovation metaphor).
            r"ecosystem (?:restoration|conservation|services|management|health)|"
            r"(?:marine|forest|coastal|watershed|freshwater)\s+ecosystems?|"
            r"ecosystem-based",
            re.I,
        ),
    ),
    (
        "Energy Access & Renewable Energy",
        2.0,
        re.compile(
            r"renewable energy|energy access|\bsolar\b|\bclean energy\b|"
            r"[ée]nergies? renouvelables",
            re.I,
        ),
    ),
    (
        "Social Protection & Safety Nets",
        2.0,
        re.compile(
            r"social protection|social policy|cash transfer|safety net|"
            r"protection sociale",
            re.I,
        ),
    ),
    (
        "Economic Recovery & Jobs / Livelihoods",
        1.8,
        re.compile(
            r"economic recovery|\blivelihoods?\b|job creation|"
            r"income generat|microfinance",
            re.I,
        ),
    ),
    (
        "Migration, Refugees & Displacement",
        2.0,
        # Prefer concrete displacement language; bare "migration" alone is weak.
        re.compile(
            r"\brefugee|\bIDP\b|internally displaced|"
            r"durable solutions|forced displacement|large-scale displacement|"
            r"\basylum\b|r[ée]fugi[ée]s?|asylum seeker|"
            r"children on the move",
            re.I,
        ),
    ),
    (
        "Shelter & CCCM",
        2.2,
        re.compile(r"\bCCCM\b|\bshelter\b|\bNFI\b|camp coordination", re.I),
    ),
    (
        "Humanitarian Response & Emergency Operations",
        1.6,
        re.compile(
            r"\bhumanitarian\b|\bemerge(?:ncy|ncias)\b|\bcrisis response\b|"
            r"\bsurge\b|r[ée]ponse humanitaire",
            re.I,
        ),
    ),
    (
        "Peacebuilding, Governance & Rule of Law",
        1.8,
        re.compile(
            r"\bpeacebuilding\b|\bgovernance\b|rule of law|\bjustice sector\b|"
            r"conflict prevention",
            re.I,
        ),
    ),
    (
        "Human Rights & Advocacy",
        1.8,
        re.compile(r"human rights|droits? de l.homme|derechos? humanos", re.I),
    ),
    (
        "Anti-Corruption & Transparency",
        2.0,
        re.compile(r"anti-?corruption|\btransparency\b|intégrité publique", re.I),
    ),
    (
        "Disability Inclusion & Accessibility",
        2.0,
        re.compile(
            # Bare "accessibility" alone is too weak (UN metadata titles); needs
            # disability / inclusion / handicap, or the accessibility post-check.
            r"disabilit(?:y|ies)|inclusive education|"
            r"accessibility (?:and )?inclusion|disability inclusion|"
            r"personnes? handicap",
            re.I,
        ),
    ),
    (
        "Indigenous Peoples & Cultural Rights",
        2.0,
        re.compile(
            r"indigenous (?:people|peoples|rights)|peuples? autochtones|"
            r"pueblos? ind[ií]genas",
            re.I,
        ),
    ),
    (
        "Digital Development & Data for Development",
        1.6,
        re.compile(
            r"digital development|data for development|\bICT4D\b|"
            r"digital transformation",
            re.I,
        ),
    ),
    (
        "Urban Resilience & Sustainable Cities",
        1.8,
        re.compile(
            r"urban resilience|sustainable cities|\bSDG 11\b|urbanisme",
            re.I,
        ),
    ),
    (
        "Monitoring, Evaluation, Accountability & Learning (MEAL)",
        2.0,
        re.compile(
            r"\bMEAL\b|\bMEL\b|\bM&E\b|"
            r"monitoring(?:[\s,]+(?:and\s+)?)?(?:evaluation|accountability|learning)|"
            r"evaluation(?:[\s,]+(?:and\s+)?)?learning|"
            r"suivi et [ée]valuation",
            re.I,
        ),
    ),
    (
        "Innovation & Human-Centred Design",
        1.6,
        re.compile(
            r"human-?centr(?:ed|ered) design|\binnovation hub\b|"
            r"design thinking|\bprototype\b",
            re.I,
        ),
    ),
]

# Terms that look like a domain hit but are usually org boilerplate or footers.
_NEGATIVE_CONTEXT: list[tuple[str, re.Pattern[str]]] = [
    (
        "Child Protection & Early Childhood Development",
        re.compile(
            r"safeguarding|child safeguarding|protection des enfants|"
            r"duty of care|code of conduct",
            re.I,
        ),
    ),
    (
        "Gender-Based Violence (GBV) Prevention & Response",
        re.compile(r"\bPSEA\b|sexual exploitation and abuse|harassment policy", re.I),
    ),
    (
        "Gender Equality & Women's Empowerment",
        re.compile(
            r"equal opportunit|diversity[, ]+equity|inclusion statement|"
            r"non-?discrimination|égalit[ée] des chances",
            re.I,
        ),
    ),
    (
        "Disability Inclusion & Accessibility",
        re.compile(
            r"reasonable accommodation|equal opportunit|diversity statement",
            re.I,
        ),
    ),
    (
        "Anti-Corruption & Transparency",
        re.compile(
            r"anti-?fraud|fraud policy|whistleblow|conflict of interest policy",
            re.I,
        ),
    ),
    (
        "Indigenous Peoples & Cultural Rights",
        re.compile(r"equal opportunit|diversity[, ]+equity", re.I),
    ),
    (
        "Public Health & Primary Health Care",
        re.compile(
            r"occupational health|health insurance|medical insurance|"
            r"employee wellbeing",
            re.I,
        ),
    ),
]

# Functional roles that must not receive SDGs (credibility guardrail).
_NON_PROGRAMMATIC_ROLES: list[tuple[str, re.Pattern[str]]] = [
    (
        "Finance, Accounting & Audit",
        re.compile(
            # Role-like only: bare "finance" would suppress Climate Finance, etc.
            r"(?<!climate )(?<!green )(?<!development )"
            r"\b(?:chief\s+)?(?:finance|financial)"
            r"(?:\s+(?:manager|officer|director|coordinator|assistant|"
            r"analyst|controller|lead|partner))?\b|"
            r"\baccountant\b|\bauditor\b|\bauditing\b|\btreasury\b|"
            r"\bbookkeep|\bcomptab|\bcfo\b",
            re.I,
        ),
    ),
    (
        "HR, Admin & Ops",
        re.compile(
            r"human resources|\bHR\b|people operations|talent acquisition|"
            r"(?<!batch )\brecruitment\b|\brecruiter\b|\bcompensation\b|"
            r"\bpayroll\b|"
            r"\badmin(?:istrative)?\s+(?:assistant|officer|manager|support|coordinator)\b|"
            r"office manager|administrative (?:assistant|support)|"
            # HQ corporate services seats (facilities/travel) — not programme governance.
            r"\bcorporate services\b|"
            # Country/regional ops managers — not Humanitarian/Emergency Operations.
            r"\b(?:senior\s+|country\s+|regional\s+)?op(?:eration)?s\s+manager\b",
            re.I,
        ),
    ),
    (
        "IT / Digital / Systems",
        re.compile(
            r"\bIT support\b|\bsystems administrator\b|\bDevOps\b|"
            r"\bAzure\b|\bAWS\b|software engineer|information technology|"
            r"\bprincipal engineer\b|\bchief technology\b|\bCTO\b|"
            r"\bICT\b(?!\s*4D)",
            re.I,
        ),
    ),
    (
        "Logistics, Supply Chain & Procurement",
        re.compile(
            r"\blogistics\b|supply chain|\bprocurement\b|\bwarehouse\b",
            re.I,
        ),
    ),
    (
        "Communications & Advocacy",
        # Bare advocacy titles are support/comms; sector advocacy stays programmatic.
        re.compile(
            r"\bcommunications?\b|\bcomms\b|media relations|public information|"
            r"\bsocial media\b|\bmedia (?:and|&) public affairs\b|"
            r"editorial(?:\s+and\s+production)?|"
            r"\badvocacy (?:specialist|officer|manager|director|coordinator|associate)\b",
            re.I,
        ),
    ),
    (
        "Grants / Partnerships / Fundraising",
        re.compile(
            r"\bfundrais|\bphilanthropy\b|resource mobili[sz]ation|"
            r"\bphilanthropic\s+(?:partner|partnerships?|giving|fundraising)\b|"
            r"\bdonor relations\b|\bgrants? (?:manager|officer|coordinator)\b|"
            r"\bloyalty giving\b|\bmajor gifts\b|\bindividual giving\b|"
            r"\bgiving (?:officer|manager|director|specialist)\b|"
            # Not bare "Development Officer" / "Community Development and Outreach".
            r"\bchief development officer\b|"
            r"\b(?:chief|director|head)\s+(?:of\s+)?development and outreach\b",
            re.I,
        ),
    ),
    (
        "Security & Safety",
        re.compile(r"\bsecurity (?:manager|officer|advisor)\b|\bsafety officer\b", re.I),
    ),
    (
        "Legal / Compliance / Donor Compliance",
        re.compile(
            r"\blegal (?:counsel|officer|advisor)\b|\battorney\b|\blawyer\b|"
            r"compliance (?:officer|manager)|donor compliance",
            re.I,
        ),
    ),
    (
        "Hospitality / Retail / Driver",
        re.compile(
            r"\bchauffeur\b|\bdriver\b|\bbookshop\b|\bretail\b|\breceptionist\b|"
            r"\bmuseum store\b|\bfood,? beverage\b|\bevents intern\b|"
            r"admission/?museum|"
            r"\bcleaner\b|\bcook\b|\bgardener\b|\bguard\b(?!\s+force)",
            re.I,
        ),
    ),
    (
        "Customer success / commercial ops",
        re.compile(
            r"\bcustomer success\b|"
            r"\b(?:customer|commercial|sales)\s+account manager\b|"
            r"\bsales (?:manager|officer|associate)\b",
            re.I,
        ),
    ),
    (
        "Talent pool / Roster",
        re.compile(
            r"\btalent pool\b|\broster\b|\bexpression of interest\b|\bEOI\b|"
            r"\bconsultant roster\b|\bbolsa de talento\b",
            re.I,
        ),
    ),
    (
        "Interpreter / Language support",
        re.compile(r"\binterpreter\b|\binterprete\b|\btranslator\b|\btraduct(?:eur|ora)\b", re.I),
    ),
]

_MEAL_ROLE_RE = re.compile(
    r"\bMEAL\b|\bMEL\b|\bM&E\b|"
    r"monitoring(?:[\s,]+(?:and\s+)?)?(?:evaluation|accountability|learning)|"
    r"evaluation(?:[\s,]+(?:and\s+)?)?learning|"
    r"suivi et [ée]valuation",
    re.I,
)

_BATCH_RECRUITMENT_RE = re.compile(r"(?i)^\s*batch\s+recruitment\s*:\s*")
# Same intent as title_facts._MEL_LEARNING_RE: strip MEL phrases before Education.
_MEL_LEARNING_RE = re.compile(
    r"(monitoring|evaluation|accountability|reporting)[^#()]{0,60}\blearning\b|"
    r"\blearning and reporting\b|"
    r"\blearning,?\s+and\s+evaluation\b",
    re.I,
)

# Opening "About us" / mission blocks (plain text after HTML strip).
_ABOUT_HEADING_RE = re.compile(
    r"(?im)^(?:about(?:\s+us|\s+the\s+(?:opportunity|organisation|organization|"
    r"agency|company|team|foundation|clinton foundation))?|"
    # "About the Programs and Policy team" / similar team blurbs.
    r"about\s+the\s+[\w&.,\- ]{0,50}\bteam\b|"
    # Named org blocks (not "About the role", which is a role heading).
    r"about(?!\s+the\s+role)\s+[A-Z][\w&.\- ]{0,60}|"
    r"who we are|our mission|our vision|organization summary|"
    r"background on (?:impact|reach)|country profile|"
    r"à propos|qui sommes[- ]nous|"
    r"sobre (?:nosotros|nosotros\/as)|nuestra misi[oó]n)\b.*$"
)
_ROLE_HEADING_RE = re.compile(
    r"(?im)^(?:the role|about the role|job description|key responsibilities|"
    r"core responsibilities|role overview|what you will do|"
    r"responsibilities|what you.?ll do|duties|position summary|"
    r"description du poste|missions?|responsabilit[ée]s|"
    r"funciones|descripci[oó]n del puesto|"
    r"principales responsabilidades)\b.*$"
)

# Titles that must not inherit Agriculture from org / incubator blurbs.
_AI_ACCESS_TITLE_RE = re.compile(r"AI Access Initiative|\b2AI\b|\bEAII\b", re.I)
_AGRI_TITLE_RE = re.compile(
    r"\bagricultur|\bagronom|\bcrop\b|\bfarm|\bcashew\b|\blivelihood",
    re.I,
)
# Programme-delivery education cues for CP companion tags (not org "in school" creed).
_EDUCATION_BODY_RE = re.compile(
    r"education in emergenc|\bEiE\b|"
    r"\bTaRL\b|teaching at the right level|"
    r"school-based|\bclassroom\b|\bcurricul|"
    r"\bteach(?:er|ing)\b|"
    r"education activities|"
    r"(?:coordinate|deliver|implement|provide|lead)\s+education|"
    r"\beducation\b.{0,40}\bin schools\b",
    re.I,
)
_CHILD_PROTECTION_TITLE_RE = re.compile(r"child protection|protecci[oó]n.*ni[ñn]", re.I)
_EDUCATION_TITLE_RE = re.compile(
    r"\beducation\b|[ée]ducation|\bschool\b|\bTaRL\b|\bteach",
    re.I,
)
_HEALTH_TITLE_RE = re.compile(
    r"\bpublic health\b|\bhealth\b|\bnurs|\bmedical\b|\bmaternal\b|\bmidwif|"
    r"\bSRH\b|\bMHPSS\b|\bepidemiolog|\bdeworm",
    re.I,
)
# Health in the title for keeping Public Health (exclude MHPSS-only titles).
_HEALTH_DOMAIN_TITLE_RE = re.compile(
    r"\bpublic health\b|\bhealth\b|\bnurs|\bmedical\b|\bmaternal\b|\bmidwif|"
    r"\bSRH\b|\bepidemiolog|\bdeworm|"
    r"sant[ée]|\bsalud\b",
    re.I,
)
# Role-body health delivery (keeps mixed education+health programme seats).
# Bare "health care" alone is not enough — needs a duty verb (stops mission blurbs).
_HEALTH_ROLE_BODY_RE = re.compile(
    r"\bmaternal\b|\bnewborn\b|"
    r"\bnurs(?:e|es|ing)\b|\bmidwif|\bclinical\b|\bprimary health\b|"
    r"\bhealth care delivery\b|\bhealthcare delivery\b|"
    r"sant[ée] (?:publique|communautaire)|\bsalud (?:p[uú]blica|comunitaria)\b|"
    r"\bSRH\b|\bMHPSS\b|psychosocial support|"
    r"\b(?:lead|deliver|provide|implement|manage|coordinate|oversee|supervise)\b"
    r".{0,48}"
    r"(?:immuni[sz]ation|vaccin|public health|health care|healthcare|medical|"
    r"sant[ée]|salud)",
    re.I,
)
_ECOSYSTEM_TITLE_RE = re.compile(r"\becosystems?\b", re.I)
_ECOSYSTEM_METAPHOR_RE = re.compile(
    r"(?:philanthropic|innovation|startup|partner(?:ship)?|digital|tech(?:nology)?)"
    r"\s+ecosystem|"
    r"ecosystem\s+(?:of\s+)?(?:partners|funders|donors|startups?)",
    re.I,
)
_MHPSS_TITLE_RE = re.compile(
    r"\bMHPSS\b|mental health|psychosocial|\bPSS\b",
    re.I,
)
# Referral TO MHPSS is not programme delivery (strip before delivery check).
# Only the "refer … to mental health/PSS" direction — not "deliver PSS … refer to cash".
_MHPSS_REFERRAL_RE = re.compile(
    r"\b(?:refer(?:ral|rals|ring|red)?|referring)\b.{0,80}"
    r"(?:mental health|psychosocial|MHPSS|\bPSS\b)",
    re.I,
)
# CP companion: require delivery, not "refer to Mental Health / healthcare".
# Duty verbs use word boundaries so "providers" does not match "provide".
_MHPSS_ROLE_BODY_RE = re.compile(
    r"\bMHPSS\b|"
    r"\bPSS\b|"
    r"psychological support|"
    r"psychosocial (?:support|counsell|counsel|care|services|activities|sessions)|"
    r"\b(?:provide|lead|deliver|implement|coordinate|conduct)\b.{0,48}"
    r"(?:psychosocial|mental health|MHPSS|\bPSS\b|psychological support)",
    re.I,
)
_OPS_MANAGER_TITLE_RE = re.compile(
    r"\b(?:senior\s+|country\s+|regional\s+)?op(?:eration)?s\s+manager\b",
    re.I,
)
_PROGRAMME_OPS_TITLE_RE = re.compile(r"\b(?:humanitarian|emergency)\b", re.I)
# Farm/crop programme evidence — not bare "livelihoods" alone.
# Avoid "off-farm" / "non-farm" (hyphen or space); plurals: farmers, crops, etc.
_AGRI_PROGRAMME_RE = re.compile(
    # Not non-agricultural / non agriculture / non-crop (hyphen or space).
    r"(?<!non-)(?<!non )\bagricultur|\bagronom|"
    r"(?<!non-)(?<!non )\bcrops?\b|"
    # Fixed-width lookbehinds: not off-farm / non-farm (hyphen or space).
    r"(?<!off-)(?<!off )(?<!non-)(?<!non )\bfarms?\b|"
    r"(?<!off-)(?<!off )(?<!non-)(?<!non )\bfarmers?\b|"
    r"(?<!off-)(?<!off )(?<!non-)(?<!non )\bfarming\b|"
    r"\bsmallholders?\b|\blivestock\b|\bseed system|"
    # Commodity only with a value-chain cue (not "meets over coffee").
    r"\b(?:coffee|cocoa|cashews?)(?:\s+and\s+(?:coffee|cocoa|cashews?))?\s+"
    r"(?:farmers?|producers?|production|growers?|value[- ]chains?)\b|"
    r"precision agriculture|ciencia agr[ií]cola|"
    r"\bsiembra\b|\bcosecha\b|\bsemilla\b|\bma[ií]z\b|\btrigo\b",
    re.I,
)
# Strong Economic Recovery / Jobs signals (not farmer-livelihoods / microfinance alone).
# "Employment opportunities" alone is weak HR/boilerplate on agri seats (Package 3).
_ECONOMIC_RECOVERY_STRONG_RE = re.compile(
    r"economic recovery|income[- ]?generat|"
    r"\bjob[- ]?creation\b|\bjobs creation\b|"
    r"\bcreat(?:e|es|ed|ing) jobs\b|\bemployment creation\b|"
    r"\bself[- ]employ(?:ment|ed)\b|"
    r"\bdecent work\b|\bemployment (?:programme|program|scheme)\b|"
    r"\bcash[- ]for[- ]work\b|\bCfW\b|\byouth employment\b|"
    r"\bjobs? (?:programme|program|scheme)\b",
    re.I,
)
# Weak ER phrase: only counts as strong when not an agri programme seat.
_ECONOMIC_RECOVERY_WEAK_RE = re.compile(r"\bemployment opportunities\b", re.I)
_MEAL_TITLE_HINT_RE = re.compile(
    r"\bMEAL\b|\bMEL\b|\bM&E\b|\bevidence\b|\bevaluation\b|\bmonitoring\b",
    re.I,
)
# Real M&E duties (title or role body) — bare "evidence" in a title is not enough.
_MEAL_DUTIES_RE = re.compile(
    r"\bMEAL\b|\bMEL\b|\bM&E\b|"
    r"monitoring(?:[\s,]+(?:and\s+)?)?(?:evaluation|accountability|learning)|"
    r"evaluation(?:[\s,]+(?:and\s+)?)?learning|"
    r"suivi et [ée]valuation|"
    r"\b(?:lead|manage|own|deliver|design|coordinate)\b.{0,48}"
    r"(?:evidence generation|monitoring|evaluation|M&E|MEAL|MEL)\b",
    re.I,
)
# EDI / EEO disability language without programme delivery (Package 3 scenario 8).
_EDI_DISABILITY_BOILERPLATE_RE = re.compile(
    r"equal opportunit|diversity[, ]+equity|diversity statement|"
    r"people with disabilit(?:y|ies).{0,40}(?:encouraged|welcome|apply)|"
    r"reasonable accommodation|disability accessibility|"
    r"workplace.{0,48}disabilit|applicants?.{0,48}disabilit|"
    r"committed to.{0,48}disability inclusion|"
    r"champions? disability inclusion|"
    r"disability inclusion (?:is|are) (?:valued|core|required)",
    re.I,
)
_DISABILITY_PROGRAMME_DELIVERY_RE = re.compile(
    # Word-bound programme/project — do not match "programming partners" EDI lines.
    r"disability inclusion (?:programmes?|programs?|projects?|"
    r"officer|specialist|advisor)\b|"
    r"inclusive education|assistive technolog|"
    r"\b(?:lead|deliver|implement|coordinate|manage|design)\b.{0,48}"
    r"(?:disability inclusion|disability programme|disability program|"
    r"reasonable accommodation planning)",
    re.I,
)
# Corporate / HQ "governance" ≠ peacebuilding / rule-of-law programme (Package 3).
_CORPORATE_GOVERNANCE_TITLE_RE = re.compile(
    r"\bcorporate (?:services|governance)\b|"
    r"\bboard secretariat\b|\bfacilities (?:manager|officer|coordinator)\b",
    re.I,
)
_PEACEBUILDING_PROGRAMME_RE = re.compile(
    r"\bpeacebuilding\b|rule of law|\bjustice sector\b|conflict prevention|"
    r"\bdemocratic governance\b|"
    r"\bgood governance\b|"
    r"governance (?:reform|programme|program|project|advisor|specialist)",
    re.I,
)
_CORPORATE_GOVERNANCE_BODY_RE = re.compile(
    r"corporate governance|governance reporting|"
    r"board (?:secretariat|governance|reporting)|"
    r"\bgovernance\b.{0,40}(?:HQ|headquarters|corporate|facilities|travel)",
    re.I,
)
_EIE_TITLE_RE = re.compile(
    r"education in emergenc|\bEiE\b|"
    r"emergenc(?:y|ies).{0,24}education|education.{0,24}emergenc",
    re.I,
)
_DISABILITY_SIGNAL_RE = re.compile(
    r"disabilit(?:y|ies)|inclusive education|personnes? handicap|"
    r"accessibility (?:and )?inclusion|disability inclusion|"
    r"reasonable accommodation|assistive technolog",
    re.I,
)

# Closing EEO / safeguarding / PSEA / anti-fraud footers.
# Bare "inclusion" / "anti-corruption" are programme section headings — do not cut.
_FOOTER_HEADING_RE = re.compile(
    r"(?im)^(?:equal opportunit(?:y|ies)?|eeo\b|diversity[, ]+equity|"
    r"diversity and inclusion|inclusion statement|"
    r"safeguarding|child safeguarding|protection against|"
    r"PSEA\b|prevention of sexual|code of conduct|anti-?fraud|"
    r"whistleblow|how to apply|application process|"
    r"nous cultivons|igualdad de oportunidades|diversit[ée] et inclusion|"
    r"protection de l.enfance|pr[ée]vention de l.exploitation)\b.*$"
)

_WS_RE = re.compile(r"\s+")


def _norm(text: str) -> str:
    return _WS_RE.sub(" ", (text or "").replace("\u00a0", " ")).strip()


def strip_boilerplate(description: str) -> str:
    """Keep role / project body; drop opening About-us and closing EEO footers.

    Plain-text only (HTML is already stripped before storage). When headings are
    missing, keep the full text — safer than guessing mid-paragraph cuts.
    """
    text = (description or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return ""

    lines = text.split("\n")
    about_idx: Optional[int] = None
    role_idx: Optional[int] = None
    footer_idx: Optional[int] = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        if about_idx is None and _ABOUT_HEADING_RE.match(stripped):
            about_idx = i
        if role_idx is None and _ROLE_HEADING_RE.match(stripped):
            role_idx = i
        # Footers sit after the role block (or deep in long adverts without headings).
        if footer_idx is None and _FOOTER_HEADING_RE.match(stripped):
            if role_idx is not None and i > role_idx:
                footer_idx = i
            elif role_idx is None and i > 8:
                footer_idx = i

    start = 0
    if about_idx is not None and role_idx is not None and role_idx > about_idx:
        start = role_idx
    end = footer_idx if footer_idx is not None else len(lines)
    if end <= start:
        return _norm(text)
    return _norm("\n".join(lines[start:end]))


def _title_for_match(title: str) -> str:
    return _BATCH_RECRUITMENT_RE.sub("", title or "")


def _score_domains(
    title: str, body: str
) -> tuple[dict[str, float], list[str], set[str]]:
    scores: dict[str, float] = {d: 0.0 for d in CANONICAL_IMPACT_DOMAINS}
    matched: list[str] = []
    title_matched: set[str] = set()
    title_l = title or ""
    # Strip MEL "learning" phrases so Education does not fire on M&E titles.
    title_for_education = _MEL_LEARNING_RE.sub(" ", title_l)
    body_l = body or ""
    body_for_education = _MEL_LEARNING_RE.sub(" ", body_l)

    for domain, weight, pattern in _DOMAIN_TERMS:
        if domain == "Education (Access & Quality)":
            title_hits = list(pattern.finditer(title_for_education))
            body_hits = list(pattern.finditer(body_for_education))
        else:
            title_hits = list(pattern.finditer(title_l))
            body_hits = list(pattern.finditer(body_l))
        if not title_hits and not body_hits:
            continue
        if title_hits:
            title_matched.add(domain)
        score = weight * (
            _TITLE_WEIGHT * len(title_hits) + _BODY_WEIGHT * min(len(body_hits), 4)
        )
        scores[domain] += score
        snippet = (title_hits[0] if title_hits else body_hits[0]).group(0)
        matched.append(f"{domain}:{snippet}")

    # MEAL from title role words, or Evidence+AI Access only when role body has M&E duties.
    if _MEAL_ROLE_RE.search(title_l) or (
        _AI_ACCESS_TITLE_RE.search(title_l)
        and re.search(r"\bevidence\b", title_l, re.I)
        and _MEAL_DUTIES_RE.search(body_l)
    ):
        scores["Monitoring, Evaluation, Accountability & Learning (MEAL)"] = max(
            scores["Monitoring, Evaluation, Accountability & Learning (MEAL)"],
            4.0,
        )
        title_matched.add(
            "Monitoring, Evaluation, Accountability & Learning (MEAL)"
        )
    elif (
        re.search(r"\bevidence\b", title_l, re.I)
        and not _MEAL_ROLE_RE.search(title_l)
        and not _MEAL_DUTIES_RE.search(body_l)
    ):
        # Bare "Evidence" title without M&E duties must not keep job MEAL.
        scores["Monitoring, Evaluation, Accountability & Learning (MEAL)"] = 0.0
        title_matched.discard(
            "Monitoring, Evaluation, Accountability & Learning (MEAL)"
        )

    # TaRL / Teaching at the Right Level is a strong education programme signal.
    # Body may boost score for programmatic roles; only title hits are title_matched
    # (Package 2 support wipe must not keep body-only TaRL as a job sector).
    if re.search(r"\bTaRL\b|teaching at the right level", f"{title_l}\n{body_l}", re.I):
        scores["Education (Access & Quality)"] = max(
            scores["Education (Access & Quality)"],
            4.0,
        )
        if re.search(r"\bTaRL\b|teaching at the right level", title_l, re.I):
            title_matched.add("Education (Access & Quality)")

    # Title-only migration/displacement words (body pattern stays concrete).
    if re.search(r"\bmigration\b|\bdisplacement\b", title_l, re.I):
        scores["Migration, Refugees & Displacement"] = max(
            scores["Migration, Refugees & Displacement"],
            6.0,
        )
        title_matched.add("Migration, Refugees & Displacement")

    # Boilerplate negatives apply only when the domain was not already title-matched.
    # Searching body (not title) avoids crushing real CP / Gender / Disability roles
    # that mention safeguarding / equal opportunity / reasonable accommodation.
    for domain, pattern in _NEGATIVE_CONTEXT:
        if domain in title_matched:
            continue
        if pattern.search(body_l):
            scores[domain] *= _NEGATIVE_FACTOR

    # AI Access / incubator titles: do not invent Agriculture from partner About text.
    if _AI_ACCESS_TITLE_RE.search(title_l) and not _AGRI_TITLE_RE.search(title_l):
        scores["Agriculture & Livelihoods"] = 0.0
    # AI Access strategy/expansion seats: MEAL only when the title is evidence/M&E.
    if _AI_ACCESS_TITLE_RE.search(title_l) and not _MEAL_TITLE_HINT_RE.search(title_l):
        scores["Monitoring, Evaluation, Accountability & Learning (MEAL)"] = 0.0

    # Education titles: drop Public Health from foundation About, but keep role-body
    # health delivery (e.g. Education Officer leading maternal health outreach).
    if (
        _EDUCATION_TITLE_RE.search(title_l)
        and not _HEALTH_TITLE_RE.search(title_l)
        and not _HEALTH_ROLE_BODY_RE.search(body_l)
    ):
        scores["Public Health & Primary Health Care"] = 0.0

    # Body-only Public Health from About blurbs ("health care") on non-health seats.
    # MHPSS-only titles do not skip this wipe (_HEALTH_DOMAIN_TITLE_RE omits MHPSS).
    if (
        "Public Health & Primary Health Care" not in title_matched
        and not _HEALTH_DOMAIN_TITLE_RE.search(title_l)
        and not _HEALTH_ROLE_BODY_RE.search(body_l)
    ):
        scores["Public Health & Primary Health Care"] = 0.0

    # Title "Ecosystem Specialist" etc. — not philanthropic/innovation metaphor.
    if (
        _ECOSYSTEM_TITLE_RE.search(title_l)
        and not _ECOSYSTEM_METAPHOR_RE.search(title_l)
    ):
        scores["Natural Resource Management & Biodiversity"] = max(
            scores["Natural Resource Management & Biodiversity"],
            4.0,
        )
        title_matched.add("Natural Resource Management & Biodiversity")

    # Agri programme seats: "farmer livelihoods" / microfinance must not beat
    # Agriculture with Economic Recovery (Impact Analyst–style posts).
    # Do not undo the AI Access agriculture wipe above.
    combined_agri_er = f"{title_l}\n{body_l}"
    ai_access_no_agri_title = bool(
        _AI_ACCESS_TITLE_RE.search(title_l) and not _AGRI_TITLE_RE.search(title_l)
    )
    strong_er = bool(_ECONOMIC_RECOVERY_STRONG_RE.search(combined_agri_er))
    # Weak "employment opportunities" alone does not dual-tag agri seats (Package 3).
    if not strong_er and _ECONOMIC_RECOVERY_WEAK_RE.search(combined_agri_er):
        if not _AGRI_PROGRAMME_RE.search(combined_agri_er):
            strong_er = True
    agri_programme = bool(_AGRI_PROGRAMME_RE.search(combined_agri_er))
    if (
        not ai_access_no_agri_title
        and agri_programme
        and scores["Economic Recovery & Jobs / Livelihoods"] > 0
        and not strong_er
    ):
        scores["Economic Recovery & Jobs / Livelihoods"] = 0.0
        scores["Agriculture & Livelihoods"] = max(
            scores["Agriculture & Livelihoods"],
            4.0,
        )
    elif not ai_access_no_agri_title and agri_programme and strong_er:
        # Dual agri + jobs: keep both above the confidence floor (ER may be 0
        # when only paraphrases like "creating jobs" matched the strong regex).
        scores["Agriculture & Livelihoods"] = max(
            scores["Agriculture & Livelihoods"],
            4.0,
        )
        scores["Economic Recovery & Jobs / Livelihoods"] = max(
            scores["Economic Recovery & Jobs / Livelihoods"],
            4.0,
        )

    # EiE is title-driven; org creed "education in emergencies" must not dual-tag.
    if not _EIE_TITLE_RE.search(title_l):
        scores["Education in Emergencies"] = 0.0

    # Bare "Accessibility" titles need an explicit disability/inclusion signal.
    if scores["Disability Inclusion & Accessibility"] > 0 and not (
        _DISABILITY_SIGNAL_RE.search(title_l) or _DISABILITY_SIGNAL_RE.search(body_l)
    ):
        scores["Disability Inclusion & Accessibility"] = 0.0

    # EDI / equal-opportunity disability lines must not tag Disability (Package 3).
    if (
        "Disability Inclusion & Accessibility" not in title_matched
        and scores["Disability Inclusion & Accessibility"] > 0
        and _EDI_DISABILITY_BOILERPLATE_RE.search(body_l)
        and not _DISABILITY_PROGRAMME_DELIVERY_RE.search(f"{title_l}\n{body_l}")
    ):
        scores["Disability Inclusion & Accessibility"] = 0.0

    # Corporate / facilities "governance" ≠ Peacebuilding + SDG 16 (Package 3).
    peace = "Peacebuilding, Governance & Rule of Law"
    if scores[peace] > 0 and not _PEACEBUILDING_PROGRAMME_RE.search(
        f"{title_l}\n{body_l}"
    ):
        corporate_title = bool(_CORPORATE_GOVERNANCE_TITLE_RE.search(title_l))
        corporate_body = bool(_CORPORATE_GOVERNANCE_BODY_RE.search(body_l))
        supportish_title = bool(
            re.search(r"\bcorporate\b|\bfacilities\b|\bHQ\b", title_l, re.I)
            or any(
                name == "HR, Admin & Ops" and pattern.search(title_l)
                for name, pattern in _NON_PROGRAMMATIC_ROLES
            )
        )
        if corporate_title or (corporate_body and supportish_title):
            scores[peace] = 0.0
            title_matched.discard(peace)

    # Child Protection titles: drop Education unless the role body delivers education
    # (not org "in school and learning" creed).
    if (
        _CHILD_PROTECTION_TITLE_RE.search(title_l)
        and not _EDUCATION_TITLE_RE.search(title_l)
        and not _EDUCATION_BODY_RE.search(body_l)
    ):
        scores["Education (Access & Quality)"] = 0.0
        scores["Education in Emergencies"] = 0.0
    elif _CHILD_PROTECTION_TITLE_RE.search(title_l) and _EDUCATION_BODY_RE.search(
        body_l
    ):
        # Role-body education must clear the confidence floor alongside CP.
        for edu in (
            "Education (Access & Quality)",
            "Education in Emergencies",
        ):
            if scores[edu] > 0:
                scores[edu] = max(scores[edu], 4.0)

    # Child Protection titles: drop MHPSS unless title or role body delivers it
    # (not "refer to Mental Health / healthcare"). One delivery hit scores ~0.55
    # under the domain floor — boost like CP+education when delivery is real.
    if _CHILD_PROTECTION_TITLE_RE.search(title_l) and not _MHPSS_TITLE_RE.search(
        title_l
    ):
        mhpss_body = _MHPSS_REFERRAL_RE.sub(" ", body_l)
        if not _MHPSS_ROLE_BODY_RE.search(mhpss_body):
            scores["Mental Health & Psychosocial Support (MHPSS)"] = 0.0
        elif scores["Mental Health & Psychosocial Support (MHPSS)"] > 0:
            scores["Mental Health & Psychosocial Support (MHPSS)"] = max(
                scores["Mental Health & Psychosocial Support (MHPSS)"],
                4.0,
            )

    # University / school admissions titles (not museum retail).
    if re.search(r"\badmissions?\b|\buniversity\b", title_l, re.I) and re.search(
        r"\bschool\b|\buniversity\b|\beducation\b|\bstudent",
        body_l,
        re.I,
    ):
        scores["Education (Access & Quality)"] = max(
            scores["Education (Access & Quality)"],
            4.0,
        )
        title_matched.add("Education (Access & Quality)")

    # Drop title_matched entries zeroed by the post-rules above.
    title_matched = {d for d in title_matched if scores.get(d, 0.0) > 0}
    return scores, matched, title_matched


def _confidence_from_score(score: float) -> float:
    if score <= 0:
        return 0.0
    # Soft saturation: 2 → ~0.66, 4 → ~0.80, 8 → ~0.89
    return round(min(0.95, score / (score + 2.0)), 3)


_SECTOR_ADVOCACY_TITLE_RE = re.compile(
    r"gender equality|\bgender\b|human rights|women.?s empowerment|\bpolicy\b",
    re.I,
)
_COMMS_CORE_TITLE_RE = re.compile(
    r"\bcommunications?\b|\bcomms\b|social media|media relations|public information|"
    r"editorial",
    re.I,
)


def _functional_roles(title: str) -> list[str]:
    clean = _title_for_match(title)
    roles = [name for name, pattern in _NON_PROGRAMMATIC_ROLES if pattern.search(clean)]
    # "Advocacy Officer, Gender Equality" stays programmatic (not Communications).
    if (
        "Communications & Advocacy" in roles
        and _SECTOR_ADVOCACY_TITLE_RE.search(clean)
        and not _COMMS_CORE_TITLE_RE.search(clean)
    ):
        roles = [r for r in roles if r != "Communications & Advocacy"]
    # Humanitarian / Emergency Operations Manager stays programmatic.
    if (
        "HR, Admin & Ops" in roles
        and _OPS_MANAGER_TITLE_RE.search(clean)
        and _PROGRAMME_OPS_TITLE_RE.search(clean)
    ):
        roles = [r for r in roles if r != "HR, Admin & Ops"]
    if _MEAL_ROLE_RE.search(clean) and "MEAL / Research / Evidence" not in roles:
        # Label only; MEAL is programmatic for domain purposes but SDG-gated later.
        pass
    return roles


def _is_non_programmatic(title: str, roles: list[str]) -> bool:
    if roles:
        return True
    clean = _title_for_match(title)
    return bool(
        re.search(
            r"\bchauffeur\b|\bdriver\b|\bbookshop\b|\bretail\b|\breceptionist\b|"
            r"\btalent pool\b|\broster\b",
            clean,
            re.I,
        )
    )


def classify_job(
    title: str,
    description: str = "",
    *,
    org_name: Optional[str] = None,
) -> dict[str, Any]:
    """Classify one job from title and description. Never raises on empty text.

    org_name is accepted for API stability; priors are not applied in this tier.
    """
    del org_name  # org focus is merged in app.title_facts (Package 2), not here
    title_clean = _title_for_match(title or "")
    body = strip_boilerplate(description or "")
    scores, matched, title_matched = _score_domains(title_clean, body)
    roles = _functional_roles(title_clean)
    non_programmatic = _is_non_programmatic(title_clean, roles)

    # Support wipe: drop body/boilerplate domains on non-programmatic titles, but
    # keep title-anchored programme homes (e.g. WASH Logistics Officer).
    kept_domains: list[str] = []
    impact_confidences: dict[str, float] = {}
    sdgs: list[int] = []
    sdg_confidences: dict[str, float] = {}
    ranked = sorted(
        (
            (domain, score, _confidence_from_score(score))
            for domain, score in scores.items()
            if score > 0
        ),
        key=lambda item: item[1],
        reverse=True,
    )
    for domain, _score, conf in ranked:
        if conf < _DOMAIN_MIN:
            continue
        if non_programmatic and domain not in title_matched:
            continue
        kept_domains.append(domain)
        impact_confidences[domain] = conf
        if len(kept_domains) >= _MAX_DOMAINS:
            break

    # SDGs only for programmatic delivery seats — never invent for support roles.
    if not non_programmatic:
        for domain in kept_domains:
            # MEAL is a function-like domain: no SDG from the domain alone.
            if domain == "Monitoring, Evaluation, Accountability & Learning (MEAL)":
                continue
            sdg = DOMAIN_PRIMARY_SDG.get(domain)
            if sdg is None:
                continue
            conf = impact_confidences[domain]
            if conf < _SDG_MIN:
                continue
            key = str(sdg)
            if key in sdg_confidences:
                sdg_confidences[key] = max(sdg_confidences[key], conf)
            else:
                sdgs.append(sdg)
                sdg_confidences[key] = conf
            if len(sdgs) >= _MAX_SDGS:
                break

    overall = 0.0
    if impact_confidences:
        overall = round(sum(impact_confidences.values()) / len(impact_confidences), 3)
    elif title_clean.strip():
        overall = 0.2

    low_confidence = False
    reasons: list[str] = []
    if non_programmatic:
        low_confidence = True
        reasons.append("non-programmatic/support role")
    if not kept_domains:
        low_confidence = True
        reasons.append("no domain above confidence threshold")
    if overall < _DOMAIN_MIN:
        low_confidence = True
        reasons.append(f"overall confidence {overall:.2f} < {_DOMAIN_MIN:.2f}")
    if not (description or "").strip():
        low_confidence = True
        reasons.append("title-only advert")

    functional_confidences = {role: 0.85 for role in roles}

    return {
        "impact_domain": kept_domains,
        "impact_confidences": impact_confidences,
        "functional_role": roles,
        "functional_confidences": functional_confidences,
        "sdgs": sdgs,
        "sdg_confidences": sdg_confidences,
        "sdg_explanation": None,
        "matched_keywords": matched[:12],
        "confidence_overall": overall,
        "low_confidence": low_confidence,
        "low_confidence_reason": "; ".join(reasons) if reasons else None,
        "enrichment_version": ENRICHMENT_VERSION,
    }

