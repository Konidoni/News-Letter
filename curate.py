"""
오늘 볼 기사 추리기.

수집은 넓게 하고, 대시보드 맨 위에는
  1) 키미디어(config/key_media.json) 기사 전부
  2) 그 외 매체에서 고른 선별 기사 약 30건
을 보여 준다. 삼성전자 생활가전 기사가 각 묶음의 맨 위, 관계사(FläktGroup)가 그다음.

AI 선별은 fetch_news.py 에서 하고, 여기는 AI 없이도 도는 규칙만 둔다.
build_dashboard.py 는 이 목록이 없는 예전 날짜 데이터에 같은 규칙을 적용한다.
"""

import json
import os
import re
from urllib.parse import urlsplit

KEY_MEDIA_FILE         = os.path.join("config", "key_media.json")
GUIDELINE_FILE         = os.path.join("config", "selection_guideline.md")
DEFAULT_CURATED_COUNT  = 30
DEFAULT_PER_CATEGORY   = 8
MIN_GUIDELINE_SCORE    = 65   # 지침 6장: 64점 이하 선정 제외

# 지침 5장 제외 기준 중 제목만 보고도 알 수 있는 것 (할인·프로모션, 시장보고서 판매, 생활 팁)
_EXCLUDE_PATTERNS = [
    r"\bsale\b", r"\bdeals?\b", r"\bdiscount", r"% off\b", r"\bsave \$?\d", r"\bsave hundreds\b",
    r"black friday", r"cyber monday", r"prime day", r"\bcoupon", r"gift (ideas|guide)",
    r"\bcagr\b", r"market (size|report|assessment|forecast|research)", r"\b20\d\d\s*[-–]\s*20\d\d\b",
    r"market to 20\d\d", r"market in [^:]+: size",
    r"slips to \$", r"price (cut|drop)", r"(only|just) \$\d", r"\bbest [\w\s-]+ 20\d\d\b",
    r"\bhow to\b", r"\btips?\b", r"\bhacks?\b", r"settings to\b", r"you (probably )?didn'?t (realize|know)",
]
_EXCLUDE_RE = re.compile("|".join(_EXCLUDE_PATTERNS), re.IGNORECASE)

# 삼성전자 타 사업부(모바일·반도체·디스플레이·TV) 기사 표시
_NON_DA_RE = re.compile(
    r"galaxy|smartphone|\bphones?\b|tablet|\bwatch\b|buds|exynos|one ui|chip|semiconductor|foundry|"
    r"\bmemory\b|\bhbm\d*\b|dram|nand|display|\boled\b|\btvs?\b|television|camera|monitor|messages|\bapps?\b",
    re.IGNORECASE,
)
_AFFILIATE_RE = re.compile(r"fl[äa]kt", re.IGNORECASE)

# AI 없이 고를 때 쓰는 가전 관련성 단서 (지침 2장 수집 분야 + 3장 경쟁사)
_RELEVANT_RE = re.compile(
    r"appliance|fridge|refrigerator|freezer|washer|washing machine|dryer|laundry|air ?condition|\bac\b|"
    r"hvac|heat pump|chiller|\bvrf\b|cooling|data ?cent(er|re)|dishwasher|oven|cooktop|microwave|"
    r"kitchen|vacuum|air purifier|dehumidifier|smart ?home|smartthings|\bmatter\b|thinq|bespoke|"
    r"samsung|\blg\b|whirlpool|haier|midea|hisense|electrolux|\bbsh\b|bosch|beko|arcelik|dyson|miele|"
    r"panasonic|daikin|carrier|trane|fl[äa]kt|tariff|recall",
    re.IGNORECASE,
)


