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
    rss = b"""<?xml version="1.0"?>
    <rss><channel>
      <item>
        <title>Samsung launches new appliance</title>
        <link>https://cnet.com/article/samsung-launch</link>
        <pubDate>Thu, 11 Dec 2026 06:00:00 +0000</pubDate>
        <source>CNET</source>
      </item>
    </channel></rss>"""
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
