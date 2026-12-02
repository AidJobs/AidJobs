"""Deterministic sector / SDG classifier: guardrails and high-precision fixtures."""

from __future__ import annotations

from core.sector_classifier import (
    CANONICAL_IMPACT_DOMAINS,
    DOMAIN_PRIMARY_SDG,
    classify_job,
    strip_boilerplate,
)


def test_canonical_domain_count_is_32():
    assert len(CANONICAL_IMPACT_DOMAINS) == 32
    assert set(DOMAIN_PRIMARY_SDG) == CANONICAL_IMPACT_DOMAINS


def test_health_officer_gets_health_and_sdg_3():
    result = classify_job(
        "Public Health Officer, P-3",
        "Key responsibilities\nLead primary health care delivery in the district.",
    )
    assert "Public Health & Primary Health Care" in result["impact_domain"]
    assert 3 in result["sdgs"]
    assert result["low_confidence"] is False


def test_nutrition_title_maps_to_food_security_and_sdg_2():
    result = classify_job("Nutrition Specialist", "The role\nIYCF and malnutrition response.")
    assert "Food Security & Nutrition" in result["impact_domain"]
    assert 2 in result["sdgs"]


def test_wash_specialist():
    result = classify_job(
        "WASH Coordinator",
        "Responsibilities\nDeliver water, sanitation and hygiene in camps.",
    )
    assert "Water, Sanitation & Hygiene (WASH)" in result["impact_domain"]
    assert 6 in result["sdgs"]


def test_mel_title_is_not_education_and_has_no_sdg():
    for title in (
        "Monitoring, Evaluation and Learning Officer",
        "Director, Monitoring, Learning, and Evaluation",
        "Director, Monitoring, Evaluation, Accountability, and Learning",
    ):
        result = classify_job(title, "The role\nDesign MEAL frameworks.")
        assert "Education (Access & Quality)" not in result["impact_domain"], title
        assert (
            "Monitoring, Evaluation, Accountability & Learning (MEAL)"
            in result["impact_domain"]
        ), title
        assert result["sdgs"] == [], title


def test_operational_finance_role_has_no_sdgs():
    result = classify_job(
        "Finance Manager",
        "About us\nWe deliver medical care in crises.\n"
        "The role\nOwn the country finance cycle and audit.\n"
        "Equal opportunity\nWe do not discriminate.",
    )
    assert result["sdgs"] == []
    assert "Finance, Accounting & Audit" in result["functional_role"]
    assert result["low_confidence"] is True


def test_msf_it_role_not_tagged_health_sdg_from_about_us():
    description = (
        "About us\nMédecins Sans Frontières provides medical care in emergencies "
        "and fights disease outbreaks worldwide.\n"
        "The role\nSenior Azure Engineer responsible for cloud infrastructure.\n"
        "Equal opportunity employer\nWe welcome applications from all backgrounds."
    )
    result = classify_job("Senior Azure Engineer", description)
    assert 3 not in result["sdgs"]
    assert "IT / Digital / Systems" in result["functional_role"]


def test_driver_and_bookshop_have_no_sdgs():
    driver = classify_job(
        "CHAUFFEUR JOURNALIER",
        "About us\nWe fight poverty with cash transfers.\nThe role\nDrive staff safely.",
    )
    bookshop = classify_job(
        "Deputy Bookshop Manager",
        "About us\nOxfam works on poverty and climate.\nThe role\nManage the bookshop floor.",
    )
    assert driver["sdgs"] == []
    assert bookshop["sdgs"] == []


def test_fundraising_and_legal_have_no_sdgs():
    fund = classify_job(
        "Major Gifts Fundraising Officer",
        "About us\nMSF provides emergency medical care.\nThe role\nRaise major gifts.",
    )
    legal = classify_job(
        "Legal Counsel",
        "About us\nWe run health programmes.\nThe role\nAdvise on contracts and compliance.",
    )
    assert fund["sdgs"] == []
    assert legal["sdgs"] == []
    assert fund["impact_domain"] == []
    assert legal["impact_domain"] == []


def test_compensation_recruiter_and_interpreter_get_no_domains_or_sdgs():
    compensation = classify_job(
        "Compensation Manager",
        "About us\nMSF provides medical care in emergencies.\nThe role\nOwn compensation bands.",
    )
    recruiter = classify_job(
        "(Senior) Recruiter, Research",
        "About us\nGiveWell researches disease control and evidence.\nThe role\nHire researchers.",
    )
    interpreter = classify_job(
        "Arabic Interpreter",
        "About us\nICRC delivers humanitarian response in conflict.\n"
        "The role\nInterpret for delegates.",
    )
    for result in (compensation, recruiter, interpreter):
        assert result["impact_domain"] == []
        assert result["sdgs"] == []
        assert result["low_confidence"] is True


def test_talent_pool_has_no_sdgs():
    result = classify_job("Consultant Roster / Talent Pool", "Expression of interest.")
    assert result["sdgs"] == []


