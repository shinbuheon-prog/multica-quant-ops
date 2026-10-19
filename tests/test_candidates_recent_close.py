"""N10(2026-10-19) — 투자대기 가격전용 행의 「최근종가 · 최근종가일」.

왜: 시트 「투자대기」 현재가는 GOOGLEFINANCE 실패(도쿄 등) 뒤 「기준종가」(사람 손값 ref_price, 50종목 중 19만 있음)로
내려와 31행이 빈칸이었다. 레포 일별 시세(ops/prices/daily_prices.csv)는 49/50 있으니 그걸 별도 열로 싣는다 — 기준종가는 덮지 않는다.
시험은 레포 데이터(watchlist_priceonly_export_generated.csv · daily_prices.csv)로 49/50 이상 채워짐을 확인한다.
candidate_rules.json은 사람 소유 파일이라 columns_out을 고치지 않고, 열은 tools/candidates.py TOOL_COLS가 태그 앞에 붙인다.
"""
import csv
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("candidates_tool", ROOT / "tools" / "candidates.py")
cand = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cand)

WATCH = ROOT / "ops/quant/watchlist_priceonly_export_generated.csv"
DAILY = ROOT / "ops/prices/daily_prices.csv"
RULES = ROOT / "ops/ledgers/candidate_rules.json"


def _rows(p):
    with open(p, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _build(daily):
    with open(RULES, encoding="utf-8") as f:
        rules = json.load(f)
    out, _ = cand.build([], _rows(WATCH), {}, rules, daily=daily)
    return out, rules


def test_self_test_passes(capsys):
    assert cand.self_test()


def test_repo_data_fills_at_least_49_of_50():
    out, _ = _build(cand.load_daily_latest(DAILY))
    po = [o for o in out if o["구분"] != "US"]
    filled = [o for o in po if o["최근종가"]]
    assert len(po) == 50, len(po)
    assert len(filled) >= 49, (len(filled), [o["티커"] for o in po if not o["최근종가"]])
    for o in filled:
        float(o["최근종가"])                          # 숫자다
        assert o["최근종가일"] >= "2026-01-01", o     # 날짜다(지어낸 값 아님)
    for o in po:
        if not o["최근종가"]:
            assert o["최근종가일"] == "시세 없음", o  # 빈칸 + 메모


def test_recent_close_matches_daily_prices_latest_row():
    """값 단위 대조 — 종목마다 daily_prices의 stale 아닌 최신 행 close와 같다."""
    latest = {}
    for r in _rows(DAILY):
        if r.get("stale", "").lower() == "true" or not r.get("close"):
            continue
        if r["ticker"] not in latest or r["date"] > latest[r["ticker"]][0]:
            latest[r["ticker"]] = (r["date"], float(r["close"]))
    out, _ = _build(cand.load_daily_latest(DAILY))
    checked = 0
    for o in out:
        if o["최근종가"]:
            assert (o["최근종가일"], float(o["최근종가"])) == latest[o["티커"]], o["티커"]
            checked += 1
    assert checked >= 49


def test_ref_price_untouched_and_us_rows_blank():
    """기준종가(사람 손값)는 그대로 · US 행은 최근종가 빈칸(가격전용만 채운다)."""
    watch = _rows(WATCH)
    out, rules = _build(cand.load_daily_latest(DAILY))
    ref = {r["ticker"]: r.get("ref_price", "") for r in watch}
    for o in out:
        assert o["기준종가"] == ref[o["티커"]], o["티커"]
    sheet = [{"티커": "US1", "매력도": "A", "판정": "중립", "킬상태": "", "현재가여력": "-10% (x)"}]
    out_us, _ = cand.build(sheet, [], {}, rules, daily={"US1": ("2026-10-14", 1.0)})
    assert out_us[0]["최근종가"] == "" and out_us[0]["최근종가일"] == ""


def test_write_adds_tool_columns_without_touching_rules(tmp_path):
    out, rules = _build(cand.load_daily_latest(DAILY))
    p = tmp_path / "c.csv"
    cand.write(out, str(p), rules)
    with open(p, encoding="utf-8") as f:
        header = f.readline().strip().split(",")
    assert header[-3:] == ["최근종가", "최근종가일", "태그"]
    assert "최근종가" not in rules["columns_out"]       # 사람 소유 파일은 그대로
    assert header[:-3] == rules["columns_out"]


def test_missing_daily_file_gives_blank_not_error():
    out, _ = _build(cand.load_daily_latest("/nonexistent/daily_prices.csv"))
    assert all(o["최근종가"] == "" and o["최근종가일"] == "시세 없음" for o in out if o["구분"] != "US")
