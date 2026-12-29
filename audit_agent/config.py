"""Environment configuration loader for Website Audit & Outreach Agent."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class AgentConfig:
    gemini_api_key: str
    gemini_model: str
    max_pages: int
    crawl_timeout_ms: int
    data_dir: Path
    db_path: Path
    screenshots_dir: Path
    dashboard_host: str
    dashboard_port: int

    @classmethod
    def from_env(cls, base_dir: Path | None = None) -> "AgentConfig":
        root = (base_dir or Path.cwd()).resolve()
        env_file = root / ".env"
        if env_file.exists():
            load_dotenv(env_file, override=False)

        raw_data = os.getenv("DATA_DIR", "./data").strip() or "./data"
        data_dir = Path(raw_data)
        if not data_dir.is_absolute():
            data_dir = (root / data_dir).resolve()

        return cls(
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite",
            max_pages=max(1, min(15, int(os.getenv("MAX_PAGES", "15")))),
            crawl_timeout_ms=max(5000, int(os.getenv("CRAWL_TIMEOUT_MS", "20000"))),
            data_dir=data_dir,
            db_path=data_dir / "audit_agent.sqlite",
            screenshots_dir=data_dir / "screenshots",
            dashboard_host=os.getenv("DASHBOARD_HOST", "127.0.0.1").strip() or "127.0.0.1",
            dashboard_port=int(os.getenv("DASHBOARD_PORT", "8040")),
        )