def test_eeo_footer_does_not_create_false_protection_or_gender_sdgs():
    # Programmatic title so the test actually exercises footer stripping / negatives.
    description = (
        "The role\nCoordinate multi-sector field programmes with partners.\n\n"
        "Equal opportunity\nWe are an equal opportunity employer committed to "
        "diversity, equity and inclusion, disability accessibility, and gender equality.\n"
        "Safeguarding\nChild safeguarding and PSEA policies apply. Anti-fraud and "
        "anti-corruption rules are mandatory.\n"
        "Indigenous peoples and cultural rights are respected in our workplace."
    )
    result = classify_job("Programme Officer", description)
    assert result["sdgs"] == []
    for domain in (
        "Child Protection & Early Childhood Development",
        "Gender-Based Violence (GBV) Prevention & Response",
        "Gender Equality & Women's Empowerment",
        "Disability Inclusion & Accessibility",
        "Anti-Corruption & Transparency",
        "Indigenous Peoples & Cultural Rights",
    ):
        assert domain not in result["impact_domain"], domain


def test_enabling_environment_does_not_invent_climate():
    result = classify_job(
        "Programme Officer",
        "The role\nStrengthen the enabling environment and the policy environment "
        "for social protection delivery.",
    )
    assert "Climate & Environment" not in result["impact_domain"]
    assert 13 not in result["sdgs"]


def test_real_protection_gender_disability_titles_survive_policy_language():
    cp = classify_job(
        "Child Protection Officer",
        "The role\nManage safeguarding referrals and case management for children.",
    )
    gender = classify_job(
        "Gender Equality Specialist",
        "The role\nApply equal opportunity principles across programme design.",
    )
    disability = classify_job(
        "Disability Inclusion Specialist",
        "The role\nLead reasonable accommodation planning for disability inclusion.",
    )
    assert "Child Protection & Early Childhood Development" in cp["impact_domain"]
    assert 16 in cp["sdgs"]
    assert "Gender Equality & Women's Empowerment" in gender["impact_domain"]
    assert 5 in gender["sdgs"]
    assert "Disability Inclusion & Accessibility" in disability["impact_domain"]


def test_programme_inclusion_heading_is_not_stripped_as_footer():
    text = (
        "The role\nKey responsibilities\n"
        "Inclusion\nLead disability inclusion programming. Also deliver WASH in schools.\n"
        "Equal opportunity\nWe welcome all applicants."
    )
    stripped = strip_boilerplate(text)
    assert "Lead disability inclusion programming" in stripped
    assert "Also deliver WASH in schools" in stripped
    assert "We welcome all applicants" not in stripped

    anti = (
        "The role\nKey responsibilities\n"
        "Anti-corruption\nDesign anti-corruption programmes with civil society.\n"
        "Equal opportunity\nApply with confidence."
    )
    anti_stripped = strip_boilerplate(anti)
    assert "Design anti-corruption programmes" in anti_stripped
    result = classify_job("Programme Specialist", anti)
    assert "Anti-Corruption & Transparency" in result["impact_domain"]


def test_climate_finance_is_not_treated_as_non_programmatic_finance():
    result = classify_job(
        "Climate Finance Specialist",
        "The role\nMobilize climate finance for adaptation programmes.",
    )
    assert "Finance, Accounting & Audit" not in result["functional_role"]
    assert "Climate & Environment" in result["impact_domain"] or (
        "Climate Adaptation & Resilience" in result["impact_domain"]
    )


def test_gender_advocacy_title_keeps_gender_domain():
    result = classify_job(
        "Gender Equality Advocacy Officer",
        "The role\nAdvocate for gender equality legislation.",
    )
    assert "Communications & Advocacy" not in result["functional_role"]
    assert "Gender Equality & Women's Empowerment" in result["impact_domain"]
    assert 5 in result["sdgs"]


def test_organizational_learning_is_not_education():
    result = classify_job(
        "Organizational Learning Officer",
        "The role\nFacilitate organizational learning and knowledge management.",
    )
    assert "Education (Access & Quality)" not in result["impact_domain"]


def test_strip_boilerplate_keeps_role_drops_about_and_footer():
    text = (
        "About us\nWe end poverty.\n"
        "The role\nDesign cash transfer programmes.\n"
        "Equal opportunity\nApply with confidence."
    )
    stripped = strip_boilerplate(text)
    assert "Design cash transfer programmes" in stripped
    assert "We end poverty" not in stripped
    assert "Apply with confidence" not in stripped


def test_title_only_is_low_confidence():
    result = classify_job("Education Officer", "")
    assert result["low_confidence"] is True
    assert "title-only" in (result["low_confidence_reason"] or "")


def test_batch_recruitment_prefix_is_not_hr():
    result = classify_job(
        "Batch recruitment: Social Policy & Economic Officer",
        "The role\nDesign social protection cash transfers.",
    )
    assert "HR, Admin & Ops" not in result["functional_role"]
    assert "Social Protection & Safety Nets" in result["impact_domain"]
    assert 1 in result["sdgs"]


def test_french_suivi_evaluation_is_meal_not_education():
    result = classify_job(
        "Chargé(e) de suivi et évaluation",
        "Missions\nMettre en place le cadre de suivi et évaluation.",
    )
    assert "Education (Access & Quality)" not in result["impact_domain"]
    assert (
        "Monitoring, Evaluation, Accountability & Learning (MEAL)"
        in result["impact_domain"]
    )
    assert result["sdgs"] == []


