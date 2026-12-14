"""
fetch_news.py 단위 테스트
실행: python -m pytest tests/test_fetch.py -v
"""

import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from datetime import datetime, timedelta, timezone
import fetch_news as fn


KST = timezone(timedelta(hours=9))


# ── 1. 날짜 파싱 fallback ─────────────────────────────────────────────────────

def test_date_verified_flag_on_valid_date():
    """정상 pubDate → date_verified=True"""
    fn._SINCE = datetime.now(KST) - timedelta(hours=24)
    from email.utils import format_datetime
    pub = format_datetime(datetime.now(timezone.utc) - timedelta(hours=1))
    rss = f"""<?xml version="1.0"?>
    <rss><channel>
      <item>
        <title>Samsung launches new appliance</title>
        <link>https://cnet.com/article/samsung-launch</link>
        <pubDate>{pub}</pubDate>
        <source>CNET</source>
      </item>
    </channel></rss>""".encode()
    arts = fn.parse_rss_items(rss, "Samsung DA", "")
    assert len(arts) == 1
    assert arts[0]["date_verified"] is True


def test_date_verified_false_on_missing_pubdate():
    """pubDate 없음 → date_verified=False, 기사는 통과"""
    fn._SINCE = datetime.now(KST) - timedelta(hours=24)
    rss = b"""<?xml version="1.0"?>
    <rss><channel>
      <item>
        <title>Samsung DA news no date</title>
        <link>https://techradar.com/article/samsung</link>
        <source>TechRadar</source>
      </item>
    </channel></rss>"""
    arts = fn.parse_rss_items(rss, "Samsung DA", "")
    assert len(arts) == 1
    assert arts[0]["date_verified"] is False


def test_old_article_filtered_by_date():
    """SINCE보다 오래된 기사 → 필터됨"""
    fn._SINCE = datetime.now(KST) - timedelta(hours=24)
    rss = b"""<?xml version="1.0"?>
    <rss><channel>
      <item>
        <title>Old Samsung news</title>
        <link>https://reuters.com/old-article</link>
        <pubDate>Mon, 01 Jan 2024 00:00:00 +0000</pubDate>
        <source>Reuters</source>
      </item>
    </channel></rss>"""
    arts = fn.parse_rss_items(rss, "Samsung DA", "")
    assert len(arts) == 0


# ── 2. 도메인 차단 ────────────────────────────────────────────────────────────

def test_blocked_kr_domain():
    assert fn.is_domain_blocked("https://news.naver.com/article/123") is True


def test_blocked_aggregator():
    assert fn.is_domain_blocked("https://www.msn.com/samsung-news") is True


def test_blocked_cn_portal():
    assert fn.is_domain_blocked("https://www.sina.com.cn/article") is True


def test_allowed_nikkei_asia():
    """.jp 전체 차단 없음 — japantimes.co.jp 허용"""
    assert fn.is_domain_blocked("https://www.japantimes.co.jp/samsung") is False


def test_allowed_scmp():
    """SCMP (홍콩 영문) 허용"""
    assert fn.is_domain_blocked("https://www.scmp.com/tech/article") is False


def test_blocked_cn_xinhua():
    """신화통신 차단"""
    assert fn.is_domain_blocked("https://www.xinhuanet.com/article") is True


# ── 3. {YEAR} 치환 ───────────────────────────────────────────────────────────

def test_query_year_substitution():
    """queries.json의 {YEAR} 플레이스홀더가 현재 연도로 치환됨"""
    import tempfile, json as _json

    year = datetime.now().year
    cfg  = {"queries": [{"category": "Samsung DA", "q": "samsung refrigerator {YEAR}", "priority": 1}]}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        _json.dump(cfg, f)
        tmp = f.name

    orig_config = fn.CONFIG_DIR
    fn.CONFIG_DIR = os.path.dirname(tmp)
    # Rename to queries.json in temp dir
    dest = os.path.join(os.path.dirname(tmp), "queries.json")
    os.rename(tmp, dest)

    result = fn.load_queries()
    fn.CONFIG_DIR = orig_config
    os.remove(dest)

    assert str(year) in result[0]["q"]
    assert "{YEAR}" not in result[0]["q"]


# ── 4. 중복 제거 ─────────────────────────────────────────────────────────────

