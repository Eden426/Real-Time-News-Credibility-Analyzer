from __future__ import annotations

import ipaddress
import json
import logging
import re
import socket
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

LOGGER = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36 SignalCheck/2.0"
)
MAX_RESPONSE_BYTES = 2_500_000
MAX_REDIRECTS = 5
FETCH_TIMEOUT_SECONDS = 12.0
FEED_CACHE_TTL_SECONDS = 300.0

RSS_FEEDS: dict[str, list[tuple[str, str]]] = {
    "top": [
        ("BBC News", "https://feeds.bbci.co.uk/news/rss.xml"),
        ("NPR News", "https://feeds.npr.org/1001/rss.xml"),
        ("The Guardian", "https://www.theguardian.com/world/rss"),
        ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
    ],
    "world": [
        ("BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml"),
        ("NPR World", "https://feeds.npr.org/1004/rss.xml"),
        ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
    ],
    "tech": [
        ("BBC Tech", "https://feeds.bbci.co.uk/news/technology/rss.xml"),
        ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index"),
        ("NASA Breaking", "https://www.nasa.gov/rss/dyn/breaking_news.rss"),
    ],
    "business": [
        ("BBC Business", "https://feeds.bbci.co.uk/news/business/rss.xml"),
        ("NPR Business", "https://feeds.npr.org/1006/rss.xml"),
        ("CNBC Top News", "https://www.cnbc.com/id/100003114/device/rss/rss.html"),
    ],
    "health": [
        ("BBC Health", "https://feeds.bbci.co.uk/news/health/rss.xml"),
        ("NPR Health", "https://feeds.npr.org/1128/rss.xml"),
        ("ScienceDaily", "https://www.sciencedaily.com/rss/top/health.xml"),
    ],
}

OFFLINE_FALLBACK_STORIES: list[dict[str, Any]] = [
    {
        "id": "offline-1",
        "title": "Federal Reserve holds benchmark interest rates steady while monitoring inflation data",
        "summary": "Central bank officials signaled patience on monetary policy after quarterly economic figures showed moderate job growth and easing consumer price pressures.",
        "source": "Editorial Sample · Economy",
        "category": "business",
        "url": "",
        "published_at": "2026-12-03T16:00:00Z",
        "image": "",
        "is_offline_sample": True,
    },
    {
        "id": "offline-2",
        "title": "SHOCKING: Secret underground lab proves drinking hot lemon water cures every disease overnight!",
        "summary": "Doctors hate this one viral trick that anonymous insiders claim pharmaceutical companies tried to hide from the public for decades.",
        "source": "Sensational Sample · Clickbait",
        "category": "health",
        "url": "",
        "published_at": "2026-12-03T14:30:00Z",
        "image": "",
        "is_offline_sample": True,
    },
    {
        "id": "offline-3",
        "title": "European Space Agency releases new high-resolution thermal maps from polar orbit satellite",
        "summary": "Researchers say the updated imaging instrument will help coastal planners track glacier melt and seasonal ocean temperature shifts with finer precision.",
        "source": "Editorial Sample · Science",
        "category": "tech",
        "url": "",
        "published_at": "2026-12-03T12:15:00Z",
        "image": "",
        "is_offline_sample": True,
    },
    {
        "id": "offline-4",
        "title": "World Health Organization bans drinking water on Mondays in leaked global memo",
        "summary": "A plainly written false claim included to demonstrate why style-based BERT classifiers can still mark calm falsehoods as REAL without external fact verification.",
        "source": "Blind-Spot Test · Plain Falsehood",
        "category": "world",
        "url": "",
        "published_at": "2026-12-03T10:00:00Z",
        "image": "",
        "is_offline_sample": True,
    },
    {
        "id": "offline-5",
        "title": "City transit authority approves electric bus fleet expansion across three commuter corridors",
        "summary": "The five-year procurement contract includes depot charging upgrades and schedule changes expected to take effect early next autumn.",
        "source": "Editorial Sample · Civic",
        "category": "top",
        "url": "",
        "published_at": "2026-12-03T08:45:00Z",
        "image": "",
        "is_offline_sample": True,
    },
    {
        "id": "offline-6",
        "title": "BREAKING: Aliens spotted secretly funding election campaign says anonymous whistleblower",
        "summary": "Unverified viral social media posts claim leaked documents reveal extraterrestrial interference, though no public agency or newsroom has reported the story.",
        "source": "Sensational Sample · Conspiracy",
        "category": "world",
        "url": "",
        "published_at": "2026-12-02T22:10:00Z",
        "image": "",
        "is_offline_sample": True,
    },
]

