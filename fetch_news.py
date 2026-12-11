"""
Samsung DA Strategy Briefing — News Fetcher v5
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
완전 무료. AI API 없음.
뉴스 수집: Google News RSS + Bing News RSS
번역:      Google Translate 비공식 API (무료, 키 없음)
Takeaways: 규칙 기반 자동 생성

의존성: requests 만
"""

import os, json, time, re, html
import requests
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote

try:
    import anthropic as _anthropic
    _AI_CLIENT = _anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))
    _AI_AVAILABLE = bool(os.environ.get("ANTHROPIC_API_KEY"))
except Exception:
    _AI_CLIENT = None
    _AI_AVAILABLE = False

DATA_DIR  = "data"

KST       = timezone(timedelta(hours=9))
NOW       = datetime.now(KST)
TODAY_STR = NOW.strftime("%Y-%m-%d")
SINCE     = NOW - timedelta(hours=24)

BLOCKED_DOMAINS = (
    ".co.kr", "naver.", "daum.", "chosun.", "joongang.", "yonhap",
    "koreatimes", "koreaherald", ".cn", ".jp", "sina.", "qq.com",
    # 어그리게이터 — URL 기반 차단
    "msn.com", "aol.com", "yahoo.com", "flipboard.com",
    "smartnews.com", "ground.news", "newsnow.co.uk",
)

# 어그리게이터 / 신디케이션 매체 — 매체명 기반 차단
BLOCKED_MEDIA = {
    "aol", "msn", "yahoo news", "yahoo finance", "flipboard",
    "smartnews", "ground news", "newsnow", "alltop", "feedly",
    "pocketworthy", "upworthy", "buzzfeed", "patch",
    "dailymotion", "dailymail", "the mirror", "the sun",
    "bing news", "google news",
}

# 삼성이 만들지 않는 제품 키워드 — 제목에 포함 시 제외
OFF_TOPIC_KEYWORDS = (
    "air fryer", "airfryer", "ninja", "instant pot", "instant vortex",
    "cosori", "philips airfryer", "gourmia", "actifry",
    "coffee maker", "coffee machine", "espresso", "keurig", "nespresso",
    "toaster", "microwave oven",           # 삼성 비주력 소형가전
    "blender", "juicer", "food processor",
    "lawnmower", "lawn mower", "chainsaw",
    "power tool", "drill",
)

QUERIES = [
    # ── Samsung DA 직접 ──────────────────────────────────────────────
    {"category": "Samsung DA",          "q": "samsung home appliance"},
    {"category": "Samsung DA",          "q": "samsung electronics home appliance"},
    {"category": "Samsung DA",          "q": "samsung DA division appliance"},
    {"category": "Samsung DA",          "q": "samsung refrigerator 2025"},
    {"category": "Samsung DA",          "q": "samsung washer dryer 2025"},
    {"category": "Samsung DA",          "q": "samsung air conditioner 2025"},
    {"category": "Samsung DA",          "q": "samsung AI home appliance"},
    # ── Samsung Bespoke ──────────────────────────────────────────────
    {"category": "Samsung Bespoke",     "q": "samsung bespoke"},
    {"category": "Samsung Bespoke",     "q": "samsung bespoke refrigerator"},
    {"category": "Samsung Bespoke",     "q": "samsung bespoke washer dryer"},
    {"category": "Samsung Bespoke",     "q": "samsung bespoke AI"},
    # ── Samsung Jet Bot / 로봇청소기 ─────────────────────────────────
    {"category": "Samsung Jet Bot",     "q": "samsung jet bot"},
    {"category": "Samsung Jet Bot",     "q": "samsung robot vacuum cleaner"},
    {"category": "Samsung Jet Bot",     "q": "samsung bespoke jet bot AI"},
    # ── 경쟁사 ──────────────────────────────────────────────────────
    {"category": "Competitor Analysis", "q": "LG electronics appliance"},
    {"category": "Competitor Analysis", "q": "LG ThinQ home appliance"},
    {"category": "Competitor Analysis", "q": "whirlpool appliance news"},
    {"category": "Competitor Analysis", "q": "haier appliance global"},
    {"category": "Competitor Analysis", "q": "midea home appliance news"},
    {"category": "Competitor Analysis", "q": "bosch home appliance"},
    {"category": "Competitor Analysis", "q": "electrolux appliance news"},
    {"category": "Competitor Analysis", "q": "dyson vacuum cleaner news"},
    {"category": "Competitor Analysis", "q": "irobot roomba news"},
    {"category": "Competitor Analysis", "q": "miele appliance news"},
    # ── 기술 트렌드 ──────────────────────────────────────────────────
    {"category": "Technology Trend",    "q": "AI home appliance"},
    {"category": "Technology Trend",    "q": "smart home appliance matter"},
    {"category": "Technology Trend",    "q": "robot vacuum AI 2025"},
    {"category": "Technology Trend",    "q": "connected home appliance"},
    {"category": "Technology Trend",    "q": "home appliance CES 2026"},
    # ── 시장 동향 ────────────────────────────────────────────────────
    {"category": "Market Dynamics",     "q": "home appliance market share"},
    {"category": "Market Dynamics",     "q": "home appliance industry news"},
    {"category": "Market Dynamics",     "q": "kitchen appliance sales trend"},
    {"category": "Market Dynamics",     "q": "home appliance demand forecast"},
    # ── 매크로·정책 ──────────────────────────────────────────────────
    {"category": "Macro / Policy",      "q": "home appliance tariff trade"},
    {"category": "Macro / Policy",      "q": "appliance energy regulation"},
    {"category": "Macro / Policy",      "q": "home appliance supply chain"},
    # ── 공급망 ───────────────────────────────────────────────────────
    {"category": "Supply Chain",        "q": "home appliance supply chain semiconductor"},
    {"category": "Supply Chain",        "q": "appliance manufacturing component shortage"},
]

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; SamsungDABot/1.0)"}