# 수집 단계에서 뺄 범위 밖 주제 (코니님 요청 12-14, 생활가전 임원 보고용):
# 반도체·메모리, 스마트폰, 생활가전과 무관한 IT 보안, 할인·판촉(캐시백·시즌 행사)·선물 가이드. 키미디어도 똑같이 뺀다.
# 단 제목에 가전·냉각·스마트홈 단서가 있으면 남긴다 (예: AI 칩과 데이터센터 냉각, 스마트홈 해킹).
_OFF_SCOPE_PATTERNS = {
    "semiconductor": r"semiconductor|\bchips?\b|chipmaker|foundry|\bhbm\d*\b|\bdram\b|\bnand\b|memory chip|"
                     r"processing-in-memory|\bsk ?hynix\b|\bmicron\b|\btsmc\b|mediatek|qualcomm|\bexynos\b",
    "mobile":        r"smartphone|\bphones?\b|\biphone|\bgalaxy\b|\bfoldable|\btablets?\b",
    "it_security":   r"vulnerab|\bexploit|\bflaws?\b|\bhack(s|ed|ers?|ing)?\b|malware|ransomware|zero-day|"
                     r"security (update|patch|bug)|\bcve-\d",
    "deal":          r"\bsteal\b|under \$\d|\bbargain|\bmarked down\b|lowest price|\bon sale\b|\bsale\b|"
                     r"\b(best|top|holiday|hot|early|tech|great|fall|spring|summer|weekend)\s+([\w-]+\s+){0,2}deals?\b|"
                     r"\bdeals? (alert|of the day|on|from|right now|live)\b|\bdeals by\b|\bdiscount|% off\b|\bsave \$?\d|\bsave hundreds\b|"
                     r"black friday|cyber monday|prime day|\bcoupon|gift(ing)? (ideas|guide)|\bgifts?\b.*\b(guide|ideas)\b|"
                     r"cash ?back|\boffers? up to\b|\b(season|festive|festival|holiday|wedding|diwali|year-end|new year)\s+"
                     r"([\w-]+\s+)?offers?\b|\boffers? on\b|\bfree (gifts?|soundbars?|installation)\b|\bexchange offer|"
                     r"\bno-cost emi\b|\bbundle (deal|offer)",
}
_OFF_SCOPE_RE = {k: re.compile(v, re.IGNORECASE) for k, v in _OFF_SCOPE_PATTERNS.items()}
_DA_CORE_RE = re.compile(
    r"appliance|fridge|refrigerator|freezer|washer|washing machine|dryer|laundry|air ?condition|"
    r"hvac|heat pump|chiller|\bvrf\b|cooling|dishwasher|\boven\b|cooktop|microwave|kitchen|vacuum|"
    r"air purifier|dehumidifier|smart ?homes?|smartthings|\bmatter\b|thinq|bespoke|\biot\b|cookers?\b|"
    r"\bmidea\b|\bhaier\b|whirlpool|electrolux|daikin|\btrane\b|\bmiele\b|arcelik|\bbeko\b",
    re.IGNORECASE,
)

# ── 설정 읽기 ────────────────────────────────────────────────────────────────

def load_key_media(path: str = KEY_MEDIA_FILE) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            km = json.load(f)
    except Exception:
        km = {}
    return {
        "domains":       [d.lower() for d in km.get("domains", [])],
        "exclude_hosts": [h.lower() for h in km.get("exclude_hosts", [])],
        "names":         {_norm_name(n) for n in km.get("names", [])},
    }


def load_guideline(path: str = GUIDELINE_FILE) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


# ── 판정 ────────────────────────────────────────────────────────────────────

def _norm_name(name: str) -> str:
    n = (name or "").strip().lower().replace("’", "'")
    n = re.sub(r"^www\.", "", n)
    return n


def _host(url: str) -> str:
    try:
        return urlsplit(url or "").netloc.lower().split(":")[0]
    except Exception:
        return ""


def _host_in(host: str, domains: list) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def is_key_media(article: dict, km: dict) -> bool:
    """원문 주소, 구글·빙이 준 매체 주소, 매체 이름 중 하나라도 키미디어면 True."""
    for url in (article.get("url"), article.get("source_url")):
        host = _host(url)
        if not host or "news.google.com" in host:
            continue
        if _host_in(host, km["exclude_hosts"]):
            return False
        if _host_in(host, km["domains"]):
            return True
    name = _norm_name(article.get("media"))
    return bool(name) and (name in km["names"] or _host_in(name, km["domains"]))


def looks_excluded(article: dict) -> bool:
    """지침 5장 제외 기준(할인·시장보고서 판매·생활 팁)에 제목이 걸리는지."""
    title = article.get("title_original") or article.get("title") or ""
    return bool(_EXCLUDE_RE.search(title))


def samsung_rank(article: dict) -> int:
    """0 = 삼성전자 생활가전, 1 = 관계사(FläktGroup), 2 = 그 외.
    검색어 분류(category)는 '삼성' 검색에 다른 회사 기사도 섞여 오므로 제목으로만 판단한다."""
    title = article.get("title_original") or article.get("title") or ""
    if _AFFILIATE_RE.search(title):
        return 1
    if "samsung" in title.lower() and not _NON_DA_RE.search(title):
        return 0
    return 2


