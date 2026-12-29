"""Gate 10 legacy removal. The orchestrator imports the crawlers; they do not import it."""
import ast
from pathlib import Path

from fastapi.testclient import TestClient

from main import app
from tests.signed_in import session_headers

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent.parent


def test_deleted_legacy_modules_stay_deleted():
    for relative in (
        "app/auth.py",
        "app/crawl.py",
        "app/find_earn.py",
        "app/crawler_v2_routes.py",
        "crawler_v2/orchestrator.py",
    ):
        assert not (ROOT / relative).exists()
    assert (ROOT / "security" / "admin_auth.py").exists()
    assert (ROOT / "app" / "normalizer.py").exists()
    assert (ROOT / "contracts" / "normalize.py").exists()
    assert (ROOT / "core" / "normalize.py").exists()
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "from app.crawl import" not in main
    assert "from app.auth import" not in main
    assert "crawler_v2_routes" not in main
    assert "find_earn" not in main


def test_orchestrator_imports_the_three_production_crawlers():
    orchestrator = (ROOT / "orchestrator.py").read_text(encoding="utf-8")
    assert "from crawler_v2.simple_crawler import SimpleCrawler" in orchestrator
    assert "from crawler_v2.rss_crawler import SimpleRSSCrawler" in orchestrator
    assert "from crawler_v2.api_crawler import SimpleAPICrawler" in orchestrator
    html = (ROOT / "crawler_v2" / "simple_crawler.py").read_text(encoding="utf-8")
    assert "persist_candidate" in html
    assert "organisation_id" in html
    for name in ("rss_crawler.py", "api_crawler.py"):
        text = (ROOT / "crawler_v2" / name).read_text(encoding="utf-8")
        assert "SimpleCrawler(self.db_url).save_jobs" in text
        assert "persist_candidate" not in text
    assert "organisation_id" in (ROOT / "contracts" / "persist.py").read_text(encoding="utf-8")


def test_shadow_catalogue_cannot_be_written():
    """jobs_side has no writer: pipeline/db_insert.py is gone (X-8) and no crawler names it."""
    assert not (ROOT / "pipeline" / "db_insert.py").exists()
    for module in [ROOT / "contracts" / "persist.py", ROOT / "orchestrator.py",
                   *sorted((ROOT / "crawler_v2").rglob("*.py"))]:
        assert "jobs_side" not in module.read_text(encoding="utf-8"), module.name
    mounted = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "/api/admin/crawl-v2" not in mounted


def test_dormant_extractor_part_one_stays_deleted():
    """X-4: the dormant extractor's unused modules, scripts, labelling tool and tests are gone.

    Since X-8 (part 2) no module under crawler_v2/ imports core.rollout_config or pipeline.
    """
    for relative in (
        "pipeline/pdf_extractor.py",
        "pipeline/monitoring.py",
        "scripts/build_classifier.py",
        "scripts/convert_labels_for_training.py",
        "scripts/generate_initial_report.py",
        "scripts/generate_initial_report_focused.py",
        "scripts/generate_labeling_batch.py",
        "scripts/retrain-classifier.py",
        "scripts/smoke_test_new_extractor.py",
        "scripts/validate_extraction_schema.py",
        "tools/labeling",
        "tests/test_classifier_training.py",
        "tests/unit",
    ):
        assert not (ROOT / relative).exists()
    modules = sorted((ROOT / "crawler_v2").rglob("*.py"))
    assert ROOT / "crawler_v2" / "simple_crawler.py" in modules
    found = {}
    for module in modules:
        names = _imported_names(module.read_text(encoding="utf-8"))
        dormant = sorted(name for name in names
                         if name == "pipeline" or name.startswith("pipeline.")
                         or name.split(".")[:2] == ["core", "rollout_config"])
        if dormant:
            found[module.relative_to(ROOT).as_posix()] = dormant
    assert not found, found


def _imported_names(source):
    """Every module name the source imports, at any depth (from x import y gives x and x.y)."""
    names = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module)
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return names


