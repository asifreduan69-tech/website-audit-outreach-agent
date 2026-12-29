"""SQLite storage layer for runs, crawled pages, knowledge items, audit findings, drafts, and logs."""

from __future__ import annotations

import datetime
import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any, Optional


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


class AuditDB:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY,
                    root_url TEXT NOT NULL,
                    status TEXT NOT NULL,
                    pages_crawled INTEGER NOT NULL DEFAULT 0,
                    pages_skipped INTEGER NOT NULL DEFAULT 0,
                    error_summary TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS pages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    status_code INTEGER NOT NULL DEFAULT 0,
                    title TEXT DEFAULT '',
                    meta_description TEXT DEFAULT '',
                    h1_text TEXT DEFAULT '',
                    load_ms INTEGER NOT NULL DEFAULT 0,
                    mobile_overflow_px INTEGER NOT NULL DEFAULT 0,
                    mobile_screenshot_path TEXT DEFAULT '',
                    raw_text TEXT DEFAULT '',
                    html_evidence_json TEXT DEFAULT '{}',
                    FOREIGN KEY (run_id) REFERENCES runs(id)
                );

                CREATE TABLE IF NOT EXISTS knowledge_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    category TEXT NOT NULL,
                    content TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES runs(id)
                );

                CREATE TABLE IF NOT EXISTS audit_findings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    area TEXT NOT NULL,
                    status TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    evidence_url TEXT DEFAULT '',
                    evidence_snippet TEXT DEFAULT '',
                    evidence_screenshot TEXT DEFAULT '',
                    FOREIGN KEY (run_id) REFERENCES runs(id)
                );

                CREATE TABLE IF NOT EXISTS outreach_drafts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL UNIQUE,
                    email_subject TEXT DEFAULT '',
                    email_body TEXT DEFAULT '',
                    linkedin_note TEXT DEFAULT '',
                    approval_status TEXT NOT NULL DEFAULT 'pending',
                    reviewer_notes TEXT DEFAULT '',
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES runs(id)
                );

                CREATE TABLE IF NOT EXISTS crawl_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    level TEXT NOT NULL,
                    url TEXT DEFAULT '',
                    event TEXT NOT NULL,
                    detail TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES runs(id)
                );
                """
            )
            conn.commit()

    def create_run(self, root_url: str) -> str:
        run_id = f"run_{uuid.uuid4().hex[:10]}"
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO runs (id, root_url, status, created_at) VALUES (?, ?, 'running', ?)",
                (run_id, root_url, utc_now_iso()),
            )
            conn.commit()
        return run_id

    def update_run(
        self,
        run_id: str,
        status: str,
        pages_crawled: int,
        pages_skipped: int,
        error_summary: str = "",
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE runs
                SET status = ?, pages_crawled = ?, pages_skipped = ?, error_summary = ?
                WHERE id = ?
                """,
                (status, pages_crawled, pages_skipped, error_summary, run_id),
            )
            conn.commit()

    def log_event(self, run_id: str, level: str, event: str, url: str = "", detail: str = "") -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO crawl_logs (run_id, level, url, event, detail, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (run_id, level, url, event, detail[:1000], utc_now_iso()),
            )
            conn.commit()

    def save_page(self, run_id: str, page_data: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO pages (
                    run_id, url, status_code, title, meta_description, h1_text,
                    load_ms, mobile_overflow_px, mobile_screenshot_path, raw_text, html_evidence_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    page_data["url"],
                    int(page_data.get("status_code", 0)),
                    page_data.get("title", ""),
                    page_data.get("meta_description", ""),
                    page_data.get("h1_text", ""),
                    int(page_data.get("load_ms", 0)),
                    int(page_data.get("mobile_overflow_px", 0)),
                    page_data.get("mobile_screenshot_path", ""),
                    page_data.get("raw_text", ""),
                    json.dumps(page_data.get("html_evidence", {}), ensure_ascii=False),
                ),
            )
            conn.commit()

    def save_knowledge_items(self, run_id: str, items: list[dict[str, str]]) -> None:
        if not items:
            return
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO knowledge_items (run_id, category, content, source_url)
                VALUES (?, ?, ?, ?)
                """,
                [(run_id, i["category"], i["content"], i["source_url"]) for i in items],
            )
            conn.commit()

    def save_audit_findings(self, run_id: str, findings: list[dict[str, str]]) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM audit_findings WHERE run_id = ?", (run_id,))
            conn.executemany(
                """
                INSERT INTO audit_findings (
                    run_id, area, status, severity, summary,
                    evidence_url, evidence_snippet, evidence_screenshot
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        run_id,
                        f["area"],
                        f["status"],
                        f.get("severity", "medium"),
                        f["summary"],
                        f.get("evidence_url", ""),
                        f.get("evidence_snippet", ""),
                        f.get("evidence_screenshot", ""),
                    )
                    for f in findings
                ],
            )
            conn.commit()

    def save_outreach_draft(
        self,
        run_id: str,
        email_subject: str,
        email_body: str,
        linkedin_note: str,
        approval_status: str = "pending",
        reviewer_notes: str = "",
    ) -> None:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO outreach_drafts (
                    run_id, email_subject, email_body, linkedin_note,
                    approval_status, reviewer_notes, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    email_subject = excluded.email_subject,
                    email_body = excluded.email_body,
                    linkedin_note = excluded.linkedin_note,
                    approval_status = excluded.approval_status,
                    reviewer_notes = excluded.reviewer_notes,
                    updated_at = excluded.updated_at
                """,
                (run_id, email_subject, email_body, linkedin_note, approval_status, reviewer_notes, now),
            )
            conn.commit()

    def list_runs(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM runs ORDER BY created_at DESC").fetchall()]

    def get_run(self, run_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            r = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            return dict(r) if r else None

    def get_pages(self, run_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM pages WHERE run_id = ? ORDER BY id ASC", (run_id,)).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                try:
                    d["html_evidence"] = json.loads(d.get("html_evidence_json") or "{}")
                except Exception:
                    d["html_evidence"] = {}
                out.append(d)
            return out

    def get_knowledge_items(self, run_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM knowledge_items WHERE run_id = ? ORDER BY id ASC", (run_id,)
                ).fetchall()
            ]

    def get_findings(self, run_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM audit_findings WHERE run_id = ? ORDER BY id ASC", (run_id,)
                ).fetchall()
            ]

    def get_draft(self, run_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            r = conn.execute("SELECT * FROM outreach_drafts WHERE run_id = ?", (run_id,)).fetchone()
            return dict(r) if r else None

    def get_logs(self, run_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM crawl_logs WHERE run_id = ? ORDER BY id ASC", (run_id,)
                ).fetchall()
            ]