_FEED_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}

BOILERPLATE_PATTERNS = re.compile(
    r"(cookie|subscribe|sign up for our newsletter|all rights reserved|advertisement|"
    r"accept all|privacy policy|terms of service|skip to content|read more:|follow us on)",
    re.IGNORECASE,
)


class ArticleFetchError(Exception):
    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


def _is_public_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return bool(
        ip.is_global
        and not ip.is_private
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
    )


def validate_public_url(raw_url: str, *, resolve_dns: bool = True) -> str:
    url = raw_url.strip()
    if not url:
        raise ArticleFetchError("Enter a news article URL to analyze.", 422)
    if re.search(r"[\s\\\x00-\x1f\x7f]", url):
        raise ArticleFetchError("Enter a valid public website link without spaces or control characters.", 422)
    if re.match(r"^[a-z][a-z0-9+.-]*://", url, re.IGNORECASE) and not re.match(r"^https?://", url, re.IGNORECASE):
        raise ArticleFetchError("Only http:// and https:// article links are supported.", 422)
    if not re.match(r"^https?://", url, re.IGNORECASE):
        url = f"https://{url}"

    try:
        parsed = httpx.URL(url)
        port = parsed.port
    except (httpx.InvalidURL, ValueError) as exc:
        raise ArticleFetchError("Enter a valid public website link.", 422) from exc
    if parsed.scheme.lower() not in ("http", "https"):
        raise ArticleFetchError("Only http:// and https:// article links are supported.", 422)
    if parsed.username or parsed.password:
        raise ArticleFetchError("Links containing embedded credentials are not allowed.", 422)

    host = parsed.raw_host.decode("ascii").lower().rstrip(".")
    if not host or ("." not in host and ":" not in host):
        raise ArticleFetchError("Enter a valid public website link (for example, https://www.bbc.com/...).", 422)
    if host in ("localhost", "0.0.0.0") or host.endswith((".local", ".internal", ".localhost")):
        raise ArticleFetchError("Local or private network addresses cannot be fetched.", 422)

    # Check literal IP hosts immediately even when resolve_dns=False
    try:
        ipaddress.ip_address(host)
        if not _is_public_ip(host):
            raise ArticleFetchError("Private or internal IP addresses cannot be fetched.", 422)
    except ValueError:
        pass

    if port is not None and not 1 <= port <= 65535:
        raise ArticleFetchError("Enter a valid website port.", 422)
    if resolve_dns:
        _resolve_public_ips(parsed)

    return str(parsed)


