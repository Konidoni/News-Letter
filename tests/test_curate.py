"""
오늘 볼 기사(키미디어 전부 + 선별 약 30건) 테스트
실행: python -m pytest tests/ -v
"""

import sys, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import curate as cu

KM = cu.load_key_media(os.path.join(ROOT, "config", "key_media.json"))


def _w(i):
    """기사마다 다른 가짜 단어 (같은 이슈로 묶이지 않게)."""
    s = ""
    i += 1
    while i:
        i, r = divmod(i, 26)
        s += chr(97 + r)
    return "q" + s


def _a(i, cat="Technology Trend", score=50.0, impact=3, url=None, title=None, media="Small Blog",
       source_url=""):
    title = title or f"Appliance {_w(i)}x {_w(i)}y {_w(i)}z"
    return {"url": url or f"https://smallblog{i}.example/{i}", "title": title,
            "category": cat, "article_score": score, "impact": impact, "pub_ts": i, "media": media,
            "source_url": source_url}


# ── 설정 파일 ───────────────────────────────────────────────────────────────

def test_guideline_has_added_checks():
    g = cu.load_guideline(os.path.join(ROOT, "config", "selection_guideline.md"))
    assert g.startswith("삼성전자 생활가전 글로벌 뉴스 수집 및 선정 지침")
    tail = g[g.index("10. 최종 검증"):]
    for line in ("보고 기사와 중복되지 않는가?",
                 "광고성 콘텐츠를 독립 기사로 분류하지 않았는가?",
                 "삼성전자 관련 기사가 목록 상단에 배치되었는가?",
                 "확인이 불가능한 기사는 선정 보류 또는 제외 처리한다."):
        assert line in tail


# ── 판정 ────────────────────────────────────────────────────────────────────

def test_key_media_by_host_source_and_name():
    assert cu.is_key_media(_a(1, url="https://www.reuters.com/x"), KM)
    assert cu.is_key_media(_a(2, url="https://uk.techradar.com/x"), KM)
    # 링크는 구글 중간 주소로 남았지만 매체 이름이나 매체 주소로 알아본다
    assert cu.is_key_media(_a(3, url="https://news.google.com/rss/articles/x", media="Tom’s Guide"), KM)
    assert cu.is_key_media(_a(4, url="https://news.google.com/rss/articles/y", media="www.t3.com"), KM)
    assert cu.is_key_media(_a(5, url="https://news.google.com/rss/articles/z", media="?",
                              source_url="https://www.cnet.com"), KM)
    assert not cu.is_key_media(_a(6, media="Gadget Flow"), KM)
    # 보도자료 피드는 키미디어로 치지 않음
    assert not cu.is_key_media(_a(7, url="https://markets.businessinsider.com/news/x",
                                  media="Markets Insider"), KM)


def test_exclusion_rules_from_guideline():
    ex = lambda t: cu.looks_excluded({"title": t})
    assert ex("Dyson Gifting Sale: Save Hundreds on Our Favorite Vacuums")
    assert ex("U.S. Small Home Appliances Market 2026-2035 | Premiumisation")
    assert ex("Change These 5 Samsung Camera Settings To Get Better Quality Photos")
    assert not ex("LG Electronics acquires HVAC maker to expand data center cooling")


def test_samsung_rank():
    assert cu.samsung_rank({"title": "Samsung unveils 702L Bespoke AI fridge"}) == 0
    assert cu.samsung_rank({"title": "FläktGroup wins data center cooling order"}) == 1
    assert cu.samsung_rank({"title": "Samsung Galaxy S27 release date"}) == 2
    assert cu.samsung_rank({"title": "Whirlpool cuts guidance"}) == 2


# ── 목록 만들기 ─────────────────────────────────────────────────────────────

