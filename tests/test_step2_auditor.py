"""Step 2 tests: Evidence-backed auditor (booking, mobile, chat, SEO, and 'unknown' when unverifiable)."""

from __future__ import annotations

from pathlib import Path

from audit_agent.auditor import run_audit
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


def test_auditor_reports_only_evidence_backed_gaps(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    db = AuditDB(cfg.db_path)

    with LocalFixtureServer() as site:
        run_id = db.create_run(site.base_url)
        crawl_website(site.base_url, cfg, db, run_id)
        findings = run_audit(db, run_id)

        gaps = [f for f in findings if f["status"] == "gap"]
        areas = {f["area"] for f in gaps}
        assert {"booking", "mobile", "chat", "seo"}.issubset(areas)

        # Every reported gap MUST include page URL plus screenshot or HTML snippet
        for g in gaps:
            assert g["evidence_url"].startswith(site.base_url)
            assert g["evidence_snippet"] or g["evidence_screenshot"]


def test_auditor_marks_unverifiable_run_as_unknown(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    db = AuditDB(cfg.db_path)
    run_id = db.create_run("https://unreachable.example.test")

    findings = run_audit(db, run_id)
    assert len(findings) == 4
    assert all(f["status"] == "unknown" for f in findings)