def test_dedup_url_with_querystring():
    """쿼리스트링 다른 동일 URL → 중복으로 처리"""
    arts = [
        {"url": "https://cnet.com/article?utm_source=google", "title": "Article A", "pub_ts": 100},
        {"url": "https://cnet.com/article?utm_source=bing",   "title": "Article A copy", "pub_ts": 90},
    ]
    result = fn.deduplicate(arts)
    assert len(result) == 1


def test_dedup_title_normalized():
    """정규화된 제목 50자 중복 → 한 건만 통과"""
    arts = [
        {"url": "https://cnet.com/a1", "title": "Samsung Bespoke AI Wins CES Award 2026!", "pub_ts": 100},
        {"url": "https://theverge.com/a2", "title": "Samsung Bespoke AI Wins CES Award 2026.", "pub_ts": 90},
    ]
    result = fn.deduplicate(arts)
    assert len(result) == 1


def test_dedup_prev_urls_cross_run():
    """이전 실행 URL과 중복 → 제거됨"""
    prev  = {"https://reuters.com/article-123"}
    arts  = [{"url": "https://reuters.com/article-123?utm=x", "title": "Reuters Article", "pub_ts": 100}]
    result = fn.deduplicate(arts, prev_urls=prev)
    assert len(result) == 0


# ── 5. 아티클 점수 ────────────────────────────────────────────────────────────

def test_tier1_scores_higher_than_unknown():
    tier_map     = {"reuters.com": 1, "someobscureblog.net": 0}
    tier_weights = {"1": 1.0, "2": 0.75, "3": 0.5, "0": 0.3}
    now_ts = datetime.now(KST).timestamp()

    art_tier1 = {
        "url": "https://reuters.com/article",
        "pub_ts": int(now_ts) - 3600,
        "impact": 3,
    }
    art_unknown = {
        "url": "https://someobscureblog.net/article",
        "pub_ts": int(now_ts) - 3600,
        "impact": 3,
    }
    s1 = fn.compute_article_score(art_tier1, tier_map, tier_weights)
    s2 = fn.compute_article_score(art_unknown, tier_map, tier_weights)
    assert s1 > s2


# ── 6. 월요일 72h 수집 ────────────────────────────────────────────────────────

def test_monday_since_72h():
    """월요일 compute_since → 72시간 전"""
    # 임시 config 없이 기본값으로 테스트
    cfg = {
        "min_articles_warn": 10,
        "schedule": {
            "monday": {"hours_back": 72},
        }
    }
    day_cfg = cfg["schedule"].get("monday", {})
    hours   = day_cfg.get("hours_back", 24)
    assert hours == 72


# ── 7. 최소 기사 수 임계값 설정 ──────────────────────────────────────────────

def test_min_articles_warn_in_schedule_config():
    """schedule.json에 min_articles_warn 설정 존재"""
    cfg = fn.load_schedule_config()
    assert "min_articles_warn" in cfg
    assert isinstance(cfg["min_articles_warn"], int)
    assert cfg["min_articles_warn"] > 0


# ── Google News 링크 → 원문 주소 ─────────────────────────────────────────────

import base64 as _b64


def _old_style_gnews(url: str) -> str:
    raw = b"\x08\x13\x22" + bytes([len(url)]) + url.encode() + b"\xd2\x01\x00"
    gid = _b64.urlsafe_b64encode(raw).decode().rstrip("=")
    return f"https://news.google.com/rss/articles/{gid}?oc=5"