def test_reading_list_key_media_all_plus_curated():
    key = [_a(100 + i, url=f"https://www.cnet.com/{i}", media="CNET", score=10) for i in range(25)]
    key.append(_a(200, url="https://www.wired.com/sale", media="Wired",
                  title="Dyson Gifting Sale: Save Hundreds"))       # 할인은 키미디어여도 뺀다 (12-14 코니님)
    others = [_a(i, score=i) for i in range(60)]
    others.append(_a(300, url="https://news.google.com/rss/articles/q", score=99))  # 원문 확인 불가
    others.append(_a(301, score=98, title="Big Appliance Sale: 40% off"))           # 할인
    r = cu.build_reading_list(key + others, {}, KM, n=30)
    assert len(r["key_media"]) == 25
    assert "https://www.wired.com/sale" not in r["key_media"]
    assert len(r["curated"]) == 30
    assert not set(r["key_media"]) & set(r["curated"])
    assert "https://news.google.com/rss/articles/q" not in r["curated"]
    assert others[-1]["url"] not in r["curated"]
    assert len(r["must_read"]) == 55


def test_samsung_on_top_and_briefing_not_repeated():
    arts = [_a(i, score=90 - i) for i in range(10)]
    arts.append(_a(50, score=1, title="Samsung Bespoke washer wins award"))
    arts.append(_a(51, url="https://www.reuters.com/s", media="Reuters", score=1,
                   title="Samsung expands HVAC investment"))
    sel = {"samsung": [], "external": [arts[0]]}
    r = cu.build_reading_list(arts, sel, KM, n=30)
    assert arts[0]["url"] not in r["curated"]                  # 추천 브리핑과 중복 없음
    assert r["must_read"][:2] == [arts[-1]["url"], arts[-2]["url"]]   # 삼성: 키미디어 → 선별


def test_ai_curated_order_is_kept_after_samsung():
    arts = [_a(i, score=i) for i in range(10)]
    arts.append(_a(20, title="Samsung Bespoke AI fridge review"))
    ai = [arts[3]["url"], arts[20 - 10]["url"], arts[7]["url"], "https://unknown/zz"]
    r = cu.build_reading_list(arts, {}, KM, curated=ai, n=30)
    assert r["curated"] == [arts[10]["url"], arts[3]["url"], arts[7]["url"]]


def test_apply_reading_list_for_old_days():
    day = {"articles": [_a(i, score=i) for i in range(40)], "selected": {}}
    cu.apply_reading_list(day, KM)
    assert len(day["curated"]) == 30 and day["key_media"] == []
    assert sum(a["must_read"] for a in day["articles"]) == 30
    kept = {"articles": [], "key_media": ["k"], "curated": ["c"], "must_read": ["k", "c"]}
    assert cu.apply_reading_list(kept, KM)["must_read"] == ["k", "c"]


def test_dashboard_has_reading_view():
    import build_dashboard as bd
    os.chdir(ROOT)
    day = {"date": "2026-12-14", "articles": [_a(i, score=i) for i in range(40)],
           "selected": {"samsung": [], "external": []}}
    html = bd.build_html({"dates": ["2026-12-14"], "latest": "2026-12-14"}, {"2026-12-14": day})
    assert "오늘 볼 기사" in html and "toggleView" in html and "pickBadge" in html
    assert len(day["curated"]) == 30


# ── AI 선별 ─────────────────────────────────────────────────────────────────

class _FakeResp:
    def __init__(self, text):
        self.content = [type("B", (), {"type": "text", "text": text})()]


class _FakeClient:
    def __init__(self, text):
        self.text, self.calls = text, []
        self.messages = self

    def create(self, **kw):
        self.calls.append(kw)
        return _FakeResp(self.text)


