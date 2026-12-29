"""Step 2: Evidence-backed website auditor (booking, mobile layout, chat visibility, SEO basics).
Every reported gap includes a page URL plus a screenshot or HTML snippet.
Anything that cannot be verified is explicitly marked 'unknown'. Never invents gaps.
"""

from __future__ import annotations

import re
from typing import Any

from audit_agent.db import AuditDB

BOOKING_RE = re.compile(
    r"(book\s*(?:now|online|appointment|a\s+call|visit)|appointment|schedule\s*(?:now|online|visit)|reserve|calendly\.com|acuityscheduling|fresha\.com|janeapp|zocdoc|squareup\.com/appointments)",
    re.IGNORECASE,
)

CHAT_RE = re.compile(
    r"(intercom|drift\.com|tidio|crisp\.chat|tawk\.to|zendesk|livechat|freshchat|hubspot|chatwoot|botpress|live\s*chat|chat\s*with\s*us)",
    re.IGNORECASE,
)


def run_audit(db: AuditDB, run_id: str) -> list[dict[str, str]]:
    pages = db.get_pages(run_id)
    findings: list[dict[str, str]] = []

    if not pages:
        for area in ("booking", "mobile", "chat", "seo"):
            findings.append(
                {
                    "area": area,
                    "status": "unknown",
                    "severity": "info",
                    "summary": f"Could not verify {area}: no public HTML pages were successfully crawled.",
                    "evidence_url": "",
                    "evidence_snippet": "",
                    "evidence_screenshot": "",
                }
            )
        db.save_audit_findings(run_id, findings)
        return findings

    home = pages[0]

    # ------------------------------------------------------------------
    # 1. Booking paths
    # ------------------------------------------------------------------
    booking_evidence: tuple[str, str] | None = None
    for p in pages:
        ev = p.get("html_evidence", {})
        for link in ev.get("links", []):
            hay = f"{link.get('text', '')} {link.get('href', '')}"
            if BOOKING_RE.search(hay):
                booking_evidence = (p["url"], f'<a href="{link.get("href", "")}">{link.get("text", "")}</a>')
                break
        if booking_evidence:
            break
        for btn in ev.get("buttons", []):
            if BOOKING_RE.search(str(btn.get("text", ""))):
                booking_evidence = (p["url"], str(btn.get("outer", btn.get("text", "")))[:180])
                break
        if booking_evidence:
            break
        for frm in ev.get("forms", []):
            if BOOKING_RE.search(f"{frm.get('action', '')} {frm.get('text', '')}"):
                booking_evidence = (p["url"], f'<form action="{frm.get("action", "")}">{frm.get("text", "")[:120]}</form>')
                break
        if booking_evidence:
            break

    if booking_evidence:
        findings.append(
            {
                "area": "booking",
                "status": "pass",
                "severity": "info",
                "summary": "Online booking path detected.",
                "evidence_url": booking_evidence[0],
                "evidence_snippet": booking_evidence[1],
                "evidence_screenshot": home.get("mobile_screenshot_path", ""),
            }
        )
    else:
        nav_links = [
            f'<a href="{l.get("href", "")}">{l.get("text", "")}</a>'
            for l in home.get("html_evidence", {}).get("links", [])[:6]
        ]
        findings.append(
            {
                "area": "booking",
                "status": "gap",
                "severity": "high",
                "summary": f"No online booking link, form, or scheduling widget found across {len(pages)} crawled page(s).",
                "evidence_url": home["url"],
                "evidence_snippet": " | ".join(nav_links) or "No booking links found in page navigation",
                "evidence_screenshot": home.get("mobile_screenshot_path", ""),
            }
        )

    # ------------------------------------------------------------------
    # 2. Mobile layout (horizontal overflow + viewport meta)
    # ------------------------------------------------------------------
    overflow_pages = [p for p in pages if int(p.get("mobile_overflow_px", 0)) > 12]
    missing_vp_pages = [
        p for p in pages if not (p.get("html_evidence", {}).get("viewport_meta") or "").strip()
    ]
    any_mobile_checked = any(p.get("mobile_screenshot_path") for p in pages)

    if not any_mobile_checked:
        findings.append(
            {
                "area": "mobile",
                "status": "unknown",
                "severity": "info",
                "summary": "Mobile layout could not be verified because mobile viewport checks failed.",
                "evidence_url": home["url"],
                "evidence_snippet": "",
                "evidence_screenshot": "",
            }
        )
    elif overflow_pages:
        worst = max(overflow_pages, key=lambda x: int(x.get("mobile_overflow_px", 0)))
        findings.append(
            {
                "area": "mobile",
                "status": "gap",
                "severity": "high",
                "summary": (
                    f"Mobile horizontal overflow detected (+{worst['mobile_overflow_px']}px beyond 390px viewport) "
                    f"on {len(overflow_pages)} page(s)."
                ),
                "evidence_url": worst["url"],
                "evidence_snippet": f"Measured scrollWidth overflow: +{worst['mobile_overflow_px']}px at 390x844 mobile viewport",
                "evidence_screenshot": worst.get("mobile_screenshot_path", ""),
            }
        )
    elif missing_vp_pages:
        first = missing_vp_pages[0]
        findings.append(
            {
                "area": "mobile",
                "status": "gap",
                "severity": "medium",
                "summary": f"Missing <meta name=\"viewport\"> tag on {len(missing_vp_pages)} page(s), risking poor mobile scaling.",
                "evidence_url": first["url"],
                "evidence_snippet": '<head> has no <meta name="viewport"> declaration',
                "evidence_screenshot": first.get("mobile_screenshot_path", ""),
            }
        )
    else:
        findings.append(
            {
                "area": "mobile",
                "status": "pass",
                "severity": "info",
                "summary": f"Mobile layout fits 390px viewport cleanly across all {len(pages)} crawled page(s).",
                "evidence_url": home["url"],
                "evidence_snippet": f'viewport: {home.get("html_evidence", {}).get("viewport_meta", "")}',
                "evidence_screenshot": home.get("mobile_screenshot_path", ""),
            }
        )

    # ------------------------------------------------------------------
    # 3. Chat visibility
    # ------------------------------------------------------------------
    chat_evidence: tuple[str, str] | None = None
    for p in pages:
        ev = p.get("html_evidence", {})
        for s in ev.get("scripts", []):
            if CHAT_RE.search(str(s)):
                chat_evidence = (p["url"], f'<script src="{s}">')
                break
        if chat_evidence:
            break
        for ifr in ev.get("iframes", []):
            hay = f"{ifr.get('src', '')} {ifr.get('title', '')}"
            if CHAT_RE.search(hay):
                chat_evidence = (p["url"], f'<iframe src="{ifr.get("src", "")}" title="{ifr.get("title", "")}">')
                break
        if chat_evidence:
            break
        for btn in ev.get("buttons", []):
            if CHAT_RE.search(str(btn.get("text", ""))):
                chat_evidence = (p["url"], str(btn.get("outer", btn.get("text", "")))[:180])
                break
        if chat_evidence:
            break

    if chat_evidence:
        findings.append(
            {
                "area": "chat",
                "status": "pass",
                "severity": "info",
                "summary": "Live chat or messaging widget detected.",
                "evidence_url": chat_evidence[0],
                "evidence_snippet": chat_evidence[1],
                "evidence_screenshot": home.get("mobile_screenshot_path", ""),
            }
        )
    else:
        findings.append(
            {
                "area": "chat",
                "status": "gap",
                "severity": "medium",
                "summary": f"No visible live chat or instant Q&A widget detected across {len(pages)} crawled page(s).",
                "evidence_url": home["url"],
                "evidence_snippet": (
                    f"Inspected {len(home.get('html_evidence', {}).get('scripts', []))} script(s), "
                    f"{len(home.get('html_evidence', {}).get('iframes', []))} iframe(s), and "
                    f"{len(home.get('html_evidence', {}).get('buttons', []))} button(s) on homepage."
                ),
                "evidence_screenshot": home.get("mobile_screenshot_path", ""),
            }
        )

    # ------------------------------------------------------------------
    # 4. SEO basics (title, meta description, H1, image alt text)
    # ------------------------------------------------------------------
    missing_meta = [p for p in pages if not (p.get("meta_description") or "").strip()]
    missing_h1 = [p for p in pages if not (p.get("h1_text") or "").strip()]
    missing_alt_pages = [
        p for p in pages if len(p.get("html_evidence", {}).get("images_missing_alt", [])) > 0
    ]

    if missing_meta:
        first = missing_meta[0]
        findings.append(
            {
                "area": "seo",
                "status": "gap",
                "severity": "medium",
                "summary": f"Missing meta description on {len(missing_meta)} of {len(pages)} crawled page(s).",
                "evidence_url": first["url"],
                "evidence_snippet": f'<title>{first.get("title", "")}</title> — no <meta name="description"> tag present',
                "evidence_screenshot": first.get("mobile_screenshot_path", ""),
            }
        )

    if missing_alt_pages:
        first = missing_alt_pages[0]
        bad_imgs = first.get("html_evidence", {}).get("images_missing_alt", [])
        findings.append(
            {
                "area": "seo",
                "status": "gap",
                "severity": "low",
                "summary": f"Image(s) missing alt text on {len(missing_alt_pages)} page(s) ({len(bad_imgs)} on first affected page).",
                "evidence_url": first["url"],
                "evidence_snippet": f'<img src="{str(bad_imgs[0].get("src", ""))[:90]}" alt="">',
                "evidence_screenshot": first.get("mobile_screenshot_path", ""),
            }
        )

    if missing_h1:
        first = missing_h1[0]
        findings.append(
            {
                "area": "seo",
                "status": "gap",
                "severity": "medium",
                "summary": f"Missing <h1> heading on {len(missing_h1)} page(s).",
                "evidence_url": first["url"],
                "evidence_snippet": "No <h1> element found in document body",
                "evidence_screenshot": first.get("mobile_screenshot_path", ""),
            }
        )

    if not missing_meta and not missing_alt_pages and not missing_h1:
        findings.append(
            {
                "area": "seo",
                "status": "pass",
                "severity": "info",
                "summary": "Core SEO basics (title, meta description, H1, image alt text) passed across crawled pages.",
                "evidence_url": home["url"],
                "evidence_snippet": f'<title>{home.get("title", "")}</title>',
                "evidence_screenshot": home.get("mobile_screenshot_path", ""),
            }
        )

    db.save_audit_findings(run_id, findings)
    return findings
