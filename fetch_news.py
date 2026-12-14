"""
Samsung DA Strategy Briefing — News Fetcher v6
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
수집: Google News RSS + Bing News RSS (다국어 locale 지원)
선별: Claude Haiku (Selector)
번역: Google Translate 비공식 API (무료, 키 없음)
분석: Claude Haiku (Writer — 선택 기사만)
Takeaways: 규칙 기반

config/queries.json     — 검색 쿼리 목록 ({YEAR} 플레이스홀더)
config/media_tiers.json — 탑티어 매체 도메인·가중치
config/schedule.json    — 요일별 수집 시간 범위
rules.json              — AI Selector 프롬프트·선택 개수

의존성: requests, anthropic (optional)
"""

import os, json, sys, time, re, html, base64
from urllib.parse import urlsplit
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as _FutTimeout
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from curate import (
    load_guideline, load_key_media, build_reading_list, mark_articles, curated_pool,
    selected_urls, is_unresolved, looks_excluded, drop_off_scope, drop_same_issue, samsung_rank, body_ok, is_key_media, DEFAULT_CURATED_COUNT, MIN_GUIDELINE_SCORE,
)

try:
    import anthropic as _anthropic
    _AI_CLIENT = _anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))
    _AI_AVAILABLE = bool(os.environ.get("ANTHROPIC_API_KEY"))
except Exception:
    _AI_CLIENT = None
    _AI_AVAILABLE = False

DATA_DIR   = "data"
CONFIG_DIR = "config"
RULES_FILE = "rules.json"

KST       = timezone(timedelta(hours=9))
NOW       = datetime.now(KST)
TODAY_STR = NOW.strftime("%Y-%m-%d")

# 모듈 레벨 — compute_since() 호출 후 main()에서 갱신됨
_SINCE: datetime = NOW - timedelta(hours=24)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

# locale → Google/Bing 파라미터 매핑
LOCALE_MAP = {
    "en-US": {"google_ceid": "US:en", "google_hl": "en-US", "bing_mkt": "en-US"},
    "en-GB": {"google_ceid": "GB:en", "google_hl": "en-GB", "bing_mkt": "en-GB"},
    "de-DE": {"google_ceid": "DE:de", "google_hl": "de",    "bing_mkt": "de-DE"},
    "fr-FR": {"google_ceid": "FR:fr", "google_hl": "fr",    "bing_mkt": "fr-FR"},
}


# ── 설정 로드 ─────────────────────────────────────────────────────────────────

def _load_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def load_schedule_config() -> dict:
    return _load_json(os.path.join(CONFIG_DIR, "schedule.json"), {
        "min_articles_warn": 10,
        "schedule": {
            "monday":    {"hours_back": 72},
            "tuesday":   {"hours_back": 24},
            "wednesday": {"hours_back": 24},
            "thursday":  {"hours_back": 24},
            "friday":    {"hours_back": 24},
            "saturday":  {"hours_back": 0, "skip": True},
            "sunday":    {"hours_back": 0, "skip": True},
        }
    })


def compute_since(now: datetime) -> datetime:
    global _SINCE
    cfg      = load_schedule_config()
    day_name = now.strftime("%A").lower()
    day_cfg  = cfg.get("schedule", {}).get(day_name, {"hours_back": 24})

    if day_cfg.get("skip", False):
        print(f"[SKIP] {day_name.capitalize()} — 수집 스케줄 없음. 종료합니다.")
        sys.exit(0)

    hours  = day_cfg.get("hours_back", 24)
    _SINCE = now - timedelta(hours=hours)
    # Recover missed runs using the latest persisted successful collection.
    # Ignore empty/failed collections and future timestamps.
    if os.path.isdir(DATA_DIR):
        for name in sorted(os.listdir(DATA_DIR), reverse=True):
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", name):
                continue
            previous = _load_json(os.path.join(DATA_DIR, name), {})
            if not previous.get("articles"):
                continue
            try:
                last = datetime.fromisoformat(previous["generated_at"])
                if last.tzinfo is None or last >= now:
                    continue
                _SINCE = min(_SINCE, last)
                break
            except (KeyError, ValueError, TypeError):
                continue
    hours = int((now - _SINCE).total_seconds() / 3600)
    note   = day_cfg.get("note", "")
    print(f"[Schedule] {day_name.capitalize()} → 최근 {hours}h 수집"
          f"  ({_SINCE.strftime('%Y-%m-%d %H:%M KST')} 이후)"
          + (f"  [{note}]" if note else ""))
    return _SINCE


def load_queries() -> list:
    cfg  = _load_json(os.path.join(CONFIG_DIR, "queries.json"), {"queries": []})
    year = NOW.year
    result = []
    for q in cfg.get("queries", []):
        entry = dict(q)
        entry["q"] = entry["q"].replace("{YEAR}", str(year))
        result.append(entry)
    if not result:
        result = _fallback_queries(year)
    return result


def load_media_tiers() -> tuple:
    """(tier_map: {domain: int}, tier_weights: {str: float}) 반환"""
    cfg = _load_json(os.path.join(CONFIG_DIR, "media_tiers.json"), {
        "tiers": {}, "tier_weights": {"1": 1.0, "2": 0.75, "3": 0.5, "0": 0.3}
    })
    tier_map = {}
    for tier_num, tier_data in cfg.get("tiers", {}).items():
        for domain in tier_data.get("domains", []):
            tier_map[domain.lower()] = int(tier_num)
    weights = {str(k): float(v) for k, v in cfg.get("tier_weights", {}).items()}
    return tier_map, weights


def load_rules() -> dict:
    default = {
        "selection_prompt": (
            "당신은 삼성전자 DA(가전) 사업부 전략 담당자를 위한 뉴스 큐레이터입니다.\n"
            "삼성 직접 관련 기사와 경쟁사/시장 중요 기사를 선별하세요."
        ),
        "samsung_count": 3,
        "external_count": 2,
        "briefing_max": 5,
        "curated_count": DEFAULT_CURATED_COUNT,
    }
    return {**default, **_load_json(RULES_FILE, {})}


# ── 차단 목록 ─────────────────────────────────────────────────────────────────

BLOCKED_KR = (
    ".co.kr", "naver.", "daum.", "chosun.", "joongang.", "yonhap",
    "koreatimes", "koreaherald",
)

BLOCKED_AGGREGATORS = (
    "msn.com", "aol.com", "yahoo.com", "flipboard.com",
    "smartnews.com", "ground.news", "newsnow.co.uk",
)

# 중국 관영/포털 도메인 (.cn 전체 차단 제거 → 개별 지정)
BLOCKED_CN = (
    "xinhuanet.com", "people.com.cn", "chinadaily.com.cn",
    "sina.com.cn", "qq.com", "weibo.com", "163.com", "sohu.com",
    "huanqiu.com", "globaltimes.cn",
)

