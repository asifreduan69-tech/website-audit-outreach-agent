"""Extracts structured business knowledge (services, FAQs, contact options, opening hours) with source_url."""

from __future__ import annotations

import re
from typing import Any

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?:\+?\d[\d\s\-()]{7,18}\d)")
HOURS_RE = re.compile(
    r"(?:mon(?:day)?|tue(?:sday)?|wed(?:nesday)?|thu(?:rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?|open|hours)[^\n]{0,120}(?:\d{1,2}\s*(?::\d{2})?\s*(?:am|pm)|closed)",
    re.IGNORECASE,
)


def extract_knowledge_from_page(url: str, page_info: dict[str, Any]) -> list[dict[str, str]]:
    """Deterministically collects services, FAQs, contact options, and opening hours with source_url."""
    items: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(category: str, content: str) -> None:
        cleaned = re.sub(r"\s+", " ", content).strip()
        if len(cleaned) < 4:
            return
        key = (category, cleaned.lower())
        if key not in seen:
            seen.add(key)
            items.append({"category": category, "content": cleaned[:400], "source_url": url})

    raw_text = str(page_info.get("raw_text") or "")
    url_low = url.lower()

    # 1. Contact options (emails, tel: links, mailto: links, phones)
    for link in page_info.get("links", []):
        href = str(link.get("href") or "")
        text = str(link.get("text") or "").strip()
        if href.startswith("mailto:"):
            add("contact", f"Email: {href.replace('mailto:', '').strip()}")
        elif href.startswith("tel:"):
            add("contact", f"Phone: {href.replace('tel:', '').strip()}")
        elif "whatsapp" in href.lower() or "wa.me" in href.lower():
            add("contact", f"WhatsApp: {text or href}")

    for email in EMAIL_RE.findall(raw_text):
        add("contact", f"Email: {email}")
    for phone in PHONE_RE.findall(raw_text)[:3]:
        add("contact", f"Phone: {phone.strip()}")

    # 2. Opening hours
    for match in HOURS_RE.findall(raw_text):
        add("hours", match)

    # 3. FAQs (details/summary, question headings, or /faq page Q&A blocks)
    for faq in page_info.get("faqs", []):
        add("faq", faq)
    if "faq" in url_low:
        for line in raw_text.splitlines():
            if "?" in line and len(line.strip()) >= 12:
                add("faq", line.strip())

    # 4. Services (explicit service cards/list items or /services page items)
    for svc in page_info.get("services", []):
        add("service", svc)
    if "service" in url_low or "treatment" in url_low or "pricing" in url_low:
        for heading in page_info.get("headings", []):
            if len(heading) >= 4 and "service" not in heading.lower():
                add("service", heading)

    return items
