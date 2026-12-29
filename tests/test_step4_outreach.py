"""Step 4 tests: Outreach drafter uses top 2-3 verified findings and saves as pending (never sends)."""

from __future__ import annotations

from pathlib import Path

from audit_agent.auditor import run_audit
from audit_agent.config import AgentConfig
from audit_agent.crawler import crawl_website
from audit_agent.db import AuditDB
from audit_agent.outreach import generate_outreach_drafts, select_top_gaps
from tests.fixture_site import LocalFixtureServer


def _cfg(tmp_path: Path) -> AgentConfig:
    real = AgentConfig.from_env(base_dir=Path(__file__).resolve().parents[1])
    return AgentConfig(
        gemini_api_key=real.gemini_api_key,
        gemini_model=real.gemini_model,
        max_pages=15,
        crawl_timeout_ms=15000,
        data_dir=tmp_path / "data",
        db_path=tmp_path / "data" / "audit_agent.sqlite",
        screenshots_dir=tmp_path / "data" / "screenshots",
        dashboard_host="127.0.0.1",
        dashboard_port=8040,
    )


def test_outreach_drafts_grounded_in_top_findings_and_pending(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    db = AuditDB(cfg.db_path)

    with LocalFixtureServer() as site:
        run_id = db.create_run(site.base_url)
        crawl_website(site.base_url, cfg, db, run_id)
        findings = run_audit(db, run_id)
        top_gaps = select_top_gaps(findings, limit=3)
        assert 2 <= len(top_gaps) <= 3

        draft = generate_outreach_drafts(db, run_id, cfg)
        assert draft["email_subject"]
        assert draft["email_body"]
        assert draft["linkedin_note"]
        assert len(draft["linkedin_note"].split()) <= 100

        saved = db.get_draft(run_id)
        assert saved is not None
        assert saved["approval_status"] == "pending"