BLOCKED_MEDIA_NAMES = {
    "aol", "msn", "yahoo news", "yahoo finance", "flipboard",
    "smartnews", "ground news", "newsnow", "alltop", "feedly",
    "pocketworthy", "upworthy", "buzzfeed", "patch",
    "dailymotion", "dailymail", "the mirror", "the sun",
    "bing news", "google news",
}

OFF_TOPIC_KEYWORDS = (
    "air fryer", "airfryer", "ninja", "instant pot", "instant vortex",
    "cosori", "philips airfryer", "gourmia", "actifry",
    "coffee maker", "coffee machine", "espresso", "keurig", "nespresso",
    "toaster",
    "blender", "juicer", "food processor",
    "lawnmower", "lawn mower", "chainsaw",
    "power tool", "drill",
)

_ALL_BLOCKED = BLOCKED_KR + BLOCKED_AGGREGATORS + BLOCKED_CN


def is_domain_blocked(url: str) -> bool:
    u = url.lower()
    return any(bd in u for bd in _ALL_BLOCKED)


# 한국 매체 — 뉴스레터에서 제외 (한국 매체 기사는 따로 뽑지 않음)
# 도메인은 호스트 끝부분으로 비교한다. .kr 도메인은 전부 한국 매체로 본다.
KOREAN_DOMAINS = (
    "chosun.com", "joins.com", "donga.com", "dongascience.com",
    "hankyung.com", "kedglobal.com", "sedaily.com", "fnnews.com",
    "heraldcorp.com", "koreaherald.com", "etnews.com", "newsis.com",
    "inews24.com", "ajupress.com", "ajunews.com", "koreabizwire.com",
    "hankookilbo.com", "segye.com", "newspim.com", "ohmynews.com",
    "pressian.com", "newsfield.net", "theggnews.com", "arirang.com",
    "naver.com", "daum.net",
)

# 영문 이름으로 나오는 한국 매체 (소문자, 부분 일치)
KOREAN_MEDIA_NAMES = (
    "korea", "chosun", "joongang", "yonhap", "hankyoreh", "hankook",
    "maeil business", "dong-a", "donga", "kedglobal", "seoul economic",
    "aju press", "the elec", "etnews", "newsis",
    "money today", "asia economy", "herald business", "arirang",
)

_HANGUL_RE = re.compile("[가-힣]")


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except Exception:
        return ""


def is_korean_media(url: str = "", media: str = "", source_url: str = "") -> bool:
    """기사 주소, 매체 주소, 매체 이름 중 하나라도 한국 매체로 보이면 True."""
    for u in (url, source_url):
        h = _host(u)
        if not h:
            continue
        if h.endswith(".kr"):
            return True
        if any(h == d or h.endswith("." + d) for d in KOREAN_DOMAINS):
            return True
    name = (media or "").strip().lower()
    if name:
        if _HANGUL_RE.search(name):
            return True
        if any(k in name for k in KOREAN_MEDIA_NAMES):
            return True
    return False


def filter_blocked_after_resolve(articles: list) -> tuple:
    """원문 주소로 바꾼 뒤 다시 거른다. (남은 기사, 한국 매체 제외 수, 차단 도메인 제외 수)"""
    kept, korean, blocked = [], 0, 0
    for a in articles:
        url = a.get("url", "")
        if is_korean_media(url, a.get("media", ""), a.get("source_url", "")):
            korean += 1
            continue
        if is_domain_blocked(url):
            blocked += 1
            continue
        kept.append(a)
    return kept, korean, blocked


# ── 헬퍼 ─────────────────────────────────────────────────────────────────────

RISK_KEYWORDS = ["recall", "lawsuit", "fine", "ban", "drop", "decline", "cut",
                 "loss", "concern", "fail", "shortage", "penalty"]
OPP_KEYWORDS  = ["launch", "new", "release", "award", "win", "growth", "rise",
                 "record", "expand", "partner", "unveil", "invest", "billion"]


def auto_tags(title: str, category: str) -> list:
    t = title.lower()
    tags = []
    if any(k in t for k in RISK_KEYWORDS): tags.append("risk")
    if any(k in t for k in OPP_KEYWORDS):  tags.append("opp")
    if category == "Competitor Analysis":   tags.append("watch")
    return tags or ["watch"]


def auto_impact(title: str, category: str) -> int:
    t = title.lower()
    if any(k in t for k in ["recall", "lawsuit", "ban", "billion", "record"]): return 5
    if any(k in t for k in ["launch", "release", "new", "award", "expand"]):   return 4
    if category in ("Samsung Bespoke", "Samsung Jet Bot", "Samsung DA"):        return 4
    return 3


def format_time(dt: datetime) -> str:
    diff  = NOW - dt
    hours = int(diff.total_seconds() / 3600)
    if hours < 1:    return "Just now"
    elif hours < 24: return f"{hours}h ago"
    elif hours < 48: return "1d ago"
    else:            return dt.strftime("%b %d")


def get_domain_tier(url: str, tier_map: dict) -> int:
    u = url.lower()
    for domain, tier in tier_map.items():
        if domain in u:
            return tier
    return 0


def compute_article_score(article: dict, tier_map: dict, tier_weights: dict) -> float:
    tier   = get_domain_tier(article.get("url", ""), tier_map)
    tier_w = float(tier_weights.get(str(tier), tier_weights.get("0", 0.3)))
    media_s = tier_w * 40.0

    pub_ts = article.get("pub_ts", 0)
    if pub_ts > 0:
        age_h = (NOW.timestamp() - pub_ts) / 3600
        if age_h <= 6:    recency_s = 30.0
        elif age_h <= 24: recency_s = 22.0
        elif age_h <= 48: recency_s = 12.0
        else:              recency_s = 5.0
    else:
        recency_s = 5.0

    impact_s = (article.get("impact", 3) / 5.0) * 30.0
    return round(media_s + recency_s + impact_s, 2)


# ── RSS 파싱 ──────────────────────────────────────────────────────────────────

