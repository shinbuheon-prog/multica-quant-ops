#!/usr/bin/env python3
"""산출물 가격일이 일별 시세(daily_prices.csv) 최신일보다 영업일 1일 넘게 늦으면 경고한다.

왜 있나 (2026-10-08)
--------------------
주간 파이프라인 산출물 다섯 개(universe·sheet_export·candidates·local_change_events·
관심종목 내보내기)의 가격일이 09-25에 멈춰 있었다. daily_prices.csv는 10-08까지 왔는데
파이프라인은 prices_long_history.csv만 읽고, 그 파일은 손으로 돌린 백필 때만 늘었다.
아무 단계도 실패하지 않았다 — 값만 낡았다. 2026-10-08 자기진단 보고가 「낡음」 5건으로
처음 잡았다. 그 보고는 주 1회라, 파이프라인이 돌 때마다 같은 질문을 던지는 자리가 여기다.

판정
----
- 기준일 = daily_prices.csv 의 date 최대 (stale=true 행은 뺀다 — 수집 실패로 옛 값을 다시 적은 행이다)
- 산출물 가격일 = 각 파일의 지정 열 최대 (build_web_dash.py 의 「가격일 최대」와 같은 정의)
- 차이 = 산출물 가격일 다음 날부터 기준일까지의 **평일** 수. 1을 넘으면 경고
- 공휴일 달력은 없다. 공휴일을 영업일로 세므로 연휴 직후에는 하루 일찍 경고할 수 있다 —
  놓치는 쪽보다 낫다
- 파일이 없거나 날짜를 못 읽으면 「미측정」 경고다. 미측정은 통과가 아니다
- --per-ticker 열: 파일 최대 대신 **종목마다** 마지막 날짜를 그 종목의 daily_prices 날짜와 견준다.
  가장 늦은 종목의 차이가 판정이다. 장기 시세 검사에 쓴다 — 한 종목만 받아도 파일 최대는 신선해 보여서
  나머지 수십 종목이 낡은 것을 가린다(2026-10-08 리뷰). 시장별 휴장도 그 종목의 날짜로 자연히 맞는다.
  daily_prices에 신선한(stale 아닌) 행이 없는 종목은 견줄 기준이 없어 빼고, 그 수를 note에 적는다

종료코드: 기본 0(경고만 낸다 — 산출물 커밋을 막지 않는다). --strict 면 경고가 하나라도 있을 때 1.
--block-after N 이면 차이가 영업일 N일을 **넘는** 것이 하나라도 있을 때 ::error:: 를 내고 1.
  N일 이하는 경고만이다. 「경고 문턱(1일)」과 「멈춤 문턱(N일)」을 가른 것이다(2026-10-08 결정):
  공휴일 달력이 없어 연휴(10-09 한글날 · 10-12 일본 체육의 날)에 하루이틀 벌어지는 것은 멈출 일이 아니고,
  파이프라인 안 증분 수집은 첫 실행 전이라 그 실패를 곧바로 「한 주 산출물 없음」으로 만들지 않는다.
  미측정(파일·열 없음)은 경고만이고 멈추지 않는다 — 날짜를 못 읽은 것과 낡은 것은 다르다.

    python3 tools/price_freshness.py                       # 기본 다섯 산출물
    python3 tools/price_freshness.py --per-ticker ticker --check long_history=ops/prices/prices_long_history.csv:timestamp
    python3 tools/price_freshness.py --self-test
"""

from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

DAILY = "ops/prices/daily_prices.csv"
MAX_GAP = 1  # 영업일

# (이름, 경로, 날짜 열) — 자기진단 2026-10-08 보고의 「낡음」 다섯 줄과 같은 열
DEFAULT_CHECKS: tuple[tuple[str, str, str], ...] = (
    ("universe", "ops/quant/universe_generated.csv", "px_last"),
    ("sheet_export", "ops/quant/sheet_export_generated.csv", "가격일"),
    ("candidates", "ops/quant/candidates.csv", "가격일"),
    ("changes", "ops/signals/local_change_events.csv", "run_date"),
    ("관심종목", "ops/quant/watchlist_priceonly_export_generated.csv", "ref_price_date"),
)


@dataclass
class Result:
    name: str
    path: str
    column: str
    asof: date | None
    gap: int | None
    note: str = ""

    @property
    def warn(self) -> bool:
        return self.gap is None or self.gap > MAX_GAP


