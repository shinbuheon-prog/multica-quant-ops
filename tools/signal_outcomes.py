#!/usr/bin/env python3
"""신호 결과 대조 — 「신호가 맞는가」를 신호 종류별 20 · 60거래일 뒤 수익률로 센다 (피드백 루프 ② · 2026-10-14 설계 §1-2 · §3).

★ 왜
  50/200일선 교차 · 급변 신호(ops/signals/local_change_events.csv)는 쌓이는데 「신호 **뒤** 주가가 어떻게 됐나」를
  아무도 세지 않았다(docs/피드백루프_설계_20261014.md §1-2). 장기 시세 이력이 레포에 있으니 지금 계산할 수 있다.
  **참고**일 뿐이다 — 매매 기준이 아니고, 신호 종류의 변별력을 나중에 되돌아보는 표다.

★ 입력 (읽기만 한다)
  변화 이벤트  ops/signals/local_change_events.csv (run_date · ticker · event)
               event는 「50일선 상향돌파 · 급변 +24.2% (2026-09-17→2026-09-25)」처럼 「 · 」로 묶인 자유 문장이라
               정해진 정규식(notify_signals.py의 _CROSS · _JUMP와 같은 어휘)으로만 신호를 꺼낸다 — 못 읽는 조각은 「미분류」로 센다.
  신호 이력    ops/signals/signal_history.csv (run_date · ticker · close …) — 이벤트의 (run_date, ticker)가 이력에 있는지 대조만
               한다(없으면 메모에 「이력 없음 n건」). 기준가는 이 파일의 close가 아니라 아래 수정주가를 쓴다(분할 · 배당 반영).
  장기 시세    ops/prices/prices_long_history.csv (ticker · timestamp · adj_close) — 수정주가만 읽는다.

★ 계산
  기준가   신호 run_date 이하 가장 가까운 거래일의 adj_close(그 종목 이력에 run_date 봉이 없으면 직전 봉).
  결과가   기준 봉에서 N거래일(20 · 60) 뒤의 adj_close — **그 종목 이력에 봉이 N개 더 있어야** 한다. 없으면 그 신호는 「미도달」.
  수익률   결과가 / 기준가 − 1 (%). 신호 종류 × 지평마다 측정된 신호의 중앙값과 양수 비율을 낸다.
  신호 종류 50일선 상향돌파 · 50일선 하향돌파 · 200일선 상향돌파 · 200일선 하향돌파 · 급변 상승 · 급변 하락 (한 이벤트에
           여러 신호가 묶여 있으면 각각 센다).

★ 산출  ops/quant/signal_outcomes.csv (열 = COLS)
  신호 · 지평 · 신호수 · 측정 · 미도달 · 수익률중앙값 · 양수비율 · 상태 · 메모
  측정 = 결과가가 있어 수익률을 잰 신호 수. 상태는 「참고」(측정 ≥ 1) 또는 「미도달」(측정 0)뿐이다.
  미도달 칸의 수익률 · 비율은 **빈칸**(지어내지 않음). 양수비율은 %로, 분모는 측정 수다. 열 이름에 「도달」을 홀로 쓰지 않는다(금칙어). 보유 · 평단 · NAV · 매매 문구는 입력에도 출력에도 없다.
  「미도달」은 notify_signals.FORBIDDEN의 「도달」을 품지만 이 표의 고정 상태 어휘라 금칙어 검사에서 그 낱말만 지운 뒤 본다.

★ 쓰는 법
  python3 tools/signal_outcomes.py [--events …] [--history …] [--prices …] [--out ops/quant/signal_outcomes.csv]
  python3 tools/signal_outcomes.py --self-test
종료코드: 0 정상 · 1 입력 오류 · 2 금칙어(산출을 쓰지 않는다)
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import os
import re
import statistics
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
HORIZONS = (20, 60)
COLS = ["신호", "지평", "신호수", "측정", "미도달", "수익률중앙값", "양수비율", "상태", "메모"]
KINDS = ("50일선 상향돌파", "50일선 하향돌파", "200일선 상향돌파", "200일선 하향돌파", "급변 상승", "급변 하락")
UNKNOWN = "미분류"
STATE_REF, STATE_NOT = "참고", "미도달"
ALLOWED_PHRASES = (STATE_NOT,)   # 고정 상태 어휘 — 금칙어 검사에서 지운 뒤 본다

_CROSS = re.compile(r"(50|200)일선 (상향|하향)돌파")
_JUMP = re.compile(r"급변 ([+-])\d+(?:\.\d+)?%")
_WINDOW = re.compile(r"\s*\(\d{4}-\d{2}-\d{2}→\d{4}-\d{2}-\d{2}\)\s*$")


class InputError(RuntimeError):
    """입력이 없거나 열이 다르다 — 멈춘다."""


def _load_notify():
    """tools/notify_signals.py를 한 번만 읽는다(FORBIDDEN · check_forbidden · ForbiddenWordError를 그대로 쓴다)."""
    if "notify_signals" in sys.modules:
        return sys.modules["notify_signals"]
    spec = importlib.util.spec_from_file_location("notify_signals", REPO / "tools" / "notify_signals.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["notify_signals"] = mod
    spec.loader.exec_module(mod)
    return mod


def parse_event(event: str) -> list[str]:
    """자유 문장에서 신호 종류를 꺼낸다. 「 · 」로 나눈 조각마다 하나 — 못 읽으면 「미분류」."""
    body = _WINDOW.sub("", event or "")
    kinds: list[str] = []
    for piece in [p.strip() for p in body.split("·") if p.strip()]:
        m = _CROSS.search(piece)
        if m:
            kinds.append(f"{m.group(1)}일선 {m.group(2)}돌파")
            continue
        j = _JUMP.search(piece)
        if j:
            kinds.append("급변 상승" if j.group(1) == "+" else "급변 하락")
            continue
        kinds.append(UNKNOWN)
    return kinds


def read_csv(path: str) -> list[dict]:
    if not os.path.isfile(path):
        raise InputError(f"{path}: 없다")
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_prices(path: str) -> dict[str, list[tuple[str, float]]]:
    """{ticker: [(date, adj_close)] 오름차순} — adj_close가 없으면 close."""
    P: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for r in read_csv(path):
        raw = r.get("adj_close") or r.get("close") or ""
        try:
            v = float(raw)
        except ValueError:
            continue
        if v > 0:
            P[r["ticker"]].append((r["timestamp"], v))
    for rows in P.values():
        rows.sort()
    return P


def _base_index(bars: list[tuple[str, float]], run_date: str) -> int | None:
    """run_date 이하 가장 가까운 봉의 위치 — 없으면 None."""
    idx = None
    for i, (d, _) in enumerate(bars):
        if d <= run_date:
            idx = i
        else:
            break
    return idx


def outcome(bars: list[tuple[str, float]], run_date: str, horizon: int) -> float | None:
    """기준 봉에서 horizon 봉 뒤 수익률(%) — 봉이 모자라면 None(미도달)."""
    i = _base_index(bars, run_date)
    if i is None or i + horizon >= len(bars):
        return None
    base, fut = bars[i][1], bars[i + horizon][1]
    return (fut / base - 1.0) * 100.0


def build(events: list[dict], prices: dict[str, list[tuple[str, float]]],
          history_keys: set[tuple[str, str]] | None = None) -> list[dict]:
    """신호 종류 × 지평 표. events는 run_date · ticker · event 열."""
    per: dict[str, list[tuple[str, str]]] = defaultdict(list)   # kind -> [(run_date, ticker)]
    no_hist = 0
    for r in events:
        rd, t = (r.get("run_date") or "").strip(), (r.get("ticker") or "").strip()
        if not rd or not t:
            continue
        if history_keys is not None and (rd, t) not in history_keys:
            no_hist += 1
        for k in parse_event(r.get("event") or ""):
            per[k].append((rd, t))
    rows: list[dict] = []
    kinds = list(KINDS) + ([UNKNOWN] if per.get(UNKNOWN) else [])
    for k in kinds:
        sigs = per.get(k, [])
        for h in HORIZONS:
            rets, no_price = [], 0
            for rd, t in sigs:
                bars = prices.get(t)
                if not bars:
                    no_price += 1
                    continue
                v = outcome(bars, rd, h)
                if v is not None:
                    rets.append(v)
            reached = len(rets)
            notes = []
            if no_price:
                notes.append(f"시세 없음 {no_price}건")
            if k == UNKNOWN:
                notes.append("정규식으로 못 읽은 조각")
            rows.append({
                "신호": k, "지평": h, "신호수": len(sigs), "측정": reached, "미도달": len(sigs) - reached,
                "수익률중앙값": f"{statistics.median(rets):.2f}" if reached else "",
                "양수비율": f"{sum(1 for x in rets if x > 0) * 100.0 / reached:.1f}" if reached else "",
                "상태": STATE_REF if reached else STATE_NOT,
                "메모": " · ".join(notes),
            })
    if no_hist and rows:
        rows[0]["메모"] = " · ".join(x for x in [rows[0]["메모"], f"이력 없음 {no_hist}건(signal_history에 (run_date, ticker) 없음)"] if x)
    return rows


def check_rows(rows: list[dict]) -> None:
    """산출 문구에 매매 지시형 낱말이 없는지 — 고정 상태 어휘(미도달)만 지운 뒤 본다."""
    ns = _load_notify()
    text = "\n".join(",".join(str(r[c]) for c in COLS) for r in rows) + "\n" + ",".join(COLS)
    ns.check_forbidden(text, ALLOWED_PHRASES)


def write_csv(rows: list[dict], out: str) -> None:
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)


def self_test() -> bool:
    ok = ng = 0

    def chk(name, a, b):
        nonlocal ok, ng
        good = a == b
        print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
        ok += good
        ng += (not good)

    chk("교차 + 급변 묶음을 각각 꺼낸다", parse_event("50일선 상향돌파 · 급변 +24.2% (2026-09-17→2026-09-25)"), ["50일선 상향돌파", "급변 상승"])
    chk("200일선 하향 · 급변 하락", parse_event("200일선 하향돌파 · 급변 -15.1% (2026-10-01→2026-10-08)"), ["200일선 하향돌파", "급변 하락"])
    chk("못 읽는 조각은 미분류", parse_event("무엇인가 (2026-10-01→2026-10-08)"), [UNKNOWN])
    chk("빈 문장은 신호 없음", parse_event(""), [])
    # 가짜 시세: 100봉, 날짜 D001…D100, 값 100 + i (매 봉 +1)
    bars = [(f"D{i:03d}", 100.0 + i) for i in range(1, 101)]
    chk("20봉 뒤 수익률 = (121/101 − 1)", round(outcome(bars, "D001", 20) or 0, 4), round((121 / 101 - 1) * 100, 4))
    chk("봉이 모자라면 None(미도달)", outcome(bars, "D090", 20), None)
    chk("이력 시작 전 날짜면 None", outcome(bars, "D000", 20), None)
    chk("run_date 봉이 없으면 직전 봉이 기준(D010.5 → D010)", outcome(bars, "D010.5", 1), outcome(bars, "D010", 1))
    down = [(f"D{i:03d}", 200.0 - i) for i in range(1, 101)]
    ev = [
        {"run_date": "D001", "ticker": "UP", "event": "50일선 상향돌파 (x→y)"},
        {"run_date": "D001", "ticker": "DN", "event": "50일선 상향돌파 · 급변 +10.0% (x→y)"},
        {"run_date": "D095", "ticker": "UP", "event": "200일선 하향돌파 (x→y)"},
        {"run_date": "D001", "ticker": "NOPX", "event": "급변 -12.0% (x→y)"},
    ]
    rows = build(ev, {"UP": bars, "DN": down}, history_keys={("D001", "UP"), ("D001", "DN"), ("D095", "UP")})
    by = {(r["신호"], r["지평"]): r for r in rows}
    chk("열 이름", list(rows[0].keys()), COLS)
    chk("종류 6 × 지평 2 = 12줄(미분류 없음)", len(rows), 12)
    r = by[("50일선 상향돌파", 20)]
    chk("50일선 상향 20일: 신호 2 · 측정 2 · 양수 1/2 = 50.0", (r["신호수"], r["측정"], r["양수비율"], r["상태"]), (2, 2, "50.0", STATE_REF))
    up20, dn20 = (121 / 101 - 1) * 100, (179 / 199 - 1) * 100
    chk("중앙값 = 두 값의 평균", r["수익률중앙값"], f"{(up20 + dn20) / 2:.2f}")
    r = by[("200일선 하향돌파", 20)]
    chk("봉이 모자란 신호는 미도달 · 값 빈칸", (r["신호수"], r["측정"], r["미도달"], r["수익률중앙값"], r["양수비율"], r["상태"]), (1, 0, 1, "", "", STATE_NOT))
    r = by[("급변 하락", 60)]
    chk("시세 없는 종목은 미도달 + 메모", (r["측정"], r["상태"], r["메모"]), (0, STATE_NOT, "시세 없음 1건"))
    chk("이력 대조: (D001, NOPX)가 signal_history에 없음 → 첫 줄 메모", "이력 없음 1건" in rows[0]["메모"], True)
    chk("신호가 없는 종류도 줄은 있다(신호수 0 · 미도달)", (by[("200일선 상향돌파", 60)]["신호수"], by[("200일선 상향돌파", 60)]["상태"]), (0, STATE_NOT))
    chk("급변 상승(DN, D001) 60일: 하락 이력이라 양수 0.0", (by[("급변 상승", 60)]["측정"], by[("급변 상승", 60)]["양수비율"]), (1, "0.0"))
    try:
        check_rows(rows)
        chk("산출 문구에 금칙어 없음(미도달은 허용 어휘)", True, True)
    except Exception as e:  # noqa: BLE001
        chk("산출 문구에 금칙어 없음(미도달은 허용 어휘)", str(e), "")
    try:
        check_rows([dict(rows[0], 메모="매수 신호")])
        chk("매매 낱말은 걸린다", False, True)
    except _load_notify().ForbiddenWordError:
        chk("매매 낱말은 걸린다", True, True)
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "o.csv")
        write_csv(rows, out)
        with open(out, encoding="utf-8", newline="") as f:
            back = list(csv.DictReader(f))
        chk("CSV 왕복 12줄 · 열 같음", (len(back), list(back[0].keys())), (12, COLS))
    chk("금칙 열 없음(보유 · 평단 · NAV)", [c for c in COLS if any(b in c for b in ("보유", "평단", "NAV", "평가", "손익"))], [])
    print(f"  OK {ok} · NG {ng}")
    return ng == 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--events", default="ops/signals/local_change_events.csv")
    ap.add_argument("--history", default="ops/signals/signal_history.csv")
    ap.add_argument("--prices", default="ops/prices/prices_long_history.csv")
    ap.add_argument("--out", default="ops/quant/signal_outcomes.csv")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return 0 if self_test() else 1
    try:
        events = read_csv(a.events)
        hist = {((r.get("run_date") or "").strip(), (r.get("ticker") or "").strip()) for r in read_csv(a.history)}
        prices = load_prices(a.prices)
    except InputError as e:
        print(f"입력 오류: {e}", file=sys.stderr)
        return 1
    rows = build(events, prices, hist)
    try:
        check_rows(rows)
    except Exception as e:  # noqa: BLE001 — notify_signals.ForbiddenWordError
        print(f"금칙어: {e}", file=sys.stderr)
        return 2
    write_csv(rows, a.out)
    reached = sum(int(r["측정"]) for r in rows)
    total = sum(int(r["신호수"]) for r in rows)
    print(f"{a.out}: 이벤트 {len(events)}건 → 신호 {total // len(HORIZONS)}개 · 지평 {HORIZONS} · 측정 {reached}/{total} · 참고용(매매 기준 아님)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
