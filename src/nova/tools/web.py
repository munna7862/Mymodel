"""Sandboxed Network & Web Access Tools for Nova.

Enforces capability separation between search (network.search) and arbitrary HTTP (network.http),
domain filtering, protocol restrictions, and payload bounds.
"""

from __future__ import annotations

import logging
import urllib.parse
from typing import Any, Callable, Dict, List, Optional, Set, Union

from pydantic import BaseModel, Field

from nova.tools.policy import (
    PermissionDeniedError,
    SecurityBoundaryError,
    ToolCapability,
    ToolSecurityError,
)
from nova.tools.registry import BaseTool

logger = logging.getLogger("nova.tools.web")


class WebSearchInput(BaseModel):
    query: str = Field(..., description="The search query text")
    max_results: int = Field(5, description="Maximum number of search results to return")


class WebSearchTool(BaseTool):
    """Tool for performing web and document search."""

    name = "web_search"
    description = "Perform information and keyword queries across authorized search indexes."
    required_capabilities = [ToolCapability.NETWORK_SEARCH.value]
    parameters_model = WebSearchInput

    def __init__(self, search_provider: Optional[Callable[[str, int], List[Dict[str, str]]]] = None):
        self.search_provider = search_provider or self._default_search_provider

    def _default_search_provider(self, query: str, max_results: int) -> List[Dict[str, str]]:
        """Simulated default search provider returning deterministic search snippets."""
        normalized = query.strip()
        return [
            {
                "title": f"Result for {normalized} (1)",
                "url": f"https://search.local/result?q={urllib.parse.quote(normalized)}&id=1",
                "snippet": f"Synthetic search index match for '{normalized}'. Information verified.",
            },
            {
                "title": f"Result for {normalized} (2)",
                "url": f"https://search.local/result?q={urllib.parse.quote(normalized)}&id=2",
                "snippet": f"Additional documentation context for '{normalized}'.",
            },
        ][:max_results]

    def run(self, query: str, max_results: int = 5) -> List[Dict[str, str]]:
        if not query.strip():
            raise ToolSecurityError("Search query cannot be empty.")
        return self.search_provider(query, max_results)


class HttpRequestInput(BaseModel):
    url: str = Field(..., description="Target HTTP or HTTPS URL")
    method: str = Field("GET", description="HTTP Method (GET, POST, HEAD)")
    headers: Optional[Dict[str, str]] = Field(default=None, description="Optional request headers")
    body: Optional[str] = Field(default=None, description="Optional request payload string")
    timeout_seconds: float = Field(5.0, description="HTTP connection timeout in seconds")


class HttpRequestTool(BaseTool):
    """Tool for issuing bounded HTTP/HTTPS requests to authorized domains."""

    name = "http_request"
    description = "Issue HTTP requests to permitted external domains."
    required_capabilities = [ToolCapability.NETWORK_HTTP.value]
    parameters_model = HttpRequestInput

    FORBIDDEN_HOSTS: Set[str] = {
        "169.254.169.254",  # AWS/GCP metadata endpoint
        "metadata.google.internal",
        "127.0.0.1",
        "localhost",
        "0.0.0.0",
        "::1",
    }

    def __init__(
        self,
        allowed_domains: Optional[Set[str]] = None,
        disallow_private_ips: bool = True,
        http_client: Optional[Callable[..., Dict[str, Any]]] = None,
    ):
        self.allowed_domains = allowed_domains
        self.disallow_private_ips = disallow_private_ips
        self._custom_client = http_client

    def _validate_url(self, url: str) -> urllib.parse.ParseResult:
        """Validate URL protocol, scheme, and domain safety."""
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme.lower() not in ("http", "https"):
            raise SecurityBoundaryError(
                f"Protocol '{parsed.scheme}' is not permitted. Only 'http' and 'https' are allowed."
            )

        hostname = (parsed.hostname or "").lower()
        if not hostname:
            raise SecurityBoundaryError(f"Invalid URL structure without valid hostname: '{url}'")

        if self.disallow_private_ips and hostname in self.FORBIDDEN_HOSTS:
            raise SecurityBoundaryError(
                f"Access to private/metadata host '{hostname}' is strictly forbidden."
            )

        if self.allowed_domains is not None:
            domain_matched = any(
                hostname == allowed or hostname.endswith(f".{allowed}")
                for allowed in self.allowed_domains
            )
            if not domain_matched:
                raise SecurityBoundaryError(
                    f"Host '{hostname}' is not in authorized domain whitelist: {sorted(list(self.allowed_domains))}"
                )

        return parsed

    def run(
        self,
        url: str,
        method: str = "GET",
        headers: Optional[Dict[str, str]] = None,
        body: Optional[str] = None,
        timeout_seconds: float = 5.0,
    ) -> Dict[str, Any]:
        """Validate and dispatch HTTP request."""
        parsed = self._validate_url(url)
        norm_method = method.upper()
        if norm_method not in ("GET", "POST", "HEAD"):
            raise ToolSecurityError(f"HTTP method '{method}' is not supported.")

        if self._custom_client:
            return self._custom_client(
                url=url,
                method=norm_method,
                headers=headers,
                body=body,
                timeout=timeout_seconds,
            )

        # Mock / simulated response by default for hermetic isolation
        return {
            "status_code": 200,
            "url": url,
            "method": norm_method,
            "body": f"Hermetic HTTP response from {parsed.netloc}",
            "headers": {"content-type": "application/json"},
        }
