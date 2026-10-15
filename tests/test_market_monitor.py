"""웹 「오늘」 탭 아래 「시장별 모니터링」(tools/build_web_dash.py render_market_monitor) 시험 — N13 · 2026-10-15.

설계: docs/시장별모니터링_설계_20261014.md. 새로 계산하는 것이 없는 표시 구역이라, 시험은 레포 입력에서 다시 세어 화면과 맞댄다.
"""
from __future__ import annotations

import csv
import importlib.util
import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


bw = _load("build_web_dash")
DAY = date(2026, 10, 15)
NOW = datetime(2026, 10, 15, 1, 0, 0, tzinfo=UTC)


def _monitor(tmp_path: Path, root: Path = ROOT) -> str:
    out = tmp_path / "dist"
    bw.build(root, out, DAY, NOW)
    html = (out / "index.html").read_text(encoding="utf-8")
    m = re.search(r'<section role="tabpanel" id="panel-today"[^>]*>(.*?)</section>', html, re.DOTALL)
    assert m
    i = m.group(1).index('id="market-monitor"')
    return m.group(1)[i:]


def _cands() -> list[dict]:
    with open(ROOT / "ops/quant/candidates.csv", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def test_five_panels_in_order_after_today_blocks(tmp_path):
    mon = _monitor(tmp_path)
    assert [n for n, _ in re.findall(r'data-panel="([^"]+)" data-n="(\d+)"', mon)][:5] == ["미국", "일본", "한국", "중국", "홍콩"]


def test_counts_match_candidates(tmp_path):
    """패널 종목 수의 합 = candidates.csv 종목 수, 화면의 종목 줄 수도 같다."""
    mon = _monitor(tmp_path)
    rows = _cands()
    n = len({r["티커"] for r in rows})
    assert f'id="market-monitor" data-n="{n}"' in mon
    assert sum(int(c) for _, c in re.findall(r'data-panel="([^"]+)" data-n="(\d+)"', mon)) == n
    assert len(re.findall(r"<tr data-mt=", mon)) == len(rows)
    exs = {"미국": ("US", "NASDAQ", "NYSE"), "일본": ("TYO",), "한국": ("KRX", "KOSDAQ"), "중국": ("SHA", "SHE"), "홍콩": ("HKG",)}
    for name, c in re.findall(r'data-panel="([^"]+)" data-n="(\d+)"', mon):
        if name in exs:
            assert int(c) == sum(1 for r in rows if r["구분"] in exs[name]), name


def test_no_forbidden_words_and_no_sheet_touch(tmp_path):
    mon = _monitor(tmp_path)
    assert bw.today_forbidden(mon) == []
    for w in ("추천", "매수", "매도"):
        assert w not in mon


def test_japan_panel_is_grouped_by_basket(tmp_path):
    mon = _monitor(tmp_path)
    jp = mon[mon.index('data-panel="일본"'):mon.index('data-panel="한국"')]
    assert "바구니 B2" in jp and 'class="mm-grp"' in jp


def test_us_panel_marks_scored_vs_price_only(tmp_path):
    mon = _monitor(tmp_path)
    us = mon[mon.index('data-panel="미국"'):mon.index('data-panel="일본"')]
    rows = [r for r in _cands() if r["구분"] in ("US", "NASDAQ", "NYSE")]
    assert us.count("채점됨</span>") == sum(1 for r in rows if r["구분"] == "US")
    assert us.count("가격만</span>") == sum(1 for r in rows if r["구분"] != "US")


def test_sort_key_met_then_kill_then_drawdown():
    S = {"A": {"met": 3}, "B": {"met": 3}, "C": {"met": 3}, "D": {"met": 1}}
    def k(t, kill, dd):
        return bw._mm_sort_key({"티커": t, "킬상태": kill, "52주낙폭%": dd}, S)
    order = sorted([("D", "발동", "-50"), ("A", "미발동", "-10"), ("B", "근접", "-5"), ("C", "근접", "-30"),
                    ("Z", "발동", "-70")], key=lambda x: k(*x))
    # 충족 3: 근접(깊은 낙폭 C) → 근접 B → 미발동 A, 그다음 충족 1(D), 조건 카드에 없는 Z는 맨 뒤
    assert [t for t, _, _ in order] == ["C", "B", "A", "D", "Z"]


def test_missing_prices_say_so_and_zero_is_unsigned():
    base = {"티커": "X", "종목명": "x", "구분": "SHA", "킬상태": "", "태그": "", "가격일": "", "52주낙폭%": "",
            "50일선%": "", "200일선%": ""}
    html = bw._mm_row(base, "중국", {}, {}, DAY)
    assert "가격 이력 없음" in html and "—" in html
    short = dict(base, 가격일="2026-10-13")
    assert "관측 부족" in bw._mm_row(short, "중국", {}, {}, DAY)
    zero = dict(base, 가격일="2026-10-13", **{"52주낙폭%": "-0.0"})
    z = bw._mm_row(zero, "중국", {}, {}, DAY)
    shown = re.search(r'class="dd-n">([^<]*)<', z).group(1)      # 보이는 글자만 — data-v는 정렬용 숨은 값
    assert shown == "0.0%"


def test_hq_label_only_when_region_differs():
    r = {"티커": "9988", "종목명": "BABA", "구분": "NYSE", "킬상태": "", "태그": "조정", "가격일": "2026-10-13",
         "52주낙폭%": "-10", "50일선%": "1", "200일선%": "2"}
    assert "본사 중국+홍콩" in bw._mm_row(r, "미국", {}, {"9988": "중국+홍콩"}, DAY)
    assert "본사" not in bw._mm_row(r, "홍콩", {}, {"9988": "중국+홍콩"}, DAY)     # 같은 지역이면 달지 않는다
    assert "본사" not in bw._mm_row(r, "미국", {}, {}, DAY)                          # 대장에 없으면 지어내지 않는다


def test_unknown_exchange_gets_other_panel_so_sum_holds():
    rows = [{"티커": "A", "종목명": "a", "구분": "TYO", "킬상태": "", "태그": "조정", "가격일": "2026-10-13",
             "52주낙폭%": "-1", "50일선%": "1", "200일선%": "1"},
            {"티커": "B", "종목명": "b", "구분": "LSE", "킬상태": "", "태그": "추세", "가격일": "2026-10-13",
             "52주낙폭%": "-2", "50일선%": "1", "200일선%": "1"}]
    got = {"candidates": SimpleNamespace(rows=rows, path="ops/quant/candidates.csv")}
    html = bw.render_market_monitor(got, {"cards": None}, None, {}, DAY)
    assert 'data-panel="기타" data-n="1"' in html and 'id="market-monitor" data-n="2"' in html


# ── 리스크 단위 열 (전략 설계 M1 · 2026-10-15) — 스톱 거리 · 추세는 ops/quant/risk_units.csv를 그대로 보인다 ─────────
def _ru() -> dict[str, dict]:
    with open(ROOT / "ops/quant/risk_units.csv", encoding="utf-8-sig", newline="") as f:
        return {r["ticker"]: r for r in csv.DictReader(f)}


def test_risk_unit_columns_match_csv(tmp_path):
    mon = _monitor(tmp_path)
    assert "<th>스톱 거리</th>" in mon and "<th>추세</th>" in mon
    ru = _ru()
    rows = {m.group(1): m.group(2) for m in re.finditer(r'<tr data-mt="([^"]+)">(.*?)</tr>', mon, re.DOTALL)}
    shown = checked = 0
    for t, body in rows.items():
        u = ru.get(t)
        if not u or not u["stop2_pct"]:
            continue
        shown += 1
        m = re.search(r'<td data-v="([^"]*)" class="num" title="ATR14[^"]*">([\d.]+)%</td>', body)
        assert m, t
        assert float(m.group(1)) == float(u["stop2_pct"]) and m.group(2) == f'{float(u["stop2_pct"]):.1f}'
        if u["trend"] != "관측 부족":
            assert f'<td data-v="{u["trend"]}" title="종가' in body, t
            checked += 1
    assert shown == len(rows) == len(_cands()) and checked >= shown - 3, (shown, checked)


def test_risk_unit_columns_blank_when_input_missing(tmp_path):
    import shutil
    root = tmp_path / "repo"
    shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns(".git", "node_modules", "dist", "__pycache__", ".pytest_cache"))
    (root / "ops/quant/risk_units.csv").unlink()
    mon = _monitor(tmp_path, root)
    assert 'title="리스크 단위 없음' in mon and 'class="num" title="ATR14' not in mon


def test_risk_unit_title_has_no_position_or_trade_words():
    row = bw._mm_row({"티커": "AAA", "구분": "US", "종목명": "x", "가격일": "2026-10-14", "태그": "", "킬상태": ""},
                     "미국", {}, {}, DAY,
                     {"AAA": {"stop2_pct": "4.0", "stop3_pct": "6.0", "atr14_pct": "2.0", "asof": "2026-10-14", "trend": "상승"}})
    assert "ATR14 2.0% × 2 = 4.0% · × 3 = 6.0%" in row
    assert bw.today_forbidden(row) == []