def off_scope_reason(article: dict):
    """선별 범위 밖 주제면 그 이름(semiconductor·mobile·it_security·deal), 아니면 None.
    할인은 늘 빼고, 나머지는 제목에 가전·냉각·스마트홈·가전 경쟁사 단서가 없을 때만 뺀다.
    삼성전자 보안 사고(해킹·유출)는 지침의 중대 리스크라 남긴다."""
    title = article.get("title_original") or article.get("title") or ""
    if _OFF_SCOPE_RE["deal"].search(title):
        return "deal"
    if _DA_CORE_RE.search(title):
        return None
    for name in ("semiconductor", "mobile", "it_security"):
        if _OFF_SCOPE_RE[name].search(title):
            # 삼성전자 보안 사고는 지침상 중대 리스크라 남긴다
            if name == "it_security" and "samsung" in title.lower():
                continue
            return name
    return None


def drop_off_scope(articles: list):
    """범위 밖 기사를 수집 단계에서 뺀다. (남은 기사, {주제: 뺀 건수}) 반환."""
    kept, counts = [], {}
    for a in articles:
        reason = off_scope_reason(a)
        if reason:
            counts[reason] = counts.get(reason, 0) + 1
        else:
            kept.append(a)
    return kept, counts


def looks_relevant(article: dict) -> bool:
    title = article.get("title_original") or article.get("title") or ""
    return bool(_RELEVANT_RE.search(title))


def _title_key(article: dict) -> str:
    """같은 기사가 다른 주소로 두 번 들어온 것을 잡기 위한 제목 키."""
    t = (article.get("title_original") or article.get("title") or "").lower()
    t = re.sub(r"\s+[-|–]\s+[^-|–]+$", "", t)        # 끝의 ' - 매체명' 제거
    return re.sub(r"[^a-z0-9가-힣]+", " ", t).strip()


def _dedupe_titles(articles: list) -> list:
    seen, out = set(), []
    for a in articles:
        k = _title_key(a)
        if k and k in seen:
            continue
        seen.add(k)
        out.append(a)
    return out


# ── 같은 이슈 묶기 ───────────────────────────────────────────────────────────
# 같은 소식을 여러 매체가 다르게 쓴 제목을 한 건으로 본다 (예: Karman $320M 투자 기사 5건).
_STOP = set("""a an the to for of in on at by with and or is are was its it from as new now how why what
this that these those more than says say after over up out into about be has have will can could
ai us uk samsung lg electronics electronic inc ltd co corp company news report
market best worst review tested lab growth grow drive fuel demand forecast reach set top year
launch announce unveil introduce help make get more most first world global new latest
which vs versus offer option look like just
bn billion million mn crore cr usd rs inr fy pct percent""".split())
_MONEY_RE = re.compile(
    r"(?:\$|usd|us\$|rs\.?|inr|€|£|₹)?\s?(?<![a-z\d.])(\d+(?:[.,]\d+)?)\s?(bn|billion|b|mn|million|m|k|crore|cr)?\b",
    re.IGNORECASE)
_UNIT = {"bn": "b", "billion": "b", "b": "b", "mn": "m", "million": "m", "m": "m", "k": "k",
         "crore": "cr", "cr": "cr"}


def _issue_sig(article: dict):
    """(숫자 묶음, 내용어 묶음). 연도와 한 자리 숫자는 뺀다."""
    t = (article.get("title_original") or article.get("title") or "").lower()
    t = re.sub(r"\s+[-|–]\s+[^-|–]+$", "", t)
    nums = set()
    money = set()
    for m in _MONEY_RE.finditer(t):
        raw, unit = m.group(1).replace(",", ""), (m.group(2) or "").lower()
        try:
            val = float(raw)
        except ValueError:
            continue
        if not unit and (val < 10 or (1900 <= val <= 2100 and "." not in raw)):
            continue
        key = f"{val:g}{_UNIT.get(unit, '')}"
        nums.add(key)
        if unit or t[max(0, m.start() - 1):m.start() + 1].strip()[:1] in "$€£₹":
            money.add(key)
    words = set()
    for w in re.findall(r"[a-z]{2,}", t):
        if w in _STOP:
            continue
        w = _stem(w)
        if len(w) > 1 and w not in _STOP:
            words.add(w)
    # "42 US states" 처럼 숫자 바로 뒤 내용어까지 같으면 같은 소식으로 본다
    for m in re.finditer(r"(?<![a-z\d.])(\d[\d,]*(?:\.\d+)?)\s+((?:[a-z]+\s+){0,2}?)([a-z]{3,})", t):
        raw = m.group(1).replace(",", "")
        try:
            val = float(raw)
        except ValueError:
            continue
        if val < 10 or (1900 <= val <= 2100 and "." not in raw):
            continue
        tail = [x for x in (m.group(2).split() + [m.group(3)]) if x not in _STOP]
        if tail:
            nums.add(f"{val:g}~{_stem(tail[0])}")
    return nums, money, words