def parse_rss_items(content: bytes, category: str, source_fallback: str) -> list:
    articles = []
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return []

    for item in root.findall(".//item"):
        title_el   = item.find("title")
        link_el    = item.find("link")
        pubdate_el = item.find("pubDate")
        desc_el    = item.find("description")
        # Google은 <source url=...>, Bing은 네임스페이스가 붙은 <News:Source>
        source_el  = None
        for child in item:
            if child.tag.split("}")[-1].lower() == "source":
                source_el = child
                break
        source_url = source_el.get("url", "") if source_el is not None else ""

        title   = html.unescape(title_el.text or "")  if title_el   is not None else ""
        link    = link_el.text                         if link_el    is not None else ""
        pubdate = pubdate_el.text                      if pubdate_el is not None else ""
        media   = (
            (source_el.text.strip() if source_el is not None and source_el.text else "")
            or source_fallback
        )
        desc    = html.unescape(desc_el.text or "")   if desc_el    is not None else ""

        if not title or not link:
            continue

        # Bing apiclick 링크(url=…)에서 원문 주소 추출 — Google News 링크는 resolve_article_urls()에서 처리
        real_url = link
        m = re.search(r'[?&]url=([^&]+)', link)
        if m:
            real_url = requests.utils.unquote(m.group(1))

        if is_domain_blocked(real_url):
            continue
        if is_korean_media(real_url, media, source_url):
            continue
        if media.lower().strip() in BLOCKED_MEDIA_NAMES:
            continue

        title_lower = title.lower()
        if any(kw in title_lower for kw in OFF_TOPIC_KEYWORDS):
            continue

        time_str      = "Today"
        pub_ts        = 0
        date_verified = False

        if pubdate:
            try:
                pub_dt = parsedate_to_datetime(pubdate).astimezone(KST)
                if pub_dt < _SINCE:
                    continue
                time_str      = format_time(pub_dt)
                pub_ts        = int(pub_dt.timestamp())
                date_verified = True
            except Exception:
                pass  # date_verified=False, 필터 미적용 (날짜 불명 기사 보존)

        # RSS description 정제 (제목과 중복 제외)
        desc_clean = re.sub(r'<[^>]+>', '', desc).strip() if desc else ""
        summary_kr = ""
        if desc_clean and len(desc_clean) > 60:
            norm_title = re.sub(r'[^a-z0-9]', '', title.lower())[:30]
            norm_desc  = re.sub(r'[^a-z0-9]', '', desc_clean.lower())
            if norm_title not in norm_desc:
                summary_kr = desc_clean[:200]

        articles.append({
            "category":               category,
            "title":                  title,
            "title_original":         title,
            "media":                  media,
            "url":                    real_url,
            "source_url":             source_url,
            "time":                   time_str,
            "pub_ts":                 pub_ts,
            "date_verified":          date_verified,
            "summary_kr":             summary_kr,
            "strategic_implications": "",
            "impact":                 auto_impact(title, category),
            "tags":                   auto_tags(title, category),
            "article_score":          0.0,
        })

    return articles


# ── Google News 링크 → 원문 기사 주소 변환 ─────────────────────────────────────
# Google News RSS는 기사 주소 대신 news.google.com/rss/articles/<id> 중간 링크를 준다.
# 이 링크는 구글 페이지의 스크립트가 원문으로 넘겨줘야 열리기 때문에, 휴대폰·앱 내
# 브라우저·회사망 등에서는 넘어가지 않을 수 있다. 수집 단계에서 원문 주소로 바꿔 저장한다.

_GNEWS_ID_RE = re.compile(r'^https?://news\.google\.com/(?:rss/)?articles/([A-Za-z0-9_\-]+)')
_GNEWS_BATCH_URL = "https://news.google.com/_/DotsSplashUi/data/batchexecute"


def _gnews_id(url: str) -> str:
    m = _GNEWS_ID_RE.match(url or "")
    return m.group(1) if m else ""


def _gnews_decode_offline(gid: str) -> str:
    """예전 형식 id는 base64 안에 원문 주소가 그대로 들어 있다."""
    try:
        raw = base64.urlsafe_b64decode(gid + "=" * (-len(gid) % 4))
    except Exception:
        return ""
    m = re.search(rb'https?://[\x21-\x7e]+', raw)
    return m.group(0).decode("ascii") if m else ""


def _gnews_decode_online(gid: str) -> str:
    """새 형식 id(AU_yqL…)는 구글 페이지의 서명값으로 batchexecute에 물어봐야 한다."""
    page = None
    for base in ("https://news.google.com/articles/", "https://news.google.com/rss/articles/"):
        try:
            r = requests.get(base + gid, headers=HEADERS, timeout=10)
            if r.ok and "data-n-a-sg" in r.text:
                page = r.text
                break
        except Exception:
            continue
    if not page:
        return ""
    sg = re.search(r'data-n-a-sg="([^"]+)"', page)
    ts = re.search(r'data-n-a-ts="([^"]+)"', page)
    if not sg or not ts:
        return ""
    inner = (
        '["garturlreq",[["X","X",["X","X"],null,null,1,1,"US:en",null,1,null,null,'
        'null,null,null,0,1],"X","X",1,[1,1,1],1,1,null,0,0,null,0],'
        f'"{gid}",{ts.group(1)},"{sg.group(1)}"]'
    )
    payload = json.dumps([[["Fbv4je", inner]]])
    try:
        r = requests.post(
            _GNEWS_BATCH_URL,
            headers={**HEADERS,
                     "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"},
            data="f.req=" + requests.utils.quote(payload),
            timeout=10,
        )
        r.raise_for_status()
        chunk = json.loads(r.text.split("\n\n")[1])[:-2]
        url = json.loads(chunk[0][2])[1]
        return url if isinstance(url, str) and url.startswith("http") else ""
    except Exception:
        return ""


def resolve_google_news_url(url: str) -> str:
    """Google News 중간 링크면 원문 주소를, 아니면(또는 실패하면) 받은 주소를 그대로 반환."""
    gid = _gnews_id(url)
    if not gid:
        return url
    return _gnews_decode_offline(gid) or _gnews_decode_online(gid) or url


def resolve_article_urls(articles: list, time_budget_s: float = 600.0) -> dict:
    """기사 목록의 Google News 링크를 원문 주소로 바꾼다. 원래 링크는 url_google에 보관.

    링크 하나에 약 0.8초가 걸린다. 수집량이 늘어 링크가 300~400개가 되므로 10분까지 쓴다.
    """
    stats = {"google_links": 0, "resolved": 0, "failed": 0}
    started = time.time()
    for a in articles:
        url = a.get("url", "")
        if not _gnews_id(url):
            continue
        stats["google_links"] += 1
        if time.time() - started > time_budget_s:
            stats["failed"] += 1
            continue
        real = resolve_google_news_url(url)
        if real != url:
            a["url_google"] = url
            a["url"]        = real
            stats["resolved"] += 1
        else:
            stats["failed"] += 1
        time.sleep(0.3)
    return stats


# ── 수집 함수 ─────────────────────────────────────────────────────────────────

