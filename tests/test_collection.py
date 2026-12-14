"""
수집 단계 테스트: 한국 매체 제외, Bing 파싱, 최근 기사 검색, AI 응답 읽기
실행: python -m pytest tests/ -v
"""

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from datetime import datetime, timedelta, timezone
import fetch_news as fn

KST = timezone(timedelta(hours=9))


# ── 한국 매체 제외 · Bing 파싱 · 날짜 연산자 · AI 응답 ─────────────────────────

def _recent_pub():
    from email.utils import format_datetime
    return format_datetime(datetime.now(timezone.utc) - timedelta(hours=1))


def test_korean_media_detection():
    assert fn.is_korean_media("https://www.businesskorea.co.kr/news/1") is True
    assert fn.is_korean_media("https://biz.chosun.com/it/1") is True
    assert fn.is_korean_media("https://newsfield.net/a") is True
    assert fn.is_korean_media("https://en.fnnews.com/a") is True
    assert fn.is_korean_media("https://example.com/a", media="뉴스필드") is True
    assert fn.is_korean_media("https://example.com/a", media="The Korea Herald") is True
    assert fn.is_korean_media("https://news.google.com/rss/articles/X",
                              source_url="https://www.mt.co.kr") is True
    assert fn.is_korean_media("https://www.theverge.com/a", media="The Verge") is False
    assert fn.is_korean_media("https://www.news18.com/a", media="News18") is False


def test_google_item_from_korean_source_dropped():
    fn._SINCE = datetime.now(KST) - timedelta(hours=24)
    rss = f"""<?xml version="1.0"?>
    <rss><channel>
      <item>
        <title>Samsung Bespoke AI fridge hits shelves</title>
        <link>https://news.google.com/rss/articles/CBMiAAA?oc=5</link>
        <pubDate>{_recent_pub()}</pubDate>
        <source url="https://www.businesskorea.co.kr">Businesskorea</source>
      </item>
      <item>
        <title>Samsung Bespoke AI fridge review</title>
        <link>https://news.google.com/rss/articles/CBMiBBB?oc=5</link>
        <pubDate>{_recent_pub()}</pubDate>
        <source url="https://www.theverge.com">The Verge</source>
      </item>
    </channel></rss>""".encode()
    arts = fn.parse_rss_items(rss, "Samsung DA", "")
    assert [a["media"] for a in arts] == ["The Verge"]
    assert arts[0]["source_url"] == "https://www.theverge.com"


def test_bing_namespaced_source_and_real_url():
    """Bing의 <News:Source>를 읽고 apiclick 링크에서 원문 주소를 꺼낸다."""
    fn._SINCE = datetime.now(KST) - timedelta(hours=24)
    ns = "https://www.bing.com/news/search?q=x&amp;format=rss"
    def item(title, target, source):
        return f"""<item><title>{title}</title>
        <link>http://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;url={target}&amp;c=1</link>
        <pubDate>{_recent_pub()}</pubDate><News:Source>{source}</News:Source></item>"""
    rss = f"""<?xml version="1.0"?>
    <rss xmlns:News="{ns}" version="2.0"><channel>
      {item("Samsung KitchenFit fridge", "https%3a%2f%2fwww.digitaltrends.com%2fhome%2ffridge%2f", "Digital Trends")}
      {item("Samsung appliances on MSN", "https%3a%2f%2fwww.msn.com%2fen-us%2fa", "XDA on MSN")}
      {item("Samsung HBM share", "https%3a%2f%2fwww.businesskorea.co.kr%2fnews%2f1", "BusinessKorea")}
    </channel></rss>""".encode()
    arts = fn.parse_rss_items(rss, "Samsung DA", "Bing News")
    assert len(arts) == 1
    assert arts[0]["media"] == "Digital Trends"
    assert arts[0]["url"] == "https://www.digitaltrends.com/home/fridge/"


def test_filter_after_resolve_drops_korean_and_blocked():
    arts = [
        {"url": "https://www.mt.co.kr/a", "media": "Money Today"},
        {"url": "https://shopping.yahoo.com/a", "media": "Yahoo"},
        {"url": "https://www.theverge.com/a", "media": "The Verge"},
    ]
    kept, korean, blocked = fn.filter_blocked_after_resolve(arts)
    assert [a["media"] for a in kept] == ["The Verge"]
    assert (korean, blocked) == (1, 1)


def test_queries_ask_for_recent_items(monkeypatch):
    fn._SINCE = datetime.now(KST) - timedelta(hours=72)
    seen = []
    class R:
        content = b"<rss><channel></channel></rss>"
        def raise_for_status(self): pass
    monkeypatch.setattr(fn.requests, "get", lambda url, **k: seen.append(url) or R())
    fn.fetch_google("samsung bespoke", "Samsung DA")
    fn.fetch_bing("samsung bespoke", "Samsung DA")
    assert "when%3A3d" in seen[0]
    assert "qft=interval%3D%228%22" in seen[1]


def test_ai_text_skips_thinking_block():
    class B:
        def __init__(self, t, text=None):
            self.type = t
            if text is not None:
                self.text = text
    class Resp:
        content = [B("thinking"), B("text", ' {"samsung": [0]} ')]
    assert fn._ai_text(Resp()) == '{"samsung": [0]}'
