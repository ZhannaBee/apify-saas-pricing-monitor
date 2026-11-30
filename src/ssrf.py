"""SSRF protection utilities for validating outbound HTTP targets and redirects."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from urllib.parse import urlparse

_ALLOWED_SCHEMES = {"http", "https"}
_CGNAT_NETWORK = ipaddress.ip_network("100.64.0.0/10")
_BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata.goog",
    "metadata",
    "instance-data",
}
_BLOCKED_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".home.arpa",
    ".lan",
)

ResolverFunc = Callable[[str, int], Awaitable[list[str]]]


class SSRFError(ValueError):
    """Raised when a URL fails SSRF validation."""


def is_ip_blocked(raw_ip: str) -> bool:
    """Return True if the IP address is private, loopback, link-local, reserved, or CGNAT."""
    try:
        ip = ipaddress.ip_address(raw_ip)
    except ValueError:
        return True

    # Unwrap IPv4-mapped IPv6 addresses (e.g. ::ffff:127.0.0.1 or ::ffff:169.254.169.254)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped

    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return True

    if isinstance(ip, ipaddress.IPv4Address) and ip in _CGNAT_NETWORK:
        return True

    return False


async def default_dns_resolver(hostname: str, port: int) -> list[str]:
    """Resolve hostname to unique IP strings using a non-blocking thread pool."""
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr:
            ip_str = str(sockaddr[0])
            if ip_str not in ips:
                ips.append(ip_str)
    return ips


def validate_url_syntax(url: str) -> tuple[str, int]:
    """Validate URL scheme, credentials, port, and hostname syntax. Returns (hostname, port)."""
    parsed = urlparse(url.strip())
    scheme = (parsed.scheme or "").lower()
    if scheme not in _ALLOWED_SCHEMES:
        raise SSRFError(f"Blocked URL scheme '{scheme or '<empty>'}': only http/https allowed.")

    if parsed.username or parsed.password:
        raise SSRFError("Blocked URL containing embedded credentials.")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise SSRFError("Blocked URL with missing hostname.")

    if hostname in _BLOCKED_HOSTNAMES or any(hostname.endswith(sfx) for sfx in _BLOCKED_SUFFIXES):
        raise SSRFError(f"Blocked internal or reserved hostname: '{hostname}'.")

    try:
        port = parsed.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise SSRFError(f"Invalid port in URL '{url}'.") from exc

    if port < 1 or port > 65535:
        raise SSRFError(f"Invalid port {port} in URL '{url}'.")

    # Direct IP literal check before DNS lookup
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        if is_ip_blocked(hostname):
            raise SSRFError(f"Blocked non-public IP literal: '{hostname}'.")

    return hostname, port


async def validate_url_ssrf(
    url: str,
    resolver: ResolverFunc = default_dns_resolver,
) -> list[str]:
    """Perform full SSRF validation including DNS resolution of every target IP."""
    hostname, port = validate_url_syntax(url)

    # If hostname is already a public IP literal, no DNS lookup needed
    try:
        ipaddress.ip_address(hostname)
        return [hostname]
    except ValueError:
        pass

    try:
        resolved_ips = await resolver(hostname, port)
    except socket.gaierror as exc:
        raise SSRFError(f"DNS resolution failed for '{hostname}': {exc}") from exc
    except OSError as exc:
        raise SSRFError(f"DNS lookup error for '{hostname}': {exc}") from exc

    if not resolved_ips:
        raise SSRFError(f"DNS returned no addresses for '{hostname}'.")

    for ip_str in resolved_ips:
        if is_ip_blocked(ip_str):
            raise SSRFError(
                f"Blocked SSRF target '{hostname}' resolving to non-public IP '{ip_str}'."
            )

    return resolved_ips
