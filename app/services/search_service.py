"""Modular search layer. Tavily is the primary provider; add others by subclassing SearchProvider."""
import logging, time
import httpx
from urllib.parse import urlparse
from app.config import settings

log = logging.getLogger("leadscout.search")

# Sites that require login, forbid collection, or are not business-owned pages.
BLOCKED_DOMAINS = ("google.com", "goo.gl", "facebook.com", "instagram.com", "twitter.com", "x.com", "linkedin.com",
                   "youtube.com", "wikipedia.org", "tripadvisor.", "pinterest.", "reddit.com", "quora.com", "yelp.com")


class SearchError(RuntimeError):
    pass


class SearchProvider:
    name = "base"
    def search(self, query: str, max_results: int) -> list[dict]:
        raise NotImplementedError


class TavilyProvider(SearchProvider):
    name = "tavily"
    URL = "https://api.tavily.com/search"

    def search(self, query: str, max_results: int) -> list[dict]:
        if not settings.tavily_api_key:
            raise SearchError("Missing configuration: TAVILY_API_KEY. Set it in your .env file.")
        body = {"query": query, "max_results": min(max(max_results, 1), 20), "search_depth": "basic"}
        headers = {"Authorization": f"Bearer {settings.tavily_api_key}", "Content-Type": "application/json"}
        for attempt in range(4):
            try:
                r = httpx.post(self.URL, json=body, headers=headers, timeout=settings.http_timeout + 10)
            except httpx.HTTPError as exc:
                if attempt == 3: raise SearchError(f"Search request failed: {type(exc).__name__}") from exc
                time.sleep(1.5 * 2 ** attempt); continue
            if r.status_code == 429 or r.status_code >= 500:
                if attempt == 3: raise SearchError(f"Search provider unavailable or rate-limited (HTTP {r.status_code}).")
                time.sleep(1.5 * 2 ** attempt); continue
            if r.status_code in (401, 403): raise SearchError("Tavily rejected the API key (HTTP %d)." % r.status_code)
            if r.status_code != 200: raise SearchError(f"Search failed with HTTP {r.status_code}.")
            return r.json().get("results", [])
        return []


_provider: SearchProvider = TavilyProvider()


def set_provider(p: SearchProvider):
    global _provider
    _provider = p


def blocked(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(b in host for b in BLOCKED_DOMAINS)


def search_businesses(business_category: str, location: str, max_results: int = 10, additional_keywords: str = "") -> list[dict]:
    query = f"{business_category} in {location} {additional_keywords}".strip()
    raw = _provider.search(query, max_results * 2)
    out, seen = [], set()
    for r in raw:
        url = r.get("url", "")
        host = (urlparse(url).hostname or "").lower().removeprefix("www.")
        if not url or blocked(url) or host in seen: continue
        seen.add(host)
        out.append({"title": r.get("title", ""), "url": url, "snippet": (r.get("content") or "")[:400],
                    "source": self_name()})
        if len(out) >= max_results: break
    return out


def self_name() -> str:
    return _provider.name
