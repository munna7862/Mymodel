"""Bounded HTTP for live missions. Search configuration is trusted, result URLs are not."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from fnmatch import fnmatchcase
from urllib.parse import unquote

import httpx

from nova.learning.research import publisher
from nova.scraping.crawler import DomainRateLimiter
from nova.scraping.schemas import ScrapedDocument

MAX_BYTES = 512 * 1024
MAX_REDIRECTS = 2
AGENT = "NovaResearch/1.0"


class PageRejected(ValueError):
    """The requested content cannot be used as evidence."""


class LimitedTransport(httpx.AsyncHTTPTransport):
    """Apply the byte cap before HTTPX buffers or decompresses a response."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        request.headers["accept-encoding"] = "identity"
        response = await super().handle_async_request(request)
        try:
            if (response.headers.get("content-encoding", "identity").lower() != "identity"
                    or int(response.headers.get("content-length", "0")) > MAX_BYTES):
                raise PageRejected("Unsupported encoding or response size")
            body = bytearray()
            async for chunk in response.aiter_raw():
                if len(body) + len(chunk) > MAX_BYTES:
                    raise PageRejected("Response size exceeded")
                body.extend(chunk)
            return httpx.Response(response.status_code, headers=response.headers, content=bytes(body))
        finally:
            await response.aclose()


def bounded_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=LimitedTransport(trust_env=False), trust_env=False,
                             timeout=7, follow_redirects=False)


def public_url(raw: str) -> httpx.URL:
    if not publisher(raw) or any(ord(c) < 32 for c in raw):
        raise PageRejected("Invalid page address")
    url = httpx.URL(raw).copy_with(fragment=None)
    if (url.scheme != "https" or url.port is not None or url.userinfo
            or publisher(str(url)) in {"", "mock-knowledge.org"}):
        raise PageRejected("Only public HTTPS pages are allowed")
    return url


async def resolve_public(host: str) -> str:
    records = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    addresses = [ipaddress.ip_address(record[4][0]) for record in records]
    if not addresses or any(not ip.is_global or ip.is_multicast or ip.is_reserved
                            or getattr(ip, "ipv4_mapped", None) for ip in addresses):
        raise PageRejected("Non-public destination")
    return str(next((ip for ip in addresses if ip.version == 4), addresses[0]))


def robots_allowed(text: str, url: httpx.URL) -> bool:
    """Conservatively honor every applicable exclusion, including repeated groups.

    A matching disallow wins over allow, even for a more specific allow exception.
    Only * and a trailing $ are special in robots paths.
    """
    path = unquote(url.raw_path.decode("ascii"))
    agents: set[str] = set()
    directives = False
    for raw in text.lstrip("\ufeff").splitlines():
        key, _, value = raw.partition("#")[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            if directives:
                agents.clear()
                directives = False
            if value:
                agents.add(value.lower())
        elif key in {"allow", "disallow", "crawl-delay", "request-rate"}:
            directives = True
            if key != "disallow" or not value:
                continue
            if not any(a == "*" or AGENT.lower().startswith(a) for a in agents):
                continue
            if len(value) > 2048:
                return False
            pattern = unquote(value.removesuffix("$")).replace("[", "[[]").replace("?", "[?]")
            if not value.endswith("$"):
                pattern += "*"
            if fnmatchcase(path, pattern):
                return False
    return True


async def fetch_public(raw: str, limiter: DomainRateLimiter) -> ScrapedDocument:
    url = public_url(raw)
    for _ in range(MAX_REDIRECTS + 1):
        # Pin the validated address for robots and page requests. Use the original
        # hostname for TLS certificate verification and never reuse a cross-host pool.
        host = url.raw_host.decode("ascii")
        address = await resolve_public(host)
        pinned = url.copy_with(host=address)
        headers = {"Host": host, "User-Agent": AGENT}
        extensions = {"sni_hostname": host}
        async with bounded_client() as client:
            await limiter.acquire(host)
            robots = await client.get(pinned.copy_with(path="/robots.txt", query=None),
                                      headers=headers, extensions=extensions)
            if robots.status_code == 200:
                if not robots_allowed(robots.text, url):
                    raise PageRejected("Robots denied access")
            elif robots.status_code not in {404, 410}:
                raise PageRejected("Robots policy unavailable")
            await limiter.acquire(host)
            response = await client.get(pinned, headers=headers, extensions=extensions)
        if response.has_redirect_location:
            url = public_url(str(url.join(response.headers["location"])))
            continue
        content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
        if response.status_code != 200 or content_type not in {"text/html", "text/plain", "text/markdown"}:
            raise PageRejected("Unsupported response")
        return ScrapedDocument(url=str(url), status_code=200, raw_content=response.text,
                               content_type="text/markdown" if content_type == "text/plain" else content_type)
    raise PageRejected("Redirect limit exceeded")
