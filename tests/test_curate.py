"""
꼭 볼 기사 추리기 테스트
실행: python -m pytest tests/ -v
"""

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from curate import pick_must_read, apply_must_read


def _a(i, cat="Technology Trend", score=50.0, impact=3, url=None):
    return {"url": url or f"https://example.com/{i}", "title": f"t{i}",
            "category": cat, "article_score": score, "impact": impact, "pub_ts": i}


def test_selected_first_then_score():
    arts = [_a(i, score=i) for i in range(30)]
    sel = {"samsung": [{"url": arts[3]["url"], "title": "번역본"}], "external": [arts[5]]}
    picks = pick_must_read(arts, sel, n=5, per_category=99)
    assert picks[:2] == [arts[3]["url"], arts[5]["url"]]
    assert picks[2:] == [arts[29]["url"], arts[28]["url"], arts[27]["url"]]


def test_size_and_no_duplicates():
    arts = [_a(i, score=i) for i in range(400)]
    picks = pick_must_read(arts, {}, n=12)
    assert len(picks) == 12 and len(set(picks)) == 12


def test_category_cap_then_fill():
    arts = [_a(i, cat="Samsung DA", score=100 + i) for i in range(10)]
    arts += [_a(100 + i, cat="Supply Chain", score=i) for i in range(2)]
    picks = pick_must_read(arts, {}, n=6, per_category=3)
    cats = [next(a for a in arts if a["url"] == u)["category"] for u in picks]
    # 삼성 3건 → 공급망 2건 → 자리가 남아 다시 삼성 1건
    assert cats == ["Samsung DA"] * 3 + ["Supply Chain"] * 2 + ["Samsung DA"]


def test_unresolved_google_links_go_last():
    arts = [_a(1, score=99, url="https://news.google.com/rss/articles/abc"),
            _a(2, score=10)]
    assert pick_must_read(arts, {}, n=2) == [arts[1]["url"], arts[0]["url"]]


def test_empty_and_apply_keeps_existing():
    assert pick_must_read([], {}, n=12) == []
    day = {"articles": [_a(1)], "selected": {}, "must_read": ["https://keep/me"]}
    assert apply_must_read(day)["must_read"] == ["https://keep/me"]
    old = {"articles": [_a(1), _a(2, score=90)], "selected": {}}
    assert apply_must_read(old)["must_read"] == [_a(2)["url"], _a(1)["url"]]


def test_dashboard_has_must_read_view():
    import build_dashboard as bd
    day = {"date": "2026-12-14", "articles": [_a(i, score=i) for i in range(20)],
           "selected": {"samsung": [], "external": []}}
    html = bd.build_html({"dates": ["2026-12-14"], "latest": "2026-12-14"}, {"2026-12-14": day})
    assert "꼭 볼 기사" in html and "toggleView" in html and "fullListWrap" in html
    assert len(day["must_read"]) == 12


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


def test_ai_curator_keeps_selected_first(monkeypatch):
    import fetch_news as fn
    arts = [_a(i, score=i) for i in range(20)]
    client = _FakeClient('{"must_read": [2, 0, 99, 2]}')
    monkeypatch.setattr(fn, "_AI_AVAILABLE", True)
    monkeypatch.setattr(fn, "_AI_CLIENT", client)
    sel = {"samsung": [arts[0]], "external": []}
    picks = fn.select_must_read_with_ai(arts, sel, 5)
    # pool 은 선택 기사를 뺀 점수 순: [19, 18, 17, ...] → 2번=17, 0번=19
    assert picks == [arts[0]["url"], arts[17]["url"], arts[19]["url"]]
    assert client.calls[0]["thinking"] == {"type": "disabled"}


def test_ai_curator_falls_back_to_score(monkeypatch):
    import fetch_news as fn
    arts = [_a(i, score=i) for i in range(20)]
    monkeypatch.setattr(fn, "_AI_AVAILABLE", True)
    monkeypatch.setattr(fn, "_AI_CLIENT", _FakeClient("모르겠어요"))
    assert len(fn.select_must_read_with_ai(arts, {}, 12)) == 12
    monkeypatch.setattr(fn, "_AI_AVAILABLE", False)
    assert fn.select_must_read_with_ai(arts, {}, 4) == [arts[i]["url"] for i in (19, 18, 17, 16)]
