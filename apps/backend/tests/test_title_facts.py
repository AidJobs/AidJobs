"""W-42 title facts: parity with apps/frontend/lib/site/facts.ts plus plan rules."""
from __future__ import annotations

from app.title_facts import (
    DESCRIPTION_PREFIX_LIMIT,
    FUNCTIONS,
    SECTOR_SDG,
    SECTORS,
    facts_of,
    map_advert_language,
    map_contract_type,
    typical_experience,
)

_APOS = "\u2019"


def test_description_prefix_limit_is_five_hundred():
    assert DESCRIPTION_PREFIX_LIMIT == 500


def test_fixed_lists_are_non_empty():
    assert "Education" in SECTORS
    assert "WASH & water" in SECTORS
    assert "Evidence & learning" in SECTORS
    assert "M&E" in FUNCTIONS
    assert "Programme management" in FUNCTIONS
    assert SECTOR_SDG["Education"]["goal"] == 4
    assert SECTOR_SDG["Humanitarian"] is None
    assert SECTOR_SDG["Evidence & learning"] is None


def test_reads_contract_grade_level_open_to_and_sector_with_sdg():
    f = facts_of("Education Officer, P-3, Fixed Term, Juba, South Sudan")
    assert f["contract"] == "Fixed term"
    assert f["grade"] == "P-3"
    assert f["level"] == "Mid-career"
    assert f["openTo"] == "International"
    assert f["sectors"] == ["Education"]
    assert f["sector_provenance"] == "job"
    assert f["language"] == "English"
    assert f["remote"] is False
    assert [s["goal"] for s in f["sdgs"]] == [4]
    assert f["functions"] == []


def test_reads_national_consultancy_with_length_and_home_based():
    f = facts_of("National Consultant - Nutrition (11 months), Home-based")
    assert f["contract"] == "Consultancy"
    assert f["openTo"] == "Nationals"
    assert f["duration"] == "11 months"
    assert f["remote"] is True
    assert f["sectors"] == ["Food & agriculture"]
    assert f["level"] is None


def test_internship_is_entry_level():
    f = facts_of("Internship - Communication (Remote)")
    assert f["contract"] == "Internship"
    assert f["level"] == "Entry"
    assert f["remote"] is True
    assert f["functions"] == ["Communications"]
    assert "Communications & Advocacy" in f["roles"]


def test_national_officer_letter_grades_and_french():
    f = facts_of("Chargé(e) de suivi et évaluation, NO-B")
    assert f["grade"] == "NO-B"
    assert f["level"] == "Mid-career"
    assert f["openTo"] == "Nationals"
    assert f["language"] == "French"


def test_mel_is_evidence_not_education():
    f = facts_of("Monitoring, Evaluation and Learning Officer")
    assert f["sectors"] == ["Evidence & learning"]
    assert "Education" not in f["sectors"]
    assert f["sdgs"] == []
    assert f["functions"] == ["M&E"]


def test_mel_oxford_comma_titles_are_not_education():
    # Commas between MEL terms used to leave "learning" for the Education sector rule.
    for title in (
        "Director, Monitoring, Learning, and Evaluation",
        "Director, Monitoring, Evaluation, Accountability, and Learning",
        "Monitoring, Evaluation, and Learning Specialist",
    ):
        f = facts_of(title)
        assert "Education" not in f["sectors"], title
        assert f["sdgs"] == [], title
        assert f["functions"] == ["M&E"], title
        assert f["sectors"] == ["Evidence & learning"], title


def test_batch_recruitment_prefix_is_not_hr():
    f = facts_of("Batch recruitment: Social Policy & Economic Officer")
    assert "HR" not in f["functions"]
    assert f["functions"] == []
    assert f["sectors"] == ["Peace & governance"]
    assert [s["goal"] for s in f["sdgs"]] == [1]


def test_driver_leaves_thematic_empty_but_may_have_role():
    f = facts_of("Driver")
    assert f["contract"] is None
    assert f["grade"] is None
    assert f["duration"] is None
    assert f["openTo"] is None
    assert f["remote"] is False
    assert f["language"] == "English"
    assert f["sectors"] == []
    assert f["sdgs"] == []
    assert f["level"] is None
    assert f["functions"] == []
    assert f["rolling"] is False
    assert f["sector_provenance"] is None
    assert "Hospitality / Retail / Driver" in f["roles"]