def test_ai_curator_uses_guideline_scores(monkeypatch):
    import fetch_news as fn
    os.chdir(ROOT)
    arts = [_a(i, score=i) for i in range(20)]
    client = _FakeClient('{"picks": [{"i": 2, "score": 88}, {"i": 0, "score": 70}, '
                         '{"i": 5, "score": 50}, {"i": 2, "score": 88}, {"i": 99, "score": 90}]}')
    monkeypatch.setattr(fn, "_AI_AVAILABLE", True)
    monkeypatch.setattr(fn, "_AI_CLIENT", client)
    sel = {"samsung": [arts[19]], "external": []}
    urls = fn.select_curated_with_ai(arts, sel, [], 30)
    # pool 은 브리핑 기사(19)를 뺀 점수 순: [18, 17, 16, ...] → 2번=16, 0번=18, 5번(50점)은 탈락
    assert urls == [arts[16]["url"], arts[18]["url"]]
    assert arts[16]["guideline_score"] == 88
    prompt = client.calls[0]["messages"][0]["content"]
    assert "삼성전자 생활가전 글로벌 뉴스 수집 및 선정 지침" in prompt
    assert client.calls[0]["thinking"] == {"type": "disabled"}


def test_ai_curator_failure_returns_none(monkeypatch):
    import fetch_news as fn
    monkeypatch.setattr(fn, "_AI_AVAILABLE", True)
    monkeypatch.setattr(fn, "_AI_CLIENT", _FakeClient("모르겠어요"))
    assert fn.select_curated_with_ai([_a(1)], {}, [], 30) is None
    monkeypatch.setattr(fn, "_AI_AVAILABLE", False)
    assert fn.select_curated_with_ai([_a(1)], {}, [], 30) is None


def test_selector_caps_briefing_at_five(monkeypatch):
    import fetch_news as fn
    arts = [_a(i, score=i, title=f"Samsung Bespoke fridge {i}" if i < 4 else f"LG news {i}")
            for i in range(10)]
    arts.append(_a(50, url="https://news.google.com/rss/articles/q", title="Samsung recall"))
    client = _FakeClient('{"samsung": [0, 1, 2, 3], "external": [4, 5, 6]}')
    monkeypatch.setattr(fn, "_AI_AVAILABLE", True)
    monkeypatch.setattr(fn, "_AI_CLIENT", client)
    monkeypatch.setattr(fn, "compute_article_score", lambda a, tm, tw: a["article_score"])
    sel = fn.select_articles_with_ai(arts, {}, {})
    assert len(sel["samsung"]) == 3 and len(sel["samsung"]) + len(sel["external"]) == 5
    assert "news.google.com/rss/articles/q" not in client.calls[0]["messages"][0]["content"]
    assert "Samsung recall" not in client.calls[0]["messages"][0]["content"]


def test_same_title_twice_shows_once_and_fallback_needs_relevance():
    km_a = _a(1, url="https://www.theverge.com/a", media="The Verge", title="Matic is making a robot with arms")
    km_b = _a(2, url="https://www.theverge.com/b", media="The Verge",
              title="Matic is making a robot with arms - The Verge")
    other = _a(3, title="Matic is making a robot with arms", score=99)
    noise = _a(4, title="Latest Election 2026 News and Updates", score=98)
    r = cu.build_reading_list([km_a, km_b, other, noise], {}, KM, n=30)
    assert len(r["key_media"]) == 1
    assert r["curated"] == []


def test_samsung_category_alone_is_not_samsung():
    a = {"title": "Our Favorite Robot Vacuum Maker Teased a Humanoid Robot", "category": "Samsung Jet Bot"}
    assert cu.samsung_rank(a) == 2


# ── 본문 확인 ───────────────────────────────────────────────────────────────

def test_fetch_bodies_marks_read_and_unread(monkeypatch):
    import fetch_news as fn
    arts = [_a(i, score=i) for i in range(5)]
    arts.append(_a(9, url="https://news.google.com/rss/articles/q", score=99))
    arts.append(_a(10, score=98, title="Big Appliance Sale: 40% off"))
    bodies = {arts[4]["url"]: "LG Electronics said on Monday it will build a new washer plant in Mexico.",
              arts[3]["url"]: ""}
    monkeypatch.setattr(fn, "fetch_article_body", lambda u: bodies.get(u, "Some appliance body text."))
    st = fn.fetch_bodies(arts, limit=10, workers=2)
    assert st["attempted"] == 5 and st["ok"] == 4 and "network_fallback" not in st
    assert arts[4]["body_excerpt"].startswith("LG Electronics")
    assert arts[3]["body_excerpt"] == ""
    assert "body_excerpt" not in arts[5] and "body_excerpt" not in arts[6]   # 구글 링크·할인 기사는 안 읽음
    # 본문을 못 읽은 기사는 선별 후보에서 빠짐
    pool = cu.curated_pool(arts, set())
    assert arts[3] not in pool and arts[4] in pool


