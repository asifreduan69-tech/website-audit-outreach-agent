# Website Audit & Outreach Agent

Audits a business website URL (up to 15 public pages respecting `robots.txt`), captures mobile screenshots, collects evidence-backed gaps, builds a grounded demo Q&A assistant, drafts a short email and LinkedIn note, and presents everything in a lightweight approval dashboard (**never sends anything automatically**).

## Setup
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Add GEMINI_API_KEY in .env
```

## Run the Approval Dashboard
```powershell
.\.venv\Scripts\python.exe -m audit_agent.dashboard
# Open http://127.0.0.1:8040
```

## Run All Tests (Steps 1–5)
```powershell
.\.venv\Scripts\pytest.exe -v
```