# ── RSS 파싱 공통 ─────────────────────────────────────────────────────────────
def parse_rss_items(content: bytes, category: str, source_tag: str) -> list:
    articles = []
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return []

    for item in root.findall(".//item"):
        title_el   = item.find("title")
        link_el    = item.find("link")
        pubdate_el = item.find("pubDate")
        source_el  = item.find("source")
        desc_el    = item.find("description")

        title   = html.unescape(title_el.text or "")  if title_el   is not None else ""
        link    = link_el.text                         if link_el    is not None else ""
        pubdate = pubdate_el.text                      if pubdate_el is not None else ""
        source  = (source_el.text if source_el is not None else "") or source_tag
        desc    = html.unescape(desc_el.text or "")   if desc_el    is not None else ""

        if not title or not link:
            continue
        if any(bd in link.lower() for bd in BLOCKED_DOMAINS):
            continue
        # 어그리게이터 매체 제외
        if source.lower().strip() in BLOCKED_MEDIA:
            continue
        # 삼성 비생산 제품 키워드 제외
        title_lower = title.lower()
        if any(kw in title_lower for kw in OFF_TOPIC_KEYWORDS):
            continue

        time_str = "Today"
        pub_ts   = 0
        if pubdate:
            try:
                pub_dt = parsedate_to_datetime(pubdate).astimezone(KST)
                if pub_dt < SINCE:
                    continue
                time_str = format_time(pub_dt)
                pub_ts   = int(pub_dt.timestamp())
            except Exception:
                pass

        # Google News redirect 처리
        real_url = link
        match = re.search(r'url=([^&]+)', link)
        if match:
            real_url = requests.utils.unquote(match.group(1))

        articles.append({
            "category":               category,
            "title":                  title,
            "media":                  source,
            "url":                    real_url,
            "time":                   time_str,
            "pub_ts":                 pub_ts,
            "summary_kr":             "" if not desc or re.sub(r'[^a-z0-9]','',title.lower())[:30] in re.sub(r'[^a-z0-9]','',desc.lower()) and len(desc) < len(title) + 30 else re.sub(r'<[^>]+>', '', desc)[:150],
            "strategic_implications": "",
            "impact":                 auto_impact(title, category),
            "tags":                   auto_tags(title, category),
        })

    return articles


# ── Google News RSS ───────────────────────────────────────────────────────────
def fetch_google(query: str, category: str) -> list:
    q_enc = requests.utils.quote(query)
    url   = f"https://news.google.com/rss/search?q={q_enc}&hl=en-US&gl=US&ceid=US:en"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        return parse_rss_items(resp.content, category, "")
    except Exception as e:
        print(f"    [Google] error: {e}")
        return []