def _resolve_public_ips(url: httpx.URL) -> list[str]:
    host = url.raw_host.decode("ascii")
    port = url.port or (443 if url.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ArticleFetchError(f"Could not resolve domain '{host}'. Check the link or your internet connection.", 502) from exc
    ips = list(dict.fromkeys(info[4][0] for info in infos if info and info[4]))
    if not ips or not all(_is_public_ip(ip) for ip in ips):
        raise ArticleFetchError("This link resolves to a private or restricted network address.", 422)
    return sorted(ips, key=lambda ip: ipaddress.ip_address(ip).version)


def _clean_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _safe_http_url(candidate: str | None, base_url: str) -> str:
    if not candidate:
        return ""
    try:
        resolved = urljoin(base_url, candidate.strip())
        parsed = urlparse(resolved)
    except ValueError:
        return ""
    if parsed.scheme.lower() in ("http", "https") and parsed.netloc:
        return resolved
    return ""


def _parse_json_ld(soup: BeautifulSoup) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.IGNORECASE)}):
        raw = script.string or script.get_text()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, TypeError, ValueError):
            LOGGER.debug("Skipping malformed JSON-LD script block")
            continue

        candidates: list[dict[str, Any]] = []
        if isinstance(data, list):
            candidates.extend(item for item in data if isinstance(item, dict))
        elif isinstance(data, dict):
            if isinstance(data.get("@graph"), list):
                candidates.extend(item for item in data["@graph"] if isinstance(item, dict))
            candidates.append(data)

        for item in candidates:
            item_type = item.get("@type", "")
            type_str = " ".join(str(value) for value in item_type) if isinstance(item_type, list) else str(item_type)
            if any(k in type_str.lower() for k in ("article", "news", "report", "blog", "webpage")):
                if not result.get("title") and isinstance(item.get("headline"), str):
                    result["title"] = _clean_whitespace(item["headline"])
                if not result.get("description") and isinstance(item.get("description"), str):
                    result["description"] = _clean_whitespace(item["description"])
                if not result.get("body") and isinstance(item.get("articleBody"), str):
                    result["body"] = _clean_whitespace(item["articleBody"])
                if not result.get("published_at") and isinstance(item.get("datePublished"), str):
                    result["published_at"] = item["datePublished"].strip()
                if not result.get("author"):
                    author = item.get("author")
                    if isinstance(author, str):
                        result["author"] = _clean_whitespace(author)
                    elif isinstance(author, dict) and isinstance(author.get("name"), str):
                        result["author"] = _clean_whitespace(author["name"])
                    elif isinstance(author, list):
                        names = [
                            _clean_whitespace(a["name"] if isinstance(a, dict) else str(a))
                            for a in author
                            if (isinstance(a, dict) and isinstance(a.get("name"), str)) or isinstance(a, str)
                        ]
                        if names:
                            result["author"] = ", ".join(names[:3])
                if not result.get("site_name"):
                    pub = item.get("publisher")
                    if isinstance(pub, dict) and isinstance(pub.get("name"), str):
                        result["site_name"] = _clean_whitespace(pub["name"])
                if not result.get("image"):
                    img = item.get("image")
                    if isinstance(img, str):
                        result["image"] = img
                    elif isinstance(img, dict) and isinstance(img.get("url"), str):
                        result["image"] = img["url"]
                    elif isinstance(img, list) and img:
                        first = img[0]
                        if isinstance(first, str):
                            result["image"] = first
                        elif isinstance(first, dict) and isinstance(first.get("url"), str):
                            result["image"] = first["url"]
    return result


def _meta_content(soup: BeautifulSoup, *selectors: tuple[str, str]) -> str:
    for attr, value in selectors:
        tag = soup.find("meta", attrs={attr: value})
        if tag and tag.get("content"):
            cleaned = _clean_whitespace(str(tag["content"]))
            if cleaned:
                return cleaned
    return ""