def test_typical_experience_matches_typescript_apostrophe():
    assert typical_experience("P-3") == f"usually 5+ years{_APOS} experience"
    assert typical_experience("G-1") == "usually no minimum experience"
    assert (
        typical_experience("D-2")
        == f"usually more than 15 years{_APOS} experience"
    )
    assert typical_experience("NO-B") == f"usually 2+ years{_APOS} experience"


def test_eau_is_wash_not_noise():
    assert "WASH & water" in facts_of("Chargé de l'eau et assainissement")["sectors"]


def test_ta_ft_gs_grades():
    assert facts_of("Programme Assistant, TA")["contract"] == "Temporary"
    assert facts_of("Finance Officer, FT, P-2")["contract"] == "Fixed term"
    assert facts_of("Driver, GS-3")["grade"] == "G-3"
    assert facts_of("Driver, GS-3")["level"] == "Support staff"


def test_no_letter_grades_a_through_e():
    assert facts_of("Officer, NO-A")["level"] == "Entry"
    assert facts_of("Officer, NO-C")["level"] == "Mid-career"
    assert facts_of("Officer, NO-E")["level"] == "Senior"


def test_programme_officer_is_not_programme_management():
    f = facts_of("Programme Officer, P-3")
    assert "Programme management" not in f["functions"]
    assert f["functions"] == []


def test_programme_manager_is_programme_management():
    assert "Programme management" in facts_of("Programme Manager, P-4")["functions"]
    assert "Programme management" in facts_of("Project Manager - Health")["functions"]


def test_sectors_and_functions_ignore_description_boilerplate():
    title = "Driver"
    description = (
        "We work on education, health, water, climate resilience and humanitarian "
        "response. Our learning programmes and community engagement reach youth."
    )
    f = facts_of(title, description)
    # Support wipe: org-mission body must not invent a job sector.
    assert f["sectors"] == []
    assert f["functions"] == []
    assert f["sector_provenance"] is None
    assert f["language"] == "English"
    assert f["rolling"] is False


def test_rolling_fact_only_true_without_fixed_deadline():
    desc = "This position will remain open until filled."
    assert facts_of("Finance Manager", desc, has_deadline=False)["rolling"] is True
    assert facts_of("Finance Manager", desc, has_deadline=True)["rolling"] is False
    assert (
        facts_of(
            "Finance Manager",
            "Short prefix without rolling cue.",
            has_deadline=False,
            rolling_text="Applications will be reviewed on a rolling basis.",
        )["rolling"]
        is True
    )


def test_description_fills_only_precision_gaps():
    description = (
        "This is a Fixed Term Appointment at P-4 for 12 months, home-based, "
        "open to international candidates only. The role covers education policy."
    )
    f = facts_of("Specialist", description)
    assert f["contract"] == "Fixed term"
    assert f["grade"] == "P-4"
    assert f["duration"] == "12 months"
    assert f["remote"] is True
    assert f["openTo"] == "International"
    assert f["level"] == "Senior"
    # Sector must not come from the description.
    assert f["sectors"] == []


def test_description_ignores_visa_annex_days_and_remote_area():
    description = (
        "The incumbent needs a G-4 visa. See Annex D-1. Apply within 14 days. "
        "Hardship posting in a remote area. We also run an internship programme. "
        "This role is a Fixed Term appointment at P-3 for 12 months."
    )
    f = facts_of("Specialist", description)
    assert f["grade"] == "P-3"
    assert f["contract"] == "Fixed term"
    assert f["duration"] == "12 months"
    assert f["remote"] is False
    assert f["level"] == "Mid-career"


def test_description_prefers_cued_duration_and_explicit_consultancy():
    f = facts_of(
        "Specialist",
        "Minimum 6 months of experience. Results expected within 6 months. "
        "Appointment at P-3 for 12 months.",
    )
    assert f["duration"] == "12 months"
    assert f["grade"] == "P-3"
    f2 = facts_of(
        "Specialist",
        "The consultant will be permanently based in Nairobi. "
        "Temporary accommodation is provided.",
    )
    assert f2["contract"] == "Consultancy"
    assert facts_of(
        "Specialist",
        "continuing to recruit consultants for the project.",
    )["contract"] == "Consultancy"


