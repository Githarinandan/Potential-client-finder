"""Safe public-page fetching: SSRF protection, robots.txt, timeouts, size limits, text extraction."""
import ipaddress, re, socket, logging
from datetime import datetime, timezone
from urllib.parse import urlparse, urljoin
from urllib.robotparser import RobotFileParser
import httpx
from bs4 import BeautifulSoup
from app.config import settings

log = logging.getLogger("leadscout.website")
USER_AGENT = "LeadScoutAI/1.0 (+research tool; respects robots.txt)"
MAX_REDIRECTS = 4
MAX_TEXT_CHARS = 14000


class UnsafeURL(ValueError):
    pass


class FetchError(RuntimeError):
    pass


def validate_public_url(url: str) -> str:
    """Raise UnsafeURL unless the URL is http(s) and every resolved IP is globally routable."""
    p = urlparse(url.strip())
    if p.scheme not in ("http", "https") or not p.hostname:
        raise UnsafeURL("Only http(s) URLs are allowed.")
    if p.username or p.password:
        raise UnsafeURL("Credentials in URLs are not allowed.")
    if p.port not in (None, 80, 443):
        raise UnsafeURL("Non-standard ports are blocked.")
    host = p.hostname
    try:
        infos = socket.getaddrinfo(host, p.port or (443 if p.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise UnsafeURL(f"Cannot resolve host: {host}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise UnsafeURL("Destination resolves to a private or reserved address.")
    return url


def _get(url: str, accept="text/html,application/xhtml+xml,text/plain") -> tuple[int, str, str]:
    """GET with manual, re-validated redirects and a hard response-size cap. Returns (status, final_url, text)."""
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        validate_public_url(current)
        try:
            with httpx.stream("GET", current, headers={"User-Agent": USER_AGENT, "Accept": accept},
                              timeout=settings.http_timeout, follow_redirects=False) as r:
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                    current = urljoin(current, r.headers["location"]); continue
                ctype = r.headers.get("content-type", "")
                if r.status_code == 200 and not any(t in ctype for t in ("html", "text/plain", "xml")):
                    raise FetchError(f"Unsupported content type: {ctype[:40]}")
                buf, size = [], 0
                for chunk in r.iter_bytes():
                    size += len(chunk)
                    if size > settings.max_page_bytes: break
                    buf.append(chunk)
                return r.status_code, current, b"".join(buf).decode(r.encoding or "utf-8", errors="replace")
        except httpx.HTTPError as exc:
            raise FetchError(f"Request failed: {type(exc).__name__}") from exc
    raise FetchError("Too many redirects.")


_robots_cache: dict[str, RobotFileParser | None] = {}


def allowed_by_robots(url: str) -> bool:
    p = urlparse(url)
    origin = f"{p.scheme}://{p.netloc}"
    if origin not in _robots_cache:
        rp = RobotFileParser()
        try:
            status, _, text = _get(origin + "/robots.txt", accept="text/plain")
            if status in (401, 403): rp = None  # treated as "disallow all"
            elif status == 200: rp.parse(text.splitlines())
            else: rp.parse([])
        except (FetchError, UnsafeURL):
            rp.parse([])
        _robots_cache[origin] = rp
    rp = _robots_cache[origin]
    return False if rp is None else rp.can_fetch(USER_AGENT, url)


PHONE_RE = re.compile(r"(?:\+?\d[\d\s().-]{7,}\d)")
CAPTCHA_HINTS = ("captcha", "are you a robot", "access denied", "enable javascript and cookies")


def _text_from_html(html: str) -> tuple[str, str, list[str], list[tuple[str, str]]]:
    soup = BeautifulSoup(html, "html.parser")
    title = (soup.title.string or "").strip() if soup.title else ""
    tels = [a["href"].replace("tel:", "").strip() for a in soup.find_all("a", href=True) if a["href"].startswith("tel:")]
    links = [(a.get_text(" ", strip=True)[:60], a["href"]) for a in soup.find_all("a", href=True)]
    for t in soup(["script", "style", "noscript", "svg", "iframe", "form"]): t.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
    return title, text, tels, links


def visit_business_website(url: str) -> dict:
    """Fetch a public page (+ its same-site contact page) and return untrusted text for extraction."""
    if not allowed_by_robots(url):
        raise FetchError("Blocked by robots.txt; skipped.")
    status, final_url, html = _get(url)
    if status != 200:
        raise FetchError(f"HTTP {status}")
    title, text, tels, links = _text_from_html(html)
    if any(h in text.lower()[:600] for h in CAPTCHA_HINTS) and len(text) < 800:
        raise FetchError("Page shows an access challenge; skipped (no bypass attempted).")
    host = urlparse(final_url).netloc
    contact_links = []
    for label, href in links:
        full = urljoin(final_url, href)
        if urlparse(full).netloc == host and re.search(r"contact|about|reach", f"{label} {href}", re.I) and full not in contact_links:
            contact_links.append(full)
    pages = [final_url]
    for cl in contact_links[:1]:
        try:
            if cl != final_url and allowed_by_robots(cl):
                s2, f2, h2 = _get(cl)
                if s2 == 200:
                    _, t2, tel2, _ = _text_from_html(h2)
                    text += " [CONTACT PAGE] " + t2; tels += tel2; pages.append(f2)
        except (FetchError, UnsafeURL):
            pass
    return {"url": url, "final_url": final_url, "pages": pages, "title": title, "text": text[:MAX_TEXT_CHARS],
            "tel_links": list(dict.fromkeys(tels))[:5], "contact_links": contact_links[:3],
            "phone_candidates": list(dict.fromkeys(m.group(0).strip() for m in PHONE_RE.finditer(text)))[:8],
            "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
