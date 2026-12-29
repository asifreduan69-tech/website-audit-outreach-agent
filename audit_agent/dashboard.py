"""Step 5: Lightweight FastAPI approval dashboard for Website Audit & Outreach Agent.
Shows audit findings (with mobile screenshots & HTML snippets), live Demo Bot, crawl logs,
and editable email/LinkedIn drafts with Approve / Reject controls. Never sends anything automatically.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from audit_agent.config import AgentConfig
from audit_agent.db import AuditDB
from audit_agent.demo_bot import answer_question
from audit_agent.pipeline import run_full_pipeline


class RunCreateRequest(BaseModel):
    url: str


class ChatRequest(BaseModel):
    question: str


class DraftUpdateRequest(BaseModel):
    email_subject: str
    email_body: str
    linkedin_note: str
    approval_status: Literal["pending", "approved", "rejected"]
    reviewer_notes: str = ""


DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, nofollow">
  <title>Website Audit & Outreach Agent — Approval Dashboard</title>
  <style>
    * { box-sizing: border-box; }
    body { margin: 0; font-family: system-ui, -apple-system, sans-serif; background: #0b1220; color: #e5edf8; }
    header { padding: 18px 24px; border-bottom: 1px solid #1e2a42; display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; background: #0f182b; }
    header h1 { margin: 0; font-size: 18px; }
    .badge { font-size: 11px; padding: 3px 9px; border-radius: 999px; font-weight: 600; display: inline-block; }
    .badge-gap { background: #4c1d1d; color: #fca5a5; }
    .badge-pass { background: #143d2b; color: #86efac; }
    .badge-unknown { background: #3f3112; color: #fcd34d; }
    .badge-approved { background: #143d2b; color: #86efac; }
    .badge-rejected { background: #4c1d1d; color: #fca5a5; }
    .badge-pending { background: #1e3a5f; color: #93c5fd; }
    .container { max-width: 1220px; margin: 0 auto; padding: 20px; display: grid; grid-template-columns: 280px 1fr; gap: 20px; }
    @media (max-width: 900px) { .container { grid-template-columns: 1fr; } }
    .card { background: #111b2e; border: 1px solid #1f2e4a; border-radius: 12px; padding: 16px; margin-bottom: 16px; }
    input, textarea, button { font: inherit; }
    input[type="text"], textarea { width: 100%; background: #09101e; color: #f8fafc; border: 1px solid #2b3e63; border-radius: 8px; padding: 9px 11px; }
    button { border: 0; border-radius: 8px; padding: 9px 14px; font-weight: 600; cursor: pointer; }
    .btn-primary { background: #2563eb; color: #fff; }
    .btn-approve { background: #16a34a; color: #fff; }
    .btn-reject { background: #dc2626; color: #fff; }
    .btn-secondary { background: #1e293b; color: #e2e8f0; }
    .run-item { padding: 10px; border: 1px solid #1f2e4a; border-radius: 8px; margin-top: 8px; cursor: pointer; background: #0c1424; }
    .run-item:hover { border-color: #3b82f6; }
    .muted { color: #94a3b8; font-size: 13px; }
    .mono { font-family: ui-monospace, monospace; font-size: 12px; }
    .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
    @media (max-width: 820px) { .grid-2 { grid-template-columns: 1fr; } }
    .shot { max-width: 180px; border-radius: 8px; border: 1px solid #2b3e63; margin-top: 8px; display: block; }
    .chat-box { max-height: 260px; overflow-y: auto; background: #09101e; border: 1px solid #1f2e4a; border-radius: 8px; padding: 10px; margin-bottom: 10px; }
    .msg { margin-bottom: 10px; font-size: 13px; line-height: 1.45; }
    a { color: #7dd3fc; }
  </style>
</head>
<body>
  <header>
    <div>
      <h1>Website Audit & Outreach Agent</h1>
      <div class="muted">Human approval required — drafts are never sent automatically.</div>
    </div>
    <form id="new-run-form" style="display:flex;gap:8px;min-width:340px;max-width:520px;width:100%;">
      <input id="url-input" type="text" placeholder="https://example-business.com" required>
      <button type="submit" class="btn-primary" id="run-btn">Run Audit</button>
    </form>
  </header>

  <div class="container">
    <aside>
      <div class="card">
        <h2 style="margin:0 0 8px;font-size:15px;">Saved Runs</h2>
        <div id="runs-list" class="muted">No runs yet. Enter a URL above.</div>
      </div>
    </aside>

    <main id="detail-pane">
      <div class="card muted">Select a run on the left or submit a business URL above to start crawling and auditing.</div>
    </main>
  </div>

<script>
let activeRunId = null;

async function loadRuns() {
  const res = await fetch('/api/runs');
  const runs = await res.json();
  const list = document.getElementById('runs-list');
  if (!runs.length) {
    list.innerHTML = '<div class="muted">No runs yet.</div>';
    return;
  }
  list.innerHTML = runs.map(r => `
    <div class="run-item" onclick="loadRun('${r.id}')">
      <div style="font-weight:600;font-size:13px;word-break:break-all;">${r.root_url}</div>
      <div class="muted" style="margin-top:4px;">${r.pages_crawled} crawled · ${r.pages_skipped} skipped · ${r.status}</div>
    </div>
  `).join('');
  if (!activeRunId && runs[0]) loadRun(runs[0].id);
}

async function loadRun(runId) {
  activeRunId = runId;
  const res = await fetch(`/api/runs/${runId}`);
  const d = await res.json();
  const pane = document.getElementById('detail-pane');
  const draft = d.draft || { email_subject:'', email_body:'', linkedin_note:'', approval_status:'pending', reviewer_notes:'' };

  pane.innerHTML = `
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;">
        <div>
          <h2 style="margin:0;font-size:18px;">${d.run.root_url}</h2>
          <div class="muted">${d.run.pages_crawled} pages crawled · ${d.run.pages_skipped} skipped · Run ID: <span class="mono">${d.run.id}</span></div>
        </div>
        <span class="badge badge-${draft.approval_status}">Draft: ${draft.approval_status.toUpperCase()}</span>
      </div>
    </div>

    <div class="card">
      <h3 style="margin:0 0 12px;font-size:16px;">Audit Findings (Evidence-Backed)</h3>
      ${d.findings.map(f => `
        <div style="border-top:1px solid #1f2e4a;padding:12px 0;">
          <span class="badge badge-${f.status}">${f.status.toUpperCase()}</span>
          <strong style="margin-left:8px;text-transform:uppercase;font-size:12px;">${f.area}</strong>
          <div style="margin-top:6px;">${f.summary}</div>
          ${f.evidence_url ? `<div class="muted" style="margin-top:4px;">Evidence URL: <a href="${f.evidence_url}" target="_blank" rel="noopener">${f.evidence_url}</a></div>` : ''}
          ${f.evidence_snippet ? `<div class="mono muted" style="margin-top:4px;background:#09101e;padding:6px 8px;border-radius:6px;overflow-x:auto;">${f.evidence_snippet.replace(/</g,'&lt;')}</div>` : ''}
          ${f.evidence_screenshot ? `<img class="shot" src="/media/${f.evidence_screenshot}" alt="Mobile screenshot evidence">` : ''}
        </div>
      `).join('')}
    </div>

    <div class="grid-2">
      <div class="card">
        <h3 style="margin:0 0 8px;font-size:16px;">Unofficial Demo Bot (Grounded Only)</h3>
        <div class="muted" style="margin-bottom:10px;">Answers only from collected pages. Says it doesn't know if missing.</div>
        <div class="chat-box" id="chat-box"><div class="muted">Ask about services, hours, FAQs, or contact details...</div></div>
        <form id="chat-form" style="display:flex;gap:8px;">
          <input id="chat-input" type="text" placeholder="Ask a question..." required>
          <button type="submit" class="btn-primary">Ask</button>
        </form>
      </div>

      <div class="card">
        <h3 style="margin:0 0 10px;font-size:16px;">Outreach Drafts & Human Approval</h3>
        <label class="muted">Email Subject</label>
        <input id="email-subject" type="text" value="${(draft.email_subject || '').replace(/"/g,'&quot;')}" style="margin:4px 0 10px;">
        <label class="muted">Email Body</label>
        <textarea id="email-body" rows="6" style="margin:4px 0 10px;">${draft.email_body || ''}</textarea>
        <label class="muted">LinkedIn Note</label>
        <textarea id="linkedin-note" rows="3" style="margin:4px 0 10px;">${draft.linkedin_note || ''}</textarea>
        <label class="muted">Reviewer Notes</label>
        <input id="reviewer-notes" type="text" value="${(draft.reviewer_notes || '').replace(/"/g,'&quot;')}" style="margin:4px 0 12px;">
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button type="button" class="btn-approve" onclick="saveDecision('approved')">Approve Draft</button>
          <button type="button" class="btn-reject" onclick="saveDecision('rejected')">Reject Draft</button>
          <button type="button" class="btn-secondary" onclick="saveDecision('pending')">Save Edits</button>
        </div>
        <div id="decision-msg" class="muted" style="margin-top:8px;"></div>
      </div>
    </div>

    <div class="card">
      <h3 style="margin:0 0 8px;font-size:15px;">Crawl Logs (Skipped Pages & Errors)</h3>
      <div class="mono muted" style="max-height:180px;overflow-y:auto;">
        ${d.logs.map(l => `<div>[${l.level}] ${l.event} — ${l.url} ${l.detail ? '(' + l.detail + ')' : ''}</div>`).join('')}
      </div>
    </div>
  `;

  document.getElementById('chat-form').onsubmit = async (e) => {
    e.preventDefault();
    const input = document.getElementById('chat-input');
    const q = input.value.trim();
    if (!q) return;
    input.value = '';
    const box = document.getElementById('chat-box');
    box.innerHTML += `<div class="msg"><strong>You:</strong> ${q.replace(/</g,'&lt;')}</div>`;
    const r = await fetch(`/api/runs/${runId}/chat`, {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ question: q })
    });
    const ans = await r.json();
    const srcs = (ans.sources || []).map(s => `<a href="${s}" target="_blank">${s}</a>`).join(', ');
    box.innerHTML += `<div class="msg"><strong>Demo Bot:</strong> ${ans.answer.replace(/</g,'&lt;')}${srcs ? `<div class="muted">Source: ${srcs}</div>` : ''}</div>`;
    box.scrollTop = box.scrollHeight;
  };
}

async function saveDecision(status) {
  const res = await fetch(`/api/runs/${activeRunId}/draft`, {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify({
      email_subject: document.getElementById('email-subject').value,
      email_body: document.getElementById('email-body').value,
      linkedin_note: document.getElementById('linkedin-note').value,
      reviewer_notes: document.getElementById('reviewer-notes').value,
      approval_status: status
    })
  });
  if (res.ok) {
    document.getElementById('decision-msg').textContent = `Saved (${status}). Nothing was sent automatically.`;
    loadRun(activeRunId);
  }
}

document.getElementById('new-run-form').onsubmit = async (e) => {
  e.preventDefault();
  const btn = document.getElementById('run-btn');
  const url = document.getElementById('url-input').value.trim();
  btn.disabled = true; btn.textContent = 'Auditing...';
  try {
    const res = await fetch('/api/runs', {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ url })
    });
    const data = await res.json();
    if (!res.ok) { alert(data.detail || 'Audit failed'); return; }
    activeRunId = data.run_id;
    await loadRuns();
    await loadRun(data.run_id);
  } finally {
    btn.disabled = false; btn.textContent = 'Run Audit';
  }
};

loadRuns();
</script>
</body>
</html>"""