def _recent_days() -> int:
    """수집 범위(_SINCE~지금)를 일 단위로 올림. 최소 1일."""
    hours = (datetime.now(KST) - _SINCE).total_seconds() / 3600
    return max(1, int(-(-round(hours, 1) // 24)))


def fetch_google(query: str, category: str, locale: str = "en-US") -> tuple:
    """(articles: list, success: bool) 반환"""
    loc     = LOCALE_MAP.get(locale, LOCALE_MAP["en-US"])
    ceid    = loc["google_ceid"]
    hl      = loc["google_hl"]
    country = ceid.split(":")[0]
    # when:Nd — 최근 기사만 받도록 (기본 검색은 오래된 기사가 섞여 날짜 필터에서 대부분 버려짐)
    q_enc   = requests.utils.quote(f"{query} when:{_recent_days()}d")
    url     = f"https://news.google.com/rss/search?q={q_enc}&hl={hl}&gl={country}&ceid={ceid}"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        return parse_rss_items(resp.content, category, ""), True
    except Exception as e:
        print(f"    [Google/{locale}] ✗ {e}")
        return [], False


def fetch_bing(query: str, category: str, locale: str = "en-US") -> tuple:
    """(articles: list, success: bool) 반환"""
    loc   = LOCALE_MAP.get(locale, LOCALE_MAP["en-US"])
    mkt   = loc["bing_mkt"]
    q_enc = requests.utils.quote(query)
    # interval "7" = 지난 24시간, "8" = 지난 1주일 (오래된 기사가 섞이지 않도록)
    interval = "7" if _recent_days() <= 1 else "8"
    qft      = requests.utils.quote(f'interval="{interval}"')
    url   = f"https://www.bing.com/news/search?q={q_enc}&format=rss&mkt={mkt}&qft={qft}"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        return parse_rss_items(resp.content, category, "Bing News"), True
    except Exception as e:
        print(f"    [Bing/{locale}] ✗ {e}")
        return [], False


# ── 중복 제거 ─────────────────────────────────────────────────────────────────

def load_previous_urls(hours_back: int) -> set:
    """직전 수집 범위에 해당하는 날짜들의 URL 집합 반환 — 실행 간 중복 제거"""
    days_back = max(1, (hours_back // 24) + 1)
    urls = set()
    for i in range(1, days_back + 1):
        date = (NOW - timedelta(days=i)).strftime("%Y-%m-%d")
        path = os.path.join(DATA_DIR, f"{date}.json")
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                for a in data.get("articles", []):
                    for key in ("url", "url_google"):
                        u = re.sub(r'\?.*$', '', a.get(key, "")).rstrip("/").lower()
                        if u:
                            urls.add(u)
            except Exception:
                pass
    return urls


def deduplicate(articles: list, prev_urls: set = None) -> list:
    seen_urls, seen_titles, unique = set(), set(), []
    if prev_urls is None:
        prev_urls = set()

    for a in articles:
        url   = re.sub(r'\?.*$', '', a.get("url", "")).rstrip("/").lower()
        title = re.sub(r'[^a-z0-9]', '', a.get("title", "").lower())[:50]

        if url and url in prev_urls:
            continue
        if url in seen_urls:
            continue
        if title and title in seen_titles:
            continue

        if url:   seen_urls.add(url)
        if title: seen_titles.add(title)
        unique.append(a)
    return unique


# ── 번역 ─────────────────────────────────────────────────────────────────────

def gtranslate(text: str) -> str:
    if not text or not text.strip():
        return text
    try:
        url    = "https://translate.googleapis.com/translate_a/single"
        params = {"client": "gtx", "sl": "auto", "tl": "ko", "dt": "t", "q": text}
        resp   = requests.get(url, params=params, headers=HEADERS, timeout=10)
        data   = resp.json()
        return "".join(seg[0] for seg in data[0] if seg[0])
    except Exception:
        return text


_SUMMARY_DROP_BLOCKS = re.compile(
    r'<(script|style|noscript|nav|header|footer|aside|form|button|figure|figcaption|svg|iframe)\b.*?</\1\s*>',
    re.DOTALL | re.IGNORECASE,
)
_SUMMARY_BOILERPLATE = (
    "cookie", "subscribe", "sign in", "sign up", "log in", "login", "newsletter",
    "advertisement", "©", "copyright", "all rights reserved", "internet explorer",
    "browser", "javascript", "navigation", "click here", "click to", "refresh",
    "bookmark", "commission", "affiliate", "why trust us", "read more", "share this",
    "password", "comment", "로그인", "비밀번호", "브라우저", "댓글", "구독", "무단 전재",
)


def _looks_like_prose(text: str) -> bool:
    """기사 문장처럼 보이는지: 코드·메뉴·안내문이 아닌 보통 문장."""
    if len(text) < 60:
        return False
    if re.search(r'[{};]|=>|function\s*\(|\w\(\)|\w+\.\w+\(', text):
        return False
    low = text.lower()
    if any(w in low for w in _SUMMARY_BOILERPLATE):
        return False
    letters = sum(ch.isalpha() for ch in text)
    if letters / max(len(text), 1) < 0.6:
        return False
    return len(text.split()) >= 8


def _meta_description(page: str) -> str:
    for prop in ("og:description", "description", "twitter:description"):
        m = (re.search(rf'<meta[^>]+(?:property|name)=["\']{prop}["\'][^>]*content=["\']([^"\']+)', page, re.I)
             or re.search(rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\']{prop}["\']', page, re.I))
        if m:
            text = html.unescape(m.group(1)).strip()
            if _looks_like_prose(text):
                return text
    return ""


def extract_article_summary(page: str, max_chars: int = 500) -> str:
    """기사 HTML에서 본문 앞부분(기본 최대 500자)을 뽑는다. 메뉴·스크립트·안내문은 제외."""
    page = re.sub(r'<!--.*?-->', '', page, flags=re.DOTALL)
    meta = _meta_description(page)
    body = _SUMMARY_DROP_BLOCKS.sub(' ', page)
    art  = re.search(r'<article\b.*?</article\s*>', body, re.DOTALL | re.IGNORECASE)
    scope = art.group(0) if art else body

    chunks = []
    for p in re.findall(r'<p(?:\s[^>]*)?>(.*?)</p\s*>', scope, re.DOTALL | re.IGNORECASE):
        text = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', p))).strip()
        if not _looks_like_prose(text):
            continue
        chunks.append(text)
        if sum(len(c) for c in chunks) >= max_chars:
            break
    result = " ".join(chunks)[:max_chars]
    if len(result) > 80:
        return result
    return meta[:max_chars] if len(meta) > 80 else ""


def fetch_article_summary(url: str) -> str:
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        return extract_article_summary(resp.text)
    except Exception:
        return ""


# ── 본문 확인 (지침 1장: 제목뿐 아니라 원문 본문을 확인해 판단) ─────────────────

BODY_CHARS = 800


def fetch_article_body(url: str) -> str:
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        return extract_article_summary(resp.text, BODY_CHARS)
    except Exception:
        return ""


def fetch_bodies(articles: list, limit: int = 260, workers: int = 8,
                 time_budget_s: float = 300.0) -> dict:
    """점수 상위 후보 기사의 본문 앞부분을 읽어 article["body_excerpt"] 에 넣는다.
    읽으려 했는데 못 읽은 기사는 빈 문자열("") → 지침 10장에 따라 선별에서 보류된다.
    원문 주소로 못 바꾼 링크와 제목만으로 제외 대상인 기사는 읽지 않는다."""
    cands = sorted(
        (a for a in articles if a.get("url") and not is_unresolved(a) and not looks_excluded(a)),
        key=lambda a: -(a.get("article_score") or 0),
    )[:limit]
    stats = {"attempted": len(cands), "ok": 0}
    if not cands:
        return stats
    pool = ThreadPoolExecutor(max_workers=workers)
    futs = {pool.submit(fetch_article_body, a["url"]): a for a in cands}
    try:
        for fut in as_completed(futs, timeout=time_budget_s):
            a = futs[fut]
            try:
                a["body_excerpt"] = fut.result() or ""
            except Exception:
                a["body_excerpt"] = ""
    except _FutTimeout:
        print(f"  [본문] 시간 한도 {int(time_budget_s)}초 도달 — 남은 기사는 본문 미확인")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    for a in cands:
        a.setdefault("body_excerpt", "")
    stats["ok"] = sum(1 for a in cands if a["body_excerpt"])
    # 대부분 못 읽었다면 기사 문제가 아니라 네트워크 문제일 가능성이 크다.
    # 이때는 못 읽은 기사를 '미확인'으로 되돌려, 선별이 통째로 비지 않게 한다.
    if stats["ok"] < 0.3 * stats["attempted"]:
        print(f"  [본문] {stats['attempted']}건 중 {stats['ok']}건만 읽힘 — 네트워크 문제로 보고 본문 없이도 후보로 둠")
        for a in cands:
            if not a["body_excerpt"]:
                del a["body_excerpt"]
        stats["network_fallback"] = True
    return stats


def _item_line(i: int, a: dict, body_chars: int = 300) -> str:
    body = (a.get("body_excerpt") or "").strip()
    head = f"{i}. [{a.get('category', '')}] {a.get('title_original') or a.get('title', '')} ({a.get('media', '')})"
    return head + (f"\n   본문: {body[:body_chars]}" if body else "\n   본문: (확인 안 됨)")


# ── AI: Selector ─────────────────────────────────────────────────────────────

def _ai_text(resp) -> str:
    """응답에서 text 블록만 모아 반환 (thinking 블록이 먼저 올 수 있음)."""
    return "".join(
        getattr(b, "text", "") for b in getattr(resp, "content", []) or []
        if getattr(b, "type", "") == "text"
    ).strip()


def select_articles_with_ai(articles: list, tier_map: dict, tier_weights: dict) -> dict:
    rules      = load_rules()
    samsung_n  = rules.get("samsung_count", 3)
    external_n = rules.get("external_count", 2)
    total_n    = int(rules.get("briefing_max", samsung_n + external_n))

    # score 계산 후 상위 100개를 AI에 전달
    for a in articles:
        a["article_score"] = compute_article_score(a, tier_map, tier_weights)

    # 지침 10장: 원문 확인이 안 되는 기사(구글 중간 주소로 남은 링크)는 보류,
    # 지침 5장: 할인·시장보고서 판매·생활 팁은 후보에서 뺀다
    # 지침 1·10장: 본문을 못 읽은 기사는 키미디어가 아니면 보류
    km = load_key_media()
    eligible = [a for a in articles if not is_unresolved(a) and not looks_excluded(a)
                and (body_ok(a) or is_key_media(a, km))]
    scored = sorted(eligible, key=lambda a: a["article_score"], reverse=True)
    top    = scored[:100]

    fb_samsung = drop_same_issue([a for a in top if samsung_rank(a) < 2])[:samsung_n]
    fallback = {
        "samsung":  fb_samsung,
        "external": drop_same_issue([a for a in top if samsung_rank(a) == 2], fb_samsung)[:max(0, min(external_n + samsung_n - len(fb_samsung), total_n - len(fb_samsung)))],
    }

    if not _AI_AVAILABLE or not top:
        return fallback

    items_text = "\n".join(_item_line(i, a) for i, a in enumerate(top))
    guide = load_guideline() or rules["selection_prompt"]
    prompt = (
        f"{guide}\n\n"
        "위 지침 7장(최종 선정 원칙)에 따라 오늘의 추천 브리핑 기사를 고르세요.\n"
        f"- 총 {total_n}건 이하(4~5건 목표).\n"
        f"- samsung: 삼성전자 생활가전 및 관계사(FläktGroup 등) 기사 최대 {samsung_n}건. "
        "2건 이상이 목표지만 중요도가 낮으면 억지로 채우지 마세요. 삼성전자 타 사업부(모바일·반도체·TV 등) 기사는 넣지 마세요.\n"
        "- external: 경쟁사, 시장, 소비자, HVAC, AI 이슈를 균형 있게.\n"
        "- 동일 이슈는 대표 기사 1건만. 지침 5장 제외 기준에 걸리는 기사, 광고·협찬성 기사는 고르지 마세요.\n"
        "- 제목만 보지 말고 각 기사의 '본문' 앞부분을 읽고 판단하세요. 본문이 제목과 맞지 않거나, "
        "본문이 '(확인 안 됨)'이라 사실을 확인할 수 없으면 고르지 마세요(지침 10장).\n\n"
        f"기사 목록 ({len(top)}건, score 기준 정렬):\n{items_text}\n\n"
        "반드시 아래 JSON 형식으로만 반환:\n"
        '{"samsung": [0, 3, 7], "external": [2, 5]}'
    )
    try:
        resp = _AI_CLIENT.messages.create(
            model="claude-haiku-5-5",
            max_tokens=400,
            # 짧은 JSON만 받으면 되므로 생각(thinking)은 끈다 — 켜 두면 max_tokens를 생각이 다 써 버림
            thinking={"type": "disabled"},
            messages=[{"role": "user", "content": prompt}],
        )
        raw = _ai_text(resp)
        m   = re.search(r'\{.*\}', raw, re.DOTALL)
        result   = json.loads(m.group(0)) if m else {}
        samsung  = [top[i] for i in result.get("samsung",  [])
                    if isinstance(i, int) and 0 <= i < len(top)][:samsung_n]
        external = [top[i] for i in result.get("external", [])
                    if isinstance(i, int) and 0 <= i < len(top) and top[i] not in samsung]
        # 같은 이슈는 대표 1건만 (AI가 겹쳐 고른 경우 대비)
        samsung  = drop_same_issue(samsung)
        external = drop_same_issue(external, samsung)
        external = external[:max(0, total_n - len(samsung))]
        if samsung or external:
            print(f"  ✅ Selector: 삼성 {len(samsung)}건, 외부 {len(external)}건 선택")
            return {"samsung": samsung, "external": external}
    except Exception as e:
        print(f"  [Selector] 오류: {e} — fallback 사용")

    return fallback


def select_curated_with_ai(articles: list, selected: dict, key_urls: list, n: int):
    """키미디어 밖에서 고를 선별 기사 URL 목록(약 n건)을 지침 6장 점수로 AI가 고른다.
    AI를 못 쓰거나 응답을 못 읽으면 None (→ 점수 규칙으로 대신 고름)."""
    if not _AI_AVAILABLE or n <= 0:
        return None
    pool = sorted(
        curated_pool(articles, set(key_urls) | set(selected_urls(selected))),
        key=lambda a: -(a.get("article_score") or 0),
    )[:150]
    if not pool:
        return []

    guide = load_guideline() or load_rules()["selection_prompt"]
    briefing = "\n".join(
        f"- {a.get('title_original') or a.get('title', '')}"
        for a in (selected.get("samsung") or []) + (selected.get("external") or [])
    ) or "- (없음)"
    items_text = "\n".join(_item_line(i, a) for i, a in enumerate(pool))
    prompt = (
        f"{guide}\n\n"
        "오늘 추천 브리핑으로 이미 고른 기사:\n"
        f"{briefing}\n\n"
        f"아래는 주요 매체(키미디어)를 뺀 나머지 기사입니다. 지침 6장 방식으로 각 기사를 100점 만점으로 "
        f"평가해 {MIN_GUIDELINE_SCORE}점 이상인 기사 중 최대 {n + 10}건을 점수가 높은 순으로 고르세요.\n"
        "- 추천 브리핑 기사와 같은 이슈, 서로 같은 이슈는 대표 1건만 (같은 투자·인수·실적 소식을 여러 매체가 쓴 경우 포함).\n"
        "- 지침 5장 제외 기준(할인·프로모션·캐시백·시즌 행사, 차별화 없는 제품 소개, 생활 팁, 시장보고서 판매, "
        "삼성전자 타 사업부 뉴스)과 광고·협찬·보도자료 전재 기사는 빼세요.\n"
        "- 반도체·메모리(HBM·DRAM 등), 스마트폰·모바일 기기, 가전·스마트홈과 무관한 일반 IT 보안 기사는 "
        "고르지 마세요. 데이터센터 냉각·HVAC·스마트홈처럼 생활가전 사업과 직접 닿는 경우만 예외입니다.\n"
        "- 제목만 보지 말고 각 기사의 '본문' 앞부분을 읽고 평가하세요. 본문이 제목과 맞지 않거나 "
        "광고·협찬·보도자료로 보이면 빼고, 본문으로도 판단이 애매하면 고르지 마세요(지침 10장).\n"
        "- 삼성전자 중대한 리스크(리콜, 소송, 보안 등)는 점수와 관계없이 포함하세요.\n\n"
        f"기사 목록 ({len(pool)}건):\n{items_text}\n\n"
        "반드시 아래 JSON 형식으로만 반환:\n"
        '{"picks": [{"i": 4, "score": 88}, {"i": 0, "score": 76}]}'
    )
    try:
        resp = _AI_CLIENT.messages.create(
            model="claude-haiku-5-5",
            max_tokens=1500,
            thinking={"type": "disabled"},
            messages=[{"role": "user", "content": prompt}],
        )
        raw = _ai_text(resp)
        m = re.search(r'\{.*\}', raw, re.DOTALL)
        picks_raw = json.loads(m.group(0)).get("picks", []) if m else None
        if picks_raw is None:
            raise ValueError("JSON 없음")
        urls, seen = [], set()
        for p in picks_raw:
            i, score = (p.get("i"), p.get("score")) if isinstance(p, dict) else (p, None)
            if not isinstance(i, int) or not 0 <= i < len(pool) or i in seen:
                continue
            if isinstance(score, (int, float)) and score < MIN_GUIDELINE_SCORE:
                continue
            seen.add(i)
            if isinstance(score, (int, float)):
                pool[i]["guideline_score"] = max(0, min(100, int(score)))
            urls.append(pool[i]["url"])
        # 같은 이슈를 뺄 여유로 n+10건까지 받고, 최종 n건은 build_reading_list 에서 자른다
        print(f"  ✅ Curator: 선별 후보 {len(urls[:n + 10])}건 (지침 점수 {MIN_GUIDELINE_SCORE}점 이상)")
        return urls[:n + 10]
    except Exception as e:
        print(f"  [Curator] 오류: {e} — 점수 규칙 사용")
        return None


# ── AI: Writer ────────────────────────────────────────────────────────────────

def enrich_selected_with_ai(articles: list) -> list:
    for i, a in enumerate(articles):
        try:
            original   = a.get("title_original") or a.get("title", "")
            translated = gtranslate(original)
            a["title"]          = translated
            a["title_original"] = original

            s = a.get("summary_kr", "").strip()
            if len(s) < 80:
                s = (a.get("body_excerpt") or "")[:500] or fetch_article_summary(a.get("url", ""))
            if s:
                a["summary_kr"] = gtranslate(s[:500])

            if _AI_AVAILABLE:
                prompt = (
                    f"기사: {a.get('title', '')}\n"
                    f"요약: {a.get('summary_kr', '')[:300]}\n\n"
                    "삼성전자 DA 사업부 전략 담당자 관점에서 이 기사의 전략적 함의를 "
                    "한국어 2~3문장으로 간결하게 작성하세요. 문장만 반환."
                )
                resp = _AI_CLIENT.messages.create(
                    model="claude-haiku-5-5",
                    max_tokens=600,
                    thinking={"type": "disabled"},
                    messages=[{"role": "user", "content": prompt}],
                )
                impl = _ai_text(resp)
                if impl:
                    a["strategic_implications"] = impl

            time.sleep(0.5)
        except Exception as e:
            print(f"  [Writer] {i+1}번 오류: {e}")
    return articles


# ── Takeaways (규칙 기반) ─────────────────────────────────────────────────────

def generate_takeaways(articles: list) -> list:
    cat_counts    = {}
    for a in articles:
        cat_counts[a.get("category", "?")] = cat_counts.get(a.get("category", "?"), 0) + 1

    risk_articles = [a for a in articles if "risk" in a.get("tags", [])]
    opp_articles  = [a for a in articles if "opp"  in a.get("tags", [])]
    comp_articles = [a for a in articles if a.get("category") == "Competitor Analysis"]

    def top_title(lst):
        return lst[0]["title"] if lst else "—"

    return [
        {
            "trend_label": "🔴 리스크 모니터링",
            "title": f"주요 리스크 {len(risk_articles)}건 감지",
            "desc": (
                f"오늘 수집된 {len(articles)}건 중 {len(risk_articles)}건이 리스크 신호를 포함합니다. "
                f"주요 이슈: {top_title(risk_articles)}. "
                f"경쟁사 동향 {cat_counts.get('Competitor Analysis', 0)}건 포함 면밀한 모니터링이 필요합니다."
            ),
        },
        {
            "trend_label": "🟢 기회 신호",
            "title": f"시장 기회 {len(opp_articles)}건 포착",
            "desc": (
                f"신규 출시·성장·수상 관련 긍정 신호 {len(opp_articles)}건이 감지됩니다. "
                f"주목 기사: {top_title(opp_articles)}. "
                f"삼성 Bespoke {cat_counts.get('Samsung Bespoke', 0)}건, "
                f"Jet Bot {cat_counts.get('Samsung Jet Bot', 0)}건 커버리지 확인 바랍니다."
            ),
        },
        {
            "trend_label": "🟡 경쟁사 동향",
            "title": f"경쟁사 기사 {cat_counts.get('Competitor Analysis', 0)}건",
            "desc": (
                f"LG·Whirlpool·Haier 등 주요 경쟁사 관련 {cat_counts.get('Competitor Analysis', 0)}건 수집. "
                f"주요 동향: {top_title(comp_articles)}. "
                f"시장 전반 기사 {cat_counts.get('Market Dynamics', 0)}건, "
                f"기술 트렌드 {cat_counts.get('Technology Trend', 0)}건 함께 검토 권장."
            ),
        },
    ]


# ── 저장 ─────────────────────────────────────────────────────────────────────

def save_data(articles: list, takeaways: list, selected: dict, run_stats: dict,
              reading: dict = None):
    os.makedirs(DATA_DIR, exist_ok=True)
    cat_counts = {}
    for a in articles:
        k = a.get("category", "Unknown")
        cat_counts[k] = cat_counts.get(k, 0) + 1

    day_data = {
        "date":                 TODAY_STR,
        "date_display":         NOW.strftime("%Y년 %m월 %d일"),
        "generated_at":         NOW.isoformat(),
        "generated_at_display": NOW.strftime("%Y.%m.%d %H:%M KST"),
        "category_counts":      cat_counts,
        "takeaways":            takeaways,
        "selected":             selected or {"samsung": [], "external": []},
        "stats":                run_stats,
        "key_media":            (reading or {}).get("key_media", []),
        "curated":              (reading or {}).get("curated", []),
        "must_read":            (reading or {}).get("must_read", []),
        "articles":             articles,
    }

    day_file = os.path.join(DATA_DIR, f"{TODAY_STR}.json")
    with open(day_file, "w", encoding="utf-8") as f:
        json.dump(day_data, f, ensure_ascii=False, indent=2)
    print(f"\n✅ 저장 → {day_file}  |  기사 {len(articles)}개  |  {cat_counts}")

    manifest_file = os.path.join(DATA_DIR, "manifest.json")
    manifest = {"dates": []}
    if os.path.exists(manifest_file):
        try:
            with open(manifest_file, encoding="utf-8") as f:
                manifest = json.load(f)
        except Exception:
            pass

    dates = manifest.get("dates", [])
    if TODAY_STR not in dates:
        dates.insert(0, TODAY_STR)
    manifest = {"dates": dates[:30], "latest": TODAY_STR}

    with open(manifest_file, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print(f"   manifest: {len(dates)}일치 아카이브")


# ── 쿼리 fallback (config 없을 때) ───────────────────────────────────────────

def _fallback_queries(year: int) -> list:
    return [
        {"category": "Samsung DA",          "q": "samsung home appliance",      "priority": 1},
        {"category": "Samsung DA",          "q": f"samsung refrigerator {year}","priority": 1},
        {"category": "Samsung Bespoke",     "q": "samsung bespoke",             "priority": 1},
        {"category": "Samsung Jet Bot",     "q": "samsung jet bot",             "priority": 1},
        {"category": "Competitor Analysis", "q": "LG electronics appliance",    "priority": 1},
        {"category": "Competitor Analysis", "q": "whirlpool appliance news",    "priority": 1},
        {"category": "Technology Trend",    "q": "AI home appliance",           "priority": 1},
        {"category": "Market Dynamics",     "q": "home appliance market share", "priority": 1},
        {"category": "Macro / Policy",      "q": "home appliance tariff trade", "priority": 1},
    ]


# ── main ──────────────────────────────────────────────────────────────────────

def main():
    global _SINCE

    # 0. 스케줄 확인
    _SINCE       = compute_since(NOW)
    schedule_cfg = load_schedule_config()
    day_name     = NOW.strftime("%A").lower()
    hours_back   = int((NOW - _SINCE).total_seconds() / 3600 + 0.999999)
    min_warn     = schedule_cfg.get("min_articles_warn", 10)

    print(f"\n{'='*60}")
    print(f" Samsung DA Briefing  |  {NOW.strftime('%Y-%m-%d %H:%M KST')}")
    print(f" 수집: Google News RSS + Bing News RSS (다국어 locale)")
    print(f" AI:   {'Claude Haiku (Selector+Writer)' if _AI_AVAILABLE else '없음 (규칙 기반 fallback)'}")
    print(f"{'='*60}\n")

    # 1. 설정 로드
    queries              = load_queries()
    tier_map, tier_weights = load_media_tiers()
    prev_urls            = load_previous_urls(hours_back)
    print(f"[Config] 쿼리 {len(queries)}개  |  매체 tier {len(tier_map)}개  "
          f"|  이전 URL {len(prev_urls)}개 (교차 중복 제거용)\n")

    # 2. 수집
    print(f"[1/4] 뉴스 수집 중 ({len(queries)}개 쿼리)...")
    raw   = []
    stats = {
        "queries_total":            len(queries),
        "queries_google_failed":    0,
        "queries_bing_failed":      0,
        "queries_both_empty":       0,
        "articles_raw":             0,
        "articles_after_dedup":     0,
        "articles_date_unverified": 0,
        "tier1_count":              0,
        "tier2_count":              0,
        "tier3_count":              0,
        "tier_unknown_count":       0,
        "hours_back":               hours_back,
    }

    for i, item in enumerate(queries):
        cat    = item["category"]
        q      = item["q"]
        locale = item.get("locale", "en-US")

        g_arts, g_ok = fetch_google(q, cat, locale)
        b_arts, b_ok = fetch_bing(q,   cat, locale)

        if not g_ok: stats["queries_google_failed"] += 1
        if not b_ok: stats["queries_bing_failed"]   += 1
        if not g_arts and not b_arts:
            stats["queries_both_empty"] += 1
            print(f"  [{i+1:02d}/{len(queries)}] [{locale}] {cat} | {q}  ⚠ 결과 없음")
        else:
            print(f"  [{i+1:02d}/{len(queries)}] [{locale}] {cat} | {q}"
                  f"  Google {len(g_arts)} / Bing {len(b_arts)}")

        raw.extend(g_arts)
        raw.extend(b_arts)
        time.sleep(1)

    stats["articles_raw"] = len(raw)

    # 3. 중복 제거 + 정렬
    articles = deduplicate(raw, prev_urls)
    articles.sort(key=lambda a: a.get("pub_ts", 0), reverse=True)
    stats["articles_after_dedup"]     = len(articles)
    stats["articles_date_unverified"] = sum(1 for a in articles if not a.get("date_verified"))

    # 3-1. Google News 중간 링크 → 원문 기사 주소
    link_stats = resolve_article_urls(articles)
    stats["links_google"]   = link_stats["google_links"]
    stats["links_resolved"] = link_stats["resolved"]
    print(f"  링크 변환: Google News 링크 {link_stats['google_links']}개 중 "
          f"{link_stats['resolved']}개 원문 주소로 변환 (실패 {link_stats['failed']}개는 원래 링크 유지)\n")

    # 3-2. 원문 주소 기준으로 한국 매체·차단 도메인 다시 거르기
    articles, n_korean, n_blocked = filter_blocked_after_resolve(articles)
    stats["excluded_korean_after_resolve"]  = n_korean
    stats["excluded_blocked_after_resolve"] = n_blocked
    stats["articles_after_dedup"]           = len(articles)
    print(f"  원문 주소 기준 제외: 한국 매체 {n_korean}개, 차단 도메인 {n_blocked}개 → {len(articles)}개 남음\n")

    # 3-3. 생활가전 임원 보고 범위 밖 주제(반도체·스마트폰·일반 IT 보안·할인) 빼기
    articles, off_counts = drop_off_scope(articles)
    stats["excluded_off_scope"]        = sum(off_counts.values())
    stats["excluded_off_scope_detail"] = off_counts
    stats["articles_after_dedup"]      = len(articles)
    _labels = {"semiconductor": "반도체", "mobile": "스마트폰", "it_security": "일반 IT 보안", "deal": "할인"}
    print("  범위 밖 주제 제외: " + (", ".join(f"{_labels.get(k, k)} {v}개" for k, v in off_counts.items()) or "없음")
          + f" → {len(articles)}개 남음\n")

    print(f"\n  원본 {len(raw)}개 → 중복 제거 후 {len(articles)}개 "
          f"(날짜 미확인 {stats['articles_date_unverified']}개)\n")

    if len(articles) < min_warn:
        print(f"⚠ [WARN] 수집 기사 {len(articles)}건 — 평균 미만 (기준: {min_warn}건). "
              f"양쪽 빈 쿼리 {stats['queries_both_empty']}건 포함, 소스 상태 확인 권장.")

    if not articles:
        save_data([], generate_takeaways([]), {"samsung": [], "external": []}, stats)
        return

    # 4. AI Selector (상위 100개 대상)
    # 본문 확인: 점수 상위 후보의 본문 앞부분을 읽어 AI 판단 근거로 쓴다
    for a in articles:
        a["article_score"] = compute_article_score(a, tier_map, tier_weights)
    body_stats = fetch_bodies(articles)
    stats["body_attempted"] = body_stats["attempted"]
    stats["body_ok"]        = body_stats["ok"]
    print(f"  본문 확인: {body_stats['attempted']}건 중 {body_stats['ok']}건 읽음\n")

    print("[2/4] [Selector] 추천 기사 선택 중 (상위 100개 대상)...")
    selected = select_articles_with_ai(articles, tier_map, tier_weights)

    # tier 통계
    for a in articles:
        t   = get_domain_tier(a.get("url", ""), tier_map)
        key = f"tier{t}_count" if t > 0 else "tier_unknown_count"
        stats[key] = stats.get(key, 0) + 1

    # 5. Writer: 선택 기사 번역·분석
    s_count      = len(selected.get("samsung",  []))
    e_count      = len(selected.get("external", []))
    all_selected = selected.get("samsung", []) + selected.get("external", [])
    print(f"[3/4] [Writer] 선택 기사 {len(all_selected)}건 번역·분석 중...")
    enriched = enrich_selected_with_ai(all_selected)
    selected["samsung"]  = enriched[:s_count]
    selected["external"] = enriched[s_count:s_count + e_count]

    # 6. Takeaways + 저장
    takeaways = generate_takeaways(articles)
    print("[4/4] 저장 중...")
    # 수집은 넓게 두고, 대시보드에 먼저 보일 기사만 추린다: 키미디어 전부 + 선별 약 30건
    km        = load_key_media()
    n_cur     = int(load_rules().get("curated_count", DEFAULT_CURATED_COUNT))
    key_first = build_reading_list(articles, selected, km, curated=[])["key_media"]
    curated   = select_curated_with_ai(articles, selected, key_first, n_cur)
    reading   = build_reading_list(articles, selected, km, curated=curated, n=n_cur)
    mark_articles(articles, reading)
    stats["key_media"] = len(reading["key_media"])
    stats["curated"]   = len(reading["curated"])
    print(f"  ⭐ 오늘 볼 기사: 키미디어 {stats['key_media']}건 + 선별 {stats['curated']}건 / 전체 {len(articles)}건")

    save_data(articles, takeaways, selected, stats, reading)

    # 요약
    print("\n📊 카테고리별:")
    cat_counts = {}
    for a in articles:
        k = a.get("category", "?")
        cat_counts[k] = cat_counts.get(k, 0) + 1
    for cat, cnt in sorted(cat_counts.items()):
        print(f"   {cat}: {cnt}개")

    print(f"\n📈 실행 통계:")
    print(f"   Google 실패: {stats['queries_google_failed']} / "
          f"Bing 실패: {stats['queries_bing_failed']} / "
          f"양쪽 빈 쿼리: {stats['queries_both_empty']}")
    print(f"   Tier1: {stats['tier1_count']}건  "
          f"Tier2: {stats['tier2_count']}건  "
          f"Tier3: {stats['tier3_count']}건  "
          f"Unknown: {stats['tier_unknown_count']}건")


if __name__ == "__main__":
    main()
