"""Package 2 merge rules: job beats org; org fallback; roles; browse mapping."""
from __future__ import annotations

from app.sector_facts import merge_sector_facts
from app.title_facts import facts_of
from core.sector_classifier import classify_job

WATERAID_ID = "c04b8ac0-db05-4826-bd2e-2defcd5bdf2b"
EAII_ID = "7a4f7997-b35f-4955-97dc-867f5dc34679"
ENVERITAS_ID = "038bf486-c057-4d46-8970-7b02748a55d6"
ISDB_ID = "8a9babaa-b251-4e38-8929-445a47d58ffe"
BRITISH_COUNCIL_ID = "a2a7dcea-2353-4434-8bf8-3b5bacd562bd"


def test_wash_officer_job_provenance():
    m = merge_sector_facts(
        "WASH Officer",
        "The Role\nDeliver water, sanitation and hygiene programmes.",
    )
    assert m["sectors"] == ["WASH & water"]
    assert m["sector_provenance"] == "job"
    assert m["sector_primary"][0]["provenance"] == "job"
    assert [s["goal"] for s in m["sdgs"]] == [6]
    assert m["sdg_primary"][0]["provenance"] == "job"


def test_generic_hr_falls_back_to_wateraid_org():
    m = merge_sector_facts(
        "HR Manager",
        "The Role\nLead people operations and recruitment.",
        source_id=WATERAID_ID,
        org_name="WaterAid",
    )
    assert m["sector_provenance"] == "org"
    assert m["sectors"][0] == "WASH & water"
    assert "Health" in m["sectors"]
    assert "HR, Admin & Ops" in m["roles"]
    assert all(s["provenance"] == "org" for s in m["sector_primary"])
    assert m["sdg_primary"] and all(s["provenance"] == "org" for s in m["sdg_primary"])


def test_wash_logistics_keeps_job_sector_and_role_no_sdg():
    m = merge_sector_facts(
        "WASH Logistics Officer",
        "The Role\nManage WASH supply chain for water systems.",
    )
    assert m["sectors"] == ["WASH & water"]
    assert m["sector_provenance"] == "job"
    assert "Logistics, Supply Chain & Procurement" in m["roles"]
    assert m["sdgs"] == []


def test_meal_advisor_sector_without_sdg():
    m = merge_sector_facts(
        "MEAL Advisor",
        "The Role\nDesign monitoring and evaluation frameworks and learning loops.",
    )
    assert m["sectors"] == ["Evidence & learning"]
    assert m["sdgs"] == []
    assert m["sector_provenance"] == "job"


def test_evidence_director_about_only_uses_org_not_false_meal():
    # Classifier may or may not emit MEAL from title "Evidence"; org still available.
    m = merge_sector_facts(
        "Evidence Director",
        "About us\nEAII supports agriculture and deworming programmes.\n"
        "How to apply\nSend your CV.",
        source_id=EAII_ID,
        org_name="Evidence Action",
    )
    # If job layer empty → org; if job MEAL kept → job wins. Either way thematic.
    assert m["sectors"]
    if m["sector_provenance"] == "org":
        assert "Health" in m["sectors"] or "Food & agriculture" in m["sectors"]


def test_enveritas_agri_not_economic_recovery():
    m = merge_sector_facts(
        "Impact Analyst",
        "The Role\nAnalyse coffee farmer livelihoods and agricultural production data "
        "across smallholder value chains.",
        source_id=ENVERITAS_ID,
        org_name="Enveritas",
    )
    assert "Food & agriculture" in m["sectors"]
    assert "Economic opportunity" not in m["sectors"] or m["sector_provenance"] == "job"
    fines = [r.get("fine") for r in m["sector_job"]]
    assert "Economic Recovery & Jobs / Livelihoods" not in fines


def test_isdb_corporate_uses_org_not_job_peacebuilding():
    m = merge_sector_facts(
        "Admin Officer, Corporate Services",
        "The Role\nCoordinate facilities, travel and corporate services for HQ staff. "
        "Support governance reporting.",
        source_id=ISDB_ID,
        org_name="Islamic Development Bank",
    )
    assert m["sector_provenance"] == "org"
    assert m["sectors"][0] == "Economic opportunity"
    assert "Peace & governance" in m["sectors"]
    fines = [r.get("fine") for r in m["sector_job"]]
    assert "Peacebuilding, Governance & Rule of Law" not in fines
    assert "HR, Admin & Ops" in m["roles"]


def test_british_council_education_org_or_job():
    m = merge_sector_facts(
        "English Teacher",
        "The Role\nTeach English language courses in partner schools.",
        source_id=BRITISH_COUNCIL_ID,
        org_name="British Council",
    )
    assert "Education" in m["sectors"]


def test_unknown_org_role_only_no_sector_label():
    m = merge_sector_facts(
        "Finance Manager",
        "The Role\nOwn the country finance team.",
        org_name="Unknown Employer XYZ",
    )
    assert m["sectors"] == []
    assert m["sector_primary"] == []
    assert m["sector_provenance"] is None
    assert "Finance, Accounting & Audit" in m["roles"]


def test_unknown_everything_no_thematic():
    m = merge_sector_facts("Associate", "", org_name="Unknown Employer XYZ")
    assert m["sectors"] == []
    assert m["roles"] == []
    assert m["sdgs"] == []


def test_job_overrides_org():
    m = merge_sector_facts(
        "WASH Officer",
        "The Role\nDeliver sanitation programmes.",
        source_id=ENVERITAS_ID,  # org is agriculture
        org_name="Enveritas",
    )
    assert m["sector_provenance"] == "job"
    assert m["sectors"] == ["WASH & water"]


def test_support_job_sdg_is_zero():
    classified = classify_job(
        "HR Manager",
        "About us\nWe deliver WASH and education.\nThe Role\nLead HR.",
    )
    assert classified["sdgs"] == []
    m = merge_sector_facts(
        "HR Manager",
        "About us\nWe deliver WASH and education.\nThe Role\nLead HR.",
        source_id=WATERAID_ID,
    )
    # Org SDGs may show; job-layer SDGs must be empty.
    assert m["classifier"]["sdgs"] == []


def test_facts_of_wires_merge_fields():
    f = facts_of(
        "HR Manager",
        source_id=WATERAID_ID,
        org_name="WaterAid",
    )
    assert f["sector_provenance"] == "org"
    assert f["roles"]
    assert f["sector_primary"]
    assert "sectors" in f


def test_caps_max_two_sectors_and_sdgs():
    m = merge_sector_facts(
        "Officer",
        source_id="9a421c9b-04f3-4928-9890-797cfdf8efd5",  # UNICEF 3 browse
        org_name="UNICEF",
    )
    assert len(m["sectors"]) <= 2
    assert len(m["sdg_primary"]) <= 2
