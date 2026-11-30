"""Unit tests for deterministic changelog & release notes parser."""

from src.changelog_parser import (
    discover_feed_url,
    extract_version,
    normalize_date,
    parse_changelog_content,
)

SAMPLE_ARTICLE_CHANGELOG_HTML = """
<html><body>
  <main>
    <h1>Changelog</h1>
    <article>
      <time datetime="2026-11-20T12:00:00Z">Nov 20, 2026</time>
      <h2><a href="/changelog/v2-5-0">v2.5.0 - Real-time Usage Webhooks</a></h2>
      <p>Stream metered billing events to your warehouse with sub-second delivery guarantees.</p>
      <p>Includes HMAC signature verification and automatic retries.</p>
    </article>
    <article>
      <time datetime="2026-11-05">November 5, 2026</time>
      <h2><a href="/changelog/v2-4-1">v2.4.1 - Improved SAML Group Sync</a></h2>
      <p>Added Okta and Entra ID SCIM group mapping for workspace roles.</p>
    </article>
  </main>
</body></html>
"""

SAMPLE_RSS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Linear Changelog</title>
    <item>
      <title>Release 3.2.0: Custom Views API</title>
      <link>https://example.com/changelog/custom-views</link>
      <pubDate>Tue, 18 Nov 2026 10:00:00 GMT</pubDate>
      <description><![CDATA[<p>Programmatically create and filter custom views via GraphQL.</p>]]></description>
    </item>
    <item>
      <title>Faster Search Indexing</title>
      <link>https://example.com/changelog/search</link>
      <pubDate>Fri, 06 Nov 2026 09:00:00 GMT</pubDate>
      <description>Full-text search now completes in under 50ms for large workspaces.</description>
    </item>
  </channel>
</rss>
"""

SAMPLE_HEADING_CHANGELOG_HTML = """
<html><body>
  <main>
    <h1>Release Notes</h1>
    <h2>v1.9.0 - 2026-10-15</h2>
    <p>Added PostgreSQL 17 support and zero-downtime read replicas.</p>
    <h2>v1.8.0 - 2026-09-28</h2>
    <ul>
      <li>New CLI command for schema diffs</li>
      <li>Reduced cold-start latency by 40%</li>
    </ul>
  </main>
</body></html>
"""


def test_parse_article_changelog() -> None:
    entries = parse_changelog_content(
        SAMPLE_ARTICLE_CHANGELOG_HTML,
        base_url="https://acme.io/changelog",
        max_entries=5,
    )
    assert len(entries) == 2
    first = entries[0]
    assert first.date == "2026-11-20"
    assert first.version == "v2.5.0"
    assert "Real-time Usage Webhooks" in first.title
    assert first.url == "https://acme.io/changelog/v2-5-0"
    assert "metered billing events" in first.summary

    second = entries[1]
    assert second.date == "2026-11-05"
    assert second.version == "v2.4.1"


def test_parse_rss_feed_changelog() -> None:
    entries = parse_changelog_content(
        SAMPLE_RSS_XML,
        base_url="https://example.com/changelog/rss.xml",
        content_type="application/rss+xml",
        max_entries=10,
    )
    assert len(entries) == 2
    assert entries[0].date == "2026-11-18"
    assert entries[0].version == "v3.2.0"
    assert "GraphQL" in entries[0].summary
    assert entries[0].url == "https://example.com/changelog/custom-views"
    assert entries[1].date == "2026-11-06"
    assert entries[1].version is None


def test_parse_heading_based_changelog_and_max_entries() -> None:
    entries = parse_changelog_content(
        SAMPLE_HEADING_CHANGELOG_HTML,
        base_url="https://dbcloud.dev/releases",
        max_entries=1,
    )
    assert len(entries) == 1
    assert entries[0].version == "v1.9.0"
    assert entries[0].date == "2026-10-15"
    assert "PostgreSQL 17" in entries[0].summary


def test_date_and_version_helpers() -> None:
    assert normalize_date("Nov 18, 2026") == "2026-11-18"
    assert normalize_date("18 Nov 2026") == "2026-11-18"
    assert normalize_date("2026/03/07") == "2026-03-07"
    assert normalize_date("November 2026") == "2026-11"
    assert extract_version("Shipped v4.12.3 today") == "v4.12.3"
    assert extract_version("Version 2.1 improvements") == "v2.1"


def test_discover_rss_alternate_feed_url() -> None:
    html = """
    <html><head>
      <link rel="alternate" type="application/rss+xml" href="/rss/changelog.xml" />
    </head><body></body></html>
    """
    assert discover_feed_url(html, "https://linear.app/changelog") == "https://linear.app/rss/changelog.xml"

