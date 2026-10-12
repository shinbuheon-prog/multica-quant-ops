"""킬 규칙 선택 필드 confirm_by(확인 대기) · direction(방향 조건) — 2026-10-12 B-3 2차 대표 결정.

kill_check가 쓴 kill_status.csv를 소비처(notify_signals)가 그대로 읽어 「확인 대기」를 발동으로 세지 않는지까지 잇는다.
날짜는 전부 시험 입력이다(--today로 준다 — 오늘 날짜에 기대지 않는다).
"""
from __future__ import annotations

import csv
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def _mod(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


kc = _mod("kill_check")
ns = _mod("notify_signals")
_spec = importlib.util.spec_from_file_location("s9an_signals", REPO / "fundamentals_pipeline" / "s9an_signals.py")
s9an = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s9an)

QS = [("2025-01-01", "2025-03-31"), ("2025-04-01", "2025-06-30"), ("2025-07-01", "2025-09-30"), ("2025-10-01", "2025-12-31")]
FACT_COLS = ["ticker", "concept", "start", "end", "val", "filed", "accn"]


def _facts(path: Path, gp: dict[str, list[float]]) -> None:
    """종목별 분기 매출 100 · 매출총이익 gp → 매출총이익률 = gp/100."""
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FACT_COLS)
        w.writeheader()
        for t, vals in gp.items():
            for (st, en), g in zip(QS, vals):
                for c, v in (("REV", 100), ("GP", g)):
                    w.writerow({"ticker": t, "concept": c, "start": st, "end": en, "val": v, "filed": "2026-01-01", "accn": "a"})


def _rule(t, rid="K1", **kw):
    return dict({"ticker": t, "id": rid, "kind": "quant", "metric": "gross_margin_q", "op": "<", "threshold": 0.47,
                 "consecutive": 1}, **kw)


