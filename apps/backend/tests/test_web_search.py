"""公共搜索适配器的结构化结果与权限测试。"""
from app.modules.agent.web_search import DuckDuckGoParser, handle_web_search, parse_bing_rss


def test_bing_rss_results_include_sources_and_dates():
    content = """<?xml version='1.0'?><rss><channel><item><title>AI news</title><link>https://example.com/news</link><description>Latest model announcement</description><pubDate>Sat, 26 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>"""
    items = parse_bing_rss(content, 5)
    assert items == [{"title": "AI news", "url": "https://example.com/news", "snippet": "Latest model announcement", "published_at": "Sat, 26 Dec 2026 10:00:00 GMT", "source": "example.com"}]


def test_duckduckgo_parser_and_unsafe_url_filter():
    parser = DuckDuckGoParser(3)
    parser.feed("""<a class='result__a' href='//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fai'>Example AI</a><a class='result__snippet'>Summary</a><a class='result__a' href='javascript:alert(1)'>Bad</a>""")
    assert len(parser.items) == 1
    assert parser.items[0]["url"] == "https://example.org/ai"
    assert parser.items[0]["title"] == "Example AI"


async def test_web_search_query_uses_public_fallback(monkeypatch):
    from app.core.actor import Actor
    from app.modules.agent import web_search

    async def fake_search(query, limit):
        assert query == "AI latest"
        assert limit == 3
        return {"items": [], "provider": "bing-rss", "query": query}

    monkeypatch.setattr(web_search, "search_web", fake_search)
    actor = Actor(user_id="u", username="u", display_name="u", permissions={"agent.chat": "edit"})
    result = await handle_web_search(actor, {"query": "AI latest", "limit": 3})
    assert result["provider"] == "bing-rss"
