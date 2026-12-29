"""Step 1 tests: SQLite storage, robots.txt compliance, mobile screenshots, knowledge extraction & error logs."""

from __future__ import annotations

from pathlib import Path

from audit_agent.config import AgentConfig
from audit_agent.crawler import crawl_website
from audit_agent.db import AuditDB
from tests.fixture_site import LocalFixtureServer


def _cfg(tmp_path: Path) -> AgentConfig:
    return AgentConfig(
        gemini_api_key="",
        gemini_model="gemini-3.5-flash-lite",
        max_pages=15,
        crawl_timeout_ms=15000,
        data_dir=tmp_path / "data",
        db_path=tmp_path / "data" / "audit_agent.sqlite",
        screenshots_dir=tmp_path / "data" / "screenshots",
        dashboard_host="127.0.0.1",
        dashboard_port=8040,
    )


def test_step1_crawler_respects_robots_logs_errors_and_extracts_knowledge(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    db = AuditDB(cfg.db_path)

    with LocalFixtureServer() as site:
        run_id = db.create_run(site.base_url)
        stats = crawl_website(site.base_url, cfg, db, run_id)

        assert stats["pages_crawled"] == 4  # /, /services, /faq, /contact
        assert stats["pages_skipped"] >= 2  # /private (robots) + /missing (404)

        pages = db.get_pages(run_id)
        crawled_urls = [p["url"] for p in pages]
        assert not any("/private" in u for u in crawled_urls), "robots.txt Disallow must be respected"

        # Mobile screenshots saved for every crawled page
        for p in pages:
            assert p["mobile_screenshot_path"]
            assert (cfg.data_dir / p["mobile_screenshot_path"]).exists()

        # Mobile overflow detected on /services
        svc_page = next(p for p in pages if p["url"].endswith("/services"))
        assert svc_page["mobile_overflow_px"] > 100

        # Knowledge items extracted with source URLs
        items = db.get_knowledge_items(run_id)
        categories = {i["category"] for i in items}
        assert {"service", "faq", "contact", "hours"}.issubset(categories)
        for item in items:
            assert item["source_url"].startswith(site.base_url)

        # Crawl logs recorded robots.txt skip AND 404 error
        logs = db.get_logs(run_id)
        events = {l["event"] for l in logs}
        assert "SKIPPED_ROBOTS" in events
        assert "HTTP_ERROR" in events
