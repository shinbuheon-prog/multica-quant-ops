"""종목별 조건 카드(tools/condition_cards.py) 시험 — 합성 입력 · 손계산.

세 상태 판정 · 확인 불가를 충족으로 세지 않음 · 덮어쓰기 우선 · 상태 변화 감지(직전 회차 대비) ·
가격전용 종목에 재무 조건이 「해당 없음」 · 금칙어 0 · 새 관심종목이 다음 회차에 카드를 얻음 · 워크플로 단계.
"""

from __future__ import annotations

import csv
import importlib.util
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ASOF = date(2026, 10, 9)


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


cc = _load("condition_cards")
cand = _load("candidates")
ss = _load("street_snapshot")

DEFAULTS = json.loads((ROOT / "ops/ledgers/condition_defaults.제안_20261012.json").read_text(encoding="utf-8"))
CAND_COLS = ["구분", "티커", "종목명", "건전성v2등급", "P/E백분위", "P/S백분위", "가격일"]


def write_csv(path: Path, rows: list[dict], cols: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = cols or list(rows[0])
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def snap(t: str, mean, low="", high="", asof: str = "2026-09-28", currency: str = "USD", n: str = "9") -> dict:
    """컨센서스 스냅샷 한 행(ops/analysis/street/snapshot/ · tools/street_snapshot.py COLS)."""
    return {"ticker": t, "target_mean": str(mean), "n_opinions": n, "target_low": str(low), "target_high": str(high),
            "currency": currency, "source": "x", "asof": asof, "collected_on": asof}


def write_snapshot(root: Path, rows: list[dict], name: str = "consensus_20260928.csv") -> None:
    write_csv(root / ss.SNAPSHOT_DIR / name, rows, ss.COLS)


def series(t: str, closes: list[float], end: date = ASOF) -> list[dict]:
    """끝날짜에서 거꾸로 하루씩 — 손계산이 쉬운 가짜 거래일."""
    n = len(closes)
    return [{"ticker": t, "timestamp": (end - timedelta(days=n - 1 - i)).isoformat(), "open": "", "high": "", "low": "",
             "close": f"{c}", "adj_close": f"{c}", "volume": "1"} for i, c in enumerate(closes)]


def make_root(tmp_path: Path, *, prices: dict[str, list[float]] | None = None, candidates: list[dict] | None = None,
              kill: list[dict] | None = None, consensus: list[dict] | None = None, watch: list[dict] | None = None,
              kill_rules: list[dict] | None = None, deep: list[dict] | None = None) -> Path:
    root = tmp_path
    led = root / "ops/ledgers"
    led.mkdir(parents=True, exist_ok=True)
    (led / "condition_defaults.제안_20261012.json").write_text(json.dumps(DEFAULTS, ensure_ascii=False), encoding="utf-8")
    prices = prices if prices is not None else {
        # DIP: 고점 100이 52주 창 안 · 마지막 200봉 70 → 낙폭 −30 · 200일선 0 → A3 충족
        "DIP": [100.0] * 52 + [70.0] * 200,
        # UP: 꾸준히 오름 → 낙폭 0 → A3 미충족
        "UP": [50 + i * 0.5 for i in range(260)],
        # JP1: 봉 30개 → A3 확인 불가
        "JP1": [1000.0] * 30,
    }
    rows = [r for t, cl in prices.items() for r in series(t, cl)]
    write_csv(root / "ops/prices/prices_long_history.csv", rows,
              ["ticker", "timestamp", "open", "high", "low", "close", "adj_close", "volume"])
    candidates = candidates if candidates is not None else [
        {"구분": "US", "티커": "DIP", "종목명": "딥", "건전성v2등급": "B", "P/E백분위": "", "P/S백분위": "12.0", "가격일": "2026-10-08"},
        {"구분": "US", "티커": "UP", "종목명": "업", "건전성v2등급": "C", "P/E백분위": "90.0", "P/S백분위": "95.0", "가격일": "2026-10-08"},
        {"구분": "TYO", "티커": "JP1", "종목명": "일본1", "건전성v2등급": "", "P/E백분위": "", "P/S백분위": "", "가격일": "이력 없음"},
    ]
    write_csv(root / "ops/quant/candidates.csv", candidates, CAND_COLS)
    write_csv(root / "ops/quant/kill_status.csv", kill if kill is not None else [
        {"ticker": "DIP", "id": "K1", "kind": "quant", "status": "미발동", "metric": "m", "detail": "", "source_text": ""},
        {"ticker": "UP", "id": "K1", "kind": "quant", "status": "미발동", "metric": "m", "detail": "", "source_text": ""},
        {"ticker": "UP", "id": "K2", "kind": "unstructured", "status": "미구조화", "metric": "", "detail": "", "source_text": ""},
    ], ["ticker", "id", "kind", "status", "metric", "detail", "source_text"])
    (led / "kill_rules.json").write_text(json.dumps({"rules": kill_rules or []}, ensure_ascii=False), encoding="utf-8")
    write_snapshot(root, consensus if consensus is not None else [
        snap("DIP", 100, 75, 150),       # DIP 현재가 70: 최저 75 이상 → 충족 / 최고 150 미만
        snap("UP", 150, 100, 170),       # UP 현재가 179.5: 최저 100 · 평균 150×0.85=127.5 위 → 미충족 / 최고 170 이상 → B1 충족
    ])
    write_csv(led / "watchlist_priceonly.csv", watch if watch is not None else [
        {"ticker": "JP1", "target_price": "900", "target_price_date": "2026-09-20"},
    ], ["ticker", "target_price", "target_price_date"])
    write_csv(led / "deep_analysis_index.csv", deep if deep is not None else [
        {"ticker": "DIP", "analyzed_on": "2026-06-01", "skill_score": "", "skill_verdict": "", "file": "", "note": ""},
    ], ["ticker", "analyzed_on", "skill_score", "skill_verdict", "file", "note"])
    (root / "ops/quant/run_summary.json").write_text(json.dumps({"measured_on": "2026-10-09"}), encoding="utf-8")
    return root


def cards_of(root: Path) -> dict[tuple[str, str], dict]:
    return {(r["티커"], r["조건ID"]): r for r in cc.read_csv(root / cc.CARDS_REL)}


def signals_of(root: Path) -> list[dict]:
    return cc.read_csv(root / cc.SIGNALS_REL)


# ── 세 상태 ───────────────────────────────────────────────────────────────────
def test_three_states_hand_computed(tmp_path):
    root = make_root(tmp_path)
    res = cc.run(root)
    C = cards_of(root)
    assert res["asof"] == ASOF                                   # 가격 이력 마지막 날짜 — 리터럴 아님
    # DIP: P/S백분위 12 ≤ 20 → 충족(P/E 빈칸이어도 OR이라 충족)
    assert C[("DIP", "A1")]["상태"] == cc.MET
    # DIP: 현재가 70 ≤ 최저 75 → 충족
    assert C[("DIP", "A2")]["상태"] == cc.MET
    # DIP: 낙폭 70/100−1 = −30 ≤ −25 · 200일선 0 ≥ −5 → 충족
    assert C[("DIP", "A3")]["상태"] == cc.MET
    assert "-30.0%" in C[("DIP", "A3")]["근거값"] and "+0.0%" in C[("DIP", "A3")]["근거값"]
    assert C[("DIP", "A4")]["상태"] == cc.MET                    # 등급 B
    assert C[("DIP", "A5")]["상태"] == cc.MET                    # 킬 전부 정량 · 미발동
    # UP: 백분위 90·95 → 미충족 · 179.5 > 최저 100 · > 127.5 → 미충족 · 낙폭 0 → 미충족 · C → 미충족
    for cid in ("A1", "A2", "A3", "A4"):
        assert C[("UP", cid)]["상태"] == cc.NOT, cid
    # UP: K2 미구조화 → 논지 확인 불가(판정한 척하지 않음)
    # UP: 정량 K1 미발동 + 미구조화 K2 → 진입 「논지」는 정량만 본다 → 충족, K2는 C6로
    assert C[("UP", "A5")]["상태"] == cc.MET and "C6" in C[("UP", "A5")]["근거값"]
    # JP1: 봉 30개 → 가격 위치 확인 불가
    assert C[("JP1", "A3")]["상태"] == cc.UNK
    assert "봉 30개 < 252" in C[("JP1", "A3")]["근거값"]


def test_unknown_never_counts_as_met(tmp_path):
    root = make_root(tmp_path)
    S = cc.summarize(cc.run(root)["cards"])
    assert (S["DIP"]["met"], S["DIP"]["m"], S["DIP"]["unk"]) == (5, 5, 0)
    assert (S["UP"]["met"], S["UP"]["m"], S["UP"]["unk"]) == (1, 5, 0)
    # JP1: A1·A4 해당 없음 · A2 스냅샷에 없음 → 해당 없음(대장 target_price는 A2가 읽지 않는다) · A3(봉 부족) 확인 불가
    #   · A5 킬 기준 없음(가격전용) → 해당 없음
    assert (S["JP1"]["met"], S["JP1"]["m"], S["JP1"]["unk"]) == (0, 1, 1)
    assert cc.entry_text(S["UP"]) == "진입 조건 충족 1/5"


def test_kleene_or_partial_unknown(tmp_path):
    """한쪽이 미충족이고 다른 쪽이 빈칸이면 OR은 확인 불가 — 미충족으로도 충족으로도 단정하지 않는다."""
    root = make_root(tmp_path, candidates=[
        {"구분": "US", "티커": "DIP", "종목명": "딥", "건전성v2등급": "", "P/E백분위": "50", "P/S백분위": "", "가격일": "2026-10-08"},
    ], prices={"DIP": [100.0] * 52 + [70.0] * 200})
    cc.run(root)
    C = cards_of(root)
    assert C[("DIP", "A1")]["상태"] == cc.UNK
    assert C[("DIP", "A4")]["상태"] == cc.UNK                    # 등급 빈칸


def test_stale_inputs_are_unknown(tmp_path):
    """낡은 컨센서스 · 낡은 시세 · 단위 의심은 판정하지 않는다."""
    root = make_root(tmp_path, consensus=[
        snap("DIP", 100, 75, 150, asof="2026-01-02"),                          # 280일 전 > 90
        snap("UP", 15, 10, 17),                                                # 179.5÷15 ≈ 12 > 5 — 단위 의심
    ], prices={"DIP": [100.0] * 52 + [70.0] * 200, "UP": [50 + i * 0.5 for i in range(260)],
               "JP1": [1000.0] * 30})
    # JP1만 낡게: 끝날짜를 20일 앞당긴다
    p = root / "ops/prices/prices_long_history.csv"
    rows = [r for r in cc.read_csv(p) if r["ticker"] != "JP1"] + series("JP1", [1000.0] * 30, ASOF - timedelta(days=20))
    write_csv(p, rows, ["ticker", "timestamp", "open", "high", "low", "close", "adj_close", "volume"])
    cc.run(root)
    C = cards_of(root)
    assert C[("DIP", "A2")]["상태"] == cc.UNK and "낡음" in C[("DIP", "A2")]["근거값"]
    assert C[("UP", "A2")]["상태"] == cc.UNK and "단위" in C[("UP", "A2")]["근거값"]
    assert C[("UP", "B1")]["상태"] == cc.UNK
    assert C[("JP1", "B3")]["상태"] == cc.UNK and "가격 낡음" in C[("JP1", "B3")]["근거값"]


# ── 가격전용 · 이익실현 · 논지 점검 ────────────────────────────────────────────
def test_priceonly_financial_conditions_not_applicable(tmp_path):
    root = make_root(tmp_path)
    cc.run(root)
    C = cards_of(root)
    for cid in ("A1", "A4", "B2", "C2"):
        assert C[("JP1", cid)]["상태"] == cc.NA, cid
    assert C[("JP1", "A1")]["분류"] == cc.PRICE_ONLY
    # SEC 종목에는 대장 target_price가 없으면 B3 해당 없음
    assert C[("DIP", "B3")]["상태"] == cc.NA


def test_profit_zone(tmp_path):
    root = make_root(tmp_path)
    S = cc.summarize(cc.run(root)["cards"])
    C = cards_of(root)
    # UP: 179.5 ≥ 최고 170 → B1 · P/E백분위 90 ≥ 85 → B2
    assert (C[("UP", "B1")]["상태"], C[("UP", "B2")]["상태"]) == (cc.MET, cc.MET)
    assert "의 106%" in C[("UP", "B1")]["근거값"]                 # 179.5/170 = 1.0559
    # JP1: 1000 ≥ target 900 → B3
    assert C[("JP1", "B3")]["상태"] == cc.MET
    assert (S["UP"]["zone"], S["JP1"]["zone"], S["DIP"]["zone"]) == (True, True, False)


def test_thesis_check_triggers(tmp_path):
    root = make_root(tmp_path, kill=[
        {"ticker": "DIP", "id": "K1", "kind": "quant", "status": "근접", "metric": "m", "detail": "", "source_text": ""},
        {"ticker": "UP", "id": "K1", "kind": "quant", "status": "발동", "metric": "m", "detail": "", "source_text": ""},
    ], kill_rules=[{"ticker": "DIP", "id": "K1", "확인_예정": "2026-10-14"},     # 5일 뒤 → 7일 이내
                   {"ticker": "UP", "id": "K1", "확인_예정": "2026-11-30"}])
    led = root / "ops/ledgers"
    key = {"proposed_on": "2026-09-01", "source": "session", "kind": "편입", "proposal": "UP 편입 제안"}
    write_csv(led / "decision_inbox_proposed_20260901.csv", [dict(key, ticker="UP", evidence_path="ops/x")],
              ["proposed_on", "source", "ticker", "kind", "proposal", "evidence_path"])
    write_csv(led / "decision_premortem_20260901.csv", [dict(key, reason_1="a", reason_2="b", reason_3="c", check_by="2026-10-01")],
              ["proposed_on", "source", "kind", "proposal", "reason_1", "reason_2", "reason_3", "check_by"])
    cc.run(root)
    C = cards_of(root)
    assert (C[("DIP", "C1")]["상태"], C[("UP", "C1")]["상태"]) == (cc.MET, cc.MET)       # 근접 · 발동
    assert (C[("DIP", "A5")]["상태"], C[("UP", "A5")]["상태"]) == (cc.MET, cc.NOT)       # 근접은 발동이 아님
    assert (C[("DIP", "C3")]["상태"], C[("UP", "C3")]["상태"]) == (cc.MET, cc.NOT)
    assert C[("UP", "C4")]["상태"] == cc.MET and C[("DIP", "C4")]["상태"] == cc.NA
    # DIP 심층분석 2026-06-01 → 130일 > 90
    assert C[("DIP", "C5")]["상태"] == cc.MET and "130일 전" in C[("DIP", "C5")]["근거값"]
    # 확인 예정일 열이 아예 없으면 지어내지 않고 확인 불가
    root2 = make_root(tmp_path / "b")
    cc.run(root2)
    assert cards_of(root2)[("DIP", "C3")]["상태"] == cc.UNK


# ── 덮어쓰기 ──────────────────────────────────────────────────────────────────
def test_override_wins_for_that_ticker_only(tmp_path):
    root = make_root(tmp_path)
    write_csv(root / cc.OVERRIDES_REL, [
        {"ticker": "DIP", "param": "val_pct_max", "value": "10", "note": "사람", "set_on": "2026-10-10"},
        {"ticker": "UP", "param": "health_grades", "value": "A|B|C", "note": "사람", "set_on": "2026-10-10"},
    ], ["ticker", "param", "value", "note", "set_on"])
    cc.run(root)
    C = cards_of(root)
    assert C[("DIP", "A1")]["상태"] == cc.UNK                    # P/S 12 > 10 · P/E 빈칸 → 확인 불가(더는 충족 아님)
    assert C[("DIP", "A1")]["기준출처"] == cc.SRC_OVERRIDE and "≤ 10" in C[("DIP", "A1")]["기준"]
    assert C[("UP", "A4")]["상태"] == cc.MET                     # C가 허용됨
    assert C[("DIP", "A3")]["기준출처"] == cc.SRC_PROPOSED        # 덮지 않은 것은 세션 제안


def test_human_defaults_beat_proposal(tmp_path):
    root = make_root(tmp_path)
    human = json.loads(json.dumps(DEFAULTS))
    human["params"]["val_pct_max"]["value"] = 5
    (root / "ops/ledgers/condition_defaults.json").write_text(json.dumps(human, ensure_ascii=False), encoding="utf-8")
    res = cc.run(root)
    assert res["ctx"]["defaults_src"] == cc.SRC_HUMAN
    assert cards_of(root)[("DIP", "A1")]["상태"] == cc.UNK       # P/S 12 > 5 · P/E 빈칸 → 확인 불가


def test_unknown_override_param_stops(tmp_path):
    root = make_root(tmp_path)
    write_csv(root / cc.OVERRIDES_REL, [{"ticker": "DIP", "param": "nope", "value": "1"}], ["ticker", "param", "value"])
    with pytest.raises(cc.InputError):
        cc.run(root)


def test_missing_defaults_is_input_error(tmp_path):
    root = make_root(tmp_path)
    (root / "ops/ledgers/condition_defaults.제안_20261012.json").unlink()
    assert cc.main(["--root", str(root)]) == 1


# ── 변화 감지 ─────────────────────────────────────────────────────────────────
def _shift_prices(root: Path, changes: dict[str, list[float]], end: date) -> None:
    p = root / "ops/prices/prices_long_history.csv"
    rows = [r for r in cc.read_csv(p) if r["ticker"] not in changes]
    for t, cl in changes.items():
        rows += series(t, cl, end)
    write_csv(p, rows, ["ticker", "timestamp", "open", "high", "low", "close", "adj_close", "volume"])


def test_change_detection_vs_previous_run(tmp_path):
    root = make_root(tmp_path)
    first = cc.run(root)
    assert first["baseline"] and signals_of(root) == []            # 기준선 회차는 신호 0
    nxt = ASOF + timedelta(days=1)
    # 다음 날: DIP 반등 70 → 95 (최저 75 위 · 평균×0.85=85 위 → A2 해제, 낙폭 −5 → A3 해제)
    #          UP 하락 179.5 → 120 (최고 170 아래 → B1 이탈 · 평균×0.85 = 127.5 이하 → A2 새로 충족)
    _shift_prices(root, {"DIP": [100.0] * 52 + [70.0] * 199 + [95.0], "UP": [50 + i * 0.5 for i in range(259)] + [120.0],
                         "JP1": [1000.0] * 31}, nxt)
    res = cc.run(root)
    assert not res["baseline"] and res["asof"] == nxt
    got = {(s["티커"], s["조건ID"], s["변화"]) for s in signals_of(root)}
    assert ("DIP", "A2", "해제") in got and ("DIP", "A3", "해제") in got
    assert ("UP", "A2", "새로 충족") in got
    # UP: B1은 빠졌지만 B2(P/E백분위 90)가 남아 구간 안 그대로 → 구간 신호 없음
    assert not any(s[0] == "UP" and s[2].startswith("이익실현") for s in got)
    s0 = next(s for s in signals_of(root) if s["티커"] == "DIP" and s["조건ID"] == "A2")
    assert (s0["직전상태"], s0["상태"], s0["직전asof"]) == (cc.MET, cc.NOT, ASOF.isoformat())
    assert s0["요약"].startswith("진입 조건 충족 ")


def test_profit_zone_enter_and_leave(tmp_path):
    root = make_root(tmp_path)
    cc.run(root)
    nxt = ASOF + timedelta(days=1)
    # JP1 1000 → 800 (target 900 아래 → 구간 이탈) · DIP 70 → 160 (최고 150 이상 → 구간 도달)
    _shift_prices(root, {"JP1": [1000.0] * 30 + [800.0], "DIP": [100.0] * 52 + [70.0] * 199 + [160.0]}, nxt)
    cc.run(root)
    got = {(s["티커"], s["변화"], s["상태"]) for s in signals_of(root)}
    assert ("JP1", "이익실현 구간 이탈", "구간 밖") in got
    assert ("DIP", "이익실현 구간 도달", "구간 안") in got


def test_same_asof_rerun_keeps_signals(tmp_path):
    root = make_root(tmp_path)
    cc.run(root)
    _shift_prices(root, {"UP": [50 + i * 0.5 for i in range(259)] + [120.0]}, ASOF + timedelta(days=1))
    cc.run(root)
    before = signals_of(root)
    assert before
    cc.run(root)                                                    # 같은 asof로 다시 — 직전 카드가 방금 것이라 diff는 0
    assert {(s["티커"], s["조건ID"], s["변화"]) for s in signals_of(root)} == \
        {(s["티커"], s["조건ID"], s["변화"]) for s in before}


def test_new_watch_ticker_gets_card_next_run(tmp_path):
    """add_ticker.py가 대장에 넣은 종목 → 다음 회차 candidates.build가 행을 만들고 → 카드 13행이 생긴다."""
    root = make_root(tmp_path)
    cc.run(root)                                                    # 기준선 회차(NEW 없음)
    at = _load("add_ticker")
    new = {c: "" for c in at.WATCH_COLS}
    new.update(ticker="NEW1", name="New One", name_ko="새종목", exchange="TYO", target_price="", gf_symbol="TYO:NEW1")
    rules = {"quality_gate": {}, "thresholds": {"drawdown_52w": -15, "iv_upside": 0, "iv_near": -15}, "watch_label": "관망",
             "columns_out": CAND_COLS}
    old = cc.read_csv(root / cc.CANDIDATES_REL)
    out, _ = cand.build([], [new], {}, rules)
    write_csv(root / cc.CANDIDATES_REL, old + [{k: o.get(k, "") for k in CAND_COLS} for o in out], CAND_COLS)
    _shift_prices(root, {"NEW1": [100.0] * 52 + [70.0] * 200}, ASOF)
    cc.run(root)
    C = cards_of(root)
    assert sum(1 for k in C if k[0] == "NEW1") == len(cc.CONDITIONS)
    assert C[("NEW1", "A3")]["상태"] == cc.MET and C[("NEW1", "A1")]["상태"] == cc.NA
    sig = [s for s in signals_of(root) if s["티커"] == "NEW1"]
    assert {(s["조건ID"], s["변화"], s["직전상태"]) for s in sig} >= {("A3", "새로 충족", "")}


# ── 금칙어 ────────────────────────────────────────────────────────────────────
def test_forbidden_words_zero_in_outputs(tmp_path):
    root = make_root(tmp_path)
    cc.run(root)
    _shift_prices(root, {"DIP": [100.0] * 52 + [70.0] * 199 + [160.0]}, ASOF + timedelta(days=1))
    cc.run(root)
    for rel in (cc.CARDS_REL, cc.SIGNALS_REL):
        for r in cc.read_csv(root / rel):
            cc.check_forbidden(" ".join(r.values()))              # 걸리면 예외


def test_forbidden_word_in_input_stops_with_code_2(tmp_path):
    root = make_root(tmp_path, candidates=[
        {"구분": "US", "티커": "DIP", "종목명": "지금 매수", "건전성v2등급": "B", "P/E백분위": "", "P/S백분위": "12", "가격일": "2026-10-08"},
    ], prices={"DIP": [100.0] * 52 + [70.0] * 200})
    assert cc.main(["--root", str(root)]) == 2
    assert not (root / cc.CARDS_REL).exists()                       # 쓰기 전에 멈춘다


def test_state_phrases_only_whitelist_exact_phrases():
    cc.check_forbidden("진입 조건 충족 3/5 · 이익실현 구간 도달 · 이익실현 구간 이탈")
    for bad in ("진입하세요", "목표가 도달", "매도 신호", "손절"):
        with pytest.raises(cc.ForbiddenWordError):
            cc.check_forbidden(bad)
    assert set(cc.FORBIDDEN) >= {"진입", "도달", "매수", "매도", "보유"}   # notify_signals 목록 그대로


def test_no_hardcoded_thresholds_in_engine():
    """임계값(20 · 85 · −25 · −5 · 0.85 · 90)은 기본값 파일에 있고 엔진 본문에는 없다."""
    src = (ROOT / "tools/condition_cards.py").read_text(encoding="utf-8")
    body = src.split("# ── 자체검사", 1)[0]
    for lit in ("0.85", "<= 20", ">= 85", "-25", "-5,", "90)"):
        assert lit not in body, lit
    p = DEFAULTS["params"]
    assert (p["val_pct_max"]["value"], p["pe_pct_profit_min"]["value"], p["dd52_max"]["value"], p["ma200_min"]["value"],
            p["cons_mean_ratio"]["value"], p["deep_stale_days"]["value"]) == (20, 85, -25, -5, 0.85, 90)
    assert all(v.get("근거") for v in p.values())


# ── 레포 산출물 · 워크플로 ─────────────────────────────────────────────────────
def test_repo_outputs_shape():
    cards = cc.read_csv(ROOT / cc.CARDS_REL)
    cands = cc.read_csv(ROOT / cc.CANDIDATES_REL)
    assert {r["티커"] for r in cards} == {r["티커"] for r in cands}
    assert len(cards) == len(cands) * len(cc.CONDITIONS)
    assert {r["상태"] for r in cards} <= set(cc.STATUSES)
    assert list(cards[0]) == cc.CARD_COLS
    assert list(cc.read_csv(ROOT / cc.SIGNALS_REL)[0]) == cc.SIGNAL_COLS if cc.read_csv(ROOT / cc.SIGNALS_REL) else True
    for r in cards:
        cc.check_forbidden(" ".join(r.values()))
    low = " ".join(cc.CARD_COLS + cc.SIGNAL_COLS).lower()
    assert not any(w in low for w in ("position", "포지션", "평단", "수량"))


def test_pipeline_runs_condition_cards_after_candidates():
    wf = yaml.safe_load((ROOT / ".github/workflows/run-pipeline.yml").read_text(encoding="utf-8"))
    steps = [s for job in wf["jobs"].values() for s in job["steps"]]
    body = next(s["run"] for s in steps if "tools/candidates.py --sheet" in (s.get("run") or ""))
    i_cand = body.index("tools/candidates.py --sheet")
    i_cc = body.index("python3 tools/condition_cards.py ||")
    assert i_cand < i_cc < body.index("git add ops/quant")
    assert "tools/condition_cards.py --self-test" in body


# ── 킬 분류(2026-10-10): 정성만 · 정량 판정 · 정량 판정불가 ───────────────────
def _kill(t, kid, kind, status):
    return {"ticker": t, "id": kid, "kind": kind, "status": status, "metric": "", "detail": "", "source_text": ""}


def test_kill_qual_only_is_not_applicable(tmp_path):
    """정량 규칙이 하나도 없으면 진입 「논지」 · 발동 감시는 해당 없음(분모에서 빠짐), 정성은 C6에 확인 예정일과 함께."""
    root = make_root(tmp_path, kill=[_kill("DIP", "K1", "qual", "정성"), _kill("DIP", "K2", "unstructured", "미구조화")],
                     kill_rules=[{"ticker": "DIP", "id": "K1"}])
    (root / "ops/ledgers/kill_rules.B3제안_20261009.json").write_text(json.dumps(
        {"rules": [{"ticker": "DIP", "id": "K1", "확인_예정": "2026-10-12"}]}, ensure_ascii=False), encoding="utf-8")
    S = cc.summarize(cc.run(root)["cards"])
    C = cards_of(root)
    assert (C[("DIP", "A5")]["상태"], C[("DIP", "C1")]["상태"], C[("DIP", "C3")]["상태"]) == (cc.NA, cc.NA, cc.NA)
    assert "정성 규칙만" in C[("DIP", "A5")]["근거값"]
    assert S["DIP"]["m"] == 4                                               # A5가 분모에서 빠짐
    # C6: K1은 제안본 확인 예정 10-12(3일 뒤 ≤ 7일) → 충족 · K2는 날짜 없음을 같이 적는다
    assert C[("DIP", "C6")]["상태"] == cc.MET
    assert "K1 확인 예정 2026-10-12(제안본)" in C[("DIP", "C6")]["근거값"]
    assert "날짜 없음 1건" in C[("DIP", "C6")]["근거값"]


def test_kill_quant_judged(tmp_path):
    root = make_root(tmp_path, kill=[_kill("DIP", "K1", "quant", "미발동"), _kill("DIP", "K2", "quant", "근접"),
                                     _kill("DIP", "K3", "qual", "정성")],
                     kill_rules=[{"ticker": "DIP", "id": "K1", "확인_예정": "2026-12-01"},
                                 {"ticker": "DIP", "id": "K2", "확인_예정": "2026-12-01"}])
    cc.run(root)
    C = cards_of(root)
    assert C[("DIP", "A5")]["상태"] == cc.MET                                 # 정량 전부 판정 · 발동 없음
    assert C[("DIP", "C1")]["상태"] == cc.MET                                 # 근접
    assert C[("DIP", "C3")]["상태"] == cc.NOT and "(정본)" in C[("DIP", "C3")]["근거값"]
    assert C[("DIP", "C6")]["상태"] == cc.UNK                                 # K3 날짜 없음 → 지어내지 않음


def test_kill_quant_unjudged_is_unknown(tmp_path):
    root = make_root(tmp_path, kill=[_kill("DIP", "K1", "quant", "판정불가"), _kill("DIP", "K2", "quant", "미발동")])
    S = cc.summarize(cc.run(root)["cards"])
    C = cards_of(root)
    assert (C[("DIP", "A5")]["상태"], C[("DIP", "C1")]["상태"]) == (cc.UNK, cc.UNK)
    assert C[("DIP", "C6")]["상태"] == cc.NA                                  # 정성 규칙 없음
    assert S["DIP"]["unk"] == 1 and S["DIP"]["m"] == 5


@pytest.mark.parametrize("pending", ["확인 대기", "데이터 부족"])
def test_kill_pending_is_not_fired_and_not_signalled(tmp_path, pending):
    """2026-10-12 B-3 2차: kill_check 「확인 대기」(confirm_by 전) · 「데이터 부족」(방향 조건)은 발동이 아니다 —
    A5 · C1 모두 확인 불가, today_signals에 「점검 사유 발생」(C1)이 생기지 않는다."""
    root = make_root(tmp_path)
    cc.run(root)                                                          # 기준선: DIP K1 미발동
    write_csv(root / "ops/quant/kill_status.csv",
              [_kill("DIP", "K1", "quant", pending), _kill("UP", "K1", "quant", "미발동")],
              ["ticker", "id", "kind", "status", "metric", "detail", "source_text"])
    nxt = ASOF + timedelta(days=1)
    _shift_prices(root, {"DIP": [100.0] * 52 + [70.0] * 201, "UP": [50 + i * 0.5 for i in range(261)], "JP1": [1000.0] * 31}, nxt)
    cc.run(root)
    C = cards_of(root)
    assert (C[("DIP", "A5")]["상태"], C[("DIP", "C1")]["상태"]) == (cc.UNK, cc.UNK)
    sig = [s for s in signals_of(root) if s["티커"] == "DIP" and s["조건ID"] in ("A5", "C1")]
    assert not any(s["변화"] == "점검 사유 발생" for s in sig)
    assert all(s["상태"] == cc.UNK for s in sig)                          # A5 충족 → 확인 불가(해제)만 — 발동(미충족)이 아니다


# ── 사람 파일 CP949 (리뷰 #131 P1) ─────────────────────────────────────────────
def test_cp949_human_files_are_read(tmp_path):
    root = make_root(tmp_path)
    (root / cc.WATCH_REL).write_bytes("ticker,name_ko,target_price,target_price_date\r\nJP1,일본종목,900,2026-09-20\r\n"
                                      .encode("cp949"))
    (root / cc.DEEP_REL).write_bytes("ticker,analyzed_on,note\r\nDIP,2026-06-01,한글 메모\r\n".encode("cp949"))
    cc.run(root)
    C = cards_of(root)
    assert C[("JP1", "B3")]["상태"] == cc.MET and C[("DIP", "C5")]["상태"] == cc.MET


# ── 매일 회차 · 신호 로그 ──────────────────────────────────────────────────────
def test_prices_only_carries_financial_rows(tmp_path):
    root = make_root(tmp_path)
    cc.run(root)                                                             # 목요일 전체 회차
    # 8일 뒤: 투자대기의 백분위가 낡음(가격일 10-08 → 9일 > 7) — 전체 회차라면 A1이 확인 불가로 바뀐다
    nxt = ASOF + timedelta(days=8)
    _shift_prices(root, {"DIP": [100.0] * 52 + [70.0] * 199 + [95.0], "UP": [50 + i * 0.5 for i in range(260)],
                         "JP1": [1000.0] * 31}, nxt)
    res = cc.run(root, prices_only=True)
    C = cards_of(root)
    assert C[("DIP", "A1")]["상태"] == cc.MET and C[("DIP", "A1")]["asof"] == nxt.isoformat()   # 재무 = 직전 값
    assert C[("DIP", "A3")]["상태"] == cc.NOT                                  # 가격 = 새로 잼(95 → 낙폭 −5)
    got = {(s["티커"], s["조건ID"], s["변화"]) for s in res["signals"]}
    assert ("DIP", "A3", "해제") in got
    assert not any(c in cc.FIN_IDS for _, c, _ in got)


def test_prices_only_overlays_daily_prices(tmp_path):
    """매일 회차는 장기 이력(목요일에만 늚)에 daily_prices.csv의 더 새로운 봉을 얹는다 — stale 행 · 옛 행은 쓰지 않는다(리뷰 #133 P1)."""
    root = make_root(tmp_path)
    cc.run(root)
    nxt = (ASOF + timedelta(days=1)).isoformat()
    write_csv(root / cc.DAILY_REL, [
        {"ticker": "DIP", "date": nxt, "close": "95", "stale": "false"},          # 새 봉 → 얹음
        {"ticker": "UP", "date": nxt, "close": "1", "stale": "true"},             # 낡음 표시 → 버림
        {"ticker": "JP1", "date": ASOF.isoformat(), "close": "1", "stale": "false"},  # 이력과 같은 날 → 버림
    ], ["ticker", "date", "close", "stale"])
    res = cc.run(root, prices_only=True)
    C = cards_of(root)
    assert res["asof"].isoformat() == nxt and res["ctx"]["daily_overlaid"] == 1
    assert C[("DIP", "A3")]["상태"] == cc.NOT and "-5.0%" in C[("DIP", "A3")]["근거값"]   # 95/100−1
    assert "179.5" in C[("UP", "A2")]["근거값"]                                          # stale 1.0을 쓰지 않음
    # 전체 회차(목요일)는 daily_prices를 얹지 않는다 — 장기 이력이 같은 날 늘어 있으므로
    assert cc.run(root)["asof"] == ASOF


def test_prices_only_does_not_overlay_split_like_jump(tmp_path):
    """목요일 갱신 뒤 분할이 있으면 수정주가 없는 매일 시세는 가짜 급락이 된다 — 얹지 않고 A3 확인 불가(리뷰 #134)."""
    root = make_root(tmp_path)
    cc.run(root)
    nxt = (ASOF + timedelta(days=1)).isoformat()
    write_csv(root / cc.DAILY_REL, [
        {"ticker": "DIP", "date": nxt, "close": "35", "stale": "false"},       # 70 → 35 (×0.5, 2:1 분할 모양)
        {"ticker": "UP", "date": nxt, "close": "170", "stale": "false"},       # 179.5 → 170 (×0.95, 정상)
    ], ["ticker", "date", "close", "stale"])
    res = cc.run(root, prices_only=True)
    C = cards_of(root)
    assert res["ctx"]["daily_overlaid"] == 1 and set(res["ctx"]["daily_suspect"]) == {"DIP"}
    assert C[("DIP", "A3")]["상태"] == cc.UNK and "분할 · 병합 의심" in C[("DIP", "A3")]["근거값"]
    assert "현재가 70" in C[("DIP", "A2")]["근거값"]                           # 의심 봉은 현재가로도 쓰지 않는다
    assert "현재가 170" in C[("UP", "A2")]["근거값"]


# ── 컨센서스 원천(2026-10-12 — 분기 스냅샷 하나): 원천 없음 · 낡음 경계 · 단위(통화) ───────────
def test_no_consensus_source_is_not_applicable(tmp_path):
    root = make_root(tmp_path, consensus=[], watch=[])
    S = cc.summarize(cc.run(root)["cards"])
    C = cards_of(root)
    assert (C[("DIP", "A2")]["상태"], C[("DIP", "B1")]["상태"]) == (cc.NA, cc.NA)
    assert "컨센서스 원천 없음" in C[("DIP", "A2")]["근거값"]
    assert S["DIP"]["m"] == 4 and S["JP1"]["m"] == 1                        # A2가 분모에서 빠짐(JP1은 A3만 남음)


def test_snapshot_folder_missing_is_no_source(tmp_path):
    root = make_root(tmp_path)
    for f in (root / ss.SNAPSHOT_DIR).glob("*.csv"):
        f.unlink()
    cc.run(root)
    assert cards_of(root)[("UP", "A2")]["상태"] == cc.NA


def test_watch_note_is_no_longer_read_by_a2(tmp_path):
    """대장 target_price 메모가 「컨센서스 평균」이어도 A2는 스냅샷만 본다 — 스냅샷에 없으면 해당 없음(B3는 그대로)."""
    root = make_root(tmp_path)
    (root / cc.WATCH_REL).write_text("ticker,target_price,target_price_date,target_price_note\n"
                                     "JP1,1250,2026-09-20,investing.com 애널리스트 11인 평균\n", encoding="utf-8")
    cc.run(root)
    C = cards_of(root)
    assert C[("JP1", "A2")]["상태"] == cc.NA and "컨센서스 원천 없음" in C[("JP1", "A2")]["근거값"]
    assert C[("JP1", "B3")]["상태"] == cc.NOT                                 # 1000 < 1250


@pytest.mark.parametrize("asof_days, want", [(90, cc.MET), (91, cc.UNK)])
def test_stale_boundary_90_days(tmp_path, asof_days, want):
    """기준일이 정확히 90일 전이면 쓴다 · 91일 전이면 확인 불가(낡음). B1도 같이 확인 불가."""
    d = (ASOF - timedelta(days=asof_days)).isoformat()
    root = make_root(tmp_path, consensus=[snap("DIP", 100, 75, 150, asof=d)])
    cc.run(root)
    C = cards_of(root)
    assert C[("DIP", "A2")]["상태"] == want
    if want == cc.UNK:
        assert "낡음" in C[("DIP", "A2")]["근거값"] and C[("DIP", "B1")]["상태"] == cc.UNK
    assert C[("DIP", "A2")]["근거asof"] == d


def test_stale_days_is_a_parameter_not_a_literal(tmp_path):
    root = make_root(tmp_path, consensus=[snap("DIP", 100, 75, 150, asof=(ASOF - timedelta(days=91)).isoformat())])
    write_csv(root / cc.OVERRIDES_REL, [{"ticker": "DIP", "param": "street_stale_days", "value": "120"}],
              ["ticker", "param", "value"])
    cc.run(root)
    assert cards_of(root)[("DIP", "A2")]["상태"] == cc.MET
    assert DEFAULTS["params"]["street_stale_days"]["value"] == 90


@pytest.mark.parametrize("currency", ["JPY", "", "usd "])
def test_currency_must_match_listing(tmp_path, currency):
    """US 종목 스냅샷이 엔화이거나 통화가 비면 판정하지 않는다(확인 불가). 대소문자 · 공백은 같은 통화로 본다."""
    root = make_root(tmp_path, consensus=[snap("DIP", 100, 75, 150, currency=currency)])
    cc.run(root)
    C = cards_of(root)
    if currency.strip().upper() == "USD":
        assert C[("DIP", "A2")]["상태"] == cc.MET
    else:
        assert C[("DIP", "A2")]["상태"] == cc.UNK and "통화 불일치" in C[("DIP", "A2")]["근거값"]
        assert C[("DIP", "B1")]["상태"] == cc.UNK


def test_priceonly_snapshot_in_listing_currency(tmp_path):
    """도쿄 종목은 JPY 스냅샷이어야 한다 · 평균만 있으면 최저 조건은 묻지 않고 B1은 해당 없음."""
    root = make_root(tmp_path, consensus=[snap("JP1", 1250, currency="JPY")])
    cc.run(root)
    C = cards_of(root)
    # JP1 현재가 1000 ≤ 1250×0.85 = 1062.5 → 충족
    assert C[("JP1", "A2")]["상태"] == cc.MET and "평균 1,250×0.85=1,062.5(최저 없음)" in C[("JP1", "A2")]["근거값"]
    assert C[("JP1", "B1")]["상태"] == cc.NA
    root2 = make_root(tmp_path / "usd", consensus=[snap("JP1", 1250, currency="USD")])
    cc.run(root2)
    assert cards_of(root2)[("JP1", "A2")]["상태"] == cc.UNK


def test_unit_sanity_still_applies(tmp_path):
    """통화가 맞아도 현재가÷평균이 0.2~5 밖이면 단위 의심(분할 미반영 · 1000배 등)."""
    root = make_root(tmp_path, consensus=[snap("DIP", 100000, 75000, 150000)])
    cc.run(root)
    C = cards_of(root)
    assert C[("DIP", "A2")]["상태"] == cc.UNK and "단위" in C[("DIP", "A2")]["근거값"]


def test_newest_snapshot_row_wins(tmp_path):
    root = make_root(tmp_path, consensus=[snap("DIP", 100, 75, 150)])
    write_snapshot(root, [snap("DIP", 60, 50, 80, asof="2026-10-01")], "consensus_20261001.csv")
    # 이름은 뒤지만 기준일이 더 오래된 이관본 — 밀려난다
    write_snapshot(root, [snap("DIP", 300, 200, 400, asof="2026-08-01")], "consensus_20261012_이관.csv")
    cc.run(root)
    C = cards_of(root)
    # 기준일 10-01 행: 70 > 최저 50 · 70 > 60×0.85=51 → 미충족
    assert C[("DIP", "A2")]["상태"] == cc.NOT and "consensus_20261001.csv" in C[("DIP", "A2")]["근거값"]


def test_signal_log_keeps_signals_across_runs(tmp_path):
    root = make_root(tmp_path)
    cc.run(root)
    _shift_prices(root, {"UP": [50 + i * 0.5 for i in range(259)] + [120.0]}, ASOF + timedelta(days=1))
    cc.run(root)
    first = cc.read_csv(root / cc.SIGNAL_LOG_REL)
    assert first
    _shift_prices(root, {"UP": [50 + i * 0.5 for i in range(258)] + [120.0, 120.0]}, ASOF + timedelta(days=2))
    cc.run(root)                                                             # 바뀐 것 없음 → today_signals 0행
    assert cc.read_csv(root / cc.SIGNALS_REL) == []
    log = cc.read_csv(root / cc.SIGNAL_LOG_REL)
    assert {(r["asof"], r["티커"], r["조건ID"]) for r in first} <= {(r["asof"], r["티커"], r["조건ID"]) for r in log}