def test_ai_prompts_include_body(monkeypatch):
    import fetch_news as fn
    os.chdir(ROOT)
    arts = [_a(i, score=i) for i in range(5)]
    for a in arts:
        a["body_excerpt"] = f"Body of story {a['pub_ts']} about refrigerators."
    client = _FakeClient('{"picks": []}')
    monkeypatch.setattr(fn, "_AI_AVAILABLE", True)
    monkeypatch.setattr(fn, "_AI_CLIENT", client)
    fn.select_curated_with_ai(arts, {}, [], 30)
    prompt = client.calls[0]["messages"][0]["content"]
    assert "본문: Body of story 4 about refrigerators." in prompt
    assert "본문" in prompt and "지침 10장" in prompt


def test_extract_article_summary_respects_max_chars():
    import fetch_news as fn
    para = "<p>" + "Whirlpool announced a new factory investment in Ohio worth millions of dollars. " * 30 + "</p>"
    out = fn.extract_article_summary("<html><article>" + para + "</article></html>", 800)
    assert 700 < len(out) <= 800


def test_guideline_queries_added():
    import json
    q = json.load(open(os.path.join(ROOT, "config", "queries.json"), encoding="utf-8"))["queries"]
    words = " ".join(x["q"].lower() for x in q)
    for w in ("hvac", "fläktgroup", "data center cooling", "smartthings", "recall", "lawsuit", "beko"):
        assert w in words
    cats = {"Samsung DA", "Samsung Bespoke", "Samsung Jet Bot", "Competitor Analysis", "Technology Trend",
            "Market Dynamics", "Macro / Policy", "Supply Chain", "Product Reviews"}
    assert all(x["category"] in cats for x in q)


def test_fetch_bodies_network_failure_keeps_candidates(monkeypatch):
    import fetch_news as fn
    arts = [_a(i, score=i) for i in range(10)]
    monkeypatch.setattr(fn, "fetch_article_body", lambda u: "")
    st = fn.fetch_bodies(arts, limit=10, workers=2)
    assert st["ok"] == 0 and st.get("network_fallback")
    assert len(cu.curated_pool(arts, set())) == 10


# ── 범위 밖 주제 (반도체·스마트폰·일반 IT 보안·할인) ─────────────────────────

def test_off_scope_topics_are_named():
    cases = {
        "SK Hynix Weighs Letting HBM Share the Computing Load": "semiconductor",
        "Samsung Targets Agentic AI and HBM4 as 2027 Battlegrounds": "semiconductor",
        "Samsung’s $81,000 gold smartphone unveiled": "mobile",
        "Galaxy S27 Release Date: Samsung Saves Best Upgrades For Ultra": "mobile",
        "Attackers Exploit Cisco Email Gateway Flaw That Can Give Them Root Access": "it_security",
        "this best-selling vacuum is a steal at under $140": "deal",
        "Dyson Gifting Sale: Save Hundreds on Our Favorite Vacuums": "deal",
        "The Verge’s 2026 holiday gift guide: 75 of the best gifts": "deal",
        "Best robot vacuum deal: Save $310 on Shark AV2501S": "deal",
    }
    for title, reason in cases.items():
        assert cu.off_scope_reason({"title": title}) == reason, title