def test_classify_job_never_returns_unknown_domains():
    result = classify_job(
        "Climate Adaptation Specialist",
        "Responsibilities\nLead climate adaptation and resilience programming.",
    )
    for domain in result["impact_domain"]:
        assert domain in CANONICAL_IMPACT_DOMAINS


def test_museum_events_loyalty_social_get_no_health_sdg():
    museum = classify_job(
        "2027 Spring Admission/Museum Store Intern (Onsite)",
        "About the Opportunity\nWe improve public health worldwide.\n"
        "The role\nWork with the Museum and Admissions team.",
    )
    events = classify_job(
        "2027 Spring Food, Beverage, and Events Intern (onsite)",
        "About the Opportunity\nWe improve public health.\n"
        "Core Responsibilities\nSchedule events and create invoices.",
    )
    loyalty = classify_job(
        "Associate Director, Loyalty Giving",
        "About MSF USA\nWe provide medical care in 70 countries.\n"
        "ROLE OVERVIEW\nLead donor retention and loyalty giving.",
    )
    social = classify_job(
        "Social Media Associate",
        "About MSF USA\nWe provide medical humanitarian assistance.\n"
        "The role\nRun social media channels for MSF USA.",
    )
    for result in (museum, events, loyalty, social):
        assert result["impact_domain"] == [], result
        assert result["sdgs"] == [], result


def test_ai_access_expansion_is_not_agriculture():
    result = classify_job(
        "(Associate) Director, Expansion, AI Access Initiative (EAII)",
        "About EAII\nEAII supports agriculture and deworming programmes.\n"
        "About The AI Access Initiative\nScale AI for people in poverty.\n"
        "What you will do\nExpand AI Access partnerships in India.",
    )
    assert "Agriculture & Livelihoods" not in result["impact_domain"]
    assert 2 not in result["sdgs"]


def test_child_protection_assistant_does_not_inherit_education_from_org():
    result = classify_job(
        "Child Protection Assistant (Service Contract)",
        "About us\nStreet Child gets every child in school and learning.\n"
        "The role\nSupport the case management team for child protection.",
    )
    assert "Child Protection & Early Childhood Development" in result["impact_domain"]
    assert "Education (Access & Quality)" not in result["impact_domain"]
    assert 4 not in result["sdgs"]


def test_bare_advocacy_specialist_is_non_programmatic_comms():
    result = classify_job(
        "Advocacy Specialist- 2025896",
        "About us\nWorld Relief delivers humanitarian response.\n"
        "The role\nAdvocate for immigrant justice in the United States.",
    )
    assert "Communications & Advocacy" in result["functional_role"]
    assert result["impact_domain"] == []
    assert result["sdgs"] == []


def test_nigeria_research_officer_not_migration_from_org_blurb():
    result = classify_job(
        "(Senior) Research Officer for Nigeria, Based in Dakar",
        "BACKGROUND ON IMPACT & REACH\nREACH supports humanitarian decision making "
        "including displacement contexts worldwide.\n"
        "The role\nSupport REACH assessments for Nigeria from Dakar.",
    )
    assert "Migration, Refugees & Displacement" not in result["impact_domain"]
    assert 10 not in result["sdgs"]


def test_syria_durable_solutions_keeps_migration():
    result = classify_job(
        "Associate Research Manager for Syria",
        "BACKGROUND ON IMPACT\nHumanitarian NGO.\n"
        "The role\nLead Early Recovery, Markets, and Durable Solutions work in Syria "
        "after large-scale displacement.",
    )
    assert "Migration, Refugees & Displacement" in result["impact_domain"]
    assert 10 in result["sdgs"]


def test_deworm_title_gets_disease_control():
    result = classify_job(
        "Associate Program, Deworm The World, Lagos",
        "The role\nSupport National Deworming Day delivery with the state government.",
    )
    assert "Disease Control & Epidemiology" in result["impact_domain"]
    assert 3 in result["sdgs"]


def test_spanish_field_assistant_gets_agriculture():
    result = classify_job(
        "Ayudante de investigación general (Locally recruited)",
        "Principales responsabilidades\n"
        "Apoyar en la siembra de la semilla y la cosecha de maíz y trigo.",
    )
    assert "Agriculture & Livelihoods" in result["impact_domain"]


def test_tarl_field_officers_get_education():
    result = classify_job(
        "Field Officers (3 postes)",
        "The role\nDeliver Teaching at the Right Level (TaRL) catch-up classes in schools.",
    )
    assert "Education (Access & Quality)" in result["impact_domain"]
    assert 4 in result["sdgs"]


def test_body_only_public_health_still_classifies():
    result = classify_job(
        "Programme Coordinator",
        "The role\nLead maternal and newborn medical care and primary health delivery.",
    )
    assert "Public Health & Primary Health Care" in result["impact_domain"]
    assert 3 in result["sdgs"]


def test_migration_and_displacement_titles_keep_migration():
    migration = classify_job(
        "Migration Officer",
        "The role\nCoordinate with partners on migration governance.",
    )
    displacement = classify_job(
        "Displacement Advisor",
        "The role\nAdvise on displacement tracking and return.",
    )
    for result in (migration, displacement):
        assert "Migration, Refugees & Displacement" in result["impact_domain"]
        assert 10 in result["sdgs"]


