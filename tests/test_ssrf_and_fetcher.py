"""Unit tests for SSRF defenses, timeout handling, and HTTP discovery."""

import httpx
import pytest

from src.fetcher import FetchError, SafeHttpFetcher, discover_links_from_html, normalize_targets
from src.ssrf import SSRFError, validate_url_ssrf


async def _public_resolver(host: str, port: int) -> list[str]:
    return ["93.184.216.34"]


async def _private_resolver(host: str, port: int) -> list[str]:
    return ["10.0.0.42"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_url",
    [
        "http://127.0.0.1/pricing",
        "http://localhost:8000/pricing",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/admin",
        "http://192.168.1.10/pricing",
        "http://172.16.5.4/pricing",
        "http://100.64.0.10/pricing",
        "http://[::1]/pricing",
        "http://[::ffff:127.0.0.1]/pricing",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://service.internal/pricing",
        "file:///etc/passwd",
        "ftp://example.com/pricing",
        "http://user:pass@example.com/pricing",
    ],
)
async def test_ssrf_blocks_dangerous_urls(bad_url: str) -> None:
    with pytest.raises(SSRFError):
        await validate_url_ssrf(bad_url, resolver=_public_resolver)


@pytest.mark.asyncio
async def test_ssrf_blocks_dns_resolving_to_private_ip() -> None:
    with pytest.raises(SSRFError, match="non-public IP"):
        await validate_url_ssrf("https://rebind.evil.com/pricing", resolver=_private_resolver)


@pytest.mark.asyncio
async def test_fetcher_blocks_redirect_to_cloud_metadata() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://public-saas.example/pricing":
            return httpx.Response(
                302,
                headers={"Location": "http://169.254.169.254/latest/meta-data/iam/"},
            )
        return httpx.Response(200, text="should never be reached")

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        async with SafeHttpFetcher(resolver=_public_resolver, client=client) as fetcher:
            with pytest.raises(SSRFError):
                await fetcher.fetch("https://public-saas.example/pricing")


@pytest.mark.asyncio
async def test_fetcher_handles_timeout_gracefully() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out reading response")

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        async with SafeHttpFetcher(
            timeout_seconds=3.0, max_retries=1, resolver=_public_resolver, client=client
        ) as fetcher:
            with pytest.raises(FetchError, match="Timeout"):
                await fetcher.fetch("https://slow-saas.example/pricing")


def test_normalize_targets_and_homepage_link_discovery() -> None:
    specs = normalize_targets(
        [
            "linear.app",
            "https://www.linear.app/pricing",
            "https://linear.app/changelog",
            "stripe.com",
        ]
    )
    assert len(specs) == 2
    by_dom = {s.domain: s for s in specs}
    assert by_dom["linear.app"].explicit_pricing_url == "https://www.linear.app/pricing"
    assert by_dom["linear.app"].explicit_changelog_url == "https://linear.app/changelog"
    assert by_dom["stripe.com"].explicit_pricing_url is None

    home_html = """
    <html><body>
      <header>
        <a href="/plans">Pricing</a>
        <a href="https://changelog.acme.io/">Changelog</a>
      </header>
    </body></html>
    """
    p_link, c_link = discover_links_from_html(home_html, "https://acme.io")
    assert p_link == "https://acme.io/plans"
    assert c_link == "https://changelog.acme.io/"
