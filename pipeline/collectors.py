"""Small, bounded public-feed collectors. No full-article scraping or access evasion."""
from __future__ import annotations

import calendar
import hashlib
import html
import ipaddress
import json
import os
import re
import socket
import time
import threading
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import feedparser
import requests

UTC = timezone.utc
CATEGORIES = ["文", "體", "藝", "醫", "科", "經", "Fashion"]
MAX_BYTES = 4 * 1024 * 1024
MAX_WORKERS = 6
USER_AGENT = "MacroEye/1.0 (public RSS dashboard; bounded requests)"
_REDDIT_LOCK = threading.Lock()
_REDDIT_PROBED = False


class FetchError(RuntimeError):
    """Safe error codes only: exception messages must never contain request URLs."""


def utcnow():
    return datetime.now(UTC)


def iso(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def parse_date(value):
    if isinstance(value, datetime):
        return value.replace(tzinfo=value.tzinfo or UTC).astimezone(UTC)
    if isinstance(value, (tuple, list)) and len(value) >= 6:
        try:
            return datetime.fromtimestamp(calendar.timegm(tuple(value)), UTC)
        except (ValueError, TypeError, OverflowError):
            return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(value, UTC)
        except (ValueError, OverflowError, OSError):
            return None
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            result = parsedate_to_datetime(value)
        except (ValueError, TypeError, OverflowError):
            return None
    return result.replace(tzinfo=result.tzinfo or UTC).astimezone(UTC)


def fresh(value, now=None, hours=48, future_minutes=15):
    stamp = parse_date(value)
    now = now or utcnow()
    return bool(stamp and now - timedelta(hours=hours) <= stamp <= now + timedelta(minutes=future_minutes))


def safe_url(url, public=False):
    """Reject credentials, local hosts, unusual ports and non-global addresses.

    Public DNS is additionally checked before every network request, including redirects.
    """
    try:
        parts = urlsplit(str(url))
        host = parts.hostname
        if parts.scheme not in ("http", "https") or not host or parts.username or parts.password:
            return False
        if parts.port not in (None, 80, 443):
            return False
        host = host.rstrip(".").lower()
        if host == "localhost" or "." not in host or host.endswith((".local", ".internal", ".localhost")):
            return False
        try:
            if not ipaddress.ip_address(host).is_global:
                return False
        except ValueError:
            pass
        if any(ord(c) < 32 for c in str(url)) or "\\" in str(url):
            return False
        if public:
            addresses = socket.getaddrinfo(host, parts.port or (443 if parts.scheme == "https" else 80), type=socket.SOCK_STREAM)
            if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
                return False
        return True
    except (ValueError, TypeError, OSError):
        return False


def redacted_url(url):
    if not safe_url(url):
        return ""
    p = urlsplit(url)
    sensitive = {"key", "api_key", "apikey", "token", "access_token", "authorization"}
    query = [(k, "REDACTED" if k.lower() in sensitive else v) for k, v in parse_qsl(p.query, keep_blank_values=True)]
    return urlunsplit((p.scheme, p.netloc, p.path, urlencode(query), ""))


def http_bytes(url, *, method="GET", headers=None, payload=None, attempts=2, timeout=(5, 12), allowed_hosts=None, deadline_seconds=30):
    """Cap decompressed bytes; retry only transient failures; never expose URL/key errors.

    POST callers use attempts=1 so every AI request is counted by the editor budget.
    Sessions do not inherit proxy credentials or netrc authentication.
    """
    last = "network_error"
    for attempt in range(max(1, min(attempts, 3))):
        target = url
        try:
            with requests.Session() as session:
                session.trust_env = False
                for _ in range(4):
                    if not safe_url(target, public=True):
                        raise FetchError("unsafe_url")
                    host = (urlsplit(target).hostname or "").lower()
                    if allowed_hosts and host not in allowed_hosts:
                        raise FetchError("redirect_host_rejected")
                    with session.request(method, target, headers={"User-Agent": USER_AGENT, **(headers or {})},
                                         json=payload, stream=True, timeout=timeout, allow_redirects=False) as response:
                        if response.status_code in (301, 302, 303, 307, 308):
                            if method != "GET":
                                raise FetchError("post_redirect_rejected")
                            target = urljoin(target, response.headers.get("Location", ""))
                            continue
                        if response.status_code >= 400:
                            code = f"http_{response.status_code}"
                            if response.status_code not in (408, 429, 500, 502, 503, 504):
                                raise FetchError(code)
                            last = code
                            break
                        length = response.headers.get("Content-Length", "")
                        if length.isdigit() and int(length) > MAX_BYTES:
                            raise FetchError("response_too_large")
                        chunks, size = [], 0
                        deadline = time.monotonic() + min(max(deadline_seconds, 10), 180)
                        for chunk in response.iter_content(65536):
                            size += len(chunk)
                            if size > MAX_BYTES:
                                raise FetchError("response_too_large")
                            if time.monotonic() > deadline:
                                raise FetchError("response_deadline")
                            chunks.append(chunk)
                        return b"".join(chunks)
                else:
                    raise FetchError("too_many_redirects")
        except FetchError:
            raise
        except (requests.RequestException, OSError):
            last = "network_error"
        if attempt + 1 < attempts:
            time.sleep(0.35 * (attempt + 1))
    raise FetchError(last)


def http_json(url, **kwargs):
    try:
        return json.loads(http_bytes(url, **kwargs))
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise FetchError("invalid_json") from None


def text(value, limit=1600):
    value = html.unescape(re.sub(r"<[^>]*>", " ", str(value or "")))
    return re.sub(r"\s+", " ", value).strip()[:limit]


def normalized_headline(value):
    return re.sub(r"[^\w\u3400-\u9fff]", "", unicodedata.normalize("NFKC", text(value)).casefold())


def normalized_url(url):
    if not safe_url(url):
        return ""
    p = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith("utm_") and k.lower() not in {"fbclid", "gclid", "ref", "source"}]
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/") or "/", urlencode(sorted(query)), ""))


