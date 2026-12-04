"""Zero-cost ($0) SSRF-safe web_fetch and web_search tools for NativeCodingAgent."""

import html
import ipaddress
import re
import socket
from urllib.parse import quote_plus, urlparse

import httpx

from aria.domain.agent_tools import ToolSpec

WEB_TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="web_fetch",
        description="Fetch readable text from a public HTTP/HTTPS URL ($0, SSRF-guarded).",
        parameters={
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "max_chars": {"type": "integer", "default": 6000},
            },
            "required": ["url"],
        },
        read_only=True,
    ),
    ToolSpec(
        name="web_search",
        description="Search public web documentation via DuckDuckGo HTML ($0, no API key).",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "max_results": {"type": "integer", "default": 5},
            },
            "required": ["query"],
        },
        read_only=True,
    ),
)

_TAG_RE = re.compile(r"<(script|style)[^>]*>.*?</\1>|<[^>]+>", re.DOTALL | re.IGNORECASE)
_SPACE_RE = re.compile(r"\s+")
_DDG_LINK_RE = re.compile(
    r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
    re.DOTALL | re.IGNORECASE,
)


def assert_public_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only public http:// or https:// URLs are permitted.")
    host = parsed.hostname
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        raise PermissionError(f"Blocked loopback/local host: {host}")
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError as exc:
        raise ValueError(f"DNS resolution failed for {host}: {exc}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise PermissionError(f"Blocked non-public IP {ip} for host {host}")
    return url.strip()


def _strip_html(raw: str) -> str:
    cleaned = _TAG_RE.sub(" ", raw)
    return _SPACE_RE.sub(" ", html.unescape(cleaned)).strip()


async def execute_web_tool(name: str, args: dict[str, object]) -> str:
    """Execute read-only $0 web_fetch or web_search."""
    headers = {"User-Agent": "ARIA-ControlPlane/2.0 (+https://aria.dirzaaulia.com)"}
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, headers=headers) as client:
        if name == "web_fetch":
            url = assert_public_url(str(args["url"]))
            limit = min(max(int(str(args.get("max_chars", 6000))), 500), 12000)
            resp = await client.get(url)
            resp.raise_for_status()
            ctype = resp.headers.get("content-type", "")
            text = _strip_html(resp.text) if "html" in ctype.lower() else resp.text.strip()
            return text[:limit]
        if name == "web_search":
            query = str(args["query"]).strip()
            if not query:
                raise ValueError("query is required")
            max_res = min(max(int(str(args.get("max_results", 5))), 1), 8)
            resp = await client.get(f"https://html.duckduckgo.com/html/?q={quote_plus(query)}")
            resp.raise_for_status()
            matches = _DDG_LINK_RE.findall(resp.text)[:max_res]
            if not matches:
                return "No public search results found."
            return "\n".join(f"- {_strip_html(title)} :: {href}" for href, title in matches)
    raise ValueError(f"Unknown web tool: {name}")
