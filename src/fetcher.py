"""Pure HTTP async fetcher with SSRF-safe redirects and SaaS endpoint discovery."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from src.models import TargetSpec
from src.ssrf import ResolverFunc, SSRFError, default_dns_resolver, validate_url_ssrf

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (compatible; ApifySaaSMonitor/1.0; +https://apify.com) "
    "AppleWebKit/537.36 (KHTML, like Gecko)"
)
MAX_REDIRECTS = 5
MAX_RESPONSE_BYTES = 4 * 1024 * 1024  # 4 MB safety cap per HTML/XML page

PRICING_CANDIDATE_PATHS = (
    "/pricing",
    "/plans",
    "/pricing/",
)
CHANGELOG_CANDIDATE_PATHS = (
    "/changelog",
    "/releases",
    "/whats-new",
    "/updates",
    "/changelog/rss.xml",
    "/changelog.xml",
)


def make_soup(markup: str, *, is_xml: bool = False) -> BeautifulSoup:
    """Create a BeautifulSoup document, using lxml if available with stdlib fallback."""
    if is_xml:
        for parser in ("lxml-xml", "xml", "html.parser"):
            try:
                return BeautifulSoup(markup, parser)
            except Exception:
                continue
        return BeautifulSoup(markup, "html.parser")

    for parser in ("lxml", "html.parser"):
        try:
            return BeautifulSoup(markup, parser)
        except Exception:
            continue
    return BeautifulSoup(markup, "html.parser")


@dataclass(slots=True)
class FetchResult:
    """Result of a single safe HTTP GET request."""

    url: str
    final_url: str
    status_code: int
    content_type: str
    text: str


class FetchError(RuntimeError):
    """Raised on network, timeout, HTTP, or payload-size failures."""


class SafeHttpFetcher:
    """HTTP-only async fetcher that enforces SSRF rules on initial URLs and every redirect."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
        resolver: ResolverFunc = default_dns_resolver,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.resolver = resolver
        self._external_client = client
        self._client: httpx.AsyncClient | None = client

    async def __aenter__(self) -> SafeHttpFetcher:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout_seconds),
                follow_redirects=False,
                headers={
                    "User-Agent": DEFAULT_USER_AGENT,
                    "Accept": (
                        "text/html,application/xhtml+xml,application/xml;q=0.9,"
                        "application/rss+xml;q=0.9,*/*;q=0.8"
                    ),
                    "Accept-Language": "en-US,en;q=0.9",
                },
            )
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._client is not None and self._external_client is None:
            await self._client.aclose()
            self._client = None

    async def fetch(self, url: str) -> FetchResult:
        """Fetch a single URL safely with SSRF checks on every hop and retry on transient errors."""
        if self._client is None:
            raise RuntimeError("SafeHttpFetcher must be used as an async context manager.")

        current_url = url.strip()
        last_exc: Exception | None = None

        for attempt in range(self.max_retries + 1):
            hop_url = current_url
            try:
                for _hop in range(MAX_REDIRECTS + 1):
                    await validate_url_ssrf(hop_url, resolver=self.resolver)
                    response = await self._client.get(hop_url, follow_redirects=False)

                    if response.is_redirect and "location" in response.headers:
                        next_url = urljoin(hop_url, response.headers["location"])
                        hop_url = next_url
                        continue

                    if response.status_code in (429, 502, 503, 504) and attempt < self.max_retries:
                        await asyncio.sleep(0.4 * (attempt + 1))
                        break

                    content = response.content
                    if len(content) > MAX_RESPONSE_BYTES:
                        content = content[:MAX_RESPONSE_BYTES]
                        text = content.decode(response.encoding or "utf-8", errors="replace")
                    else:
                        text = response.text

                    return FetchResult(
                        url=current_url,
                        final_url=str(response.url),
                        status_code=response.status_code,
                        content_type=response.headers.get("content-type", ""),
                        text=text,
                    )
                else:
                    raise FetchError(f"Too many redirects (> {MAX_REDIRECTS}) for {current_url}")

            except SSRFError:
                raise
            except httpx.TimeoutException as exc:
                last_exc = FetchError(f"Timeout after {self.timeout_seconds}s fetching {hop_url}")
                if attempt < self.max_retries:
                    await asyncio.sleep(0.3 * (attempt + 1))
                    continue
                raise last_exc from exc
            except httpx.HTTPError as exc:
                last_exc = FetchError(f"HTTP error fetching {hop_url}: {exc}")
                if attempt < self.max_retries:
                    await asyncio.sleep(0.3 * (attempt + 1))
                    continue
                raise last_exc from exc

        raise last_exc or FetchError(f"Failed to fetch {current_url}")


