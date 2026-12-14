"""
꼭 볼 기사(must-read) 추리기.

수집은 넓게 하고, 대시보드 맨 위에는 짧은 목록만 보여 주기 위한 순수 함수 모음.
fetch_news.py 가 저장할 때 쓰고, build_dashboard.py 는 must_read 가 없는
예전 날짜 데이터에 같은 규칙을 적용할 때 쓴다.
"""

DEFAULT_MUST_READ_COUNT = 12
DEFAULT_PER_CATEGORY    = 3


def _is_unresolved(article: dict) -> bool:
    """원문 주소로 못 바꾼 구글 뉴스 링크인지."""
    return "news.google.com" in (article.get("url") or "")


def pick_must_read(articles: list, selected: dict = None,
                   n: int = DEFAULT_MUST_READ_COUNT,
                   per_category: int = DEFAULT_PER_CATEGORY) -> list:
    """꼭 볼 기사 URL 목록을 순서대로 돌려준다.

    1) AI가 고른 추천 브리핑 기사(삼성 → 외부 순)를 먼저 넣는다.
    2) 나머지는 article_score(매체 등급·최신성·영향도), 같으면 impact 순.
    3) 한 카테고리가 목록을 독차지하지 않도록 카테고리당 per_category 건까지.
       자리가 남으면 그 제한을 풀고 점수 순으로 채운다.
    4) 원문 주소로 못 바꾼 링크는 마지막 순서로 미룬다.
    """
    if n <= 0 or not articles:
        return []
    selected = selected or {}
    by_url = {a.get("url"): a for a in articles if a.get("url")}

    picks, seen = [], set()
    cat_count = {}

    def add(a):
        url = a.get("url")
        if not url or url in seen:
            return
        seen.add(url)
        picks.append(url)
        cat = a.get("category", "")
        cat_count[cat] = cat_count.get(cat, 0) + 1

    for a in (selected.get("samsung") or []) + (selected.get("external") or []):
        if len(picks) >= n:
            break
        # 추천 브리핑 항목은 번역본이라 원본 기사 dict 와 다를 수 있으니 URL로 맞춘다
        add(by_url.get(a.get("url"), a))

    ranked = sorted(
        (a for a in articles if a.get("url") and a.get("url") not in seen),
        key=lambda a: (
            _is_unresolved(a),
            -(a.get("article_score") or 0),
            -(a.get("impact") or 0),
            -(a.get("pub_ts") or 0),
        ),
    )

    for a in ranked:
        if len(picks) >= n:
            break
        if cat_count.get(a.get("category", ""), 0) >= per_category:
            continue
        add(a)

    for a in ranked:
        if len(picks) >= n:
            break
        add(a)

    return picks


def apply_must_read(day: dict, n: int = DEFAULT_MUST_READ_COUNT) -> dict:
    """하루치 데이터에 must_read 가 없으면 채워 넣는다(예전 데이터용)."""
    if not day or day.get("must_read"):
        return day
    day["must_read"] = pick_must_read(day.get("articles") or [], day.get("selected"), n)
    return day