def test_appliance_and_samsung_risk_stay():
    for title in (
        "Nvidia Says AI Chips Need No Chillers. Karman Raised $320M for One",
        "More than 11,000 Dutch smart homes vulnerable to hacking because of security flaw",
        "Samsung suffers major data leak after hackers breach cloud partner",
        "Samsung Sits on $162 Billion War Chest, Signals Big Deals Beyond AI",
        "Samsung To Acquire US Data Centre Cooling Firm Modexus For $14.5 Bn",
        "Phones, cars, cookers and more: How Xiaomi can make so many different products",
        "China Galaxy: Boosting Consumption; Recommends Midea Group",
    ):
        assert cu.off_scope_reason({"title": title}) is None, title


def test_drop_off_scope_counts_and_key_media_filtered():
    arts = [
        _a(1, title="Samsung HBM4 roadmap", url="https://www.reuters.com/a", media="Reuters"),
        _a(2, title="Samsung Bespoke AI fridge launch", url="https://www.reuters.com/b", media="Reuters"),
        _a(3, title="Windows server flaw exploited"),
        _a(4, title="LG washer launch"),
    ]
    kept, counts = cu.drop_off_scope(arts)
    assert [a["url"] for a in kept] == ["https://www.reuters.com/b", "https://smallblog4.example/4"]
    assert counts == {"semiconductor": 1, "it_security": 1}
    # 이미 저장된 날짜를 다시 그릴 때도 키미디어에서 빠진다
    assert cu.pick_key_media(arts, KM) == ["https://www.reuters.com/b"]
    assert "https://smallblog3.example/3" not in [a["url"] for a in cu.curated_pool(arts, set())]


def test_collection_drops_off_scope_before_bodies():
    src = open(os.path.join(ROOT, "fetch_news.py"), encoding="utf-8").read()
    assert src.index("drop_off_scope(articles)") < src.index("fetch_bodies(articles)")


# ── 판촉 기사·같은 이슈·복사 범위 (12-14 코니님 요청) ───────────────────────────

def test_promo_wording_is_dropped():
    for title in ("Samsung Offers Up to 20% Cashback, Free Soundbars and More",
                  "Samsung India launches wedding season offers on AI appliances and TVs",
                  "Samsung announces offers on AI-powered home appliances"):
        assert cu.off_scope_reason({"title": title}) == "deal", title
    assert cu.off_scope_reason({"title": "Whirlpool Vs GE Refrigerators: Which Brand Offers The Most"}) is None


def test_same_issue_pairs():
    same = [
        ("SpaceX-inspired heat pump startup raises $320M to cool data centers",
         "Karman Industries Raises $320m at $1.6bn Valuation After Pivot to AI Data Centre Cooling"),
        ("Samsung agrees to acquire Modexus for USD 14.5 billion to expand data centre cooling business",
         "Samsung To Acquire US Data Centre Cooling Firm Modexus For $14.5 Bn"),
        ("Samsung Smart Home Savings Expands to 42 US States",
         "Samsung’s Smart Home Savings Service Now Covers 42 US States - SammyGuru"),
    ]
    different = [
        ("Samsung To Acquire US Data Centre Cooling Firm Modexus For $14.5 Bn",
         "Karman Industries Raises $320m at $1.6bn Valuation After Pivot to AI Data Centre Cooling"),
        ("LG Electronics India Q1FY27 net profit up 27% to ₹6.5 billion",
         "Epack Durable Q2FY27 Results: Revenue doubles, net loss widens to ₹25.1 crore"),
        ("The cooling question is settled: Five predictions for AI data centers in 2027",
         "SpaceX-inspired heat pump startup raises $320M to cool data centers"),
    ]
    for a, b in same:
        assert cu.same_issue({"title": a}, {"title": b}), (a, b)
    for a, b in different:
        assert not cu.same_issue({"title": a}, {"title": b}), (a, b)


