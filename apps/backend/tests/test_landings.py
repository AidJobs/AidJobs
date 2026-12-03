"""UX-25 first landings: catalog rules (org/country/hub/sector/function/role)."""
from app.landings import (
    INDEX_ON,
    assign_org_slugs,
    build_catalog_from_jobs,
    catalog_public_view,
    find_landing,
    hub_membership,
    path_for,
    slugify_label,
)


def _job(
    *,
    job_id: str,
    title: str,
    org: str,
    iso: str | None = "KE",
    org_type: str = "ingo",
    sectors: list[str] | None = None,
    functions: list[str] | None = None,
    roles: list[str] | None = None,
    last_seen: str = "2026-12-01T12:00:00+00:00",
):
    browse = sectors or []
    return {
        "id": job_id,
        "title": title,
        "org_name": org,
        "country_iso": iso,
        "location_raw": "Nairobi",
        "is_remote": False,
        "deadline": None,
        "apply_url": "https://example.org/apply",
        "last_seen_at": last_seen,
        "org_type": org_type,
        "facts": {
            "sectors": browse,
            "sector_primary": [{"browse": b, "label": b, "id": b} for b in browse],
            "functions": functions or [],
            "roles": roles or [],
        },
    }


def test_slugify_and_paths():
    assert slugify_label("WASH & water") == "wash-water"
    assert slugify_label("Finance, Accounting & Audit") == "finance-accounting-audit"
    assert path_for("org", "unicef") == "/org/unicef"
    assert path_for("country", "ke") == "/country/ke"
    assert path_for("hub", "un") == "/hubs/un"
    assert path_for("sector", "health") == "/sector/health"
    assert path_for("function", "finance") == "/function/finance"
    assert path_for("role", "finance-accounting-audit") == "/role/finance-accounting-audit"


def test_org_slug_collision_gets_suffix():
    slugs = assign_org_slugs(["ACME (Kenya)", "ACME Kenya"])
    assert slugs["ACME (Kenya)"] != slugs["ACME Kenya"]
    assert slugs["ACME (Kenya)"].startswith("acme-kenya")
    assert slugs["ACME Kenya"].startswith("acme-kenya")


def test_hub_membership_un_and_humanitarian():
    hubs = hub_membership(
        org_type="un",
        org_name="United Nations",
        title="Humanitarian Affairs Officer",
        browse_sectors=["Humanitarian"],
    )
    assert "un" in hubs
    assert "humanitarian" in hubs
    # Pure Humanitarian browse alone does not force international-development.
    assert "international-development" not in hubs

    hubs_dev = hub_membership(
        org_type="ingo",
        org_name="Plan International",
        title="Education Specialist",
        browse_sectors=["Education"],
    )
    assert "ngo" in hubs_dev
    assert "nonprofit" in hubs_dev
    assert "international-development" in hubs_dev


def test_catalog_threshold_and_kinds():
    jobs = []
    # Five UNICEF Health/Finance jobs → org + sector + function indexable
    for i in range(5):
        jobs.append(
            _job(
                job_id=f"00000000-0000-0000-0000-00000000000{i}",
                title=f"Finance Officer {i}",
                org="UNICEF",
                org_type="un",
                sectors=["Health"],
                functions=["Finance"],
                roles=["Finance, Accounting & Audit"],
            )
        )
    # One thin org
    jobs.append(
        _job(
            job_id="00000000-0000-0000-0000-000000000099",
            title="Intern",
            org="Tiny NGO",
            org_type="ngo",
            sectors=["Education"],
            functions=["HR"],
            roles=["HR, Admin & Ops"],
        )
    )

    entries = build_catalog_from_jobs(jobs, index_on=INDEX_ON)
    public = catalog_public_view(entries)
    assert all("_jobs" not in e for e in public)

    by = {(e["kind"], e["slug"]): e for e in entries}
    unicef = by[("org", "unicef")]
    assert unicef["count"] == 5
    assert unicef["indexable"] is True
    tiny = by[("org", "tiny-ngo")]
    assert tiny["count"] == 1
    assert tiny["indexable"] is False

    assert by[("country", "ke")]["count"] == 6
    assert by[("sector", "health")]["count"] == 5
    assert by[("sector", "education")]["count"] == 1
    assert by[("function", "finance")]["count"] == 5
    assert by[("role", "finance-accounting-audit")]["count"] == 5
    assert by[("hub", "un")]["count"] == 5

    detail = find_landing(entries, "org", "unicef")
    assert detail is not None
    assert len(detail["jobs"]) == 5
    assert detail["jobs"][0]["apply_url"].startswith("https://")
    assert find_landing(entries, "org", "missing") is None


def test_blank_country_skipped():
    jobs = [
        _job(
            job_id="00000000-0000-0000-0000-000000000001",
            title="Remote Role",
            org="World Relief",
            iso=None,
            sectors=["Humanitarian"],
        )
    ]
    entries = build_catalog_from_jobs(jobs)
    assert not any(e["kind"] == "country" for e in entries)
    assert any(e["kind"] == "org" and e["slug"] == "world-relief" for e in entries)
