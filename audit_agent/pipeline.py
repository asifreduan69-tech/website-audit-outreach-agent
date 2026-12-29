"""End-to-end pipeline orchestrator: Crawl -> Audit -> Outreach Drafts (never auto-sends)."""

from __future__ import annotations

from typing import Any

from audit_agent.auditor import run_audit
from audit_agent.config import AgentConfig
from audit_agent.crawler import crawl_website
from audit_agent.db import AuditDB
from audit_agent.outreach import generate_outreach_drafts
from audit_agent.safety import normalize_root_url


def run_full_pipeline(raw_url: str, config: AgentConfig, db: AuditDB) -> dict[str, Any]:
    root_url = normalize_root_url(raw_url)
    run_id = db.create_run(root_url)
    try:
        stats = crawl_website(root_url, config, db, run_id)
        findings = run_audit(db, run_id)
        draft = generate_outreach_drafts(db, run_id, config)
        status = "completed" if stats["pages_crawled"] > 0 else "completed_with_errors"
        db.update_run(
            run_id=run_id,
            status=status,
            pages_crawled=stats["pages_crawled"],
            pages_skipped=stats["pages_skipped"],
        )
        return {
            "run_id": run_id,
            "root_url": root_url,
            "status": status,
            "pages_crawled": stats["pages_crawled"],
            "pages_skipped": stats["pages_skipped"],
            "findings_count": len(findings),
            "draft": draft,
        }
    except Exception as exc:
        db.log_event(run_id, "ERROR", "PIPELINE_ERROR", root_url, str(exc))
        db.update_run(run_id=run_id, status="failed", pages_crawled=0, pages_skipped=0, error_summary=str(exc))
        raise