def test_programme_account_manager_is_not_wiped():
    result = classify_job(
        "Account Manager, Refugee Livelihoods",
        "The role\nManage refugee livelihoods partnerships and cash grants.",
    )
    assert "Customer success / commercial ops" not in result["functional_role"]
    assert "Migration, Refugees & Displacement" in result["impact_domain"] or (
        "Economic Recovery & Jobs / Livelihoods" in result["impact_domain"]
    )


def test_university_admissions_not_hospitality():
    result = classify_job(
        "University Admissions Officer",
        "The role\nAdvise students on university admissions and school pathways.",
    )
    assert "Hospitality / Retail / Driver" not in result["functional_role"]
    assert "Education (Access & Quality)" in result["impact_domain"]


def test_child_protection_keeps_education_when_role_body_has_it():
    result = classify_job(
        "Child Protection Officer",
        "The role\nDeliver education in emergencies and school-based child protection.",
    )
    assert "Child Protection & Early Childhood Development" in result["impact_domain"]
    assert "Education (Access & Quality)" in result["impact_domain"] or (
        "Education in Emergencies" in result["impact_domain"]
    )


def test_child_protection_keeps_education_when_coordinating_school_activities():
    result = classify_job(
        "Child Protection Officer",
        "The role\nCoordinate education activities in schools with case workers.",
    )
    assert "Child Protection & Early Childhood Development" in result["impact_domain"]
    assert "Education (Access & Quality)" in result["impact_domain"]


def test_advocacy_officer_gender_equality_stays_programmatic():
    result = classify_job(
        "Advocacy Officer, Gender Equality",
        "The role\nAdvocate for gender equality legislation.",
    )
    assert "Communications & Advocacy" not in result["functional_role"]
    assert "Gender Equality & Women's Empowerment" in result["impact_domain"]


def test_education_intern_does_not_inherit_public_health_from_foundation():
    result = classify_job(
        "2027 Spring Education Programs Intern (onsite)",
        "About the Opportunity\nWe create economic opportunity, improve public health, "
        "and inspire civic engagement. Vaccines and disability programmes are core.\n"
        "Core Responsibilities\nEducation interns plan education programs and tours.",
    )
    assert "Education (Access & Quality)" in result["impact_domain"]
    assert "Public Health & Primary Health Care" not in result["impact_domain"]
    assert 3 not in result["sdgs"]
    assert 4 in result["sdgs"]


def test_education_officer_keeps_role_body_public_health():
    result = classify_job(
        "Education Officer",
        "About us\nWe improve public health worldwide.\n"
        "The role\nLead primary health care and maternal health outreach in schools.",
    )
    assert "Education (Access & Quality)" in result["impact_domain"]
    assert "Public Health & Primary Health Care" in result["impact_domain"]
    assert 3 in result["sdgs"]


def test_ai_access_program_strategy_is_not_meal():
    result = classify_job(
        "(Associate) Director, Program Strategy, The AI Access Initiative",
        "About The AI Access Initiative\nScale AI for people in poverty.\n"
        "The Role\nOwn the program portfolio roadmap and M&E dashboards with partners.",
    )
    assert (
        "Monitoring, Evaluation, Accountability & Learning (MEAL)"
        not in result["impact_domain"]
    )


def test_ai_access_evidence_director_keeps_meal():
    result = classify_job(
        "(Associate) Director, Evidence, AI Access Initiative (EAII Advisors)",
        "About The AI Access Initiative\nScale AI for people in poverty.\n"
        "The Role\nLead evidence generation and Monitoring, Learning for AI Access.",
    )
    assert (
        "Monitoring, Evaluation, Accountability & Learning (MEAL)"
        in result["impact_domain"]
    )
    assert result["sdgs"] == []


def test_nutrition_evidence_manager_is_not_forced_meal_from_title():
    result = classify_job(
        "Senior Evidence Manager, Nutrition",
        "The role\nLead IYCF evidence reviews and malnutrition programme learning.",
    )
    assert "Food Security & Nutrition" in result["impact_domain"]
    assert (
        "Monitoring, Evaluation, Accountability & Learning (MEAL)"
        not in result["impact_domain"]
    )


def test_education_training_specialist_not_eie_from_org_creed():
    result = classify_job(
        "Education & Training Specialist (System Integration Lead)",
        "About Street Child\nWe deliver Education in Emergencies and child protection.\n"
        "The role\nLead TaRL teacher training and ministry system integration.",
    )
    assert "Education (Access & Quality)" in result["impact_domain"]
    assert "Education in Emergencies" not in result["impact_domain"]
    assert 4 in result["sdgs"]


def test_title_only_accessibility_consultant_not_disability():
    result = classify_job(
        "Accessibility Resources Consultant",
        "Level : CON\nJob ID : 289229\n"
        "Department/Office : United Nations Human Settlements Programme\n"
        "Duty Station : RIO DE JANEIRO\n",
    )
    assert result["impact_domain"] == []
    assert result["sdgs"] == []


def test_disability_accessibility_officer_still_classifies():
    result = classify_job(
        "Disability Inclusion and Accessibility Officer",
        "The role\nLead disability inclusion and accessibility across programmes.",
    )
    assert "Disability Inclusion & Accessibility" in result["impact_domain"]
    assert 10 in result["sdgs"]