def host_matches(url, domains):
    if not safe_url(url):
        return False
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    return any(host == d.lower() or host.endswith("." + d.lower()) for d in domains)


def publisher_allowed(entry, source):
    """Google News source metadata must match both a configured name and domain.

    A scoped Google query is never proof of publisher identity.
    """
    allow = source.get("allowed_publishers", [])
    if not allow:
        return source.get("channel") in {"trends", "reddit", "hn", "youtube", "social_search"}
    if source.get("channel") == "google_news":
        publisher = entry.get("source", {})
        name = normalized_headline(publisher.get("title", ""))
        url = publisher.get("href", publisher.get("url", ""))
        for item in allow:
            if not isinstance(item, dict):
                continue
            names = [item.get("name", ""), *item.get("aliases", [])]
            if name and name in {normalized_headline(n) for n in names} and host_matches(url, item.get("domains", [])):
                return True
        return False
    return any(isinstance(p, dict) and host_matches(entry.get("link", ""), p.get("domains", [])) for p in allow)


def make_candidate(source, title, snippet, url, published, source_name=None):
    stamp = parse_date(published)
    title = text(title, 400)
    if not title or not stamp or not safe_url(url):
        return None
    identity = f"{source['id']}:{normalized_url(url)}:{normalized_headline(title)}"
    return {"id": hashlib.sha256(identity.encode()).hexdigest()[:20], "category": source["category"],
            "title": title, "snippet": text(snippet), "url": url, "published_at": iso(stamp),
            "source_id": source["id"], "source_name": text(source_name or source["name"], 150),
            "source_type": "社交媒體熱話" if source["channel"] in {"trends", "reddit", "hn", "youtube", "social_search"} else "官方權威媒體",
            "region": source["region"], "channel": source["channel"]}