def normalize_targets(raw_targets: list[str | dict]) -> list[TargetSpec]:
    """Group user-supplied domains and explicit pricing/changelog URLs by canonical domain."""
    grouped: dict[str, TargetSpec] = {}

    for item in raw_targets:
        raw = item.get("url", "") if isinstance(item, dict) else str(item)
        raw = raw.strip()
        if not raw:
            continue

        if "://" not in raw:
            candidate_url = f"https://{raw}"
        else:
            candidate_url = raw

        parsed = urlparse(candidate_url)
        scheme = (parsed.scheme or "").lower()
        if scheme not in ("http", "https"):
            # Preserve invalid scheme so SSRF validator explicitly rejects it downstream
            domain_key = raw
            grouped[domain_key] = TargetSpec(
                domain=domain_key,
                base_url=raw,
                explicit_pricing_url=raw,
            )
            continue

        host = (parsed.hostname or "").lower()
        if not host:
            continue
        canonical_domain = host[4:] if host.startswith("www.") else host
        netloc = parsed.netloc
        base_url = f"{scheme}://{netloc}"

        spec = grouped.get(canonical_domain)
        if spec is None:
            spec = TargetSpec(domain=canonical_domain, base_url=base_url)
            grouped[canonical_domain] = spec

        path = (parsed.path or "").lower().rstrip("/")
        if path:
            if any(tok in path for tok in ("pricing", "plan", "billing")):
                spec.explicit_pricing_url = candidate_url
            elif any(tok in path for tok in ("changelog", "release", "whats-new", "updates", "rss", "feed")):
                spec.explicit_changelog_url = candidate_url
            else:
                # Non-root generic path: treat as explicit pricing if none set yet, keep base_url
                spec.base_url = base_url

    return list(grouped.values())


def discover_links_from_html(html: str, base_url: str) -> tuple[str | None, str | None]:
    """Scan homepage navigation/footer links for pricing and changelog URLs."""
    soup = make_soup(html)
    pricing_link: str | None = None
    changelog_link: str | None = None
    base_host = (urlparse(base_url).hostname or "").lower().lstrip("www.")

    for a_tag in soup.find_all("a", href=True):
        href = str(a_tag["href"]).strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        full_url = urljoin(base_url, href)
        parsed = urlparse(full_url)
        link_host = (parsed.hostname or "").lower().lstrip("www.")
        # Keep links on same domain or subdomain (e.g. changelog.company.com)
        if not (link_host == base_host or link_host.endswith(f".{base_host}")):
            continue

        path_lower = (parsed.path or "").lower()
        text_lower = a_tag.get_text(" ", strip=True).lower()

        if pricing_link is None and (
            path_lower.rstrip("/").endswith(("/pricing", "/plans"))
            or text_lower in ("pricing", "plans", "plans & pricing")
        ):
            pricing_link = full_url

        if changelog_link is None and (
            any(
                path_lower.rstrip("/").endswith(p)
                for p in ("/changelog", "/releases", "/whats-new", "/updates")
            )
            or link_host.startswith(("changelog.", "releases."))
            or text_lower in ("changelog", "releases", "release notes", "what's new")
        ):
            changelog_link = full_url

        if pricing_link and changelog_link:
            break

    return pricing_link, changelog_link


async def discover_and_fetch_page(
    fetcher: SafeHttpFetcher,
    *,
    base_url: str,
    explicit_url: str | None,
    candidate_paths: tuple[str, ...],
    discovered_hint_url: str | None = None,
) -> FetchResult | None:
    """Try explicit URL first, then homepage-discovered link, then well-known paths."""
    urls_to_try: list[str] = []
    if explicit_url:
        urls_to_try.append(explicit_url)
    else:
        if discovered_hint_url:
            urls_to_try.append(discovered_hint_url)
        for path in candidate_paths:
            candidate = urljoin(base_url.rstrip("/") + "/", path.lstrip("/"))
            if candidate not in urls_to_try:
                urls_to_try.append(candidate)

    last_ssrf: SSRFError | None = None
    last_fetch_err: FetchError | None = None

    for candidate in urls_to_try:
        try:
            res = await fetcher.fetch(candidate)
        except SSRFError as exc:
            last_ssrf = exc
            if explicit_url:
                raise
            continue
        except FetchError as exc:
            last_fetch_err = exc
            if explicit_url:
                raise
            continue

        if 200 <= res.status_code < 300 and res.text.strip():
            # Guard against soft-404 pages
            if _looks_like_soft_404(res.text):
                continue
            return res

    if last_ssrf is not None:
        raise last_ssrf
    if last_fetch_err is not None and explicit_url:
        raise last_fetch_err
    return None


def _looks_like_soft_404(html: str) -> bool:
    head = html[:4000].lower()
    if "<title" in head:
        start = head.find("<title")
        end = head.find("</title>", start)
        if end != -1:
            title_text = head[start:end]
            if "404" in title_text or "page not found" in title_text or "not found" in title_text:
                return True
    return False