def test_individual_giving_specialist_is_fundraising_not_health():
    result = classify_job(
        "Individual Giving Specialist",
        "ABOUT VILLAGEREACH\nVillageReach transforms health care delivery.\n"
        "Summary\nThe Individual Giving Specialist leads annual giving and mid-level "
        "donor programs to increase donor acquisition and revenue.",
    )
    assert "Grants / Partnerships / Fundraising" in result["functional_role"]
    assert result["impact_domain"] == []
    assert result["sdgs"] == []


def test_chief_development_officer_is_fundraising_not_human_rights():
    result = classify_job(
        "Chief Development Officer",
        "About us\nWe take on human rights abuses around the world.\n"
        "The Role\nLead fundraising, marketing, and donor engagement. "
        "Shape the fundraising strategy and inspire donors.",
    )
    assert "Grants / Partnerships / Fundraising" in result["functional_role"]
    assert result["impact_domain"] == []
    assert result["sdgs"] == []


def test_community_development_and_outreach_stays_programmatic():
    result = classify_job(
        "Community Development and Outreach Officer",
        "The Role\nLead crop trials, farming extension, and agriculture livelihoods "
        "with smallholder partners.",
    )
    assert "Grants / Partnerships / Fundraising" not in result["functional_role"]
    assert "Agriculture & Livelihoods" in result["impact_domain"]


def test_programs_policy_digital_coalitions_not_public_health_from_about():
    result = classify_job(
        "Principal, Programs and Policy (Coalitions)",
        "About Example Network\n"
        "We fund digital technology and mention health care access.\n"
        "About the Programs and Policy team\n"
        "Focus on governance of digital tech.\n"
        "The Role\nLead coalitions on digital technology policy.",
    )
    assert "Public Health & Primary Health Care" not in result["impact_domain"]
    assert 3 not in result["sdgs"]


def test_headingless_mission_health_care_blurb_not_public_health():
    result = classify_job(
        "Principal, Programs and Policy (Political Economy of AI)",
        "We improve health care for communities worldwide through digital tools. "
        "Lead work on the political economy of AI, labour, and markets.",
    )
    assert "Public Health & Primary Health Care" not in result["impact_domain"]
    assert 3 not in result["sdgs"]


def test_philanthropic_partnerships_not_nrm_or_health_from_ecosystem():
    result = classify_job(
        "Principal, Programs and Policy (Philanthropic Partnerships)",
        "About us\nGrow the philanthropic ecosystem and health care partnerships.\n"
        "The Role\nPartner with funders on AI and digital technology.",
    )
    assert "Grants / Partnerships / Fundraising" in result["functional_role"]
    assert result["impact_domain"] == []
    assert result["sdgs"] == []


def test_philanthropic_programme_officer_climate_stays_programmatic():
    result = classify_job(
        "Philanthropic Programme Officer, Climate",
        "The Role\nLead climate change adaptation grants with community partners.",
    )
    assert "Grants / Partnerships / Fundraising" not in result["functional_role"]
    assert "Climate & Environment" in result["impact_domain"] or (
        "Climate Adaptation & Resilience" in result["impact_domain"]
    )


def test_political_economy_of_ai_not_public_health_from_about():
    result = classify_job(
        "Principal, Programs and Policy (Political Economy of AI)",
        "About us\nDigital technology and health care in our mission.\n"
        "The Role\nLead work on the political economy of AI, labour, and markets.",
    )
    assert "Public Health & Primary Health Care" not in result["impact_domain"]
    assert 3 not in result["sdgs"]


def test_senior_ops_manager_is_support_not_agriculture():
    result = classify_job(
        "Senior Ops Manager - Asia",
        "The Role\nLead country operations: teams, vendors, logistics, contracts, "
        "budgets, and hiring. Represent the organisation to growers and agriculture "
        "industry partners.",
    )
    assert "HR, Admin & Ops" in result["functional_role"]
    assert result["impact_domain"] == []
    assert result["sdgs"] == []


def test_operations_manager_is_support_not_wash():
    result = classify_job(
        "Senior Operations Manager",
        "The Role\nRun country operations, budgets, and hiring across WASH partner "
        "sites with sanitation and hygiene vendors.",
    )
    assert "HR, Admin & Ops" in result["functional_role"]
    assert result["impact_domain"] == []
    assert result["sdgs"] == []


def test_humanitarian_operations_manager_stays_programmatic():
    result = classify_job(
        "Humanitarian Operations Manager",
        "The Role\nLead emergency humanitarian response operations in conflict.",
    )
    assert "HR, Admin & Ops" not in result["functional_role"]
    assert "Humanitarian Response & Emergency Operations" in result["impact_domain"]


def test_child_protection_assistant_not_mhpss_from_referral():
    result = classify_job(
        "Child Protection Assistant (Service Contract)",
        "About us\nEducation, child protection and livelihood support.\n"
        "The Role\nCase management under CPMS and CAAFAG. Refer children to "
        "Mental Health services and healthcare when needed. "
        "Referrals to Mental Health services are routine. "
        "Refer them again to mental health providers and mental health teams. "
        "Children are referred to psychosocial support.",
    )
    assert "Child Protection & Early Childhood Development" in result["impact_domain"]
    assert 16 in result["sdgs"]
    assert "Mental Health & Psychosocial Support (MHPSS)" not in result["impact_domain"]
    assert 3 not in result["sdgs"]


