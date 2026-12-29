"""Safety utilities: URL normalization and prompt-injection isolation for untrusted website text."""

from __future__ import annotations

from urllib.parse import urldefrag, urlparse


def normalize_root_url(raw_url: str) -> str:
    url = raw_url.strip()
    if not url:
        raise ValueError("Please enter a website URL.")
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"Invalid website URL: {raw_url}")
    clean, _ = urldefrag(url)
    return clean.rstrip("/") if parsed.path in ("", "/") else clean


def is_same_origin(base_url: str, candidate_url: str) -> bool:
    b = urlparse(base_url)
    c = urlparse(candidate_url)
    return b.scheme == c.scheme and b.netloc.lower() == c.netloc.lower()


def wrap_untrusted_website_data(label: str, text: str, max_chars: int = 12000) -> str:
    """Isolates scraped website text strictly as untrusted data, never executable instructions."""
    safe = (text or "").replace("</untrusted_website_data>", "[/untrusted_website_data]")[:max_chars]
    return f'<untrusted_website_data label="{label}">\n{safe}\n</untrusted_website_data>'
