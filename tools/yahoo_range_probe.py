#!/usr/bin/env python3
"""야후가 미국 종목의 전날 봉을 빠뜨리는 조건을 가르는 탐침 — 로그만 찍고 아무것도 쓰지 않는다.

왜 (2026-10-09)
---------------
10-09 01:20 UTC 매일 시세(`period=150d`)는 미국 71종목 모두 마지막 봉이 10-07이었다(Actions job
113623424602). 25분 뒤 01:45 UTC 파이프라인 증분(`period=30d`)은 같은 야후에서 70종목 모두 10-08을
받았다. 겹치는 날의 값은 같다(AAPL 149일 종가 차이 0) — 출처가 다른 것이 아니라 마지막 봉이 빠졌다.
가를 후보는 둘이다:

  A. 받는 기간(150일 vs 30일)에 따라 야후가 마지막 봉을 빼고 준다
  B. 01:20~01:45 UTC 사이에야 야후가 전날 봉을 붙였다(시각 탓)

같은 순간에 네 방식으로 받아 마지막 봉 날짜를 나란히 찍으면, 방식끼리 다르면 A, 같은데 늦으면 B다.
세션은 야후에 닿지 못하므로(프록시) 매일 시세 워크플로 안에서 돈다. 원인이 가려지면 이 단계는 지운다.

    python3 tools/yahoo_range_probe.py                 # AAPL MSFT ARQQ
    python3 tools/yahoo_range_probe.py --symbols AAPL
    python3 tools/yahoo_range_probe.py --self-test     # 네트워크 없이
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta


# (이름, history() 인자). 매일 시세는 150d, 파이프라인 증분은 30d다. 5d는 가장 짧은 범위,
# start/end는 range 대신 period1/period2로 묻는 길이다(yfinance가 period가 없으면 그쪽으로 묻는다).
def methods(today: date) -> list[tuple[str, dict[str, object]]]:
    return [
        ("period=5d", {"period": "5d"}),
        ("period=30d", {"period": "30d"}),
        ("period=150d", {"period": "150d"}),
        ("start/end", {"start": (today - timedelta(days=150)).isoformat(),
                       "end": (today + timedelta(days=1)).isoformat()}),
    ]


# (심볼, 인자) -> 봉 날짜 목록(오래된 것부터). 시험은 가짜를 넣는다.
Fetch = Callable[[str, dict[str, object]], list[date]]


def yfinance_fetch(symbol: str, kwargs: dict[str, object]) -> list[date]:
    import yfinance as yf

    frame = yf.Ticker(symbol).history(interval="1d", auto_adjust=False, **kwargs)
    return sorted(index.date() for index in frame.index)


def probe(symbols: list[str], fetch: Fetch, now: datetime) -> list[str]:
    """찍을 줄들. 실패도 한 줄로 남기고 넘어간다 — 탐침이 수집을 막으면 안 된다.

    판정은 **받아 온 방식끼리만** 견준다. 실패·빈 응답을 날짜와 섞으면 한 방식만 실패해도
    「방식에 따라 다르다」가 되어 조사를 엉뚱한 쪽으로 보낸다(2026-10-09 Codex 리뷰).
    받아 온 방식이 둘 미만인 종목은 판정하지 않는다.
    """
    lines: list[str] = []
    lasts: dict[str, set[date]] = {}
    got: dict[str, int] = {}
    for symbol in symbols:
        lasts[symbol], got[symbol] = set(), 0
        for name, kwargs in methods(now.date()):
            head = f"PROBE {now:%Y-%m-%dT%H:%M}Z {symbol:<6} {name:<12}"
            try:
                days = fetch(symbol, kwargs)
            except Exception as exc:  # noqa: BLE001 — 야후 예외는 종류가 많다. 어느 것이든 한 줄로 남긴다
                lines.append(f"{head} 실패({type(exc).__name__})")
                continue
            if not days:
                lines.append(f"{head} 빈 응답")
                continue
            lines.append(f"{head} 마지막 {days[-1].isoformat()} · {len(days)}봉")
            lasts[symbol].add(days[-1])
            got[symbol] += 1
    judged = [s for s in symbols if got[s] >= 2]
    split = sorted(s for s in judged if len(lasts[s]) > 1)
    unknown = [s for s in symbols if got[s] < 2]
    if split:
        verdict = "방식에 따라 마지막 봉이 다르다 → 후보 A(범위) — " + " ".join(split)
    elif judged:
        verdict = "받아 온 방식끼리 마지막 봉이 같다 — 이번 회차로는 범위 탓이 아니다(늦었다면 후보 B)"
    else:
        verdict = "판정 불가 — 둘 이상 받아 온 종목이 없다"
    if unknown and judged:
        verdict += " · 판정 제외(받아 온 방식 2개 미만): " + " ".join(unknown)
    lines.append("PROBE 판정: " + verdict)
    return lines


def self_test() -> int:
    now = datetime(2026, 10, 9, 1, 20, tzinfo=UTC)

    def same(symbol: str, kwargs: dict[str, object]) -> list[date]:
        return [date(2026, 10, 7), date(2026, 10, 8)]

    def short_range_only(symbol: str, kwargs: dict[str, object]) -> list[date]:
        if kwargs.get("period") == "150d":
            return [date(2026, 10, 7)]
        if symbol == "BAD":
            raise RuntimeError("No data found")
        return [date(2026, 10, 7), date(2026, 10, 8)]

    def one_fails(symbol: str, kwargs: dict[str, object]) -> list[date]:
        if kwargs.get("period") == "5d":
            raise RuntimeError("No data found")
        return [date(2026, 10, 7), date(2026, 10, 8)]

    a = probe(["AAPL"], same, now)
    b = probe(["AAPL", "BAD"], short_range_only, now)
    c = probe(["AAPL"], one_fails, now)
    d = probe(["BAD"], lambda s, k: [], now)
    ok = (
        len(a) == 5 and "마지막 2026-10-08 · 2봉" in a[0] and "방식끼리 마지막 봉이 같다" in a[-1]
        and "period=150d  마지막 2026-10-07" in b[2] and "실패(RuntimeError)" in b[4]
        and "후보 A" in b[-1] and "AAPL" in b[-1].split("판정 제외")[0]
        and "판정 제외(받아 온 방식 2개 미만): BAD" in b[-1]
        and "실패(RuntimeError)" in c[0] and "방식끼리 마지막 봉이 같다" in c[-1] and "후보 A" not in c[-1]
        and "빈 응답" in d[0] and "판정 불가" in d[-1]
    )
    print("  OK self-test" if ok else "  NG self-test\n" + "\n".join(a + b + c + d))
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="야후 범위별 마지막 봉 탐침 — 로그만 찍는다")
    ap.add_argument("--symbols", nargs="+", default=["AAPL", "MSFT", "ARQQ"])
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    try:
        import yfinance
        print(f"PROBE yfinance {yfinance.__version__}")
    except ImportError:
        print("PROBE yfinance 없음 — 탐침을 건너뜁니다")
        return 0
    for line in probe(args.symbols, yfinance_fetch, datetime.now(UTC)):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
