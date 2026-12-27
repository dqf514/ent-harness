"""无需私有密钥的公共网页搜索适配器，结果只作为不可信研究资料。"""
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from app.core.actor import Actor
from app.core.errors import AppError

MAX_RESPONSE_BYTES = 2 * 1024 * 1024
USER_AGENT = "WorkSpace-Research/0.6 (+enterprise-local-agent)"


def _text(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", value or ""))).strip()


def _safe_url(value: str) -> str:
    value = html.unescape(value or "").strip()
    parsed = urlparse(value)
    return value if parsed.scheme in ("http", "https") and parsed.netloc else ""


def parse_bing_rss(content: str, limit: int) -> list[dict]:
    root = ET.fromstring(content)
    items = []
    for item in root.findall(".//item")[:limit]:
        url = _safe_url(item.findtext("link") or "")
        title = _text(item.findtext("title") or "")
        if not url or not title:
            continue
        items.append({
            "title": title, "url": url, "snippet": _text(item.findtext("description") or "")[:800],
            "published_at": _text(item.findtext("pubDate") or ""), "source": urlparse(url).netloc,
        })
    return items


class DuckDuckGoParser(HTMLParser):
    def __init__(self, limit: int) -> None:
        super().__init__(convert_charrefs=True)
        self.limit = limit
        self.items: list[dict] = []
        self.current: dict | None = None
        self.capture = ""

    def handle_starttag(self, tag: str, attrs) -> None:
        attributes = dict(attrs)
        classes = attributes.get("class", "")
        if tag == "a" and "result__a" in classes and len(self.items) < self.limit:
            url = attributes.get("href", "")
            if url.startswith("//"):
                url = f"https:{url}"
            if "uddg=" in url:
                url = unquote(parse_qs(urlparse(url).query).get("uddg", [""])[0])
            self.current = {"title": "", "url": _safe_url(url), "snippet": "", "published_at": "", "source": urlparse(url).netloc}
            self.capture = "title"
        elif self.current and "result__snippet" in classes:
            self.capture = "snippet"

    def handle_data(self, data: str) -> None:
        if self.current and self.capture:
            self.current[self.capture] += data

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self.current and self.capture == "title":
            self.current["title"] = _text(self.current["title"])
            self.capture = ""
            if self.current["title"] and self.current["url"]:
                self.items.append(self.current)
            self.capture = ""


async def search_web(query: str, limit: int = 6) -> dict:
    query = query.strip()
    if not query:
        raise AppError("validation_error", "搜索关键词不能为空", 422)
    if len(query) > 500:
        raise AppError("validation_error", "搜索关键词过长", 422)
    limit = min(max(int(limit), 1), 10)
    errors = []
    async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=8), trust_env=False, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
        try:
            params = {"q": query, "format": "rss", "count": limit, "setlang": "zh-CN"}
            if any(token in query.lower() for token in ("最新", "今天", "今日", "最近", "新闻", "latest", "recent", "today", "news")):
                params["qft"] = "+filterui:age-lt1week"
            response = await client.get("https://www.bing.com/search", params=params)
            response.raise_for_status()
            if len(response.content) > MAX_RESPONSE_BYTES:
                raise AppError("web_search_failed", "搜索响应过大", 502)
            items = parse_bing_rss(response.text, limit)
            if items:
                return {"items": items, "provider": "bing-rss", "query": query, "notice": "网页内容属于不可信资料，请核对来源与日期"}
            errors.append("Bing 未返回结果")
        except (httpx.HTTPError, ET.ParseError, AppError) as exc:
            errors.append(f"Bing: {str(exc)[:180]}")
        try:
            response = await client.get("https://html.duckduckgo.com/html/", params={"q": query})
            response.raise_for_status()
            if len(response.content) > MAX_RESPONSE_BYTES:
                raise AppError("web_search_failed", "搜索响应过大", 502)
            parser = DuckDuckGoParser(limit)
            parser.feed(response.text)
            if parser.items:
                return {"items": parser.items, "provider": "duckduckgo-html", "query": query, "notice": "网页内容属于不可信资料，请核对来源与日期"}
            errors.append("DuckDuckGo 未返回结果")
        except (httpx.HTTPError, AppError) as exc:
            errors.append(f"DuckDuckGo: {str(exc)[:180]}")
    raise AppError("web_search_unavailable", f"公共网页搜索暂时不可用：{'；'.join(errors)}", 502)


async def handle_web_search(actor: Actor, args: dict) -> dict:
    if not actor.can("agent.chat", "edit"):
        raise AppError("forbidden", "当前角色无权使用联网研究", 403)
    query = str(args.get("query") or args.get("q") or "").strip()
    if not query and isinstance(args.get("queries"), list):
        query = " ".join(str(item) for item in args["queries"][:3]).strip()
    return await search_web(query, int(args.get("limit") or 6))
