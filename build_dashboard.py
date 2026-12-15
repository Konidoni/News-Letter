"""
Samsung DA Strategy Briefing — Dashboard Builder
data/manifest.json + data/YYYY-MM-DD.json → index.html
날짜 탭으로 과거 브리핑 열람 가능
"""

import json
from pathlib import Path

from curate import apply_reading_list, load_key_media

DATA_DIR    = "data"
OUTPUT_FILE = "index.html"


def load_manifest():
    p = Path(DATA_DIR) / "manifest.json"
    if not p.exists():
        return {"dates": [], "latest": ""}
    return json.loads(p.read_text(encoding="utf-8"))


def load_day(date_str: str) -> dict:
    p = Path(DATA_DIR) / f"{date_str}.json"
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def build_html(manifest: dict, days_data: dict) -> str:
    dates      = manifest.get("dates", [])
    latest     = manifest.get("latest", dates[0] if dates else "")
    # 예전 날짜 데이터에도 오늘 볼 기사 목록(키미디어 + 선별)을 같은 규칙으로 채운다
    _km = load_key_media()
    for _d in days_data.values():
        apply_reading_list(_d, _km)
    # JS에 넘길 전체 데이터 (날짜 → 데이터 맵)
    all_data_json = json.dumps(days_data, ensure_ascii=False)
    dates_json    = json.dumps(dates, ensure_ascii=False)
    latest_json   = json.dumps(latest, ensure_ascii=False)

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Samsung DA | Global Appliance Strategy Briefing</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@300;400;500;600;700;900&family=DM+Serif+Display:ital@0;1&family=DM+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
:root {{
  --samsung-blue:#1428A0;--samsung-blue-accent:#2A50D8;--samsung-sky:#1A6FE8;
  --bg-deep:#F5F0E8;--bg-card:#FFFDF8;--bg-card-hover:#FFF8ED;
  --border:rgba(0,0,0,0.09);--border-blue:rgba(20,40,160,0.2);
  --text-primary:#1A1A2E;--text-secondary:#3D3D5C;--text-muted:#8A8AA8;
  --accent-gold:#B8860B;--accent-red:#C0392B;--accent-green:#1A7A4A;
  --font-display:'DM Serif Display',serif;
  --font-body:'Noto Sans KR',sans-serif;
  --font-mono:'DM Mono',monospace;
}}
*{{margin:0;padding:0;box-sizing:border-box;}}
body{{font-family:var(--font-body);background:var(--bg-deep);color:var(--text-primary);min-height:100vh;-webkit-font-smoothing:antialiased;overflow-x:hidden;}}
body::before{{content:'';position:fixed;top:0;left:0;width:100%;height:100%;background:radial-gradient(ellipse 80% 50% at 20% -10%,rgba(20,40,160,.06) 0%,transparent 60%),radial-gradient(ellipse 60% 40% at 80% 100%,rgba(20,40,160,.04) 0%,transparent 50%);pointer-events:none;z-index:0;}}
.wrapper{{position:relative;z-index:1;max-width:1440px;margin:0 auto;padding:0 24px;}}