# ── Bing News RSS ─────────────────────────────────────────────────────────────
def fetch_bing(query: str, category: str) -> list:
    q_enc = requests.utils.quote(query)
    url   = f"https://www.bing.com/news/search?q={q_enc}&format=rss&mkt=en-US"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        return parse_rss_items(resp.content, category, "Bing News")
    except Exception as e:
        print(f"    [Bing] error: {e}")
        return []


def format_time(dt: datetime) -> str:
    diff  = NOW - dt
    hours = int(diff.total_seconds() / 3600)
    if hours < 1:   return "Just now"
    elif hours < 24: return f"{hours}h ago"
    elif hours < 48: return "1d ago"
    else:            return dt.strftime("%b %d")


RISK_KEYWORDS = ["recall","lawsuit","fine","ban","drop","decline","cut","loss","concern","fail"]
OPP_KEYWORDS  = ["launch","new","release","award","win","growth","rise","record","expand","partner","unveil"]

def auto_tags(title: str, category: str) -> list:
    t = title.lower()
    tags = []
    if any(k in t for k in RISK_KEYWORDS): tags.append("risk")
    if any(k in t for k in OPP_KEYWORDS):  tags.append("opp")
    if category == "Competitor Analysis":   tags.append("watch")
    return tags or ["watch"]

def auto_impact(title: str, category: str) -> int:
    t = title.lower()
    if any(k in t for k in ["recall","lawsuit","ban","billion","record"]): return 5
    if any(k in t for k in ["launch","release","new","award","expand"]):   return 4
    if category in ("Samsung Bespoke","Samsung Jet Bot","Samsung DA"):     return 4
    return 3


def deduplicate(articles: list) -> list:
    seen_urls, seen_titles, unique = set(), set(), []
    for a in articles:
        url   = re.sub(r'\?.*$', '', a.get("url","")).rstrip("/").lower()
        title = re.sub(r'[^a-z0-9]', '', a.get("title","").lower())[:50]
        if url in seen_urls or (title and title in seen_titles):
            continue
        if url:   seen_urls.add(url)
        if title: seen_titles.add(title)
        unique.append(a)
    return unique


def fetch_article_summary(url: str, title: str) -> str:
    """기사 본문 첫 단락 추출 — 요약용 (최대 500자)"""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        body = resp.text

        # <p> 태그에서 텍스트 추출
        paragraphs = re.findall(r'<p[^>]*>(.*?)</p>', body, re.DOTALL | re.IGNORECASE)
        chunks = []
        for p in paragraphs:
            text = re.sub(r'<[^>]+>', '', p).strip()
            text = html.unescape(text)
            # 너무 짧거나 메뉴/광고성 텍스트 제외
            if len(text) < 40:
                continue
            if any(w in text.lower() for w in ["cookie", "subscribe", "sign in", "newsletter", "advertisement", "©"]):
                continue
            chunks.append(text)
            if sum(len(c) for c in chunks) >= 500:
                break

        result = " ".join(chunks)[:500]
        return result if len(result) > 80 else ""
    except Exception:
        return ""


def gtranslate(text: str) -> str:
    """Google Translate 비공식 API — 무료, 키 없음"""
    if not text or not text.strip():
        return text
    try:
        url    = "https://translate.googleapis.com/translate_a/single"
        params = {"client": "gtx", "sl": "en", "tl": "ko", "dt": "t", "q": text}
        resp   = requests.get(url, params=params, headers=HEADERS, timeout=10)
        data   = resp.json()
        return "".join(seg[0] for seg in data[0] if seg[0])
    except Exception:
        return text


def translate_articles(articles: list) -> list:
    """기사 본문 fetch → 요약 추출 → 한국어 번역"""
    total = len(articles)
    for i, a in enumerate(articles):
        try:
            # 1) 제목 번역
            a["title"] = gtranslate(a.get("title", ""))

            # 2) 요약: RSS snippet이 짧으면 본문 직접 fetch
            s = a.get("summary_kr", "").strip()
            if len(s) < 80:
                s = fetch_article_summary(a.get("url", ""), a.get("title", ""))

            # 3) 요약 번역
            if s:
                a["summary_kr"] = gtranslate(s[:500])
            else:
                a["summary_kr"] = ""

            if (i + 1) % 5 == 0:
                print(f"  번역/요약 {i+1}/{total}...")
            time.sleep(0.5)
        except Exception as e:
            print(f"  [WARN] {i+1}번 실패: {e}")

    print(f"  ✅ 완료 ({total}건)")
    return articles


