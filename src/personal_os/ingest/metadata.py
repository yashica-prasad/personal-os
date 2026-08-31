"""Best-effort URL metadata extraction. Never raises — an unreachable page
yields whatever can be inferred from the URL alone.

Special cases (both free, no API key): GitHub repos via the public API and
YouTube via its oEmbed endpoint. Everything else: HTML <title>/meta tags.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

USER_AGENT = "Mozilla/5.0 (Macintosh) personal-os/0.1 (+local reading library)"
TIMEOUT = 15.0


@dataclass
class UrlMetadata:
    url: str
    title: str | None = None
    description: str | None = None
    resource_type: str = "article"
    extra: str = ""  # e.g. repo language, video author
    fetch_error: str | None = None


def infer_type(url: str) -> str:
    host = (urlparse(url).netloc or "").lower()
    path = (urlparse(url).path or "").lower()
    if "github.com" in host:
        return "repo"
    if "youtube.com" in host or "youtu.be" in host:
        return "video"
    if "arxiv.org" in host or path.endswith(".pdf"):
        return "paper"
    return "article"


def _fetch_github(url: str) -> UrlMetadata:
    parts = [p for p in urlparse(url).path.split("/") if p]
    if len(parts) < 2:
        return UrlMetadata(url=url, resource_type="repo")
    owner, repo = parts[0], parts[1]
    api = f"https://api.github.com/repos/{owner}/{repo}"
    resp = httpx.get(api, timeout=TIMEOUT, follow_redirects=True,
                     headers={"User-Agent": USER_AGENT})
    resp.raise_for_status()
    data = resp.json()
    extra = ", ".join(filter(None, [data.get("language"),
                                    *(data.get("topics") or [])[:5]]))
    return UrlMetadata(url=url, title=data.get("full_name"),
                       description=data.get("description"),
                       resource_type="repo", extra=extra)


def _fetch_youtube(url: str) -> UrlMetadata:
    oembed = "https://www.youtube.com/oembed"
    resp = httpx.get(oembed, params={"url": url, "format": "json"},
                     timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})
    resp.raise_for_status()
    data = resp.json()
    return UrlMetadata(url=url, title=data.get("title"),
                       description=None, resource_type="video",
                       extra=f"by {data.get('author_name', '')}".strip())


def parse_html(url: str, html: str) -> UrlMetadata:
    soup = BeautifulSoup(html, "html.parser")
    title = None
    og_title = soup.find("meta", property="og:title")
    if og_title and og_title.get("content"):
        title = og_title["content"].strip()
    elif soup.title and soup.title.string:
        title = soup.title.string.strip()

    description = None
    for finder in (
        lambda: soup.find("meta", attrs={"name": "description"}),
        lambda: soup.find("meta", property="og:description"),
    ):
        tag = finder()
        if tag and tag.get("content"):
            description = re.sub(r"\s+", " ", tag["content"]).strip()
            break

    return UrlMetadata(url=url, title=title, description=description,
                       resource_type=infer_type(url))


def _fetch_generic(url: str) -> UrlMetadata:
    resp = httpx.get(url, timeout=TIMEOUT, follow_redirects=True,
                     headers={"User-Agent": USER_AGENT})
    resp.raise_for_status()
    content_type = resp.headers.get("content-type", "")
    if "html" not in content_type:
        return UrlMetadata(url=url, resource_type=infer_type(url))
    return parse_html(url, resp.text)


def fetch_metadata(url: str) -> UrlMetadata:
    if not urlparse(url).scheme:
        url = "https://" + url
    host = (urlparse(url).netloc or "").lower()
    try:
        if "github.com" in host:
            return _fetch_github(url)
        if "youtube.com" in host or "youtu.be" in host:
            return _fetch_youtube(url)
        return _fetch_generic(url)
    except Exception as e:
        return UrlMetadata(url=url, resource_type=infer_type(url),
                           fetch_error=str(e))