def test_removed_admin_routes_are_absent(monkeypatch):
    client = TestClient(app)
    submit = client.post("/api/find-earn/submit", json={"url": "https://example.org"})
    assert submit.status_code == 404
    assert client.post("/admin/database/migrate").status_code == 404
    assert client.post("/admin/jobs/enrich", json={"job_id": "1"}).status_code == 404
    assert client.post("/admin/normalize/reindex").status_code == 404
    signed_in = session_headers(monkeypatch)
    assert client.post("/api/admin/crawl-v2/run", json={"source_id": "1"},
                       headers=signed_in).status_code == 404
    assert "/api/admin/setup/status" in [getattr(route, "path", "") for route in app.routes]


def test_old_enrichment_path_stays_deleted(monkeypatch):
    """X-3: the old OpenRouter enrichment is gone; UNICEF blank-description enrich stays."""
    for relative in (
        "app/ai_service.py",
        "app/enrichment.py",
        "app/enrichment_consistency.py",
        "app/enrichment_dashboard.py",
        "app/enrichment_feedback.py",
        "app/enrichment_ground_truth.py",
        "app/enrichment_history.py",
        "app/enrichment_preprocessor.py",
        "app/enrichment_review.py",
        "app/enrichment_worker.py",
        "core/job_categorizer.py",
    ):
        assert not (ROOT / relative).exists()
    proxies = REPO / "apps" / "frontend" / "app" / "api" / "admin"
    assert not (proxies / "jobs" / "enrich").exists()
    assert (proxies / "crawl" / "enrich_blank" / "route.ts").exists()
    client = TestClient(app)
    signed_in = session_headers(monkeypatch)
    assert client.post("/admin/jobs/enrich/batch", json={"job_ids": ["1"]},
                       headers=signed_in).status_code == 404
    assert client.post("/api/admin/jobs/enrich/batch", json={"job_ids": ["1"]},
                       headers=signed_in).status_code == 404
    assert client.get("/api/admin/enrichment/quality-dashboard",
                      headers=signed_in).status_code == 404


X6_DELETED = (
    "requirements-dev.txt",
    "runtime.txt",
    "scripts/delete_invalid_jobs.py",
    "scripts/repair_rejected_jobs.py",
    "scripts/test_unesco_extraction.py",
    "scripts/test_extraction_via_api.py",
    "scripts/test_search_api.py",
    "scripts/extract_sample_jobs.py",
    "scripts/diagnose_insertion_flow.py",
    "scripts/check_sources.py",
    "scripts/check_undp_crawl.py",
    "scripts/diagnose_failed_inserts.py",
    "scripts/test_unesco_extraction_simple.py",
    "test_api_source.py",
    "test_e2e_api_source.py",
    "core/secrets.py",
    "tests/fixtures/sample_job_1.html",
    "tests/fixtures/sample_job_2.html",
    "AI_EXTRACTION_SETUP.md",
    "AI_EXTRACTION_SOURCE_TYPES.md",
    "AI_MODEL_CHANGE_PLAN.md",
    "AI_MODEL_RECOMMENDATIONS.md",
    "ANSWERS_TO_QUESTIONS.md",
    "CLARIFICATION_NEEDED.md",
    "COMPREHENSIVE_CRAWLER_DIAGNOSIS.md",
    "CRAWLER_ARCHITECTURE_ISSUE.md",
    "CRAWLER_CONSOLIDATION_COMPLETE.md",
    "DEPLOYMENT_API_KEY.md",
    "ENTERPRISE_ROADMAP.md",
    "HOW_TO_USE_VALIDATION_ERRORS_API.md",
    "IMPLEMENTATION_COMPLETE.md",
    "IMPLEMENTATION_SUMMARY.md",
    "INSERTION_DIAGNOSIS_SUMMARY.md",
    "ISSUES_AND_FIXES.md",
    "LEGACY_SCRAPERS_REMOVED.md",
    "MASTER_PLAN_PRIORITY_ANALYSIS.md",
    "MODEL_DEFAULT_RECOMMENDATION.md",
    "NEXT_STEPS.md",
    "PHASE1_SUMMARY.md",
    "PHASE2_SETUP_GUIDE.md",
    "PHASE2_SETUP_WINDOWS.md",
    "PHASE2_SUMMARY.md",
    "PHASE3_SUMMARY.md",
    "PHASE4_MIGRATION_COMPLETE.md",
    "PHASE4_OVERLAP_ANALYSIS.md",
    "PHASE4_SUMMARY.md",
    "PHASE4_UI_UPDATES.md",
    "PIPELINE_IMPLEMENTATION_SUMMARY.md",
    "PRE_UPSERT_VALIDATION_COMPLETE.md",
    "PR_DELIVERY_SUMMARY.md",
    "PR_DESCRIPTION.md",
    "PR_SUMMARY.md",
    "QUICK_CRAWLER_FIX.md",
    "QUICK_MIGRATION.md",
    "QUICK_START_PHASE2.md",
    "ROOT_CAUSE_AND_SOLUTION.md",
    "SECURE_API_KEY_SETUP.md",
    "SHADOW_ROLLOUT_SUMMARY.md",
    "TASKS_1-8_COMPLETE.md",
    "UI_VS_PHASE4_DECISION.md",
    "URGENT_DEBUG_STEPS.md",
    "URGENT_FIX_INSERT_ERROR.md",
    "VALIDATION_ERROR_LOGGING.md",
    "WHY_NO_QUALITY_SCORES.md",
    "WHY_SCRIPTS_HANG.md",
    "docs/EXTRACTION_RUNBOOK.md",
    "docs/HOW_TO_CHECK_DEBUG_LOGS.md",
    "docs/HOW_TO_GENERATE_INTERNAL_API_KEY.md",
    "docs/INTEGRATION_RUNBOOK.md",
    "docs/SHADOW_ROLLOUT_ENV_VARS.md",
    "docs/WHAT_PIPELINE_STORAGE_DOES.md",
    "scripts/README_UNESCO_FIX.md",
)