RULES_FILE = "rules.json"
DEFAULT_RULES = {
    "selection_prompt": "삼성전자 DA 사업부 전략 담당자를 위한 뉴스 큐레이터입니다.\n삼성 직접 관련 기사와 경쟁사/시장 중요 기사를 선별하세요.",
    "samsung_count": 3,
    "external_count": 2,
}

def load_rules() -> dict:
    try:
        with open(RULES_FILE, encoding="utf-8") as f:
            return {**DEFAULT_RULES, **json.load(f)}
    except Exception:
        return DEFAULT_RULES


def select_articles_with_ai(articles: list) -> dict:
    """[Selector] Haiku로 Samsung / External 각각 추천 기사 선택"""
    rules = load_rules()
    samsung_n  = rules.get("samsung_count", 3)
    external_n = rules.get("external_count", 2)

    fallback = {
        "samsung":  [a for a in articles if "Samsung" in a.get("category","")][:samsung_n],
        "external": [a for a in articles if "Samsung" not in a.get("category","")][:external_n],
    }

    if not _AI_AVAILABLE or not articles:
        return fallback

    items_text = "\n".join(
        f"{i}. [{a['category']}] {a.get('title','')} ({a.get('media','')})"
        for i, a in enumerate(articles[:60])
    )
    prompt = (
        f"{rules['selection_prompt']}\n\n"
        f"전체 기사 목록 ({len(articles[:60])}건):\n{items_text}\n\n"
        f"삼성 직접 관련 {samsung_n}개와 외부/경쟁사 {external_n}개를 선택하세요.\n"
        "반드시 아래 JSON 형식으로만 반환:\n"
        "{\"samsung\": [0, 3, 7], \"external\": [2, 5]}"
    )
    try:
        resp = _AI_CLIENT.messages.create(
            model="claude-haiku-5-5",
            max_tokens=200,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = resp.content[0].text.strip()
        m = re.search(r'\{.*\}', raw, re.DOTALL)
        result = json.loads(m.group(0)) if m else {}
        samsung  = [articles[i] for i in result.get("samsung", [])  if i < len(articles)][:samsung_n]
        external = [articles[i] for i in result.get("external", []) if i < len(articles)][:external_n]
        if samsung or external:
            print(f"  ✅ Selector: 삼성 {len(samsung)}건, 외부 {len(external)}건 선택")
            return {"samsung": samsung, "external": external}
    except Exception as e:
        print(f"  [Selector] 오류: {e} — 기본 선택으로 대체")

    return fallback


def enrich_selected_with_ai(articles: list) -> list:
    """[Writer] Haiku로 선택된 기사 번역 + 전략적 함의 작성"""
    for i, a in enumerate(articles):
        try:
            a["title"] = gtranslate(a.get("title", ""))
            s = a.get("summary_kr", "").strip()
            if len(s) < 80:
                s = fetch_article_summary(a.get("url", ""), a.get("title", ""))
            if s:
                a["summary_kr"] = gtranslate(s[:500])

            if _AI_AVAILABLE:
                prompt = (
                    f"기사: {a.get('title','')}\n요약: {a.get('summary_kr','')[:300]}\n\n"
                    "삼성전자 DA 사업부 전략 담당자 관점에서 이 기사의 전략적 함의를 "
                    "한국어 2~3문장으로 간결하게 작성하세요. 문장만 반환."
                )
                resp = _AI_CLIENT.messages.create(
                    model="claude-haiku-5-5",
                    max_tokens=200,
                    messages=[{"role": "user", "content": prompt}],
                )
                impl = resp.content[0].text.strip()
                if impl:
                    a["strategic_implications"] = impl
            time.sleep(0.5)
        except Exception as e:
            print(f"  [Writer] {i+1}번 오류: {e}")
    return articles


def generate_takeaways(articles: list) -> list:
    """규칙 기반 Takeaways — AI 없음, 완전 무료"""
    cat_counts = {}
    for a in articles:
        cat_counts[a.get("category","?")] = cat_counts.get(a.get("category","?"), 0) + 1

    risk_articles = [a for a in articles if "risk" in a.get("tags", [])]
    opp_articles  = [a for a in articles if "opp"  in a.get("tags", [])]
    comp_articles = [a for a in articles if a.get("category") == "Competitor Analysis"]

    def top_title(lst):
        return lst[0]["title"] if lst else "—"

    takeaways = [
        {
            "trend_label": "🔴 리스크 모니터링",
            "title": f"주요 리스크 {len(risk_articles)}건 감지",
            "desc": (
                f"오늘 수집된 {len(articles)}건 중 {len(risk_articles)}건이 리스크 신호를 포함합니다. "
                f"주요 이슈: {top_title(risk_articles)}. "
                f"경쟁사 동향 {cat_counts.get('Competitor Analysis',0)}건 포함 면밀한 모니터링이 필요합니다."
            ),
        },
        {
            "trend_label": "🟢 기회 신호",
            "title": f"시장 기회 {len(opp_articles)}건 포착",
            "desc": (
                f"신규 출시·성장·수상 관련 긍정 신호 {len(opp_articles)}건이 감지됩니다. "
                f"주목 기사: {top_title(opp_articles)}. "
                f"삼성 Bespoke {cat_counts.get('Samsung Bespoke',0)}건, "
                f"Jet Bot {cat_counts.get('Samsung Jet Bot',0)}건 커버리지 확인 바랍니다."
            ),
        },
        {
            "trend_label": "🟡 경쟁사 동향",
            "title": f"경쟁사 기사 {cat_counts.get('Competitor Analysis',0)}건",
            "desc": (
                f"LG·Whirlpool·Haier 등 주요 경쟁사 관련 {cat_counts.get('Competitor Analysis',0)}건 수집. "
                f"주요 동향: {top_title(comp_articles)}. "
                f"시장 전반 기사 {cat_counts.get('Market Dynamics',0)}건, "
                f"기술 트렌드 {cat_counts.get('Technology Trend',0)}건 함께 검토 권장."
            ),
        },
    ]
    return takeaways


def save_data(articles: list, takeaways: list, selected: dict = None):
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


def main():
    print(f"\n{'='*60}")
    print(f" Samsung DA Briefing  |  {NOW.strftime('%Y-%m-%d %H:%M KST')}")
    print(f" 수집: Google News RSS + Bing News RSS")
    print(f" AI:   {'Claude Haiku (Selector+Writer)' if _AI_AVAILABLE else '없음 (규칙 기반 fallback)'}")
    print(f"{'='*60}\n")

    # ── 1단계: 수집 ──────────────────────────────────────────────────
    print("[1/4] 뉴스 수집 중...")
    raw = []
    total = len(QUERIES)
    for i, item in enumerate(QUERIES):
        cat, q = item["category"], item["q"]
        print(f"  [{i+1:02d}/{total}] {cat} | {q}")
        g = fetch_google(q, cat)
        b = fetch_bing(q, cat)
        print(f"         Google {len(g)}개 / Bing {len(b)}개")
        raw.extend(g)
        raw.extend(b)
        time.sleep(1)

    articles = deduplicate(raw)
    articles.sort(key=lambda a: a.get("pub_ts", 0), reverse=True)
    print(f"\n  원본 {len(raw)}개 → 중복 제거 후 {len(articles)}개 (최신순)\n")

    if not articles:
        print("[WARN] 수집된 기사 없음")
        save_data([], generate_takeaways([]), {"samsung": [], "external": []})
        return

    # ── 2단계: AI Selector — 추천 5개 선택 ──────────────────────────
    print("[2/4] [Selector] 추천 기사 선택 중...")
    selected = select_articles_with_ai(articles)

    # ── 3단계: 선택된 기사만 번역 + 전략적 함의 작성 ─────────────────
    all_selected = selected.get("samsung", []) + selected.get("external", [])
    print(f"[3/4] [Writer] 선택 기사 {len(all_selected)}건 번역·분석 중...")
    enriched = enrich_selected_with_ai(all_selected)
    # selected dict에 반영
    s_len = len(selected.get("samsung", []))
    selected["samsung"]  = enriched[:s_len]
    selected["external"] = enriched[s_len:]

    # ── Takeaways (rule-based, 전체 기사 기반) ───────────────────────
    takeaways = generate_takeaways(articles)

    # ── 4단계: 저장 ──────────────────────────────────────────────────
    print("[4/4] 저장 중...")
    save_data(articles, takeaways, selected)

    print("\n📊 카테고리별:")
    cat_counts = {}
    for a in articles:
        k = a.get("category","?")
        cat_counts[k] = cat_counts.get(k, 0) + 1
    for cat, cnt in sorted(cat_counts.items()):
        print(f"   {cat}: {cnt}개")


if __name__ == "__main__":
    main()