/* HEADER */
header{{border-bottom:1px solid var(--border);background:rgba(245,240,232,.95);backdrop-filter:blur(20px);position:sticky;top:0;z-index:100;}}
.header-inner{{display:flex;align-items:center;justify-content:space-between;padding:14px 24px;max-width:1440px;margin:0 auto;gap:12px;flex-wrap:wrap;}}
.header-left{{display:flex;align-items:center;gap:14px;}}
.logo-mark{{width:34px;height:34px;background:var(--samsung-blue);border-radius:7px;display:flex;align-items:center;justify-content:center;font-size:10px;font-weight:700;color:#fff;flex-shrink:0;letter-spacing:.05em;}}
.header-title-main{{font-size:12px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;}}
.header-title-sub{{font-size:10px;color:var(--text-secondary);letter-spacing:.04em;margin-top:2px;}}
.header-right{{display:flex;align-items:center;gap:10px;}}
.live-badge{{display:flex;align-items:center;gap:5px;font-size:10px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:var(--accent-green);font-family:var(--font-mono);}}
.live-dot{{width:5px;height:5px;border-radius:50%;background:var(--accent-green);animation:pulse 2s infinite;}}
@keyframes pulse{{0%,100%{{opacity:1;transform:scale(1);}}50%{{opacity:.5;transform:scale(1.4);}}}}
.timestamp{{font-size:10px;color:var(--text-muted);font-family:var(--font-mono);}}
.refresh-btn{{display:flex;align-items:center;gap:5px;padding:6px 12px;border-radius:7px;border:1px solid rgba(20,40,160,.3);background:rgba(20,40,160,.08);color:var(--samsung-blue);font-size:10px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;cursor:pointer;text-decoration:none;transition:all .2s;font-family:var(--font-mono);white-space:nowrap;}}
.refresh-btn:hover{{background:rgba(20,40,160,.15);border-color:var(--samsung-blue);color:var(--samsung-blue);}}
.refresh-btn svg{{transition:transform .4s;}}
.refresh-btn:hover svg{{transform:rotate(180deg);}}

/* DATE TABS */
.date-tabs-wrap{{background:rgba(245,240,232,.9);border-bottom:1px solid var(--border);backdrop-filter:blur(10px);position:sticky;top:62px;z-index:90;overflow-x:auto;scrollbar-width:none;}}
.date-tabs-wrap::-webkit-scrollbar{{display:none;}}
.date-tabs{{display:flex;gap:0;padding:0 24px;max-width:1440px;margin:0 auto;width:max-content;min-width:100%;}}
.date-tab{{padding:10px 18px;font-size:12px;font-weight:600;color:var(--text-muted);cursor:pointer;border:none;background:transparent;border-bottom:2px solid transparent;white-space:nowrap;transition:all .2s;font-family:var(--font-body);letter-spacing:.02em;}}
.date-tab:hover{{color:var(--text-secondary);}}
.date-tab.active{{color:var(--samsung-blue);border-bottom-color:var(--samsung-blue);}}
.date-tab.today-tab{{color:var(--accent-green);}}
.date-tab.today-tab.active{{border-bottom-color:var(--accent-green);}}

/* SEARCH */
.search-container{{padding:18px 24px 0;max-width:1440px;margin:0 auto;display:flex;gap:10px;align-items:center;flex-wrap:wrap;}}
.search-wrap{{position:relative;flex:1;min-width:200px;max-width:400px;}}
.search-wrap svg{{position:absolute;left:13px;top:50%;transform:translateY(-50%);color:var(--text-muted);pointer-events:none;}}
.search-input{{width:100%;background:var(--bg-card);border:1px solid var(--border);border-radius:8px;padding:9px 13px 9px 38px;font-size:13px;color:var(--text-primary);font-family:var(--font-body);outline:none;transition:border-color .2s;}}
.search-input::placeholder{{color:var(--text-muted);}}
.search-input:focus{{border-color:var(--samsung-blue-accent);}}
.filter-chips{{display:flex;gap:7px;flex-wrap:wrap;}}
.chip{{padding:6px 13px;border-radius:20px;font-size:11px;font-weight:500;cursor:pointer;border:1px solid var(--border);background:transparent;color:var(--text-secondary);transition:all .2s;white-space:nowrap;}}
.chip:hover{{border-color:var(--samsung-blue-accent);color:var(--text-primary);}}
.chip.active{{background:var(--samsung-blue);border-color:var(--samsung-blue);color:#fff;}}

/* SECTION */
.section{{padding:24px 0;}}
.section-label{{font-size:10px;font-weight:700;letter-spacing:.18em;text-transform:uppercase;color:var(--samsung-sky);margin-bottom:14px;display:flex;align-items:center;gap:8px;}}
.section-label::after{{content:'';flex:1;height:1px;background:linear-gradient(90deg,var(--border-blue),transparent);}}

/* TAKEAWAYS */
.takeaways-grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;}}
@media(max-width:900px){{.takeaways-grid{{grid-template-columns:1fr;}}}}
.takeaway-card{{background:linear-gradient(135deg,rgba(20,40,160,.07),rgba(240,235,225,.9));border:1px solid rgba(20,40,160,.15);border-radius:12px;padding:18px;position:relative;overflow:hidden;transition:transform .2s,border-color .2s;box-shadow:0 2px 12px rgba(0,0,0,.06);}}
.takeaway-card:hover{{transform:translateY(-2px);border-color:rgba(20,40,160,.3);box-shadow:0 6px 20px rgba(0,0,0,.1);}}
.takeaway-card::before{{content:'';position:absolute;top:0;left:0;right:0;height:2px;background:linear-gradient(90deg,var(--samsung-blue),#6AABFF);}}
.takeaway-num{{font-family:var(--font-display);font-size:44px;line-height:1;color:rgba(20,40,160,.12);position:absolute;top:10px;right:14px;font-style:italic;}}
.takeaway-trend{{font-size:9px;font-weight:700;letter-spacing:.15em;text-transform:uppercase;color:var(--accent-gold);margin-bottom:7px;font-family:var(--font-mono);}}
.takeaway-title{{font-size:14px;font-weight:700;line-height:1.45;margin-bottom:8px;padding-right:38px;}}
.takeaway-desc{{font-size:12px;color:var(--text-secondary);line-height:1.7;}}

/* STATS */
.stats-bar{{display:flex;border:1px solid var(--border);border-radius:10px;overflow:hidden;margin-bottom:24px;flex-wrap:wrap;background:var(--bg-card);box-shadow:0 1px 6px rgba(0,0,0,.05);}}
.stat-item{{flex:1;min-width:100px;padding:12px 18px;border-right:1px solid var(--border);display:flex;flex-direction:column;gap:3px;}}
.stat-item:last-child{{border-right:none;}}
.stat-value{{font-size:20px;font-weight:900;letter-spacing:-.02em;font-family:var(--font-mono);}}
.stat-label{{font-size:10px;color:var(--text-muted);font-weight:500;}}
.stat-delta{{font-size:10px;font-weight:700;font-family:var(--font-mono);}}
.delta-up{{color:var(--accent-green);}}.delta-down{{color:var(--accent-red);}}

/* NEWS */
.news-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:14px;}}
@media(max-width:580px){{.news-grid{{grid-template-columns:1fr;}}}}
a.news-card{{display:block;text-decoration:none;color:inherit;}}
.news-card{{background:var(--bg-card);border:1px solid var(--border);border-radius:12px;padding:20px;transition:all .25s;animation:fadeInUp .35s ease both;box-shadow:0 1px 6px rgba(0,0,0,.05);}}
.news-card:hover{{background:var(--bg-card-hover);border-color:rgba(20,40,160,.2);transform:translateY(-2px);box-shadow:0 8px 24px rgba(0,0,0,.1);}}
.card-header{{display:flex;justify-content:space-between;align-items:flex-start;gap:10px;margin-bottom:12px;}}
.category-badge{{font-size:9px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;padding:3px 9px;border-radius:4px;white-space:nowrap;font-family:var(--font-mono);}}
.cat-competitor{{background:rgba(192,57,43,.1);color:#A0291D;border:1px solid rgba(192,57,43,.2);}}
.cat-tech{{background:rgba(20,40,160,.1);color:#1428A0;border:1px solid rgba(20,40,160,.2);}}
.cat-macro{{background:rgba(184,134,11,.1);color:#8A6500;border:1px solid rgba(184,134,11,.2);}}
.cat-market{{background:rgba(26,122,74,.1);color:#145C38;border:1px solid rgba(26,122,74,.2);}}
.cat-supply{{background:rgba(100,60,180,.1);color:#5A2EA0;border:1px solid rgba(100,60,180,.2);}}
.cat-samsung{{background:rgba(20,40,160,.1);color:#1428A0;border:1px solid rgba(20,40,160,.25);}}
.cat-reviews{{background:rgba(180,100,20,.1);color:#8A4A00;border:1px solid rgba(180,100,20,.2);}}
.card-time{{font-size:10px;color:var(--text-muted);font-family:var(--font-mono);white-space:nowrap;}}
.card-title{{font-size:15px;font-weight:700;line-height:1.45;margin-bottom:10px;letter-spacing:-.01em;}}
.card-section-label{{font-size:9px;font-weight:700;letter-spacing:.15em;text-transform:uppercase;color:var(--text-muted);margin-bottom:5px;font-family:var(--font-mono);}}
.card-summary{{font-size:12.5px;color:var(--text-secondary);line-height:1.75;margin-bottom:12px;}}
.implications-box{{background:rgba(20,40,160,.05);border:1px solid rgba(20,40,160,.15);border-left:3px solid var(--samsung-blue);border-radius:0 7px 7px 0;padding:10px 13px;margin-bottom:12px;}}
.implications-text{{font-size:12px;color:#2A3060;line-height:1.75;}}
.impl-tags{{display:flex;gap:5px;flex-wrap:wrap;margin-top:7px;}}
.impl-tag{{font-size:9px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;padding:2px 7px;border-radius:3px;font-family:var(--font-mono);}}
.impl-risk{{background:rgba(192,57,43,.1);color:#A0291D;}}
.impl-opp{{background:rgba(26,122,74,.1);color:#145C38;}}
.impl-watch{{background:rgba(184,134,11,.1);color:#8A6500;}}
.card-footer{{display:flex;justify-content:space-between;align-items:center;}}
.media-name{{font-size:11px;font-weight:600;color:var(--text-secondary);}}
.impact-meter{{display:flex;align-items:center;gap:5px;}}
.impact-label{{font-size:9px;color:var(--text-muted);font-family:var(--font-mono);}}
.impact-bars{{display:flex;gap:2px;}}
.impact-bar{{width:3px;height:12px;border-radius:2px;}}
.impact-bar.filled-high{{background:var(--accent-red);}}.impact-bar.filled-med{{background:var(--accent-gold);}}.impact-bar.filled-low{{background:#D4CEBC;}}
.share-btn{{background:transparent;border:1px solid var(--border);border-radius:5px;padding:4px 9px;font-size:10px;font-weight:600;color:var(--text-muted);cursor:pointer;display:flex;align-items:center;gap:4px;transition:all .2s;font-family:var(--font-body);}}
.share-btn:hover{{border-color:var(--samsung-blue);color:var(--samsung-blue);}}
.share-btn.copied{{border-color:var(--accent-green);color:var(--accent-green);}}

/* EMPTY */
.empty-state{{text-align:center;padding:60px 20px;color:var(--text-muted);font-size:14px;display:none;}}
.empty-state.visible{{display:block;}}

/* TOAST */
.toast{{position:fixed;bottom:24px;left:50%;transform:translateX(-50%) translateY(80px);background:var(--accent-green);color:#07090F;font-size:13px;font-weight:700;padding:11px 22px;border-radius:8px;z-index:999;transition:transform .3s cubic-bezier(.34,1.56,.64,1);white-space:nowrap;}}
.toast.show{{transform:translateX(-50%) translateY(0);}}

/* PAT MODAL */
.modal-overlay{{position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:1000;display:flex;align-items:center;justify-content:center;backdrop-filter:blur(4px);opacity:0;pointer-events:none;transition:opacity .2s;}}
.modal-overlay.open{{opacity:1;pointer-events:all;}}
.modal-box{{background:var(--bg-card);border:1px solid var(--border);border-radius:14px;padding:28px;max-width:420px;width:90%;box-shadow:0 20px 60px rgba(0,0,0,.2);}}
.modal-title{{font-size:15px;font-weight:700;margin-bottom:6px;}}
.modal-desc{{font-size:12px;color:var(--text-secondary);line-height:1.7;margin-bottom:16px;}}
.modal-desc a{{color:var(--samsung-blue);}}
.modal-input{{width:100%;border:1px solid var(--border);border-radius:8px;padding:10px 13px;font-size:13px;font-family:var(--font-mono);background:var(--bg-deep);color:var(--text-primary);outline:none;transition:border-color .2s;}}
.modal-input:focus{{border-color:var(--samsung-blue-accent);}}
.modal-actions{{display:flex;gap:9px;margin-top:14px;justify-content:flex-end;}}
.modal-btn{{padding:8px 18px;border-radius:7px;font-size:12px;font-weight:700;cursor:pointer;border:none;font-family:var(--font-body);transition:all .2s;}}
.modal-btn-cancel{{background:transparent;border:1px solid var(--border);color:var(--text-muted);}}
.modal-btn-cancel:hover{{border-color:var(--text-secondary);color:var(--text-secondary);}}
.modal-btn-confirm{{background:var(--samsung-blue);color:#fff;}}
.modal-btn-confirm:hover{{background:var(--samsung-blue-accent);}}

/* ANIMATIONS */
@keyframes fadeInUp{{from{{opacity:0;transform:translateY(14px);}}to{{opacity:1;transform:translateY(0);}}}}
.animate-in{{animation:fadeInUp .4s ease both;}}
.d1{{animation-delay:.05s;}}.d2{{animation-delay:.1s;}}.d3{{animation-delay:.15s;}}

mark{{background:rgba(20,40,160,.12);color:var(--samsung-blue);border-radius:2px;padding:0 2px;}}
::-webkit-scrollbar{{width:5px;}}::-webkit-scrollbar-track{{background:var(--bg-deep);}}::-webkit-scrollbar-thumb{{background:#C8C0AA;border-radius:3px;}}

/* REPORT */
.copy-report-btn{{display:flex;align-items:center;gap:6px;padding:7px 14px;border-radius:7px;border:1px solid var(--samsung-blue);background:rgba(20,40,160,.07);color:var(--samsung-blue);font-size:11px;font-weight:700;cursor:pointer;transition:all .2s;font-family:var(--font-body);white-space:nowrap;}}
.copy-report-btn:hover{{background:var(--samsung-blue);color:#fff;}}
.copy-report-btn.copied{{background:var(--accent-green);border-color:var(--accent-green);color:#fff;}}
.report-section-label{{font-size:11px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:var(--text-secondary);margin-bottom:10px;padding:6px 12px;background:rgba(20,40,160,.05);border-left:3px solid var(--samsung-blue);border-radius:0 6px 6px 0;display:inline-block;}}
.report-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:12px;}}
@media(max-width:580px){{.report-grid{{grid-template-columns:1fr;}}}}
.report-card{{background:var(--bg-card);border:1px solid rgba(20,40,160,.18);border-radius:12px;padding:18px;border-top:3px solid var(--samsung-blue);box-shadow:0 2px 10px rgba(0,0,0,.07);}}
.report-card-external{{border-top-color:var(--accent-gold);border-color:rgba(184,134,11,.2);}}
.report-card-num{{font-size:11px;font-weight:700;color:var(--text-muted);font-family:var(--font-mono);margin-bottom:6px;}}
.report-card-title{{font-size:14px;font-weight:700;line-height:1.5;margin-bottom:8px;}}
.report-card-title a{{color:var(--text-primary);text-decoration:none;}}
.report-card-title a:hover{{color:var(--samsung-blue);text-decoration:underline;}}
.report-card-impl{{font-size:12px;color:var(--text-secondary);line-height:1.75;background:rgba(20,40,160,.04);border-left:3px solid var(--samsung-blue);padding:8px 12px;border-radius:0 6px 6px 0;margin-bottom:10px;}}
.report-card-external .report-card-impl{{border-left-color:var(--accent-gold);background:rgba(184,134,11,.04);}}
.report-card-meta{{display:flex;align-items:center;gap:10px;font-size:10px;color:var(--text-muted);font-family:var(--font-mono);}}

/* FULL LIST */
.pick-badge{{display:inline-block;font-size:10px;font-weight:700;padding:2px 7px;border-radius:5px;margin-bottom:6px;}}
.pick-key{{background:rgba(20,40,160,.10);color:var(--samsung-blue);}}
.pick-cur{{background:rgba(0,0,0,.06);color:var(--text-secondary);}}
.full-list-wrap{{margin-top:22px;border-top:1px solid var(--border);padding-top:14px;}}
.full-list-wrap summary{{cursor:pointer;font-size:13px;font-weight:600;color:var(--text-secondary);padding:6px 0;}}
.full-list-wrap summary:hover{{color:var(--samsung-blue);}}
.full-list-wrap[open] summary{{margin-bottom:10px;}}
.full-list{{display:flex;flex-direction:column;gap:4px;margin-bottom:16px;}}
.full-list-item{{display:flex;align-items:baseline;gap:10px;padding:7px 10px;border-radius:7px;transition:background .15s;}}
.full-list-item:hover{{background:var(--bg-card);}}
.full-list-num{{font-size:10px;font-weight:700;color:var(--text-muted);font-family:var(--font-mono);min-width:22px;flex-shrink:0;}}
.full-list-title{{font-size:13px;color:var(--text-primary);text-decoration:none;line-height:1.5;flex:1;}}
.full-list-title:hover{{color:var(--samsung-blue);text-decoration:underline;}}
.full-list-meta{{font-size:10px;color:var(--text-muted);font-family:var(--font-mono);white-space:nowrap;flex-shrink:0;}}

/* VALUE PROP BANNER */
.value-banner{{background:rgba(20,40,160,.06);border-bottom:1px solid rgba(20,40,160,.1);padding:9px 24px;font-size:12px;color:var(--text-secondary);text-align:center;letter-spacing:.02em;}}
.value-banner strong{{color:var(--samsung-blue);font-weight:700;}}

/* SORT */
.sort-select{{padding:7px 10px;border:1px solid var(--border);border-radius:8px;font-size:12px;color:var(--text-secondary);background:var(--bg-card);cursor:pointer;font-family:var(--font-body);outline:none;}}
.sort-select:focus{{border-color:var(--samsung-blue-accent);}}

/* TAG QUICK FILTERS */
.tag-filters{{display:flex;gap:7px;flex-wrap:wrap;padding:8px 24px 0;max-width:1440px;margin:0 auto;align-items:center;}}
.tag-label{{font-size:10px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:var(--text-muted);font-family:var(--font-mono);margin-right:2px;}}
.tag-chip{{padding:5px 12px;border-radius:20px;font-size:11px;font-weight:600;cursor:pointer;border:1px solid transparent;background:transparent;transition:all .2s;white-space:nowrap;}}
.tag-chip-risk{{color:var(--accent-red);border-color:rgba(192,57,43,.3);background:rgba(192,57,43,.06);}}
.tag-chip-risk:hover,.tag-chip-risk.active{{background:var(--accent-red);color:#fff;border-color:var(--accent-red);}}
.tag-chip-opp{{color:var(--accent-green);border-color:rgba(26,122,74,.3);background:rgba(26,122,74,.06);}}
.tag-chip-opp:hover,.tag-chip-opp.active{{background:var(--accent-green);color:#fff;border-color:var(--accent-green);}}
.tag-chip-watch{{color:var(--accent-gold);border-color:rgba(184,134,11,.3);background:rgba(184,134,11,.06);}}
.tag-chip-watch:hover,.tag-chip-watch.active{{background:var(--accent-gold);color:#fff;border-color:var(--accent-gold);}}
.tag-chip-all{{color:var(--text-muted);border-color:var(--border);}}
.tag-chip-all.active,.tag-chip-all:hover{{background:var(--samsung-blue);color:#fff;border-color:var(--samsung-blue);}}

/* ENHANCED EMPTY STATE */
.empty-info{{margin-top:20px;display:flex;gap:28px;justify-content:center;flex-wrap:wrap;}}
.empty-info-item{{text-align:center;}}
.empty-info-label{{font-size:10px;color:var(--text-muted);text-transform:uppercase;letter-spacing:.1em;font-family:var(--font-mono);}}
.empty-info-value{{font-size:13px;font-weight:700;color:var(--text-secondary);margin-top:4px;}}
.empty-hint{{margin-top:16px;font-size:12px;color:var(--text-muted);}}
.empty-hint a{{color:var(--samsung-blue);text-decoration:none;font-weight:600;}}
.empty-hint a:hover{{text-decoration:underline;}}

/* SOURCE CREDIBILITY */
.trust-bar{{display:flex;align-items:center;gap:16px;padding:8px 0;flex-wrap:wrap;}}
.trust-item{{display:flex;align-items:center;gap:5px;font-size:10px;color:var(--text-muted);font-family:var(--font-mono);}}
.trust-dot{{width:5px;height:5px;border-radius:50%;background:var(--accent-green);}}
</style>
</head>
<body>

<!-- HEADER -->
<header>
  <div class="header-inner">
    <div class="header-left">
      <div class="logo-mark">SEC</div>
      <div>
        <div class="header-title-main">Global Appliance Strategy Briefing</div>
        <div class="header-title-sub">Samsung Electronics · DA Division · Executive Intelligence</div>
      </div>
    </div>
    <div class="header-right">
      <div class="live-badge"><span class="live-dot"></span>LIVE</div>
      <div class="timestamp" id="ts">—</div>
      <button class="refresh-btn" id="collectBtn" onclick="triggerCollection()">
        <svg id="collectIcon" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M21 2v6h-6"/><path d="M3 12a9 9 0 0 1 15-6.7L21 8"/><path d="M3 22v-6h6"/><path d="M21 12a9 9 0 0 1-15 6.7L3 16"/></svg>
        <span id="collectLabel">지금 수집</span>
      </button>
    </div>
  </div>
</header>

<!-- VALUE PROP -->
<div class="value-banner">
  지난 <strong>24시간</strong> 내 글로벌 가전 업계 뉴스 중, <strong>삼성 DA 전략에 영향 있는 이슈만</strong> 선별한 브리핑 — 18종 키워드 자동 수집 · 중복 제거 · 한국어 번역
</div>

<!-- DATE TABS -->
<div class="date-tabs-wrap">
  <div class="date-tabs" id="dateTabs"></div>
</div>

<!-- SEARCH -->
<div class="search-container wrapper">
  <div class="search-wrap">
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/></svg>
    <input class="search-input" type="text" id="searchInput" placeholder="키워드 검색 (예: Samsung, LFP, Whirlpool)">
  </div>
  <select class="sort-select" id="sortSelect" title="정렬 기준">
    <option value="rank">추천순</option>
    <option value="time">최신순</option>
    <option value="impact">영향도순</option>
  </select>
  <div class="filter-chips" id="filterChips">
    <button class="chip active" data-cat="ALL">전체</button>
    <button class="chip" data-cat="Samsung DA">삼성 가전</button>
    <button class="chip" data-cat="Competitor Analysis">경쟁사</button>
    <button class="chip" data-cat="Product Reviews">제품 리뷰</button>
    <button class="chip" data-cat="Technology Trend">기술 트렌드</button>
    <button class="chip" data-cat="Macro / Policy">매크로·정책</button>
    <button class="chip" data-cat="Market Dynamics">시장 동향</button>
    <button class="chip" data-cat="Supply Chain">공급망</button>
  </div>
</div>

<!-- TAG FILTERS -->
<div class="tag-filters wrapper" id="tagFilters">
  <span class="tag-label">이슈 필터</span>
  <button class="tag-chip tag-chip-all active" data-tag="ALL">전체</button>
  <button class="tag-chip tag-chip-risk" data-tag="risk">🔴 위기 이슈</button>
  <button class="tag-chip tag-chip-opp" data-tag="opp">🟢 기회 신호</button>
  <button class="tag-chip tag-chip-watch" data-tag="watch">🟡 모니터링</button>
</div>

<!-- MAIN -->
<main class="wrapper">
  <div class="section animate-in d1">
    <div class="stats-bar" id="statsBar"></div>
  </div>

  <!-- 보고서 섹션 -->
  <div class="section animate-in d2" id="reportSection">
    <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;margin-bottom:16px;">
      <div class="section-label" style="margin-bottom:0;">오늘의 추천 브리핑</div>
      <button class="copy-report-btn" id="copyReportBtn" onclick="copyFullReport()">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>
        보고서 전체 복사
      </button>
    </div>
    <div class="report-section-label" id="samsungLabel">🔵 삼성 가전</div>
    <div class="report-grid" id="samsungGrid"></div>
    <div class="report-section-label" id="externalLabel" style="margin-top:20px;">🌐 외부·경쟁사</div>
    <div class="report-grid" id="externalGrid"></div>
  </div>

  <!-- 전체 기사 리스트 -->
  <div class="section animate-in d3">
    <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;margin-bottom:14px;">
      <div class="section-label" style="margin-bottom:0;" id="feedLabel">⭐ 오늘 볼 기사</div>
      <button class="copy-report-btn" id="viewToggle" onclick="toggleView()">전체 기사 보기</button>
      <button class="copy-report-btn" id="copyMustBtn" onclick="copyMustList()">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>
        <span id="copyMustLabel">오늘 볼 기사 복사</span>
      </button>
    </div>
    <div class="news-grid" id="newsGrid"></div>
    <div class="empty-state" id="emptyState">
      <div style="font-size:32px;margin-bottom:12px;">📭</div>
      <div id="emptyTitle" style="font-size:15px;font-weight:700;color:var(--text-secondary);margin-bottom:8px;">오늘은 관련 뉴스가 없습니다</div>
      <div id="emptyDesc" style="font-size:13px;color:var(--text-muted);line-height:1.7;"></div>
      <div class="empty-info" id="emptyInfo">
        <div class="empty-info-item"><div class="empty-info-label">마지막 수집</div><div class="empty-info-value" id="emptyLastFetch">—</div></div>
        <div class="empty-info-item"><div class="empty-info-label">다음 자동 수집</div><div class="empty-info-value" id="emptyNextFetch">—</div></div>
        <div class="empty-info-item"><div class="empty-info-label">모니터링 키워드</div><div class="empty-info-value">18종</div></div>
        <div class="empty-info-item"><div class="empty-info-label">수집 대상 매체</div><div class="empty-info-value">글로벌 주요 언론</div></div>
      </div>
      <div class="empty-hint" id="emptyHint"></div>
    </div>
    <details class="full-list-wrap" id="fullListWrap">
      <summary id="fullListSummary">전체 기사 제목 펼치기</summary>
      <div class="full-list" id="fullList"></div>
    </details>
  </div>
</main>

<div class="toast" id="toast">✓ 클립보드에 복사되었습니다</div>

<!-- PAT MODAL -->
<div class="modal-overlay" id="patModal">
  <div class="modal-box">
    <div class="modal-title">🔑 GitHub Personal Access Token</div>
    <div class="modal-desc">
      수집을 즉시 실행하려면 GitHub PAT이 필요합니다.<br>
      <strong>필요 권한:</strong> <code>repo</code> 또는 <code>actions:write</code><br>
      <a href="https://github.com/settings/tokens/new?scopes=repo&description=Samsung+DA+Briefing" target="_blank" rel="noopener">토큰 생성하기 →</a><br><br>
      토큰은 이 브라우저에만 저장되며 외부로 전송되지 않습니다.
    </div>
    <input class="modal-input" type="password" id="patInput" placeholder="ghp_xxxxxxxxxxxxxxxxxxxx" autocomplete="off">
    <div class="modal-actions">
      <button class="modal-btn modal-btn-cancel" onclick="closePatModal()">취소</button>
      <button class="modal-btn modal-btn-confirm" onclick="confirmPat()">저장 후 수집 시작</button>
    </div>
  </div>
</div>

<script>
const ALL_DATA  = {all_data_json};
const DATES     = {dates_json};
const LATEST    = {latest_json};

const catClass = {{"Competitor Analysis":"cat-competitor","Technology Trend":"cat-tech","Macro / Policy":"cat-macro","Market Dynamics":"cat-market","Supply Chain":"cat-supply","Samsung DA":"cat-samsung","Product Reviews":"cat-reviews"}};
const catLabel = {{"Competitor Analysis":"경쟁사 동향","Technology Trend":"기술 트렌드","Macro / Policy":"매크로·정책","Market Dynamics":"시장 동향","Supply Chain":"공급망","Samsung DA":"삼성 가전","Product Reviews":"제품 리뷰"}};

let curDate = LATEST;
let curCat  = 'ALL';
let curQ    = '';
let curTag  = 'ALL';
let curSort = 'rank';
let curView = 'must';   // 'must' = 오늘 볼 기사만, 'all' = 전체

// ── 날짜 탭 렌더 ──────────────────────────────────────────────────────────
function renderTabs() {{
  const today = new Date().toLocaleDateString('ko-KR',{{year:'numeric',month:'2-digit',day:'2-digit'}}).replace(/\. /g,'-').replace('.','');
  const tabs  = document.getElementById('dateTabs');
  tabs.innerHTML = DATES.map((d,i) => {{
    const isToday  = (i === 0);
    const label    = isToday ? '📅 오늘' : d.replace(/^\\d{{4}}-/,'').replace('-','월 ')+'일';
    const active   = d === curDate ? 'active' : '';
    const todayCls = isToday ? 'today-tab' : '';
    return `<button class="date-tab ${{active}} ${{todayCls}}" onclick="switchDate('${{d}}')">${{label}}</button>`;
  }}).join('');
}}

// ── 날짜 전환 ─────────────────────────────────────────────────────────────
function switchDate(date) {{
  curDate = date;
  curCat  = 'ALL';
  curQ    = '';
  curTag  = 'ALL';
  curView = 'must';
  document.getElementById('searchInput').value = '';
  document.querySelectorAll('.chip').forEach(c => c.classList.toggle('active', c.dataset.cat === 'ALL'));
  document.querySelectorAll('.tag-chip').forEach(c => c.classList.toggle('active', c.dataset.tag === 'ALL'));
  renderTabs();
  renderStats();
  renderReport();
  renderFullList();
  renderTakeaways();
  render();
}}

// ── 현재 날짜 데이터 가져오기 ─────────────────────────────────────────────
function curData() {{
  return ALL_DATA[curDate] || {{}};
}}

// ── 오늘 볼 기사 (키미디어 + 선별) ───────────────────────────────────────────────────────────
function mustRank() {{
  const m = {{}};
  (curData().must_read || []).forEach((u,i) => {{ m[u] = i; }});
  return m;
}}
function mustArticles() {{
  const rank = mustRank();
  const seen = new Set();
  return (curData().articles || []).filter(a => {{
    if (!(a.url in rank) || seen.has(a.url)) return false;
    seen.add(a.url); return true;
  }}).sort((a,b) => rank[a.url] - rank[b.url]);
}}
function toggleView() {{
  curView = curView === 'must' ? 'all' : 'must';
  render();
}}

// ── 보고서 카드 렌더 ─────────────────────────────────────────────────────
function reportCardHtml(item, num, isExternal) {{
  const cls = isExternal ? 'report-card report-card-external' : 'report-card';
  const impl = item.strategic_implications || item.summary_kr || '';
  return `
    <div class="${{cls}}">
      <div class="report-card-num">${{String(num).padStart(2,'0')}}</div>
      <div class="report-card-title"><a href="${{item.url}}" target="_blank" rel="noopener">${{item.title||''}}</a></div>
      ${{impl ? `<div class="report-card-impl">${{impl}}</div>` : ''}}
      <div class="report-card-meta">
        <span>${{item.media||''}}</span>
        <span>·</span>
        <span>${{item.time||''}}</span>
        <span>·</span>
        <span>${{catLabel[item.category]||item.category||''}}</span>
      </div>
    </div>`;
}}

function renderReport() {{
  const d        = curData();
  const selected = d.selected || {{}};
  const samsung  = selected.samsung  || [];
  const external = selected.external || [];

  document.getElementById('samsungLabel').textContent  = `🔵 삼성 가전 (${{samsung.length}}건)`;
  document.getElementById('externalLabel').textContent = `🌐 외부·경쟁사 (${{external.length}}건)`;

  document.getElementById('samsungGrid').innerHTML =
    samsung.length  ? samsung.map((a,i) => reportCardHtml(a, i+1, false)).join('') :
    '<div style="color:var(--text-muted);font-size:13px;padding:12px 0;">선택된 삼성 기사 없음</div>';

  document.getElementById('externalGrid').innerHTML =
    external.length ? external.map((a,i) => reportCardHtml(a, samsung.length+i+1, true)).join('') :
    '<div style="color:var(--text-muted);font-size:13px;padding:12px 0;">선택된 외부 기사 없음</div>';
}}

// ── 전체 기사 리스트 렌더 ────────────────────────────────────────────────
function renderFullList() {{
  const articles = curData().articles || [];
  document.getElementById('fullListSummary').textContent = `전체 기사 제목 ${{articles.length}}건 펼치기`;
  document.getElementById('fullList').innerHTML = articles.map((a,i) =>
    `<div class="full-list-item">
      <span class="full-list-num">${{i+1}}</span>
      <a class="full-list-title" href="${{a.url}}" target="_blank" rel="noopener">${{a.title||''}}</a>
      <span class="full-list-meta">${{a.media||''}} · ${{a.time||''}}</span>
    </div>`
  ).join('');
}}

// ── 보고서 전체 복사 ─────────────────────────────────────────────────────
function copyFullReport() {{
  const d = curData();
  const selected = d.selected || {{}};
  const samsung  = selected.samsung  || [];
  const external = selected.external || [];
  const date     = d.date_display || curDate;

  let text = `📋 Samsung DA 전략 브리핑 — ${{date}}\\n`;
  text += `==================================================\\n\\n`;

  if (samsung.length) {{
    text += `■ 삼성 가전 주요 동향\\n\\n`;
    samsung.forEach((a,i) => {{
      text += `${{i+1}}. ${{a.title||''}}\\n`;
      if (a.strategic_implications) text += `   → ${{a.strategic_implications}}\\n`;
      text += `   출처: ${{a.media||''}} | 🔗 ${{a.url||''}}\\n\\n`;
    }});
  }}

  if (external.length) {{
    text += `■ 외부·경쟁사 동향\\n\\n`;
    external.forEach((a,i) => {{
      text += `${{samsung.length+i+1}}. ${{a.title||''}}\\n`;
      if (a.strategic_implications) text += `   → ${{a.strategic_implications}}\\n`;
      text += `   출처: ${{a.media||''}} | 🔗 ${{a.url||''}}\\n\\n`;
    }});
  }}

  text += `──────────────────────────────────────────────────\\n`;
  text += mustCopyText(d);

  text += `\\n— Samsung Electronics DA Division · ${{date}}`;

  navigator.clipboard.writeText(text).then(() => {{
    const btn = document.getElementById('copyReportBtn');
    btn.classList.add('copied');
    btn.innerHTML = '✓ 복사됨';
    showToast('✓ 보고서가 클립보드에 복사되었습니다');
    setTimeout(() => {{
      btn.classList.remove('copied');
      btn.innerHTML = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>보고서 전체 복사';
    }}, 3000);
  }});
}}

// ── 오늘 볼 기사(키미디어 + 선별)만 복사 ─────────────────────────────────────
// 전체 기사 목록은 복사하지 않는다 (코니님 요청 12-14)
function mustLists(d) {{
  const byUrl = {{}};
  (d.articles || []).forEach(a => {{ if (a.url && !(a.url in byUrl)) byUrl[a.url] = a; }});
  const pick = urls => (urls || []).map(u => byUrl[u]).filter(Boolean);
  return {{ key: pick(d.key_media), cur: pick(d.curated) }};
}}
function mustCopyText(d) {{
  const {{key, cur}} = mustLists(d);
  let text = `⭐ 오늘 볼 기사 (키미디어 ${{key.length}}건 · 선별 ${{cur.length}}건)\\n\\n`;
  let n = 0;
  if (key.length) {{
    text += `■ 키미디어 (${{key.length}}건)\\n\\n`;
    key.forEach(a => {{ n++; text += `${{n}}. ${{a.title||''}} (${{a.media||''}})\\n   🔗 ${{a.url||''}}\\n`; }});
    text += `\\n`;
  }}
  if (cur.length) {{
    text += `■ 선별 기사 (${{cur.length}}건)\\n\\n`;
    cur.forEach(a => {{ n++; text += `${{n}}. ${{a.title||''}} (${{a.media||''}})\\n   🔗 ${{a.url||''}}\\n`; }});
  }}
  return text;
}}
function copyMustList() {{
  const d = curData();
  const date = d.date_display || curDate;
  const text = mustCopyText(d).replace('\\n', ` — ${{date}}\\n`);
  navigator.clipboard.writeText(text).then(() => showToast('✓ 오늘 볼 기사가 복사되었습니다'));
}}

// ── 타임스탬프 ───────────────────────────────────────────────────────────
function updateTs() {{
  const d = curData();
  document.getElementById('ts').textContent = d.generated_at_display || '—';
}}

// ── STATS ────────────────────────────────────────────────────────────────
function renderStats() {{
  updateTs();
  const articles = curData().articles || [];
  const cc = curData().category_counts || {{}};
  const highRisk = articles.filter(a => (a.tags||[]).includes('risk') && a.impact >= 4).length;
  const riskLevel = highRisk >= 4 ? 'High' : highRisk >= 2 ? 'Med' : 'Low';
  const riskCls   = highRisk >= 2 ? 'delta-down' : 'delta-up';
  const riskTxt   = highRisk >= 4 ? '↑ 위기 이슈 집중' : highRisk >= 2 ? '→ 주의 필요' : '↓ 안정적';
  document.getElementById('statsBar').innerHTML = `
    <div class="stat-item"><span class="stat-value">${{articles.length}}</span><span class="stat-label">수집 기사 수 (24h)</span></div>
    <div class="stat-item"><span class="stat-value">${{cc['Samsung DA']||0}}</span><span class="stat-label">삼성 가전 뉴스</span><span class="stat-delta delta-up">자사 모니터링</span></div>
    <div class="stat-item"><span class="stat-value">${{cc['Competitor Analysis']||0}}</span><span class="stat-label">경쟁사 동향</span></div>
    <div class="stat-item"><span class="stat-value">${{cc['Product Reviews']||0}}</span><span class="stat-label">제품 리뷰·순위</span></div>
    <div class="stat-item"><span class="stat-value">${{riskLevel}}</span><span class="stat-label">금일 시장 리스크</span><span class="stat-delta ${{riskCls}}">${{riskTxt}}</span></div>`;
}}

// ── TAKEAWAYS ───────────────────────────────────────────────────────────
function renderTakeaways() {{
  const takeaways = curData().takeaways || [];
  const nums = ['01','02','03'];
  document.getElementById('takeawaysGrid').innerHTML = takeaways.map((t,i) => `
    <div class="takeaway-card">
      <span class="takeaway-num">${{nums[i]||''}}</span>
      <div class="takeaway-trend">${{t.trend_label||''}}</div>
      <div class="takeaway-title">${{t.title||''}}</div>
      <div class="takeaway-desc">${{t.desc||''}}</div>
    </div>`).join('') || '<div style="color:var(--text-muted);font-size:13px;padding:20px 0;">데이터 없음</div>';
}}

// ── HELPERS ──────────────────────────────────────────────────────────────
function impactBars(n) {{
  let h=''; for(let i=1;i<=5;i++) h+=`<span class="impact-bar ${{i<=n?(n>=4?'filled-high':'filled-med'):'filled-low'}}"></span>`; return h;
}}
function tagsHtml(tags) {{
  const m={{risk:['impl-risk','🔴 위기'],opp:['impl-opp','🟢 기회'],watch:['impl-watch','🟡 모니터링']}};
  return (tags||[]).filter(t=>m[t]).map(t=>`<span class="impl-tag ${{m[t][0]}}">${{m[t][1]}}</span>`).join('');
}}
function hl(text,q) {{
  if(!q||!text) return text||'';
  return text.replace(new RegExp(`(${{q.replace(/[.*+?^${{}}()|[\\]\\\\]/g,'\\\\$&')}})`, 'gi'),'<mark>$1</mark>');
}}

function pickBadge(item) {{
  if (item.key_media) return '<span class="pick-badge pick-key">키미디어</span>';
  if (item.curated)   return `<span class="pick-badge pick-cur">선별${{item.guideline_score ? ' ' + item.guideline_score + '점' : ''}}</span>`;
  return '';
}}

// ── CARD HTML ─────────────────────────────────────────────────────────────
function cardHtml(item) {{
  const t  = (item.title||'').replace(/`/g,"'");
  const s  = (item.summary_kr||'').replace(/`/g,"'");
  const im = (item.strategic_implications||'').replace(/`/g,"'");
  return `<a class="news-card" href="${{item.url}}" target="_blank" rel="noopener noreferrer">
    <div class="card-header">
      <span class="category-badge ${{catClass[item.category]||'cat-market'}}">${{catLabel[item.category]||item.category}}</span>
      <div style="display:flex;align-items:center;gap:7px;">
        <span class="card-time">${{item.time||''}}</span>
        <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="color:var(--text-muted)"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>
      </div>
    </div>
    ${{pickBadge(item)}}<div class="card-title">${{hl(item.title,curQ)}}</div>
    <div class="card-section-label">What Happened</div>
    <div class="card-summary">${{hl(item.summary_kr,curQ)}}</div>
    <div class="card-section-label">Strategic Implications</div>
    <div class="implications-box">
      <div class="implications-text">${{hl(item.strategic_implications,curQ)}}</div>
      <div class="impl-tags">${{tagsHtml(item.tags)}}</div>
    </div>
    <div class="card-footer">
      <div style="display:flex;align-items:center;gap:8px;">
        <span class="media-name">${{item.media||''}}</span>
        <div class="impact-meter"><span class="impact-label">영향도</span><div class="impact-bars">${{impactBars(item.impact)}}</div></div>
      </div>
      <button class="share-btn" onclick="event.preventDefault();event.stopPropagation();copyCard(this,\`${{t}}\`,\`${{s}}\`,\`${{im}}\`,\`${{item.media}}\`,\`${{item.url}}\`)">
        <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>복사
      </button>
    </div>
  </a>`;
}}

// ── RENDER ───────────────────────────────────────────────────────────────
function nextCollectionTime() {{
  const now = new Date();
  const next = new Date();
  next.setUTCHours(5, 50, 0, 0); // 14:50 KST = 05:50 UTC
  if (now >= next) next.setDate(next.getDate() + 1);
  const diffMs = next - now;
  const diffH  = Math.floor(diffMs / 3600000);
  const diffM  = Math.floor((diffMs % 3600000) / 60000);
  return `약 ${{diffH}}시간 ${{diffM}}분 후 (14:50 KST)`;
}}

function render() {{
  const q        = curQ.toLowerCase();
  const all      = curData().articles || [];
  const must     = mustArticles();
  // 오늘 볼 기사가 없는 날(예: 수집 0건)은 전체를 보여 준다
  const view     = (curView === 'must' && must.length) ? 'must' : 'all';
  const articles = view === 'must' ? must : all;
  const rank     = mustRank();
  let filtered = articles.filter(a => {{
    const catOk = curCat === 'ALL' || a.category === curCat;
    const tagOk = curTag === 'ALL' || (a.tags||[]).includes(curTag);
    const txtOk = !q || (a.title+a.summary_kr+a.strategic_implications).toLowerCase().includes(q);
    return catOk && tagOk && txtOk;
  }});

  // 정렬
  if (curSort === 'impact') {{
    filtered = filtered.slice().sort((a,b) => (b.impact||0) - (a.impact||0));
  }} else if (curSort === 'rank') {{
    // 오늘 볼 기사 순서 먼저, 나머지는 점수 순
    const r = a => (a.url in rank) ? rank[a.url] : 1e6 - (a.article_score||0);
    filtered = filtered.slice().sort((a,b) => r(a) - r(b));
  }} else {{
    filtered = filtered.slice().sort((a,b) => (b.pub_ts||0) - (a.pub_ts||0));
  }}

  const empty = document.getElementById('emptyState');
  const d     = curData();
  const allArticles = d.articles || [];

  const nKey = (d.key_media || []).length, nCur = (d.curated || []).length;
  document.getElementById('feedLabel').textContent = view === 'must'
    ? `⭐ 오늘 볼 기사 — ${{d.date_display || curDate}} (키미디어 ${{nKey}}건 · 선별 ${{nCur}}건${{filtered.length !== must.length ? ` 중 ${{filtered.length}}건` : ''}})`
    : `전체 기사 — ${{d.date_display || curDate}} (${{filtered.length}}건)`;
  const cml = document.getElementById('copyMustLabel');
  if (cml) cml.textContent = `오늘 볼 기사 복사 (${{nKey + nCur}}건)`;
  const tog = document.getElementById('viewToggle');
  tog.style.display = must.length ? '' : 'none';
  tog.textContent   = view === 'must' ? `전체 ${{all.length}}건 보기` : '오늘 볼 기사만 보기';

  if (!filtered.length) {{
    document.getElementById('newsGrid').innerHTML = '';
    empty.classList.add('visible');

    if (allArticles.length === 0) {{
      document.getElementById('emptyTitle').textContent = '해당 날짜에 수집된 뉴스가 없습니다';
      document.getElementById('emptyDesc').textContent = '가전 업계 주요 뉴스가 없었거나 수집이 아직 완료되지 않았습니다.';
      document.getElementById('emptyLastFetch').textContent = d.generated_at_display || '수집 기록 없음';
      document.getElementById('emptyNextFetch').textContent = nextCollectionTime();
      document.getElementById('emptyHint').innerHTML =
        `수집 대상: Samsung Bespoke · Jet Bot · LG · Whirlpool · Haier · Bosch 외 18종 키워드`;
    }} else {{
      document.getElementById('emptyTitle').textContent = '검색 결과가 없습니다';
      document.getElementById('emptyDesc').textContent = view === 'must'
        ? `오늘 볼 기사 중에는 이 조건에 맞는 기사가 없습니다. 전체 ${{allArticles.length}}건에서 찾아보세요.`
        : `현재 필터 조건으로는 결과가 없습니다. 총 ${{allArticles.length}}건 수집됨.`;
      document.getElementById('emptyLastFetch').textContent = d.generated_at_display || '—';
      document.getElementById('emptyNextFetch').textContent = nextCollectionTime();
      document.getElementById('emptyHint').innerHTML =
        view === 'must'
          ? `<a href="#" onclick="toggleView();return false;">전체 기사에서 보기</a> 또는 <a href="#" onclick="resetFilters();return false;">필터 초기화</a>`
          : `<a href="#" onclick="resetFilters();return false;">필터 초기화</a>하거나 다른 키워드를 시도해보세요.`;
    }}
    return;
  }}
  empty.classList.remove('visible');
  document.getElementById('newsGrid').innerHTML = filtered.map(cardHtml).join('');
}}

function resetFilters() {{
  curCat = 'ALL'; curTag = 'ALL'; curQ = '';
  document.getElementById('searchInput').value = '';
  document.querySelectorAll('.chip').forEach(c => c.classList.toggle('active', c.dataset.cat === 'ALL'));
  document.querySelectorAll('.tag-chip').forEach(c => c.classList.toggle('active', c.dataset.tag === 'ALL'));
  render();
}}

// ── EVENTS ───────────────────────────────────────────────────────────────
document.getElementById('filterChips').addEventListener('click', e => {{
  const chip = e.target.closest('.chip'); if(!chip) return;
  document.querySelectorAll('.chip').forEach(c => c.classList.remove('active'));
  chip.classList.add('active'); curCat = chip.dataset.cat; render();
}});
document.getElementById('searchInput').addEventListener('input', e => {{
  curQ = e.target.value.trim(); render();
}});
document.getElementById('sortSelect').addEventListener('change', e => {{
  curSort = e.target.value; render();
}});
document.getElementById('tagFilters').addEventListener('click', e => {{
  const chip = e.target.closest('.tag-chip'); if(!chip) return;
  document.querySelectorAll('.tag-chip').forEach(c => c.classList.remove('active'));
  chip.classList.add('active'); curTag = chip.dataset.tag; render();
}});

function copyCard(btn,title,summary,impl,media,url) {{
  const text = `📋 [Samsung DA 전략 브리핑]\\n\\n■ ${{title}}\\n\\n▶ 현황\\n${{summary}}\\n\\n▶ 전략적 비고\\n${{impl}}\\n\\n출처: ${{media}}\\n🔗 ${{url}}\\n\\n— Samsung Electronics DA Division · ${{new Date().toLocaleDateString('ko-KR')}}`;
  navigator.clipboard.writeText(text).then(() => {{
    btn.classList.add('copied'); btn.textContent='✓ 복사됨';
    showToast('✓ 클립보드에 복사되었습니다');
    setTimeout(() => {{
      btn.classList.remove('copied');
      btn.innerHTML='<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>복사';
    }}, 2000);
  }});
}}

// ── COLLECTION TRIGGER ────────────────────────────────────────────────────
const GH_OWNER = 'konidoni';
const GH_REPO  = 'News-Letter';
const GH_WORKFLOW = 'daily.yml';

function triggerCollection() {{
  const token = localStorage.getItem('gh_pat');
  if (!token) {{
    document.getElementById('patModal').classList.add('open');
    setTimeout(() => document.getElementById('patInput').focus(), 100);
    return;
  }}
  runWorkflow(token);
}}

function closePatModal() {{
  document.getElementById('patModal').classList.remove('open');
  document.getElementById('patInput').value = '';
}}

function confirmPat() {{
  const token = document.getElementById('patInput').value.trim();
  if (!token) return;
  localStorage.setItem('gh_pat', token);
  closePatModal();
  runWorkflow(token);
}}

async function runWorkflow(token) {{
  const btn   = document.getElementById('collectBtn');
  const label = document.getElementById('collectLabel');
  const icon  = document.getElementById('collectIcon');

  btn.disabled = true;
  label.textContent = '수집 중...';
  icon.style.animation = 'spin 1s linear infinite';
  icon.style.transformOrigin = 'center';

  // spin keyframe 동적 추가 (최초 1회)
  if (!document.getElementById('spinStyle')) {{
    const s = document.createElement('style');
    s.id = 'spinStyle';
    s.textContent = '@keyframes spin{{from{{transform:rotate(0deg)}}to{{transform:rotate(360deg)}}}}';
    document.head.appendChild(s);
  }}

  try {{
    const res = await fetch(
      `https://api.github.com/repos/${{GH_OWNER}}/${{GH_REPO}}/actions/workflows/${{GH_WORKFLOW}}/dispatches`,
      {{
        method: 'POST',
        headers: {{
          'Authorization': `Bearer ${{token}}`,
          'Accept': 'application/vnd.github+json',
          'X-GitHub-Api-Version': '2022-11-28',
          'Content-Type': 'application/json'
        }},
        body: JSON.stringify({{ ref: 'main' }})
      }}
    );

    if (res.status === 204) {{
      label.textContent = '✓ 수집 시작됨';
      icon.style.animation = '';
      showToast('✓ 수집이 시작되었습니다 — 약 3~5분 후 자동 업데이트됩니다');
      setTimeout(() => {{
        label.textContent = '지금 수집';
        btn.disabled = false;
      }}, 5000);
    }} else if (res.status === 401 || res.status === 403) {{
      localStorage.removeItem('gh_pat');
      label.textContent = '지금 수집';
      icon.style.animation = '';
      btn.disabled = false;
      showToast('❌ 토큰 인증 실패 — 다시 시도하면 재입력할 수 있습니다', true);
    }} else {{
      const body = await res.json().catch(()=>({{}}));
      throw new Error(body.message || `HTTP ${{res.status}}`);
    }}
  }} catch(e) {{
    label.textContent = '지금 수집';
    icon.style.animation = '';
    btn.disabled = false;
    showToast('❌ 오류: ' + e.message, true);
  }}
}}

function showToast(msg, isError) {{
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.style.background = isError ? 'var(--accent-red)' : 'var(--accent-green)';
  t.style.color = '#fff';
  t.classList.add('show');
  setTimeout(() => t.classList.remove('show'), 4000);
}}

// 모달 외부 클릭 시 닫기
document.getElementById('patModal').addEventListener('click', e => {{
  if (e.target === e.currentTarget) closePatModal();
}});
// Enter 키로 확인
document.getElementById('patInput').addEventListener('keydown', e => {{
  if (e.key === 'Enter') confirmPat();
}});

// ── INIT ─────────────────────────────────────────────────────────────────
renderTabs();
renderStats();
renderReport();
renderFullList();
renderTakeaways();
render();
</script>
</body>
</html>"""


def main():
    manifest  = load_manifest()
    dates     = manifest.get("dates", [])

    # 모든 날짜 데이터 로드
    days_data = {}
    for d in dates:
        data = load_day(d)
        if data:
            days_data[d] = data

    if not days_data:
        print("[WARN] No data files found in data/. Run fetch_news.py first.")
        # 빈 페이지라도 생성
        days_data = {}

    html = build_html(manifest, days_data)
    Path(OUTPUT_FILE).write_text(html, encoding="utf-8")
    print(f"✅ Dashboard built → {{OUTPUT_FILE}}")
    print(f"   날짜 탭: {{len(days_data)}}일치 아카이브")
    print(f"   최신: {{manifest.get('latest')}}")


if __name__ == "__main__":
    main()