def test_child_protection_officer_keeps_pss_delivery_without_mhpss_title():
    result = classify_job(
        "Child Protection Officer",
        "The Role\nDeliver PSS activities and psychological support for children. "
        "PSS is central to case management under CPMS.",
    )
    assert "Child Protection & Early Childhood Development" in result["impact_domain"]
    assert "Mental Health & Psychosocial Support (MHPSS)" in result["impact_domain"]


def test_child_protection_keeps_isolated_pss_delivery():
    isolated_pss = classify_job(
        "Child Protection Officer",
        "The Role\nDeliver PSS activities for children under CPMS.",
    )
    isolated_activities = classify_job(
        "Child Protection Officer",
        "The Role\nConduct psychosocial activities with caregivers.",
    )
    for result in (isolated_pss, isolated_activities):
        assert "Child Protection & Early Childhood Development" in result["impact_domain"]
        assert "Mental Health & Psychosocial Support (MHPSS)" in result["impact_domain"]
        assert 3 in result["sdgs"]


def test_child_protection_keeps_pss_when_other_referral_nearby():
    result = classify_job(
        "Child Protection Officer",
        "The Role\nDeliver PSS activities and refer survivors to health services. "
        "Provide psychosocial support to families. Refer them to cash assistance.",
    )
    assert "Child Protection & Early Childhood Development" in result["impact_domain"]
    assert "Mental Health & Psychosocial Support (MHPSS)" in result["impact_domain"]


def test_child_protection_mhpss_officer_keeps_mhpss_delivery():
    result = classify_job(
        "Child Protection and MHPSS Officer",
        "The Role\nProvide psychosocial support and lead MHPSS activities for "
        "children alongside child protection case management.",
    )
    assert "Child Protection & Early Childhood Development" in result["impact_domain"]
    assert "Mental Health & Psychosocial Support (MHPSS)" in result["impact_domain"]


def test_biodiversity_officer_still_classifies_nrm():
    result = classify_job(
        "Biodiversity Conservation Officer",
        "The Role\nLead biodiversity conservation and natural resource management "
        "with community forestry partners.",
    )
    assert "Natural Resource Management & Biodiversity" in result["impact_domain"]
    assert 15 in result["sdgs"]


def test_ecosystem_specialist_title_classifies_nrm():
    result = classify_job(
        "Ecosystem Specialist",
        "The Role\nLead marine ecosystem monitoring and ecosystem-based adaptation "
        "with coastal communities.",
    )
    assert "Natural Resource Management & Biodiversity" in result["impact_domain"]
    assert 15 in result["sdgs"]


def test_public_health_officer_still_classifies():
    result = classify_job(
        "Public Health Officer",
        "The Role\nDeliver primary health care and maternal health outreach.",
    )
    assert "Public Health & Primary Health Care" in result["impact_domain"]
    assert 3 in result["sdgs"]


def test_programme_coordinator_healthcare_delivery_keeps_public_health():
    result = classify_job(
        "Programme Coordinator",
        "The Role\nCoordinate healthcare services across clinics and health care "
        "facilities with district partners.",
    )
    assert "Public Health & Primary Health Care" in result["impact_domain"]
    assert 3 in result["sdgs"]


def test_project_officer_midwifery_keeps_public_health():
    result = classify_job(
        "Project Officer",
        "The Role\nSupport midwives and midwifery mentoring in primary facilities. "
        "Train midwife supervisors on maternal care.",
    )
    assert "Public Health & Primary Health Care" in result["impact_domain"]
    assert 3 in result["sdgs"]


def test_french_sante_publique_keeps_public_health():
    result = classify_job(
        "Chargé de projet",
        "The Role\nCoordonner les activités de santé publique et santé "
        "communautaire avec les partenaires.",
    )
    assert "Public Health & Primary Health Care" in result["impact_domain"]
    assert 3 in result["sdgs"]


def test_agri_impact_analyst_not_economic_recovery_from_livelihoods():
    result = classify_job(
        "Senior Impact Analyst",
        "The Role\nWork with farmers and smallholders. Improve livelihoods, "
        "livelihoods programming, and microfinance for coffee and cocoa "
        "producers. Sustainable livelihoods across origin communities.",
    )
    assert "Agriculture & Livelihoods" in result["impact_domain"]
    assert 2 in result["sdgs"]
    assert "Economic Recovery & Jobs / Livelihoods" not in result["impact_domain"]
    assert 8 not in result["sdgs"]


def test_agri_plus_job_creation_keeps_economic_recovery():
    result = classify_job(
        "Senior Impact Analyst",
        "The Role\nWork with smallholder farmers on agriculture and farming. "
        "Lead job creation and decent work pathways alongside crop programmes.",
    )
    assert "Agriculture & Livelihoods" in result["impact_domain"]
    assert "Economic Recovery & Jobs / Livelihoods" in result["impact_domain"]
    assert 2 in result["sdgs"]
    assert 8 in result["sdgs"]


def test_off_farm_livelihoods_stays_economic_recovery():
    result = classify_job(
        "Senior Livelihoods Advisor",
        "The Role\nExpand off-farm livelihoods and non-farm microfinance for "
        "rural households. Promote livelihoods, livelihoods diversification, "
        "and microfinance access.",
    )
    assert "Economic Recovery & Jobs / Livelihoods" in result["impact_domain"]
    assert 8 in result["sdgs"]
    assert "Agriculture & Livelihoods" not in result["impact_domain"]