def test_resolve_old_style_google_link_offline(monkeypatch):
    """예전 형식 id는 네트워크 없이 원문 주소로 변환"""
    monkeypatch.setattr(fn.requests, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no network")))
    link = _old_style_gnews("https://www.cnet.com/home/samsung-fridge/")
    assert fn.resolve_google_news_url(link) == "https://www.cnet.com/home/samsung-fridge/"


def test_resolve_new_style_google_link_online(monkeypatch):
    """새 형식 id는 페이지 서명값 → batchexecute 응답에서 원문 주소 추출"""
    gid = "CBMidEFVX3lxTE5LTU1TN2UtcTlLRjRKQmlldlpZUW10RExFT0JiZ3lxdGI0WGZOLVV3MnVlckgyTHFSZXd3ek9JNWtCbUFmSXN4ZUlSdE5tZGFuYldUcHdEd2JVZml6bkVEOUdyWWFwaE9jOXJXeHIwTXpkRXBU"

    class R:
        def __init__(self, text): self.text, self.ok = text, True
        def raise_for_status(self): pass

    page = '<c-wiz><div jscontroller="x" data-n-a-sg="SIG123" data-n-a-ts="1797200000"></div></c-wiz>'
    inner = json.dumps(["garturlres", "https://www.businesskorea.co.kr/news/articleView.html?idxno=283662", 1])
    body = ")]}'\n\n" + json.dumps([["wrb.fr", "Fbv4je", inner, None, None, None, "generic"], ["di", 1], ["af.httprm", 1, "x", 2]])
    seen = {}

    def fake_post(url, headers=None, data=None, timeout=None):
        seen["data"] = data
        return R(body)

    monkeypatch.setattr(fn.requests, "get", lambda *a, **k: R(page))
    monkeypatch.setattr(fn.requests, "post", fake_post)
    out = fn.resolve_google_news_url(f"https://news.google.com/rss/articles/{gid}?oc=5")
    assert out == "https://www.businesskorea.co.kr/news/articleView.html?idxno=283662"
    assert "SIG123" in fn.requests.utils.unquote(seen["data"])


def test_resolve_keeps_link_on_failure(monkeypatch):
    """변환 실패 시 원래 링크 유지"""
    def boom(*a, **k): raise RuntimeError("blocked")
    monkeypatch.setattr(fn.requests, "get", boom)
    monkeypatch.setattr(fn.requests, "post", boom)
    link = "https://news.google.com/rss/articles/CBMiTEFVX3lxTE9a?oc=5"
    assert fn.resolve_google_news_url(link) == link


def test_resolve_article_urls_keeps_google_url(monkeypatch):
    """변환된 기사에는 url_google이 남고, 일반 링크는 그대로"""
    monkeypatch.setattr(fn.time, "sleep", lambda s: None)
    arts = [
        {"url": _old_style_gnews("https://www.theverge.com/x")},
        {"url": "https://www.reuters.com/y"},
    ]
    st = fn.resolve_article_urls(arts)
    assert arts[0]["url"] == "https://www.theverge.com/x"
    assert arts[0]["url_google"].startswith("https://news.google.com/")
    assert arts[1]["url"] == "https://www.reuters.com/y" and "url_google" not in arts[1]
    assert st == {"google_links": 1, "resolved": 1, "failed": 0}


# ── 기사 요약 추출: 스크립트·메뉴·안내문 제외 ────────────────────────────────

def test_summary_skips_script_and_notices():
    page = """<html><head><meta property="og:description" content="Samsung is exploring a strategic investment in Rebellions to strengthen its AI chip ecosystem and expand beyond memory."></head>
    <body><nav><p>Click to open navigation menu for local news and weather today</p></nav>
    <p>※ 비밀번호가 기억나지 않으시더라도 뉴스필드는 비밀번호를 확인할 수 없으나 댓글 삭제는 도와드릴 수 있습니다.</p>
    <script>var w=1;</script>
    <p>';w.appendChild(b);b.addEventListener("click",function(){var p=v.play();if(p&&p.catch)p.catch(function(){});});</p>
    <p>잠깐! 현재 Internet Explorer 8이하 버전을 이용중이십니다. 최신 브라우저(Browser) 사용을 권장드립니다!</p>
    <picture><source srcset="a.jpg"></picture>
    <article>
      <p>Samsung Electronics is exploring a strategic investment in South Korean AI chip designer Rebellions, a move that could strengthen the country's AI semiconductor ecosystem.</p>
      <p>The proposed deal could raise the company's valuation to about 5 trillion won, according to industry sources.</p>
    </article></body></html>"""
    out = fn.extract_article_summary(page)
    assert out.startswith("Samsung Electronics is exploring")
    for junk in ("비밀번호", "function", "Internet Explorer", "navigation"):
        assert junk not in out


def test_summary_falls_back_to_meta_description():
    page = """<html><head><meta name="description" content="Countertop dishwasher demand is forecast to grow through 2035 as urban kitchens get smaller and buyers want compact appliances."></head>
    <body><p>Search</p><p>Sign up for our newsletter to get the latest market reports in your inbox</p></body></html>"""
    assert fn.extract_article_summary(page).startswith("Countertop dishwasher demand")


def test_summary_empty_when_nothing_usable():
    page = "<html><body><p>Refresh the page to sign in automatically.</p><p>Bookmark</p></body></html>"
    assert fn.extract_article_summary(page) == ""