def rss_candidates(source, raw):
    feed = feedparser.parse(raw)
    if not feed.entries and feed.get("bozo"):
        raise FetchError("invalid_feed")
    candidates, dated, rejected = [], [], 0
    for entry in feed.entries[:200]:
        if not publisher_allowed(entry, source):
            rejected += 1
            continue
        published = entry.get("published_parsed") or entry.get("updated_parsed") or entry.get("published") or entry.get("updated")
        stamp = parse_date(published)
        if stamp:
            dated.append(stamp)
        name = (entry.get("source") or {}).get("title") if source["channel"] == "google_news" else None
        title = entry.get("title", "")
        if name and title.endswith(" - " + name):
            title = title[:-(len(name) + 3)]
        link = entry.get("link", "")
        if source["channel"] == "trends" and host_matches(link, ["trends.google.com"]):
            parts = urlsplit(link)
            query = [(k, v) for k, v in parse_qsl(parts.query) if k != "q"] + [("q", text(title, 300))]
            link = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))
        item = make_candidate(source, title, entry.get("summary", ""), link, published, name)
        if item:
            candidates.append(item)
    return candidates, dated, rejected


def fetch_source(source, now=None):
    now = now or utcnow()
    report = {k: source.get(k, "") for k in ("id", "name", "channel", "region")}
    report.update(status="error", count=0, url=redacted_url(source.get("url", "")), error="", fetched_at=iso(now))
    try:
        channel = source["channel"]
        if source.get("category") not in CATEGORIES:
            raise FetchError("invalid_category")
        if channel == "youtube" and not os.environ.get("YOUTUBE_API_KEY"):
            report.update(status="needs_key", error="YOUTUBE_API_KEY_missing")
            return [], report
        dated, rejected = [], 0
        if channel in {"rss", "google_news", "trends", "social_search"}:
            candidates, dated, rejected = rss_candidates(source, http_bytes(source["url"]))
        elif channel == "reddit":
            global _REDDIT_PROBED
            token = os.environ.get("REDDIT_ACCESS_TOKEN")
            try:
                if token:
                    parts = urlsplit(source["url"])
                    target = urlunsplit(("https", "oauth.reddit.com", parts.path, parts.query, ""))
                    data = http_json(target, headers={"Authorization": "Bearer " + token}, allowed_hosts={"oauth.reddit.com"}, attempts=1)
                else:
                    # One unauthenticated JSON probe per collection run, not per feed.
                    with _REDDIT_LOCK:
                        if _REDDIT_PROBED:
                            raise FetchError("reddit_unauth_probe_already_attempted")
                        _REDDIT_PROBED = True
                    data = http_json(source["url"], attempts=1)
                candidates = []
                for child in data.get("data", {}).get("children", [])[:min(int(source.get("limit", 12)), 20)]:
                    post = child.get("data", {})
                    if post.get("stickied") or post.get("over_18"):
                        continue
                    # Link to the social discussion even if the post links to reporting.
                    item = make_candidate(source, post.get("title"), post.get("selftext", ""),
                                          "https://www.reddit.com" + post.get("permalink", ""), post.get("created_utc"))
                    if item:
                        candidates.append(item)
            except FetchError as json_error:
                try:
                    if not source.get("rss_url"):
                        raise json_error
                    candidates, dated, rejected = rss_candidates(source, http_bytes(source["rss_url"], attempts=1))
                    report["fallback"] = "rss"
                except FetchError:
                    if not token:
                        report.update(status="needs_key", error="REDDIT_ACCESS_TOKEN_missing; public_JSON_or_RSS_unavailable")
                        return [], report
                    raise
        elif channel == "hn":
            ids = http_json(source["url"])
            if not isinstance(ids, list):
                raise FetchError("invalid_hn_list")
            candidates = []
            for item_id in ids[:min(int(source.get("limit", 8)), 12)]:
                if not isinstance(item_id, int):
                    continue
                try:
                    post = http_json(f"https://hacker-news.firebaseio.com/v0/item/{item_id}.json") or {}
                except FetchError:
                    continue
                if post.get("deleted") or post.get("dead") or post.get("type") != "story":
                    continue
                item = make_candidate(source, post.get("title"), post.get("text", ""),
                                      f"https://news.ycombinator.com/item?id={item_id}", post.get("time"))
                if item:
                    candidates.append(item)
        elif channel == "youtube":
            params = {"part": "snippet", "chart": "mostPopular", "regionCode": source["region"],
                      "maxResults": min(int(source.get("limit", 8)), 20), "key": os.environ["YOUTUBE_API_KEY"]}
            data = http_json(source["url"] + "?" + urlencode(params), allowed_hosts={"www.googleapis.com"})
            candidates = []
            for video in data.get("items", []):
                snippet = video.get("snippet", {})
                video_id = video.get("id", "")
                if not re.fullmatch(r"[A-Za-z0-9_-]{11}", str(video_id)):
                    continue
                item = make_candidate(source, snippet.get("title"), snippet.get("description", ""),
                                      "https://www.youtube.com/watch?v=" + video_id, snippet.get("publishedAt"))
                if item:
                    candidates.append(item)
            report["coverage"] = "regional mostPopular Music/Movies/Gaming chart sample; not all-category or global trending"
        else:
            raise FetchError("unsupported_channel")
        valid = [c for c in candidates if fresh(c["published_at"], now)]
        valid = deduplicate(valid)[:min(max(int(source.get("limit", 12)), 1), 20)]
        report.update(status="ok" if valid else "stale", count=len(valid), rejected_publishers=rejected,
                      raw_count=len(candidates), error="" if valid else "no_fresh_allowlisted_items_with_valid_dates")
        stamps = dated or [parse_date(c["published_at"]) for c in candidates]
        if stamps:
            report["latest_published_at"] = iso(max(stamps))
        return valid, report
    except FetchError as exc:
        report["error"] = str(exc)[:100]
    except (ValueError, TypeError, KeyError, AttributeError):
        report["error"] = "invalid_source_response"
    return [], report