def _stem(w: str) -> str:
    """대충 어간: 복수·진행·과거 꼬리를 떼고 앞 6글자 (certificate·certification → certif)."""
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > 4 and w.endswith(suf):
            w = w[: -len(suf)]
            break
    return w[:6]


_COMPANY_RE = re.compile(r"\b(samsung|lg|midea|haier|whirlpool|electrolux|daikin|trane|miele|"
                         r"arcelik|beko|bosch|panasonic|sony|xiaomi|dyson|atomberg|carrier|"
                         r"mitsubishi|hisense|tcl|gree|lennox|roborock|ecovacs|apple|google|amazon)\b")


_COMPANY_WORDS = {"samsung", "lg", "midea", "haier", "whirlp", "electr", "daikin", "trane", "miele",
                  "arceli", "beko", "bosch", "panaso", "sony", "xiaomi", "dyson", "atombe", "carrie",
                  "mitsub", "hisens", "tcl", "gree", "lennox", "roboro", "ecovac", "apple", "google",
                  "amazon", "techno", "limit", "ltd"}


def _companies(article: dict) -> set:
    t = (article.get("title_original") or article.get("title") or "").lower()
    t = re.sub(r"\s+[-|–]\s+[^-|–]+$", "", t)
    return set(_COMPANY_RE.findall(t))


def same_issue(a: dict, b: dict) -> bool:
    """두 기사가 같은 소식인지 (제목 기준).
    같은 금액 + 내용어 1개, 같은 수치 + 내용어 2개, 내용어 4개(3개면 겹침 30% 이상),
    또는 내용어 절반 이상이 겹치면 같은 이슈."""
    na, ma, wa = _issue_sig(a)
    nb, mb, wb = _issue_sig(b)
    if not wa or not wb:
        return False
    shared = wa & wb
    if ma & mb and shared:                  # 같은 금액 ($320M 등) + 내용어 1개
        return True
    if na & nb and len(shared) >= 2:        # 같은 수치 + 내용어 2개
        return True
    if any("~" in k for k in na & nb) and shared:   # "42 states" 같은 수치 묶음 + 내용어 1개
        return True
    # 같은 회사 + 내용어 2개(그중 하나는 긴 단어): "LG … robot certification" 처럼 각도만 다른 같은 소식
    co = _companies(a) & _companies(b)
    rest = {w for w in shared if w not in _COMPANY_WORDS}
    if co and len(rest) >= 2 and any(len(w) >= 6 for w in rest):
        return True
    overlap = len(shared) / len(wa | wb)
    if len(shared) >= 4 or (len(shared) >= 3 and overlap >= 0.3):
        return True
    return overlap >= 0.5


def drop_same_issue(articles: list, against: list = ()) -> list:
    """앞에 나온 기사(및 against)와 같은 이슈인 기사를 뺀다. 순서는 유지."""
    kept = []
    for a in articles:
        if any(same_issue(a, b) for b in list(against) + kept):
            continue
        kept.append(a)
    return kept


def is_unresolved(article: dict) -> bool:
    """원문 주소로 못 바꾼 구글 뉴스 링크 — 원문 확인이 안 되는 기사."""
    return "news.google.com" in (article.get("url") or "")


def body_ok(article: dict) -> bool:
    """본문을 읽으려 했는데 못 읽은 기사만 False. 읽기를 시도하지 않은 기사는 True."""
    return "body_excerpt" not in article or bool(article.get("body_excerpt"))


def _score_key(a: dict):
    return (-(a.get("guideline_score") or 0), -(a.get("article_score") or 0),
            -(a.get("impact") or 0), -(a.get("pub_ts") or 0))


def samsung_first(articles: list) -> list:
    """삼성 → 관계사 → 그 외. 같은 묶음 안에서는 들어온 순서를 지킨다."""
    return sorted(articles, key=samsung_rank)


# ── 고르기 ──────────────────────────────────────────────────────────────────

def pick_key_media(articles: list, km: dict) -> list:
    """키미디어 기사 전부 (범위 밖 주제 제외, 삼성 먼저, 그다음 점수 순)."""
    hits = sorted((a for a in articles if a.get("url") and is_key_media(a, km)
                   and not off_scope_reason(a)), key=_score_key)
    return [a["url"] for a in samsung_first(_dedupe_titles(hits))]