def test_non_agricultural_livelihoods_not_agriculture():
    result = classify_job(
        "Non-Agricultural Livelihoods Advisor",
        "The Role\nLead non-agricultural livelihoods and non agriculture "
        "microfinance for rural households. Promote livelihoods, livelihoods "
        "diversification, and microfinance access.",
    )
    assert "Economic Recovery & Jobs / Livelihoods" in result["impact_domain"]
    assert 8 in result["sdgs"]
    assert "Agriculture & Livelihoods" not in result["impact_domain"]
    assert 2 not in result["sdgs"]


def test_non_farming_title_stays_economic_recovery():
    result = classify_job(
        "Non-Farming Livelihoods Advisor",
        "The Role\nPromote livelihoods, livelihoods diversification, and "
        "microfinance access for rural households.",
    )
    assert "Economic Recovery & Jobs / Livelihoods" in result["impact_domain"]
    assert 8 in result["sdgs"]
    assert "Agriculture & Livelihoods" not in result["impact_domain"]
    assert 2 not in result["sdgs"]


def test_non_crop_livelihoods_not_agriculture():
    result = classify_job(
        "Livelihoods Advisor",
        "The Role\nLead non-crop livelihoods and microfinance for rural "
        "households. Promote livelihoods and livelihoods diversification.",
    )
    assert "Economic Recovery & Jobs / Livelihoods" in result["impact_domain"]
    assert 8 in result["sdgs"]
    assert "Agriculture & Livelihoods" not in result["impact_domain"]
    assert 2 not in result["sdgs"]


def test_incidental_coffee_does_not_wipe_livelihoods():
    result = classify_job(
        "Senior Livelihoods Advisor",
        "The Role\nPromote livelihoods and microfinance access for rural youth. "
        "The team meets over coffee.",
    )
    assert "Economic Recovery & Jobs / Livelihoods" in result["impact_domain"]
    assert 8 in result["sdgs"]
    assert "Agriculture & Livelihoods" not in result["impact_domain"]
    assert 2 not in result["sdgs"]


def test_creating_jobs_with_smallholders_keeps_both():
    # Strong ER paraphrase only ("creating jobs") — lexicon may leave ER at 0
    # until the dual agri floor; must still keep both domains + SDGs 2 and 8.
    result = classify_job(
        "Programme Officer",
        "The Role\nSupport smallholders while creating jobs and self-employment "
        "pathways in origin communities.",
    )
    assert "Agriculture & Livelihoods" in result["impact_domain"]
    assert "Economic Recovery & Jobs / Livelihoods" in result["impact_domain"]
    assert 2 in result["sdgs"]
    assert 8 in result["sdgs"]


def test_creating_jobs_alone_does_not_invent_economic_recovery():
    result = classify_job(
        "Programme Officer",
        "The Role\nCoordinate partner workshops while creating jobs narratives "
        "in the annual report.",
    )
    assert "Economic Recovery & Jobs / Livelihoods" not in result["impact_domain"]
    assert 8 not in result["sdgs"]


def test_ai_access_agriculture_livelihoods_not_forced_agriculture():
    result = classify_job(
        "(Associate) Director, Expansion, AI Access Initiative (EAII)",
        "Scale AI for people in poverty. Partner stories mention agriculture "
        "livelihoods and microfinance in the portfolio narrative.",
    )
    assert "Agriculture & Livelihoods" not in result["impact_domain"]
    assert 2 not in result["sdgs"]


def test_job_creation_livelihoods_officer_keeps_economic_recovery():
    result = classify_job(
        "Livelihoods and Job Creation Officer",
        "The Role\nLead economic recovery and job creation programmes, income "
        "generation schemes, and decent work for youth.",
    )
    assert "Economic Recovery & Jobs / Livelihoods" in result["impact_domain"]
    assert 8 in result["sdgs"]


def test_one_acre_agronomist_still_agriculture():
    result = classify_job(
        "Agronomist Consultant, High Value Crop (HVC) Production",
        "The Role\nLead crop trials, seed systems, and farming extension with "
        "smallholder partners.",
    )
    assert "Agriculture & Livelihoods" in result["impact_domain"]
    assert 2 in result["sdgs"]


def test_wash_logistics_keeps_title_programme_home_without_sdg():
    """Package 2 support wipe: title programme home + role; no job SDG."""
    result = classify_job(
        "WASH Logistics Officer",
        "The Role\nManage logistics for water and sanitation deliveries.",
    )
    assert "Logistics, Supply Chain & Procurement" in result["functional_role"]
    assert "Water, Sanitation & Hygiene (WASH)" in result["impact_domain"]
    assert result["sdgs"] == []


def test_education_hr_partner_keeps_title_education_without_sdg():
    result = classify_job(
        "Education HR Partner",
        "The Role\nProvide HR partnership for education programme teams.",
    )
    assert "HR, Admin & Ops" in result["functional_role"]
    assert "Education (Access & Quality)" in result["impact_domain"]
    assert result["sdgs"] == []


