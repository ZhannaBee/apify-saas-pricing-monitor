"""Deterministic HTML & RSS/Atom changelog and release notes parser ($0 LLM)."""

from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from src.fetcher import make_soup
from src.models import ChangelogEntry

MONTH_MAP = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

ISO_DATE_RE = re.compile(r"\b(20\d{2})[-/.](0?[1-9]|1[0-2])[-/.](0?[1-9]|[12]\d|3[01])\b")
MONTH_DAY_YEAR_RE = re.compile(
    r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(20\d{2}))?\b",
    re.IGNORECASE,
)
DAY_MONTH_YEAR_RE = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+"
    r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\.?,?\s+(20\d{2})\b",
    re.IGNORECASE,
)
MONTH_YEAR_RE = re.compile(
    r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\.?\s+(20\d{2})\b",
    re.IGNORECASE,
)
VERSION_RE = re.compile(
    r"\b(?:v(?:ersion)?\s*|release\s+)?(\d+\.\d+(?:\.\d+)?(?:-[a-z0-9.]+)?)\b",
    re.IGNORECASE,
)
STRICT_VERSION_RE = re.compile(
    r"(?:\b[vV](\d+\.\d+(?:\.\d+)?(?:-[a-zA-Z0-9.]+)?)\b|\b(?:Version|Release)\s+(\d+\.\d+(?:\.\d+)?)\b|\b(\d+\.\d+\.\d+)\b)"
)

NOISE_TITLES = {
    "changelog",
    "releases",
    "release notes",
    "what's new",
    "whats new",
    "updates",
    "product updates",
    "recent updates",
    "latest updates",
    "subscribe",
    "rss feed",
}


def _clean_text(text: str) -> str:
    cleaned = (text or "").replace("\u2060", "").replace("\u200b", "")
    return re.sub(r"\s+", " ", cleaned).strip()


def discover_feed_url(html: str, base_url: str) -> str | None:
    """Discover an RSS or Atom alternate feed URL from an HTML document's <head>."""
    if not html or "<link" not in html.lower():
        return None
    soup = make_soup(html)
    for link in soup.find_all("link", href=True):
        rels = [r.lower() for r in (link.get("rel") or [])]
        ltype = str(link.get("type") or "").lower()
        if "alternate" in rels and any(
            t in ltype for t in ("rss+xml", "atom+xml", "application/xml", "text/xml")
        ):
            return urljoin(base_url, str(link["href"]).strip())
    return None


def _truncate_summary(text: str, max_len: int = 280) -> str:
    cleaned = _clean_text(text)
    if len(cleaned) <= max_len:
        return cleaned
    cut = cleaned[:max_len].rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-") + "..."