def test_international_in_parens_is_not_nationals():
    f = facts_of("Specialist", "Fixed Term Appointment at P-4 (International).")
    assert f["grade"] == "P-4"
    assert f["openTo"] == "International"
    assert facts_of("Officer (International)")["openTo"] != "Nationals"
    assert facts_of("Consultant (national)")["openTo"] == "Nationals"


def test_open_to_international_travel_is_not_eligibility():
    f = facts_of("Officer, NO-B", "The role is open to international travel.")
    assert f["openTo"] == "Nationals"


def test_open_to_deep_internationally_recruited():
    padding = "x" * DESCRIPTION_PREFIX_LIMIT
    f = facts_of("Programme Specialist", padding + " This post is internationally recruited.")
    assert f["openTo"] == "International"


def test_open_to_all_nationalities_and_ignores_international_development():
    assert (
        facts_of("Advisor", "Open to candidates of all nationalities.")["openTo"]
        == "International"
    )
    f = facts_of("Advisor", "A career in international development awaits.")
    assert f["openTo"] is None


def test_title_contract_and_open_to_win_over_description():
    f = facts_of(
        "Consultant, P-4",
        "This is a Fixed Term role open to nationals only.",
    )
    assert f["contract"] == "Consultancy"
    assert f["openTo"] == "International"


def test_description_prefix_cap_stops_late_grade_not_contract():
    # Grade stays prefix-only; Contract coverage may read appointment cues deeper.
    padding = "x" * DESCRIPTION_PREFIX_LIMIT
    f = facts_of("Specialist", padding + " appointment at P-3 Fixed Term")
    assert f["grade"] is None
    assert f["contract"] == "Fixed term"


def test_stored_contract_type_maps_when_known():
    f = facts_of("Officer", contract_type="Fixed Term Appointment")
    assert f["contract"] == "Fixed term"
    f2 = facts_of("Officer", contract_type="Consultant")
    assert f2["contract"] == "Consultancy"
    assert map_contract_type("Intern Consultant") == "Internship"
    assert map_contract_type("Consulting Intern") == "Internship"


def test_international_stored_contract_is_not_internship():
    assert map_contract_type("International Consultant") == "Consultancy"
    assert map_contract_type("International Fellowship") == "Fellowship"
    assert map_contract_type("International Fixed Term") == "Fixed term"
    assert map_contract_type("Internal candidate") is None
    f = facts_of("Education Officer, P-4", contract_type="International Consultant")
    assert f["contract"] == "Consultancy"
    assert f["level"] == "Senior"


def test_unmapped_contract_type_leaves_title_result():
    f = facts_of("Education Officer, Fixed Term", contract_type="Full-time")
    assert f["contract"] == "Fixed term"
    assert map_contract_type("Full-time") is None
    assert map_contract_type("FULL_TIME") is None


def test_contract_coverage_stored_map_expansion():
    """Contract coverage plan: careful ATS maps; never bare Full-time."""
    assert map_contract_type("CONTRACTOR") == "Consultancy"
    assert map_contract_type("Contractor") == "Consultancy"
    assert map_contract_type("freelance") == "Consultancy"
    assert map_contract_type("Max term contract") == "Temporary"
    assert map_contract_type("Limited Term, Full-time") == "Temporary"
    assert map_contract_type("FTC -UK 1 (End Date: 30 June 2027)") == "Temporary"
    assert map_contract_type("Full-time") is None
    assert map_contract_type("FULL_TIME") is None
    assert map_contract_type("Regular, Full-time") is None
    # BambooHR hours string — not Limited Term; stay unmapped (P2).
    assert (
        map_contract_type("Regular or Limited Full-Time - 40 hours per week") is None
    )
    assert map_contract_type("Contract") is None
    assert map_contract_type("Other") is None
    assert map_contract_type("Indefinite") is None
    assert facts_of("Case Manager", contract_type="CONTRACTOR")["contract"] == (
        "Consultancy"
    )
    assert facts_of("Finance Officer", contract_type="Full-time")["contract"] is None