def parse_day(text: str) -> date | None:
    text = (text or "").strip()[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def col_max(path: Path, column: str, skip_stale: bool = False) -> date | None:
    """열의 최댓값(날짜). 파일·열이 없거나 날짜가 하나도 없으면 None."""
    if not path.exists():
        return None
    best: date | None = None
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            if skip_stale and (row.get("stale") or "").strip().lower() == "true":
                continue
            day = parse_day(row.get(column) or "")
            if day and (best is None or day > best):
                best = day
    return best


def ticker_max(path: Path, key: str, column: str, skip_stale: bool = False) -> dict[str, date]:
    """{종목: 열 최대 날짜}. 파일이 없으면 빈 것."""
    out: dict[str, date] = {}
    if not path.exists():
        return out
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            if skip_stale and (row.get("stale") or "").strip().lower() == "true":
                continue
            t = (row.get(key) or "").strip()
            day = parse_day(row.get(column) or "")
            if t and day and (t not in out or day > out[t]):
                out[t] = day
    return out


def evaluate_per_ticker(repo: Path, daily: str, key: str, name: str, path: str, column: str) -> Result:
    """종목마다 마지막 날짜를 그 종목의 daily_prices 날짜와 견준다. 가장 늦은 종목이 판정이다."""
    ref = ticker_max(repo / daily, "ticker", "date", skip_stale=True)
    have = ticker_max(repo / path, key, column)
    if not ref:
        return Result(name, path, column, None, None, f"기준일 미측정 — {daily}에서 날짜를 못 읽음")
    if not have:
        why = "파일 없음" if not (repo / path).exists() else f"「{key}」·「{column}」 열에 값이 없음"
        return Result(name, path, column, None, None, f"미측정 — {why}")
    both = sorted(set(have) & set(ref))
    if not both:
        return Result(name, path, column, None, None, f"미측정 — {daily}와 겹치는 종목이 없음")
    gaps = {t: business_gap(have[t], ref[t]) for t in both}
    late = sorted((t for t in both if gaps[t] > MAX_GAP), key=lambda t: (-gaps[t], t))
    worst = max(gaps.values())
    note = f"종목 {len(both)}개 중 {len(late)}개가 영업일 {MAX_GAP}일 넘게 늦음"
    if late:
        note += ": " + " ".join(f"{t}({have[t]}<{ref[t]})" for t in late[:10]) + (" …" if len(late) > 10 else "")
    if len(set(have) - set(ref)):
        note += f" · daily_prices에 신선한(stale 아닌) 행이 없어 뺀 종목 {len(set(have) - set(ref))}개"
    return Result(name, path, column, min(have[t] for t in both), worst, note)


def business_gap(older: date, newer: date) -> int:
    """older 다음 날부터 newer까지의 평일 수. older가 더 늦으면 0."""
    gap, day = 0, older
    while day < newer:
        day += timedelta(days=1)
        if day.weekday() < 5:
            gap += 1
    return gap


def evaluate(repo: Path, daily: str, checks: list[tuple[str, str, str]]) -> tuple[date | None, list[Result]]:
    ref = col_max(repo / daily, "date", skip_stale=True)
    out: list[Result] = []
    for name, path, column in checks:
        p = repo / path
        asof = col_max(p, column)
        if ref is None:
            out.append(Result(name, path, column, asof, None, f"기준일 미측정 — {daily}에서 날짜를 못 읽음"))
        elif asof is None:
            why = "파일 없음" if not p.exists() else f"「{column}」 열에 날짜가 없음"
            out.append(Result(name, path, column, None, None, f"미측정 — {why}"))
        else:
            out.append(Result(name, path, column, asof, business_gap(asof, ref)))
    return ref, out


def report(ref: date | None, results: list[Result]) -> int:
    print(f"기준: daily_prices 최신일 {ref or '미측정'} · 허용 차이 영업일 {MAX_GAP}일")
    for r in results:
        mark = "경고" if r.warn else "OK  "
        gap = "?" if r.gap is None else str(r.gap)
        print(f"  {mark} {r.name:<14} {r.asof or '-'!s:<10} 차이 {gap:>2}영업일  {r.path}:{r.column} {r.note}")
    warns = [r for r in results if r.warn]
    for r in warns:
        why = (r.note if r.gap is None else
               f"가격일 {r.asof} — daily_prices 기준보다 영업일 {r.gap}일 늦음 (최신일 {ref})" + (f" · {r.note}" if r.note else ""))
        print(f"::warning title=가격일 낡음 ({r.name})::{r.path} {why}")
    print(f"경고 {len(warns)}건 / {len(results)}개")
    return len(warns)


def blocking(results: list[Result], block_after: int | None) -> list[Result]:
    """차이가 영업일 block_after일을 넘은 결과. 미측정(gap None)은 넣지 않는다."""
    if block_after is None:
        return []
    return [r for r in results if r.gap is not None and r.gap > block_after]


def parse_check(spec: str) -> tuple[str, str, str]:
    """'이름=경로:열' → (이름, 경로, 열)."""
    name, _, rest = spec.partition("=")
    path, _, column = rest.rpartition(":")
    if not (name and path and column):
        raise argparse.ArgumentTypeError(f"--check 형식은 이름=경로:열 입니다 — {spec!r}")
    return name, path, column


def self_test() -> int:
    import tempfile

    ok = ng = 0

    def check(label: str, got: object, want: object) -> None:
        nonlocal ok, ng
        good = got == want
        print(("  OK " if good else "  NG ") + label + ("" if good else f"  ({got!r} vs {want!r})"))
        ok += good
        ng += not good

    d = date.fromisoformat
    check("금→다음 주 목: 영업일 9일 (09-25→10-08)", business_gap(d("2026-09-25"), d("2026-10-08")), 9)
    check("같은 날은 0", business_gap(d("2026-10-08"), d("2026-10-08")), 0)
    check("금→월은 1 (주말은 세지 않는다)", business_gap(d("2026-10-02"), d("2026-10-05")), 1)
    check("산출물이 더 늦으면 0", business_gap(d("2026-10-09"), d("2026-10-08")), 0)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "d.csv").write_text("ticker,date,stale\nA,2026-10-08,false\nB,2026-10-20,true\n", encoding="utf-8")
        (root / "x.csv").write_text("ticker,px\nA,2026-10-07\nB,2026-09-25\n", encoding="utf-8")
        ref, res = evaluate(root, "d.csv", [("x", "x.csv", "px"), ("없음", "none.csv", "px")])
        check("stale=true 행은 기준일에서 뺀다", ref, d("2026-10-08"))
        check("열 최대를 쓴다 → 차이 1 → 경고 아님", (res[0].gap, res[0].warn), (1, False))
        check("파일 없음은 미측정 경고", (res[1].gap, res[1].warn), (None, True))
    print(f"self-test: OK {ok} · NG {ng}")
    return 1 if ng else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--daily", default=DAILY)
    ap.add_argument("--check", action="append", type=parse_check, metavar="이름=경로:열",
                    help="검사할 파일 (여러 번). 없으면 기본 다섯 산출물")
    ap.add_argument("--per-ticker", metavar="종목열",
                    help="파일 최대 대신 종목마다 그 종목의 daily_prices 날짜와 견준다 (예: ticker)")
    ap.add_argument("--strict", action="store_true", help="경고가 있으면 종료코드 1")
    ap.add_argument("--block-after", type=int, metavar="N",
                    help="차이가 영업일 N일을 넘는 것이 있으면 ::error:: 와 종료코드 1 (N일 이하는 경고만)")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    checks = args.check or list(DEFAULT_CHECKS)
    ref, results = evaluate(Path(args.repo), args.daily, checks)
    if args.per_ticker:
        results = [evaluate_per_ticker(Path(args.repo), args.daily, args.per_ticker, *c) for c in checks]
    if args.block_after is not None and args.block_after < MAX_GAP:
        ap.error(f"--block-after 는 경고 문턱({MAX_GAP}) 이상이어야 합니다")
    warns = report(ref, results)
    stop = blocking(results, args.block_after)
    for r in stop:
        print(f"::error title=가격일 멈춤 ({r.name})::{r.path} 영업일 {r.gap}일 늦음 — "
              f"멈춤 문턱 {args.block_after}일을 넘어 다음 단계를 멈춘다")
    if stop:
        print(f"멈춤 {len(stop)}건 (문턱 영업일 {args.block_after}일 초과)")
        return 1
    return 1 if (args.strict and warns) else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