def extract_article_from_html(html: str, url: str) -> dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    ld = _parse_json_ld(soup)

    title = (
        ld.get("title")
        or _meta_content(soup, ("property", "og:title"), ("name", "twitter:title"))
        or (_clean_whitespace(soup.find("h1").get_text(" ", strip=True)) if soup.find("h1") else "")
        or (_clean_whitespace(soup.title.get_text(" ", strip=True)) if soup.title else "")
    )
    description = ld.get("description") or _meta_content(
        soup,
        ("property", "og:description"),
        ("name", "description"),
        ("name", "twitter:description"),
    )
    parsed_url = urlparse(url)
    domain = (parsed_url.hostname or "").lower().removeprefix("www.")
    site_name = ld.get("site_name") or _meta_content(soup, ("property", "og:site_name")) or domain
    author = ld.get("author") or _meta_content(
        soup, ("name", "author"), ("property", "article:author"), ("name", "parsely-author")
    )
    published_at = ld.get("published_at") or _meta_content(
        soup,
        ("property", "article:published_time"),
        ("name", "pubdate"),
        ("name", "publish-date"),
        ("itemprop", "datePublished"),
    )
    if not published_at:
        time_tag = soup.find("time", attrs={"datetime": True})
        if time_tag:
            published_at = str(time_tag.get("datetime", "")).strip()

    raw_image = ld.get("image") or _meta_content(
        soup, ("property", "og:image"), ("name", "twitter:image")
    )
    image = _safe_http_url(raw_image, url)

    # Remove non-content chrome before extracting paragraphs
    for noisy in soup.find_all(
        ["script", "style", "noscript", "svg", "nav", "footer", "header", "aside", "form", "iframe", "button"]
    ):
        noisy.decompose()

    container = soup.find("article") or soup.find(attrs={"role": "main"}) or soup.find("main") or soup.body or soup
    paragraphs: list[str] = []
    seen: set[str] = set()
    extraction_truncated = False
    for p in container.find_all("p"):
        text = _clean_whitespace(p.get_text(" ", strip=True))
        if len(text) < 35:
            continue
        if BOILERPLATE_PATTERNS.search(text) and len(text) < 160:
            continue
        key = text.lower()
        if key not in seen:
            seen.add(key)
            paragraphs.append(text)
        if sum(len(item) for item in paragraphs) > 9000:
            extraction_truncated = True
            break

    body = "\n\n".join(paragraphs)
    if len(body) < 160 and ld.get("body"):
        extraction_truncated = len(ld["body"]) > 9000
        body = ld["body"][:9000]

    if body:
        extraction_quality = "full" if len(body.split()) >= 60 else "partial"
    elif description:
        body = description
        extraction_quality = "partial"
    else:
        extraction_quality = "headline_only"

    parts: list[str] = []
    if title:
        parts.append(title)
    if body and (not title or body.lower() != title.lower()):
        parts.append(body)
    elif description and description.lower() != title.lower():
        parts.append(description)

    combined_text = "\n\n".join(parts).strip()
    extraction_truncated = extraction_truncated or len(combined_text) > 10000
    analysis_text = combined_text[:10000]
    if len(analysis_text) < 15:
        raise ArticleFetchError(
            "Could not extract readable article text from this link. "
            "The site may block automated readers or require a login — try pasting the headline and text directly.",
            422,
        )

    word_count = len(analysis_text.split())
    return {
        "url": url,
        "final_url": url,
        "domain": domain,
        "https": parsed_url.scheme.lower() == "https",
        "title": title or domain,
        "description": description[:360],
        "site_name": site_name,
        "author": author[:120],
        "published_at": published_at[:64],
        "image": image,
        "body_preview": (body or description)[:600],
        "analysis_text": analysis_text,
        "word_count": word_count,
        "extraction_quality": extraction_quality,
        "extraction_truncated": extraction_truncated,
    }