def test_support_role_does_not_keep_body_only_tarl_as_job_education():
    result = classify_job(
        "HR Manager",
        "The Role\nLead people operations. Partner teams use Teaching at the "
        "Right Level (TaRL) methods in schools.",
    )
    assert "HR, Admin & Ops" in result["functional_role"]
    assert "Education (Access & Quality)" not in result["impact_domain"]
    assert result["sdgs"] == []


# --- Package 3: four #275 consensus FP rules (general; nearby TPs kept) ---


def test_peacebuilding_arts_manager_not_disability_from_edi_boilerplate():
    """Scenario 8: HR/EEO disability lines must not tag Disability / SDG 10.

    Fixture deliberately avoids equal-opportunity wording that the older
    `_NEGATIVE_CONTEXT` damper alone would already suppress below threshold.
    """
    result = classify_job(
        "Arts Manager, Peacebuilding",
        "The Role\nLead community arts programmes that contribute to "
        "peacebuilding with local partners.\n"
        "People with disabilities are encouraged to apply. Our workplace "
        "disability inclusion and disability accessibility policies cover all "
        "applicants. Disability inclusion programming partners may visit the "
        "office.",
    )
    assert "Peacebuilding, Governance & Rule of Law" in result["impact_domain"]
    assert 16 in result["sdgs"]
    assert "Disability Inclusion & Accessibility" not in result["impact_domain"]
    assert 10 not in result["sdgs"]
    assert result["enrichment_version"] == 6


def test_disability_inclusion_officer_still_classifies():
    result = classify_job(
        "Disability Inclusion Officer",
        "The Role\nManage a disability inclusion programme for inclusive "
        "education and assistive technology with partners.",
    )
    assert "Disability Inclusion & Accessibility" in result["impact_domain"]
    assert 10 in result["sdgs"]


def test_disability_programme_mandate_copy_still_classifies():
    """Mandate copy must keep Disability; would be wiped by the old broad EDI arms.

    Avoid `_DISABILITY_PROGRAMME_DELIVERY_RE` hits (no programme/project/inclusive
    education wording) so this guards reintroduction of committed-to / champions arms.
    """
    result = classify_job(
        "Programme Officer",
        "The Role\nWe are committed to disability inclusion for people with "
        "disabilities with DPO partners. Champions disability inclusion across "
        "community outreach with organisations of persons with disabilities.",
    )
    assert "Disability Inclusion & Accessibility" in result["impact_domain"]
    assert 10 in result["sdgs"]


def test_agri_employment_opportunities_not_economic_recovery():
    """Scenario 6: weak employment opportunities must not force ER on agri seats."""
    result = classify_job(
        "Impact Analyst",
        "The Role\nAnalyse coffee farmer livelihoods and agricultural "
        "production across smallholder value chains. Expand employment "
        "opportunities for origin communities.",
    )
    assert "Agriculture & Livelihoods" in result["impact_domain"]
    assert 2 in result["sdgs"]
    assert "Economic Recovery & Jobs / Livelihoods" not in result["impact_domain"]
    assert 8 not in result["sdgs"]


def test_evidence_title_without_meal_duties_is_not_meal():
    """Scenario 5: Evidence title ≠ MEAL without real M&E duties."""
    result = classify_job(
        "(Associate) Director, Evidence, AI Access Initiative (EAII Advisors)",
        "About The AI Access Initiative\nScale AI for people in poverty through "
        "agriculture partners.\nHow to apply\nSend your CV.",
    )
    assert (
        "Monitoring, Evaluation, Accountability & Learning (MEAL)"
        not in result["impact_domain"]
    )
    assert result["sdgs"] == []


def test_evidence_title_with_meal_duties_keeps_meal():
    result = classify_job(
        "(Associate) Director, Evidence, AI Access Initiative (EAII Advisors)",
        "About The AI Access Initiative\nScale AI for people in poverty.\n"
        "The Role\nLead evidence generation and Monitoring, Learning for AI Access.",
    )
    assert (
        "Monitoring, Evaluation, Accountability & Learning (MEAL)"
        in result["impact_domain"]
    )
    assert result["sdgs"] == []


def test_corporate_governance_not_peacebuilding_job_domain():
    """Scenario 7: corporate governance ≠ Peacebuilding / SDG 16 on the job layer."""
    result = classify_job(
        "Corporate Governance Officer",
        "The Role\nSupport corporate governance reporting and board secretariat "
        "for HQ facilities and travel.",
    )
    assert "Peacebuilding, Governance & Rule of Law" not in result["impact_domain"]
    assert 16 not in result["sdgs"]
    assert "HR, Admin & Ops" in result["functional_role"] or result["impact_domain"] == []


def test_corporate_services_governance_reporting_not_peacebuilding():
    result = classify_job(
        "Director, Corporate Services",
        "The Role\nOversee corporate services and governance reporting for HQ "
        "facilities and travel.",
    )
    assert "Peacebuilding, Governance & Rule of Law" not in result["impact_domain"]
    assert 16 not in result["sdgs"]
    assert "HR, Admin & Ops" in result["functional_role"]


def test_peacebuilding_officer_still_classifies():
    result = classify_job(
        "Peacebuilding Officer",
        "The Role\nLead peacebuilding and rule of law programmes with local "
        "partners on conflict prevention.",
    )
    assert "Peacebuilding, Governance & Rule of Law" in result["impact_domain"]
    assert 16 in result["sdgs"]