def _kill_check(tmp: Path, rules: list[dict], today: str) -> tuple[list[dict], Path]:
    root = tmp / today
    (root / "ops/quant").mkdir(parents=True)
    (root / "rules.json").write_text(json.dumps({"rules": rules}, ensure_ascii=False), encoding="utf-8")
    out = root / ns.KILL_REL
    r = subprocess.run([sys.executable, str(REPO / "tools/kill_check.py"), "--facts", str(tmp / "facts.csv"),
                        "--rules", str(root / "rules.json"), "--out", str(out), "--today", today],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr
    with open(out, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return rows, root


@pytest.fixture
def facts(tmp_path):
    # FALL: 48 → 47 → 44 (내려오는 중) · RISE: 40 → 42 → 45 · ONE: 한 분기뿐
    _facts(tmp_path / "facts.csv", {"FALL": [48, 47, 44], "RISE": [40, 42, 45], "ONE": [44]})   # zip이 ONE을 한 분기로 자른다
    return tmp_path


def test_확인_대기는_kill_status에_그대로_적히고_알림이_세지_않는다(facts):
    rules = [_rule("FALL", confirm_by="2026-10-23")]
    rows, root = _kill_check(facts, rules, "2026-10-12")
    assert [r["status"] for r in rows] == ["확인 대기"]
    assert "confirm_by 2026-10-23" in rows[0]["detail"] and "44.0%" in rows[0]["detail"]
    assert "발동" not in rows[0]["detail"]                      # 시트가 /발동/으로 찾는다
    assert ns.kill_items(root) == []                             # 알림 대상 아님
    # confirm_by 당일부터는 평소처럼 발동 → 알림 대상
    rows2, root2 = _kill_check(facts, rules, "2026-10-23")
    assert [r["status"] for r in rows2] == ["발동"]
    assert [i.key for i in ns.kill_items(root2)] == ["kill|FALL|K1|발동"]


def test_방향_조건_세_갈래(facts):
    rules = [_rule("FALL", direction="rising"),                                  # 문턱 충족 · 감소 → 근접
             _rule("RISE", op=">", threshold=0.44, direction="rising"),         # 45 > 44 · 42 → 45 증가 → 발동
             _rule("ONE", direction="rising")]                                  # 한 분기뿐 → 데이터 부족
    rows, root = _kill_check(facts, rules, "2026-10-12")
    got = {r["ticker"]: r["status"] for r in rows}
    assert got == {"FALL": "근접", "RISE": "발동", "ONE": "데이터 부족"}
    assert "방향 미충족" in next(r for r in rows if r["ticker"] == "FALL")["detail"]
    # 근접은 원래대로 알리고, 데이터 부족은 알리지 않는다
    assert sorted(i.key for i in ns.kill_items(root)) == ["kill|FALL|K1|근접", "kill|RISE|K1|발동"]


def test_방향_발동도_confirm_by_전이면_확인_대기(facts):
    rows, _ = _kill_check(facts, [_rule("RISE", op=">", threshold=0.44, direction="rising", confirm_by="2026-10-23")],
                          "2026-10-22")
    assert rows[0]["status"] == "확인 대기"


def test_날짜가_지나도_새_분기가_없으면_확인_대기를_유지한다(facts):
    """confirm_basis_quarter = 결정 때 본 최신 분기. FALL의 최신은 2025-09 — 같은 숫자로 날짜만 지나 발동하지 않는다."""
    rules = [_rule("FALL", confirm_by="2026-10-23", confirm_basis_quarter="2025-09")]
    rows, root = _kill_check(facts, rules, "2026-11-30")
    assert rows[0]["status"] == "확인 대기"
    assert "새 분기 없음" in rows[0]["detail"] and "발동" not in rows[0]["detail"]
    assert ns.kill_items(root) == []


def test_날짜가_지나고_새_분기가_들어오면_평소대로_발동한다(tmp_path):
    _facts(tmp_path / "facts.csv", {"FALL": [48, 47, 44, 43]})                 # 2025-12 분기가 새로 들어옴
    rules = [_rule("FALL", confirm_by="2026-10-23", confirm_basis_quarter="2025-09")]
    rows, root = _kill_check(tmp_path, rules, "2026-11-30")
    assert rows[0]["status"] == "발동" and rows[0]["detail"].startswith("2025-12 43.0%")
    assert [i.key for i in ns.kill_items(root)] == ["kill|FALL|K1|발동"]


@pytest.mark.parametrize("bad", ["Q2", "2025-99", "2025-13-01"])
def test_결정_기준_분기가_달력에_없으면_confirm_by_전이라도_발동(facts, bad):
    """Codex 리뷰 #156 P1 — 형식이 틀린 confirm_basis_quarter가 발동을 숨기지 않는다."""
    rows, root = _kill_check(facts, [_rule("FALL", confirm_by="2026-10-23", confirm_basis_quarter=bad)], "2026-10-12")
    assert rows[0]["status"] == "발동" and "형식 오류" in rows[0]["detail"]
    assert [i.key for i in ns.kill_items(root)] == ["kill|FALL|K1|발동"]


def test_확인_대기와_데이터_부족은_시트_킬_신호를_켜지_않는다(facts):
    """Codex 리뷰 #156 P2 — kill_status.csv → s9an(시트 「킬상태」 · 「관심신호」). 판정이 끝나지 않은 규칙이 하나라도 있으면
    킬 신호(kill_clear)는 꺼지고, 종목 판정이 「미발동」으로 보이지 않는다."""
    rules = [_rule("FALL", confirm_by="2026-10-23"), _rule("FALL", "K2", threshold=0.30),          # 확인 대기 + 미발동
             _rule("ONE", direction="rising"), _rule("ONE", "K2", threshold=0.30),               # 데이터 부족 + 미발동
             _rule("RISE", threshold=0.30)]                                                      # 미발동만 — 대조군
    rows, _ = _kill_check(facts, rules, "2026-10-12")
    assert [r["status"] for r in rows] == ["확인 대기", "미발동", "데이터 부족", "미발동", "미발동"]
    kills = s9an.kill_lines(rows)
    assert (kills["FALL"]["head"], kills["ONE"]["head"], kills["RISE"]["head"]) == ("확인 대기", "미발동", "미발동")
    flags = json.loads((REPO / "ops/ledgers/signal_rules.json").read_text(encoding="utf-8"))["flags"]
    clear = next(f for f in flags if f["test"] == "kill_clear")
    assert [s9an.flag_on(clear, {}, kills[t]) for t in ("FALL", "ONE", "RISE")] == [False, False, True]


def test_today_기본값은_KST():
    assert kc.KST.utcoffset(None).total_seconds() == 9 * 3600
