"""Gate 10 legacy removal. The orchestrator imports the crawlers; they do not import it."""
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
    source = (ROOT / "pipeline" / "db_insert.py").read_text(encoding="utf-8")
    assert "jobs_side" not in source
    assert "CREATE TABLE" not in source
    mounted = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "/api/admin/crawl-v2" not in mounted


def test_dormant_extractor_part_one_stays_deleted():
    """X-4: the dormant extractor's unused modules, scripts, labelling tool and tests are gone.

    While simple_crawler.py's rollout branch still imports core.rollout_config and
    pipeline.integration, those and every module pipeline/extractor.py imports must stay.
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
    html = (ROOT / "crawler_v2" / "simple_crawler.py").read_text(encoding="utf-8")
    if "from core.rollout_config import" in html:
        assert (ROOT / "core" / "rollout_config.py").exists()
    if "from pipeline.integration import" in html:
        for name in ("__init__", "integration", "extractor", "classifier", "jsonld",
                     "heuristics", "ai_fallback", "snapshot", "db_insert"):
            assert (ROOT / "pipeline" / f"{name}.py").exists()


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