def test_contract_coverage_labeled_description_and_deeper_cues():
    pad = "x" * 520
    labeled = (
        pad
        + " Contract type: Fixed Term Appointment. Duties include reporting."
    )
    assert facts_of("Team Leader", description=labeled)["contract"] == "Fixed term"
    employment = pad + " Employment type: CONTRACTOR\nRole summary follows."
    assert facts_of("Staff Attorney", description=employment)["contract"] == (
        "Consultancy"
    )
    fixed_emp = (
        pad + " This is a one year fixed-term employment role based in Nairobi."
    )
    assert facts_of("Field Coordinator", description=fixed_emp)["contract"] == (
        "Fixed term"
    )
    # Bare "This is a … role" must not invent a contract.
    builder = pad + " This is a builder role in a fast-growing startup."
    assert facts_of("Chief of Staff", description=builder)["contract"] is None
    # Full-time stored still does not map over an empty title/desc.
    assert (
        facts_of(
            "Officer",
            description=builder,
            contract_type="Full-time",
        )["contract"]
        is None
    )


def test_is_remote_true_overrides_title_false_does_not():
    assert facts_of("Officer", is_remote=True)["remote"] is True
    # Stored false must not clear a title remote signal.
    assert facts_of("Officer (Remote)", is_remote=False)["remote"] is True
    assert facts_of("Officer", is_remote=False)["remote"] is False


def test_advert_language_maps_codes_and_names():
    assert map_advert_language("fr") == "French"
    assert map_advert_language("en-US") == "English"
    assert map_advert_language("Spanish") == "Spanish"
    assert map_advert_language("de") == "German"
    assert map_advert_language("sw") == "Swahili"
    assert facts_of("Officer", advert_language="pt")["language"] == "Portuguese"
    # Mapped stored language wins over a French title.
    f = facts_of("Chargé(e) de suivi et évaluation, NO-B", advert_language="de")
    assert f["language"] == "German"
    f2 = facts_of("Chargé(e) de suivi et évaluation, NO-B", advert_language="en")
    assert f2["language"] == "English"
    # Package B2: weak titles are ambient English (never null).
    assert facts_of("Driver", advert_language="en")["language"] == "English"
    assert facts_of("Driver", advert_language=None)["language"] == "English"


def test_language_never_null_and_recovers_live_misses():
    """Package B2: never null; ES/FR title cues still classify; residual English."""
    assert facts_of("Education Officer, P-3")["language"] == "English"
    assert facts_of("Teacher of English")["language"] == "English"
    assert facts_of("Especialista Senior en Energía")["language"] == "Spanish"
    assert (
        facts_of("Consultor/a en Finanzas Climáticas y Mecanismos Financieros")["language"]
        == "Spanish"
    )
    assert facts_of("Oficial de Salud-Resguardos Indígenas")["language"] == "Spanish"
    assert facts_of("Técnico/a de Salvaguarda y PSHEA")["language"] == "Spanish"
    assert (
        facts_of("INTERN - Auxiliar Economista para la OCR Guatemala")["language"]
        == "Spanish"
    )
    assert (
        facts_of(
            "Représentant.e Pays pour la République Démocratique de Congo, basé.e à Goma"
        )["language"]
        == "French"
    )
    assert (
        facts_of("Spécialiste de la Conformité (Relations avec le Gouvernement)")[
            "language"
        ]
        == "French"
    )
    assert (
        facts_of(
            "Un(e) consultant(e) international (e) en Protection de l'Enfance, Conakry"
        )["language"]
        == "French"
    )
    assert facts_of("Nafasi ya kazi: Afisa Maendeleo")["language"] == "Swahili"
    assert facts_of("Mitarbeiterin für die Projektleitung")["language"] == "German"


def test_sdg_colours_match_typescript_table():
    assert SECTOR_SDG["Education"] == {
        "goal": 4,
        "name": "Quality education",
        "colour": "#C5192D",
    }
    assert SECTOR_SDG["WASH & water"]["colour"] == "#26BDE2"
    assert SECTOR_SDG["Economic opportunity"]["goal"] == 8
