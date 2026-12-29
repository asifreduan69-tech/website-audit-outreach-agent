"""Step 1: Playwright crawler respecting robots.txt, <=15 public pages, mobile screenshots & skip/error logs."""

from __future__ import annotations

import hashlib
import time
from collections import deque
from pathlib import Path
from typing import Any
from urllib.parse import urldefrag, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from playwright.sync_api import sync_playwright

from audit_agent.config import AgentConfig
from audit_agent.db import AuditDB
from audit_agent.extractor import extract_knowledge_from_page
from audit_agent.safety import is_same_origin, normalize_root_url

USER_AGENT = "WebsiteAuditOutreachBot/1.0"
SKIP_EXTENSIONS = (
    ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg",
    ".zip", ".mp4", ".mp3", ".css", ".js", ".ico", ".xml", ".json",
)


def load_robots_parser(root_url: str, db: AuditDB, run_id: str) -> RobotFileParser:
    parsed = urlparse(root_url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = RobotFileParser()
    rp.set_url(robots_url)
    try:
        resp = httpx.get(robots_url, headers={"User-Agent": USER_AGENT}, timeout=8.0, follow_redirects=True)
        if resp.status_code == 200:
            rp.parse(resp.text.splitlines())
            db.log_event(run_id, "INFO", "ROBOTS_LOADED", robots_url, "Loaded robots.txt rules")
        else:
            rp.parse([])
            db.log_event(run_id, "INFO", "ROBOTS_NOT_FOUND", robots_url, f"HTTP {resp.status_code}; assuming public crawl allowed")
    except Exception as exc:
        rp.parse([])
        db.log_event(run_id, "WARN", "ROBOTS_ERROR", robots_url, f"Could not fetch robots.txt: {exc}")
    return rp


def _launch_browser(pw: Any):
    try:
        return pw.chromium.launch(headless=True, channel="chrome")
    except Exception:
        return pw.chromium.launch(headless=True)


def _inspect_dom(page: Any) -> dict[str, Any]:
    return page.evaluate(
        """() => {
            const title = (document.title || '').trim();
            const metaDesc = (document.querySelector('meta[name="description"]')?.getAttribute('content') || '').trim();
            const viewportMeta = (document.querySelector('meta[name="viewport"]')?.getAttribute('content') || '').trim();
            const h1s = Array.from(document.querySelectorAll('h1')).map(el => (el.innerText || '').trim()).filter(Boolean);
            const headings = Array.from(document.querySelectorAll('h2, h3')).map(el => (el.innerText || '').trim()).filter(Boolean);
            const imgs = Array.from(document.querySelectorAll('img')).map(img => ({
                src: img.getAttribute('src') || '',
                alt: (img.getAttribute('alt') || '').trim()
            }));
            const links = Array.from(document.querySelectorAll('a[href]')).map(a => ({
                href: a.getAttribute('href') || '',
                text: (a.innerText || '').trim()
            }));
            const buttons = Array.from(document.querySelectorAll('button, input[type="submit"], a[role="button"]')).map(b => ({
                text: (b.innerText || b.value || '').trim(),
                outer: (b.outerHTML || '').slice(0, 180)
            }));
            const forms = Array.from(document.querySelectorAll('form')).map(f => ({
                action: f.getAttribute('action') || '',
                text: (f.innerText || '').trim().slice(0, 200)
            }));
            const iframes = Array.from(document.querySelectorAll('iframe')).map(f => ({
                src: f.getAttribute('src') || '',
                title: f.getAttribute('title') || ''
            }));
            const scripts = Array.from(document.querySelectorAll('script[src]')).map(s => s.getAttribute('src') || '');
            const faqs = Array.from(document.querySelectorAll('details, [data-faq], .faq-item')).map(el => (el.innerText || '').trim()).filter(Boolean);
            const services = Array.from(document.querySelectorAll('[data-service], .service-item, .service-card')).map(el => (el.innerText || '').trim()).filter(Boolean);
            const rawText = (document.body?.innerText || '').trim();
            return {
                title,
                meta_description: metaDesc,
                viewport_meta: viewportMeta,
                h1_text: h1s[0] || '',
                h1_count: h1s.length,
                headings: headings.slice(0, 25),
                images_total: imgs.length,
                images_missing_alt: imgs.filter(i => !i.alt).slice(0, 10),
                links,
                buttons,
                forms,
                iframes,
                scripts,
                faqs,
                services,
                raw_text: rawText.slice(0, 20000)
            };
        }"""
    )


def crawl_website(
    root_url: str,
    config: AgentConfig,
    db: AuditDB,
    run_id: str,
) -> dict[str, int]:
    """Crawls up to config.max_pages same-origin public pages respecting robots.txt and capturing mobile screenshots."""
    normalized_root = normalize_root_url(root_url)
    rp = load_robots_parser(normalized_root, db, run_id)

    queue: deque[str] = deque([normalized_root])
    queued_or_visited: set[str] = {normalized_root}
    pages_crawled = 0
    pages_skipped = 0

    run_shots_dir = config.screenshots_dir / run_id
    run_shots_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        browser = _launch_browser(pw)
        desktop_ctx = browser.new_context(viewport={"width": 1280, "height": 800}, user_agent=USER_AGENT)
        mobile_ctx = browser.new_context(
            viewport={"width": 390, "height": 844},
            is_mobile=True,
            has_touch=True,
            user_agent=USER_AGENT,
        )

        try:
            while queue and pages_crawled < config.max_pages:
                current_url = queue.popleft()

                # Respect robots.txt strictly
                if not rp.can_fetch(USER_AGENT, current_url):
                    pages_skipped += 1
                    db.log_event(run_id, "INFO", "SKIPPED_ROBOTS", current_url, "Disallowed by robots.txt")
                    continue

                page = desktop_ctx.new_page()
                t0 = time.perf_counter()
                try:
                    resp = page.goto(current_url, wait_until="domcontentloaded", timeout=config.crawl_timeout_ms)
                    try:
                        page.wait_for_load_state("networkidle", timeout=6000)
                    except Exception:
                        pass
                    load_ms = int((time.perf_counter() - t0) * 1000)
                    status_code = resp.status if resp else 0
                    content_type = (resp.headers.get("content-type", "") if resp else "").lower()

                    if status_code >= 400:
                        pages_skipped += 1
                        db.log_event(run_id, "WARN", "HTTP_ERROR", current_url, f"HTTP {status_code}")
                        continue
                    if content_type and "text/html" not in content_type:
                        pages_skipped += 1
                        db.log_event(run_id, "INFO", "SKIPPED_NON_HTML", current_url, f"Content-Type: {content_type}")
                        continue

                    dom = _inspect_dom(page)

                    # Discover internal same-origin links
                    for link in dom.get("links", []):
                        href = str(link.get("href") or "").strip()
                        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
                            continue
                        abs_url, _ = urldefrag(urljoin(current_url + "/", href))
                        if not is_same_origin(normalized_root, abs_url):
                            continue
                        if urlparse(abs_url).path.lower().endswith(SKIP_EXTENSIONS):
                            continue
                        if abs_url not in queued_or_visited:
                            if len(queued_or_visited) < config.max_pages * 3:
                                queued_or_visited.add(abs_url)
                                queue.append(abs_url)

                except Exception as exc:
                    pages_skipped += 1
                    db.log_event(run_id, "ERROR", "CRAWL_ERROR", current_url, str(exc))
                    continue
                finally:
                    page.close()

                # Mobile viewport check + screenshot capture
                mobile_overflow_px = 0
                mobile_shot_rel = ""
                m_page = mobile_ctx.new_page()
                try:
                    m_page.goto(current_url, wait_until="domcontentloaded", timeout=config.crawl_timeout_ms)
                    try:
                        m_page.wait_for_load_state("networkidle", timeout=6000)
                    except Exception:
                        pass
                    overflow = m_page.evaluate(
                        "() => Math.max(0, Math.round(Math.max(document.documentElement.scrollWidth, document.body ? document.body.scrollWidth : 0) - 390))"
                    )
                    mobile_overflow_px = int(overflow or 0)
                    slug = hashlib.sha256(current_url.encode("utf-8")).hexdigest()[:10]
                    shot_path = run_shots_dir / f"mobile_{pages_crawled + 1:02d}_{slug}.png"
                    m_page.screenshot(path=str(shot_path), full_page=False)
                    mobile_shot_rel = str(shot_path.relative_to(config.data_dir)).replace("\\", "/")
                except Exception as exc:
                    db.log_event(run_id, "WARN", "MOBILE_CHECK_ERROR", current_url, str(exc))
                finally:
                    m_page.close()

                db.save_page(
                    run_id,
                    {
                        "url": current_url,
                        "status_code": status_code,
                        "title": dom.get("title", ""),
                        "meta_description": dom.get("meta_description", ""),
                        "h1_text": dom.get("h1_text", ""),
                        "load_ms": load_ms,
                        "mobile_overflow_px": mobile_overflow_px,
                        "mobile_screenshot_path": mobile_shot_rel,
                        "raw_text": dom.get("raw_text", ""),
                        "html_evidence": {
                            "viewport_meta": dom.get("viewport_meta", ""),
                            "h1_count": dom.get("h1_count", 0),
                            "images_total": dom.get("images_total", 0),
                            "images_missing_alt": dom.get("images_missing_alt", []),
                            "links": dom.get("links", [])[:60],
                            "buttons": dom.get("buttons", [])[:30],
                            "forms": dom.get("forms", [])[:10],
                            "iframes": dom.get("iframes", [])[:10],
                            "scripts": dom.get("scripts", [])[:25],
                        },
                    },
                )

                knowledge = extract_knowledge_from_page(current_url, dom)
                db.save_knowledge_items(run_id, knowledge)
                pages_crawled += 1
                db.log_event(
                    run_id,
                    "INFO",
                    "PAGE_CRAWLED",
                    current_url,
                    f"HTTP {status_code}, {load_ms}ms, mobile_overflow={mobile_overflow_px}px, knowledge={len(knowledge)}",
                )

            if queue:
                db.log_event(
                    run_id,
                    "INFO",
                    "PAGE_CAP_REACHED",
                    normalized_root,
                    f"Stopped at MAX_PAGES={config.max_pages}; {len(queue)} additional link(s) skipped.",
                )
        finally:
            desktop_ctx.close()
            mobile_ctx.close()
            browser.close()

    return {"pages_crawled": pages_crawled, "pages_skipped": pages_skipped}