X6_KEPT_SCRIPTS = (
    "backfill_advert_language",
    "backfill_remote_modality",
    "backfill_work_modality",
    "export_work_modality_sample",
    "measure_us_nonprofit_share",
    "set_source_org_types",
    "offline_crawl_compare",
    "generate_cookie_secret",
)


def test_unreferenced_scripts_and_notes_stay_deleted():
    """X-6: unreferenced scripts, notes and packages are gone.

    The 8 ops scripts (close-out plan, decision 5) and the two D-13 files stay.
    """
    back = [relative for relative in X6_DELETED if (ROOT / relative).exists()]
    assert not back, back
    seed = ROOT / "tests" / "fixtures" / "classifier_seed"
    assert not [p for p in seed.rglob("*") if p.is_file()]
    assert not (REPO / "tests" / "test_insert_builder.py").exists()
    missing = [name for name in X6_KEPT_SCRIPTS if not (ROOT / "scripts" / f"{name}.py").exists()]
    assert not missing, missing
    assert (ROOT / "scripts" / "diagnose_enrichment_bias.py").exists()
    assert (REPO / "tests" / "test_link_heuristics.py").exists()
    for relative in ("requirements.in", "requirements.txt", "requirements-test.txt",
                     ".python-version", "scripts/migrate.py", "scripts/lightsail_deploy.sh"):
        assert (ROOT / relative).exists(), relative

def test_v1_admin_pages_remain():
    admin = REPO / "apps" / "frontend" / "app" / "admin"
    for relative in (
        "page.tsx",
        "organisations/page.tsx",
        "sources/page.tsx",
        "sources/[id]/page.tsx",
        "jobs/page.tsx",
        "crawl/page.tsx",
        "data-quality/page.tsx",
        "setup/page.tsx",
        "login/page.tsx",
    ):
        assert (admin / relative).exists()
    removed = (
        "find-earn/page.tsx",
        "taxonomy/page.tsx",
        "normalize/page.tsx",
        "enrichment/page.tsx",
        "analytics/page.tsx",
    )
    for relative in removed:
        assert not (admin / relative).exists()
    setup = (admin / "setup" / "page.tsx").read_text(encoding="utf-8")
    assert "Run Migration" not in setup
    assert "/api/admin/setup/status" in setup
    layout_path = REPO / "apps" / "frontend" / "components" / "AdminLayoutClient.tsx"
    layout = layout_path.read_text(encoding="utf-8")
    assert "Settings" in layout
    assert "session !== 'ok'" in layout
