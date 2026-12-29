"""Step 5 E2E tests: Full FastAPI approval dashboard flow (run audit, inspect evidence, chat, edit/approve/reject)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from audit_agent.config import AgentConfig
from audit_agent.dashboard import create_app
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


def test_dashboard_e2e_audit_chat_and_approval(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    app = create_app(cfg)
    client = TestClient(app)

    # 1. Dashboard loads with noindex meta
    home = client.get("/")
    assert home.status_code == 200
    assert "noindex, nofollow" in home.text

    with LocalFixtureServer() as site:
        # 2. Submit business URL
        run_res = client.post("/api/runs", json={"url": site.base_url})
        assert run_res.status_code == 200
        run_id = run_res.json()["run_id"]

        # 3. Fetch full run details (findings, mobile screenshots, knowledge, logs, pending draft)
        detail = client.get(f"/api/runs/{run_id}").json()
        assert detail["run"]["pages_crawled"] == 4
        assert detail["draft"]["approval_status"] == "pending"
        gaps = [f for f in detail["findings"] if f["status"] == "gap"]
        assert len(gaps) >= 3
        shot = gaps[0]["evidence_screenshot"]
        assert shot
        assert client.get(f"/media/{shot}").status_code == 200

        # 4. Chat with grounded demo bot
        chat_ok = client.post(f"/api/runs/{run_id}/chat", json={"question": "What are your opening hours?"}).json()
        assert chat_ok["known"] is True
        assert "9:00" in chat_ok["answer"] or "monday" in chat_ok["answer"].lower()

        chat_unk = client.post(f"/api/runs/{run_id}/chat", json={"question": "Do you sell laptops?"}).json()
        assert chat_unk["known"] is False

        # 5. Edit & Approve draft (never sends automatically)
        upd = client.post(
            f"/api/runs/{run_id}/draft",
            json={
                "email_subject": "Edited Subject",
                "email_body": "Edited Body",
                "linkedin_note": "Edited Note",
                "approval_status": "approved",
                "reviewer_notes": "Ready for manual send",
            },
        )
        assert upd.status_code == 200
        assert upd.json()["sent_automatically"] is False

        updated_detail = client.get(f"/api/runs/{run_id}").json()
        assert updated_detail["draft"]["approval_status"] == "approved"
        assert updated_detail["draft"]["email_subject"] == "Edited Subject"