def test_curated_keeps_one_per_issue_across_briefing_and_key_media():
    brief = _a(1, title="Samsung agrees to acquire Modexus for USD 14.5 billion")
    key = _a(2, url="https://www.reuters.com/karman", media="Reuters",
             title="Karman raises $320 million to develop heat pumps")
    c1 = _a(3, title="Samsung To Acquire US Data Centre Cooling Firm Modexus For $14.5 Bn")
    c2 = _a(4, title="Nvidia Says AI Chips Need No Chillers. Karman Raised $320M for One")
    c3 = _a(5, title="Haier recalls dishwashers in Europe")
    c4 = _a(6, title="Haier dishwasher recall widens across Europe")
    arts = [brief, key, c1, c2, c3, c4]
    r = cu.build_reading_list(arts, {"samsung": [brief], "external": []}, KM,
                              curated=[c1["url"], c2["url"], c3["url"], c4["url"]], n=30)
    assert r["key_media"] == [key["url"]]
    assert r["curated"] == [c3["url"]]


def test_selector_drops_same_issue(monkeypatch):
    import fetch_news as fn
    top = [_a(i, title=t, score=90 - i) for i, t in enumerate([
        "Samsung agrees to acquire Modexus for USD 14.5 billion",
        "Samsung To Acquire Cooling Firm Modexus For $14.5 Bn",
        "Karman raises $320 million for heat pumps",
        "US heat pump startup raises $320 million",
        "Whirlpool cuts outlook on weak demand",
    ])]
    monkeypatch.setattr(fn, "_AI_AVAILABLE", True)
    monkeypatch.setattr(fn, "_AI_CLIENT", _FakeClient('{"samsung": [0, 1], "external": [2, 3, 4]}'))
    monkeypatch.setattr(fn, "load_key_media", lambda: KM)
    sel = fn.select_articles_with_ai(top, {}, {})
    assert [a["title"] for a in sel["samsung"]] == [top[0]["title"]]
    assert [a["title"] for a in sel["external"]] == [top[2]["title"], top[4]["title"]]


def test_copy_buttons_cover_only_key_media_and_picks():
    src = open(os.path.join(ROOT, "build_dashboard.py"), encoding="utf-8").read()
    assert "copyFullList" not in src and "전체 리스트 복사" not in src
    assert "function copyMustList" in src and "mustCopyText(d)" in src
    report = src[src.index("function copyFullReport"):src.index("function mustLists")]
    assert "전체 수집 기사" not in report


def test_same_issue_number_phrase_and_stem():
    a = {"title": "Samsung expands to 42 US states with a new way for homeowners to slash insurance bills"}
    b = {"title": "Samsung's Smart Home Savings Service Now Covers 42 US States - SammyGuru"}
    assert cu.same_issue(a, b)
    c = {"title": "LG ELECTRONICS EARNS WORLD'S FIRST UL 3115 CERTIFICATION FOR ROBOT AI SOFTWARE"}
    d = {"title": "LG's 'World's First' Robot Certificate Is a Sales Tool, Not a Revenue Stream"}
    assert cu.same_issue(c, d)
    e = {"title": "Atomberg Technologies IPO Day 2: Subscribed 4.63x; Retail leads demand at 10.36x - scanx.trade"}
    f = {"title": "Atomberg Technologies Ltd IPO Date: Check Issue Date, Price, Lot size, Subscription, News and Details"}
    assert cu.same_issue(e, f)


def test_same_issue_keeps_different_stories_of_same_company():
    a = {"title": "Google is shutting down the Nest app: Do these 3 things before January"}
    b = {"title": "4 things Google Messages should borrow from Samsung Messages - How-To Geek"}
    assert not cu.same_issue(a, b)
    c = {"title": "Samsung Bot Handy smart home robot uses advanced AI to recognize objects"}
    d = {"title": "Samsung expands to 42 US states with a new way for homeowners to slash insurance bills"}
    assert not cu.same_issue(c, d)
    e = {"title": "LG Electronics India Q1FY27 net profit up 27% to ₹6.5 billion"}
    f = {"title": "Epack Durable Q2FY27 profit rises 27% on AC demand"}
    assert not cu.same_issue(e, f)