def fetch_article_from_url(raw_url: str) -> dict[str, Any]:
    current_url = validate_public_url(raw_url, resolve_dns=False)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }

    try:
        response = None
        deadline = time.monotonic() + FETCH_TIMEOUT_SECONDS
        for _ in range(MAX_REDIRECTS + 1):
            url = httpx.URL(current_url)
            ip = _resolve_public_ips(url)[0]
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ArticleFetchError("Timed out waiting for the news website to respond.", 504)
            # Connect to the validated address while preserving the original HTTP host
            # and TLS certificate identity. A new connection is used for every redirect.
            with (
                httpx.Client(timeout=remaining, follow_redirects=False, headers=headers, trust_env=False) as client,
                client.stream(
                    "GET",
                    url.copy_with(host=ip),
                    headers={"Host": url.netloc.decode("ascii")},
                    extensions={"sni_hostname": url.raw_host.decode("ascii")},
                ) as resp,
            ):
                if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get("location"):
                    next_url = urljoin(current_url, resp.headers["location"])
                    current_url = validate_public_url(next_url, resolve_dns=False)
                    continue
                if resp.status_code >= 400:
                    raise ArticleFetchError(
                        f"The publisher returned HTTP {resp.status_code}. "
                        "Some news sites block automated fetching — you can still copy and paste the text directly.",
                        502,
                    )
                content_type = (resp.headers.get("content-type") or "").lower()
                if content_type and not any(t in content_type for t in ("text/html", "application/xhtml", "text/plain", "xml")):
                    raise ArticleFetchError(
                        "This link does not point to a readable news webpage (unsupported content type).",
                        422,
                    )

                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_bytes(chunk_size=16384):
                    if time.monotonic() >= deadline:
                        raise ArticleFetchError("Timed out downloading the news webpage.", 504)
                    total += len(chunk)
                    if total > MAX_RESPONSE_BYTES:
                        raise ArticleFetchError("The news webpage exceeds the download size limit. Try pasting the article text.", 422)
                    chunks.append(chunk)
                encoding = resp.encoding or "utf-8"
                html = b"".join(chunks).decode(encoding, errors="replace")
                response = html
                break
        if response is None:
            raise ArticleFetchError("Too many redirects while loading that article link.", 502)
    except ArticleFetchError:
        raise
    except httpx.TimeoutException as exc:
        raise ArticleFetchError("Timed out waiting for the news website to respond.", 504) from exc
    except httpx.HTTPError as exc:
        raise ArticleFetchError(
            "Could not reach that news website. Check the link or your internet connection.",
            502,
        ) from exc

    article = extract_article_from_html(response, current_url)
    article["url"] = raw_url.strip()
    article["final_url"] = current_url
    return article


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    return _clean_whitespace(BeautifulSoup(raw, "html.parser").get_text(" ", strip=True))


def _parse_date_iso(raw: str) -> str:
    if not raw:
        return ""
    raw = raw.strip()
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except (TypeError, ValueError, OverflowError):
        return raw[:40]


def _extract_feed_image(item: ET.Element, raw_desc: str, base_link: str) -> str:
    for elem in item.iter():
        tag = elem.tag.lower().split("}")[-1]
        if tag in ("thumbnail", "content", "enclosure"):
            url = elem.attrib.get("url") or elem.attrib.get("href") or ""
            media_type = (elem.attrib.get("type") or "").lower()
            if url and (not media_type or "image" in media_type or tag == "thumbnail"):
                safe = _safe_http_url(url, base_link)
                if safe:
                    return safe
    if raw_desc and "<img" in raw_desc.lower():
        soup = BeautifulSoup(raw_desc, "html.parser")
        img = soup.find("img", attrs={"src": True})
        if img:
            return _safe_http_url(str(img["src"]), base_link)
    return ""