def normalize_date(raw: str | None) -> str | None:
    """Normalize common date strings (ISO, RFC-2822, 'Nov 18, 2026', '18 Nov 2026') to YYYY-MM-DD."""
    if not raw:
        return None
    text = _clean_text(raw)

    # ISO YYYY-MM-DD
    m = ISO_DATE_RE.search(text)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return f"{y:04d}-{mo:02d}-{d:02d}"

    # RFC 2822 (e.g. "Tue, 18 Nov 2026 10:00:00 GMT")
    for fmt in ("%a, %d %b %Y %H:%M:%S %Z", "%a, %d %b %Y %H:%M:%S %z", "%d %b %Y"):
        try:
            dt = datetime.strptime(text[:31].strip(), fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            pass

    # "November 18, 2026"
    m = MONTH_DAY_YEAR_RE.search(text)
    if m:
        mo = MONTH_MAP.get(m.group(1).lower().rstrip("."))
        day = int(m.group(2))
        year = int(m.group(3)) if m.group(3) else None
        if mo and year:
            return f"{year:04d}-{mo:02d}-{day:02d}"
        if mo:
            return f"{m.group(1).title()} {day}"

    # "18 Nov 2026"
    m = DAY_MONTH_YEAR_RE.search(text)
    if m:
        day = int(m.group(1))
        mo = MONTH_MAP.get(m.group(2).lower().rstrip("."))
        year = int(m.group(3))
        if mo:
            return f"{year:04d}-{mo:02d}-{day:02d}"

    # "November 2026"
    m = MONTH_YEAR_RE.search(text)
    if m:
        mo = MONTH_MAP.get(m.group(1).lower().rstrip("."))
        year = int(m.group(2))
        if mo:
            return f"{year:04d}-{mo:02d}"

    return None


def extract_version(text: str) -> str | None:
    """Extract a SemVer or release version string like v2.4.0 or 1.12.3."""
    if not text:
        return None
    m = STRICT_VERSION_RE.search(text)
    if m:
        ver = next((g for g in m.groups() if g), None)
        if ver:
            return f"v{ver}" if not ver.lower().startswith("v") else ver
    return None


def _parse_feed_xml(xml_text: str, base_url: str, max_entries: int) -> list[ChangelogEntry]:
    soup = make_soup(xml_text, is_xml=True)
    entries: list[ChangelogEntry] = []

    items = soup.find_all("item") or soup.find_all("entry")
    for item in items:
        title_tag = item.find("title")
        title = _clean_text(title_tag.get_text(" ", strip=True)) if title_tag else ""
        if not title:
            continue

        date_tag = item.find(["pubDate", "pubdate", "published", "updated", "dc:date", "date"])
        date_val = normalize_date(date_tag.get_text(" ", strip=True)) if date_tag else None

        desc_tag = item.find(["description", "summary", "content", "content:encoded"])
        raw_desc = desc_tag.get_text(" ", strip=True) if desc_tag else ""
        if "<" in raw_desc and ">" in raw_desc:
            raw_desc = make_soup(raw_desc).get_text(" ", strip=True)
        summary = _truncate_summary(raw_desc)

        link_url: str | None = None
        link_tag = item.find("link")
        if link_tag:
            href = link_tag.get("href") or link_tag.get_text(strip=True)
            if href:
                link_url = urljoin(base_url, str(href).strip())

        version = extract_version(title) or extract_version(summary)
        entries.append(
            ChangelogEntry(
                title=title,
                date=date_val,
                version=version,
                summary=summary,
                url=link_url,
            )
        )
        if len(entries) >= max_entries:
            break

    return entries


def _extract_entry_from_block(block: Tag, base_url: str) -> ChangelogEntry | None:
    heading = block.find(["h2", "h3", "h4", "h1"])
    if heading is None:
        return None

    title = _clean_text(heading.get_text(" ", strip=True))
    if not title or len(title) < 3 or len(title) > 200:
        return None
    if title.lower() in NOISE_TITLES:
        return None

    # Date from <time> tag or block text
    date_val: str | None = None
    time_tag = block.find("time")
    if time_tag is not None:
        date_val = normalize_date(str(time_tag.get("datetime") or "")) or normalize_date(
            time_tag.get_text(" ", strip=True)
        )

    if date_val is None:
        date_val = normalize_date(title)

    if date_val is None:
        # Check short metadata spans/divs/paragraphs before or near heading
        for meta in block.find_all(["span", "p", "div", "small", "a"], limit=8):
            if meta is heading:
                continue
            txt = _clean_text(meta.get_text(" ", strip=True))
            if 4 <= len(txt) <= 45:
                maybe_date = normalize_date(txt)
                if maybe_date:
                    date_val = maybe_date
                    break

    # Permalink from heading <a> or block <a>
    link_url: str | None = None
    a_tag = heading.find("a", href=True) or block.find("a", href=True)
    if a_tag is not None:
        href = str(a_tag["href"]).strip()
        if href and not href.startswith(("javascript:", "mailto:")):
            link_url = urljoin(base_url, href)

    # Summary from paragraphs or list items
    summary_parts: list[str] = []
    for p in block.find_all(["p", "li"], limit=6):
        if p.find_parent(["h1", "h2", "h3", "h4"]):
            continue
        p_txt = _clean_text(p.get_text(" ", strip=True))
        if not p_txt or p_txt == title:
            continue
        # Skip pure date strings as summary
        if len(p_txt) <= 30 and normalize_date(p_txt) is not None:
            continue
        summary_parts.append(p_txt)
        if sum(len(s) for s in summary_parts) >= 240:
            break

    summary = _truncate_summary(" ".join(summary_parts))
    version = extract_version(title) or extract_version(block.get_text(" ", strip=True)[:160])

    # Clean redundant date/version prefix from title if date was embedded with separator
    return ChangelogEntry(
        title=title,
        date=date_val,
        version=version,
        summary=summary,
        url=link_url,
    )


def _parse_semantic_blocks(soup: BeautifulSoup, base_url: str, max_entries: int) -> list[ChangelogEntry]:
    for noisy in soup.find_all(["script", "style", "noscript", "svg", "nav", "footer", "header"]):
        noisy.decompose()

    entries: list[ChangelogEntry] = []
    seen_keys: set[str] = set()

    # Pass 1: <article> elements (most modern SaaS changelogs: Linear, Resend, PostHog, Supabase, Vercel)
    articles = soup.find_all("article")
    for art in articles:
        entry = _extract_entry_from_block(art, base_url)
        if entry is None:
            continue
        key = f"{entry.date}|{entry.title.lower()}"
        if key not in seen_keys:
            seen_keys.add(key)
            entries.append(entry)
        if len(entries) >= max_entries:
            return entries

    if entries:
        return entries

    # Pass 2: Containers with <time> elements
    for time_tag in soup.find_all("time"):
        parent = time_tag.parent
        # Walk up at most 6 levels to handle split-column timeline layouts
        block: Tag | None = None
        curr = parent
        for _ in range(6):
            if curr is None or not isinstance(curr, Tag) or curr.name in ("body", "main", "html"):
                break
            if curr.find(["h2", "h3", "h4"]):
                if len(curr.find_all("time")) <= 2:
                    block = curr
                    break
            curr = curr.parent

        if block is None:
            continue

        entry = _extract_entry_from_block(block, base_url)
        if entry is None:
            continue
        key = f"{entry.date}|{entry.title.lower()}"
        if key not in seen_keys:
            seen_keys.add(key)
            entries.append(entry)
        if len(entries) >= max_entries:
            return entries

    if entries:
        return entries

    # Pass 3: Flat heading-separated changelog (Keep a Changelog / Markdown style)
    for heading in soup.find_all(["h2", "h3"]):
        title = _clean_text(heading.get_text(" ", strip=True))
        if not title or title.lower() in NOISE_TITLES or len(title) > 180:
            continue
        date_val = normalize_date(title)
        version = extract_version(title)

        # Look at immediately adjacent siblings for date/summary
        summary_parts: list[str] = []
        sib = heading.find_next_sibling()
        steps = 0
        while sib is not None and steps < 5:
            if isinstance(sib, Tag):
                if sib.name in ("h1", "h2", "h3"):
                    break
                sib_text = _clean_text(sib.get_text(" ", strip=True))
                if date_val is None and len(sib_text) <= 40:
                    maybe_date = normalize_date(sib_text)
                    if maybe_date:
                        date_val = maybe_date
                        sib = sib.find_next_sibling()
                        steps += 1
                        continue
                if sib_text:
                    summary_parts.append(sib_text)
            sib = sib.find_next_sibling()
            steps += 1

        if date_val is None and version is None:
            continue

        link_url: str | None = None
        a_tag = heading.find("a", href=True)
        if a_tag:
            link_url = urljoin(base_url, str(a_tag["href"]).strip())

        key = f"{date_val}|{title.lower()}"
        if key not in seen_keys:
            seen_keys.add(key)
            entries.append(
                ChangelogEntry(
                    title=title,
                    date=date_val,
                    version=version,
                    summary=_truncate_summary(" ".join(summary_parts)),
                    url=link_url,
                )
            )
        if len(entries) >= max_entries:
            break

    return entries


def parse_changelog_content(
    content: str,
    *,
    base_url: str = "",
    content_type: str = "",
    max_entries: int = 10,
) -> list[ChangelogEntry]:
    """Parse changelog/release entries from HTML, RSS, or Atom XML deterministically."""
    if not content or not content.strip():
        return []

    head = content.lstrip()[:200].lower()
    is_xml = (
        "xml" in content_type.lower()
        or "rss" in content_type.lower()
        or "atom" in content_type.lower()
        or head.startswith(("<?xml", "<rss", "<feed"))
    )
    if is_xml:
        feed_entries = _parse_feed_xml(content, base_url=base_url, max_entries=max_entries)
        if feed_entries:
            return feed_entries

    soup = make_soup(content)
    return _parse_semantic_blocks(soup, base_url=base_url, max_entries=max_entries)