def deduplicate(candidates):
    urls, titles, result = set(), set(), []
    # Prefer official reporting when the same headline appears in social discussion.
    ordered = sorted(candidates, key=lambda c: (c.get("source_type") != "官方權威媒體", c.get("published_at", "")))
    for item in ordered:
        url, title = normalized_url(item.get("url", "")), normalized_headline(item.get("title", ""))
        if not url or not title or url in urls or title in titles:
            continue
        urls.add(url)
        titles.add(title)
        result.append(item)
    return result


def balance_candidates(candidates, maximum=140):
    """Greedy fair sampling across source, category and region, not feed order."""
    pool = sorted((c for c in deduplicate(candidates) if parse_date(c.get("published_at"))), key=lambda c: c["published_at"], reverse=True)
    def newest(item):
        stamp = parse_date(item["published_at"])
        return -stamp.timestamp() if stamp else 0
    counts = {key: Counter() for key in ("source_id", "category", "region")}
    result = []
    maximum = min(maximum, 140)
    while pool and len(result) < maximum:
        eligible = [c for c in pool if counts["source_id"][c["source_id"]] < 20 and counts["category"][c["category"]] < 20]
        if not eligible:
            break
        choice = min(eligible, key=lambda c: (counts["category"][c["category"]], counts["source_id"][c["source_id"]], counts["region"][c["region"]], newest(c)))
        pool.remove(choice)
        result.append(choice)
        for key in counts:
            counts[key][choice[key]] += 1
    return result


def collect(sources, now=None):
    global _REDDIT_PROBED
    _REDDIT_PROBED = False
    items, reports = [], {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {executor.submit(fetch_source, source, now): source for source in sources}
        for future in as_completed(futures):
            source = futures[future]
            try:
                candidates, report = future.result()
            except Exception:
                candidates, report = [], {k: source.get(k, "") for k in ("id", "name", "channel", "region")}
                report.update(status="error", count=0, url=redacted_url(source.get("url", "")), error="collector_internal_error")
            items.extend(candidates)
            reports[source["id"]] = report
    return balance_candidates(items), [reports[s["id"]] for s in sources]