def _fetch_single_rss(source_name: str, feed_url: str, category: str) -> list[dict[str, Any]]:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/xml, text/xml, */*"}
    deadline = time.monotonic() + 10.0
    with (
        httpx.Client(timeout=6.0, follow_redirects=True, headers=headers) as client,
        client.stream("GET", feed_url) as resp,
    ):
        resp.raise_for_status()
        buffer = bytearray()
        for chunk in resp.iter_bytes(chunk_size=16384):
            if time.monotonic() >= deadline:
                raise ValueError("RSS download timed out")
            if len(buffer) + len(chunk) > 1_500_000:
                raise ValueError("RSS response exceeds size limit")
            buffer.extend(chunk)
        xml_bytes = bytes(buffer)

    root = ET.fromstring(xml_bytes)
    items: list[dict[str, Any]] = []

    # Support both RSS (<item>) and Atom (<entry>)
    entries = root.findall(".//item")
    is_atom = False
    if not entries:
        entries = root.findall(".//{http://www.w3.org/2005/Atom}entry") or root.findall(".//entry")
        is_atom = True

    for idx, entry in enumerate(entries[:12]):
        def child_text(*names: str, _entry: ET.Element = entry) -> str:
            for child in _entry:
                local = child.tag.lower().split("}")[-1]
                if local in names and child.text:
                    return child.text.strip()
            return ""

        title = _strip_html(child_text("title"))
        if not title:
            continue

        link = ""
        if is_atom:
            for child in entry:
                if child.tag.lower().split("}")[-1] == "link":
                    href = child.attrib.get("href", "").strip()
                    rel = child.attrib.get("rel", "alternate")
                    if href and rel in ("alternate", ""):
                        link = href
                        break
        else:
            link = child_text("link")

        raw_desc = child_text("description", "summary", "content")
        summary = _strip_html(raw_desc)[:280]
        pub = _parse_date_iso(child_text("pubdate", "published", "updated", "date"))
        image = _extract_feed_image(entry, raw_desc, link or feed_url)

        items.append(
            {
                "id": f"{category}-{source_name.lower().replace(' ', '-')}-{idx}",
                "title": title,
                "summary": summary,
                "source": source_name,
                "category": category,
                "url": _safe_http_url(link, feed_url),
                "published_at": pub,
                "image": image,
                "is_offline_sample": False,
            }
        )
    return items


def fetch_news_feed(category: str = "top", query: str = "", force_refresh: bool = False) -> dict[str, Any]:
    cat = category.lower().strip()
    if cat not in RSS_FEEDS:
        cat = "top"

    now = time.monotonic()
    cached = _FEED_CACHE.get(cat)
    cache_hit = bool(not force_refresh and cached and (now - cached[0]) < FEED_CACHE_TTL_SECONDS)
    if cache_hit:
        base_payload = cached[1]
    else:
        feeds = RSS_FEEDS[cat]
        collected: list[dict[str, Any]] = []
        active_sources: list[str] = []

        with ThreadPoolExecutor(max_workers=len(feeds)) as pool:
            futures = {
                pool.submit(_fetch_single_rss, name, url, cat): name
                for name, url in feeds
            }
            for future in as_completed(futures):
                name = futures[future]
                try:
                    stories = future.result()
                    if stories:
                        active_sources.append(name)
                        collected.extend(stories)
                except (httpx.HTTPError, ET.ParseError, OSError, ValueError) as exc:
                    LOGGER.debug("RSS feed %s unavailable: %s", name, exc)

        # Deduplicate by normalized title
        deduped: list[dict[str, Any]] = []
        seen_titles: set[str] = set()
        for story in collected:
            norm = re.sub(r"[^a-z0-9]+", "", story["title"].lower())[:80]
            if norm and norm not in seen_titles:
                seen_titles.add(norm)
                deduped.append(story)

        deduped.sort(key=lambda s: s.get("published_at") or "", reverse=True)

        if deduped:
            base_payload = {
                "category": cat,
                "source_mode": "live",
                "sources": sorted(active_sources),
                "fetched_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "items": deduped[:24],
            }
        else:
            fallback = [
                story for story in OFFLINE_FALLBACK_STORIES
                if cat == "top" or story["category"] == cat
            ] or OFFLINE_FALLBACK_STORIES
            base_payload = {
                "category": cat,
                "source_mode": "offline_fallback",
                "sources": ["Offline Sample Library"],
                "fetched_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "items": fallback,
            }

        _FEED_CACHE[cat] = (now, base_payload)

    q = query.strip().lower()
    items = base_payload["items"]
    if q:
        items = [
            item
            for item in items
            if q in item["title"].lower()
            or q in item["summary"].lower()
            or q in item["source"].lower()
        ]

    return {
        **base_payload,
        "cached": cache_hit,
        "query": query.strip(),
        "total": len(items),
        "items": items,
    }