def create_app(config: AgentConfig | None = None) -> FastAPI:
    cfg = config or AgentConfig.from_env()
    db = AuditDB(cfg.db_path)
    app = FastAPI(title="Website Audit & Outreach Agent")

    @app.get("/", response_class=HTMLResponse)
    def home() -> str:
        return DASHBOARD_HTML

    @app.get("/api/runs")
    def list_runs():
        return db.list_runs()

    @app.post("/api/runs")
    def start_run(req: RunCreateRequest):
        try:
            return run_full_pipeline(req.url, cfg, db)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str):
        run = db.get_run(run_id)
        if not run:
            raise HTTPException(status_code=404, detail="Run not found")
        return {
            "run": run,
            "pages": db.get_pages(run_id),
            "knowledge": db.get_knowledge_items(run_id),
            "findings": db.get_findings(run_id),
            "draft": db.get_draft(run_id),
            "logs": db.get_logs(run_id),
        }

    @app.post("/api/runs/{run_id}/chat")
    def chat(run_id: str, req: ChatRequest):
        if not db.get_run(run_id):
            raise HTTPException(status_code=404, detail="Run not found")
        return answer_question(db, run_id, req.question, cfg)

    @app.post("/api/runs/{run_id}/draft")
    def update_draft(run_id: str, req: DraftUpdateRequest):
        if not db.get_run(run_id):
            raise HTTPException(status_code=404, detail="Run not found")
        db.save_outreach_draft(
            run_id=run_id,
            email_subject=req.email_subject,
            email_body=req.email_body,
            linkedin_note=req.linkedin_note,
            approval_status=req.approval_status,
            reviewer_notes=req.reviewer_notes,
        )
        return {"ok": True, "approval_status": req.approval_status, "sent_automatically": False}

    @app.get("/media/{file_path:path}")
    def serve_screenshot(file_path: str):
        target = (cfg.data_dir / file_path).resolve()
        if not str(target).startswith(str(cfg.data_dir.resolve())) or not target.is_file():
            raise HTTPException(status_code=404, detail="Screenshot not found")
        return FileResponse(str(target))

    return app


if __name__ == "__main__":
    import uvicorn

    cfg = AgentConfig.from_env()
    uvicorn.run(create_app(cfg), host=cfg.dashboard_host, port=cfg.dashboard_port)