def curated_pool(articles: list, exclude_urls: set) -> list:
    """선별 후보: 키미디어·추천 브리핑 제외, 원문 확인 안 되는 링크·본문을 못 읽은 기사 제외,
    지침 5장 제외 기준 제외, 범위 밖 주제(반도체·스마트폰·일반 IT 보안·할인) 제외."""
    return [
        a for a in articles
        if a.get("url") and a["url"] not in exclude_urls
        and not is_unresolved(a) and not looks_excluded(a) and body_ok(a)
        and not off_scope_reason(a)
    ]


def pick_curated_by_score(pool: list, n: int = DEFAULT_CURATED_COUNT,
                          per_category: int = DEFAULT_PER_CATEGORY) -> list:
    """AI 없이 고르기: 점수 순, 카테고리당 per_category 건까지, 자리가 남으면 제한 없이."""
    if n <= 0:
        return []
    # AI가 없으면 제목만으로 가전 관련성을 확인할 수 있는 기사만 고른다
    ranked = _dedupe_titles(sorted((a for a in pool if looks_relevant(a)), key=_score_key))
    picks, seen, cat_count = [], set(), {}
    for limit in (per_category, None):
        for a in ranked:
            if len(picks) >= n:
                break
            if a["url"] in seen:
                continue
            cat = a.get("category", "")
            if limit is not None and cat_count.get(cat, 0) >= limit:
                continue
            seen.add(a["url"])
            picks.append(a)
            cat_count[cat] = cat_count.get(cat, 0) + 1
    return [a["url"] for a in samsung_first(picks)]


def selected_urls(selected: dict) -> list:
    selected = selected or {}
    return [a.get("url") for a in (selected.get("samsung") or []) + (selected.get("external") or [])
            if a.get("url")]


def build_reading_list(articles: list, selected: dict, km: dict,
                       curated: list = None, n: int = DEFAULT_CURATED_COUNT) -> dict:
    """하루치 '오늘 볼 기사' 목록.

    curated 를 주면(AI가 고른 URL 순서) 그대로 쓰고, 없으면 점수 규칙으로 고른다.
    반환: key_media, curated, must_read(= 키미디어 + 선별, 중복 없이)
    """
    key = pick_key_media(articles, km)
    if curated is None:
        exclude = set(key) | set(selected_urls(selected))
        curated = pick_curated_by_score(curated_pool(articles, exclude), n + 10)  # 같은 이슈 뺄 여유
    by_url = {a.get("url"): a for a in articles}
    key_titles = {_title_key(by_url[u]) for u in key}
    curated = [u for u in curated if u in by_url and u not in set(key)
               and _title_key(by_url[u]) not in key_titles]
    curated = [a["url"] for a in _dedupe_titles([by_url[u] for u in curated])]
    # 같은 이슈는 한 건만: 추천 브리핑·키미디어에 이미 있는 소식, 앞에서 고른 소식과 겹치면 뺀다
    anchors = [by_url[u] for u in key] + [
        by_url.get(a.get("url"), a) for a in (selected or {}).get("samsung", []) + (selected or {}).get("external", [])
        if isinstance(a, dict)]
    curated = [a["url"] for a in drop_same_issue([by_url[u] for u in curated], anchors)][:n]
    curated = [a["url"] for a in samsung_first([by_url[u] for u in curated])]
    # 지침 10장: 삼성전자 기사가 목록 맨 위 (같은 묶음 안에서는 키미디어 → 선별 순)
    must = [a["url"] for a in samsung_first([by_url[u] for u in key + curated if u in by_url])]
    return {"key_media": key, "curated": curated, "must_read": must}


def mark_articles(articles: list, reading: dict) -> None:
    key, cur = set(reading["key_media"]), set(reading["curated"])
    for a in articles:
        a["key_media"] = a.get("url") in key
        a["curated"]   = a.get("url") in cur
        a["must_read"] = a["key_media"] or a["curated"]


def apply_reading_list(day: dict, km: dict = None) -> dict:
    """예전 날짜 데이터에 목록이 없으면 점수 규칙으로 채운다."""
    if not day or ("key_media" in day and "curated" in day):
        return day
    km = km or load_key_media()
    arts = day.get("articles") or []
    reading = build_reading_list(arts, day.get("selected"), km)
    day.update(reading)
    mark_articles(arts, reading)
    return day
