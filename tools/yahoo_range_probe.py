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
    """찍을 줄들. 실패도 한 줄로 남기고 넘어간다 — 탐침이 수집을 막으면 안 된다."""
    lines: list[str] = []
    lasts: dict[str, set[str]] = {}
    for symbol in symbols:
        for name, kwargs in methods(now.date()):
            try:
                days = fetch(symbol, kwargs)
                last = days[-1].isoformat() if days else "없음"
                lines.append(f"PROBE {now:%Y-%m-%dT%H:%M}Z {symbol:<6} {name:<12} 마지막 {last} · {len(days)}봉")
            except Exception as exc:  # noqa: BLE001 — 야후 예외는 종류가 많다. 어느 것이든 한 줄로 남긴다
                last = f"실패({type(exc).__name__})"
                lines.append(f"PROBE {now:%Y-%m-%dT%H:%M}Z {symbol:<6} {name:<12} {last}")
            lasts.setdefault(symbol, set()).add(last)
    split = sorted(s for s, v in lasts.items() if len(v) > 1)
    lines.append(
        "PROBE 판정: 방식에 따라 마지막 봉이 다르다 → 후보 A(범위) — " + " ".join(split)
        if split else
        "PROBE 판정: 네 방식 모두 같은 마지막 봉 — 이번 회차로는 범위 탓이 아니다(늦었다면 후보 B)"
    )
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

    a = probe(["AAPL"], same, now)
    b = probe(["AAPL", "BAD"], short_range_only, now)
    ok = (
        len(a) == 5 and "마지막 2026-10-08 · 2봉" in a[0] and "네 방식 모두 같은" in a[-1]
        and "period=150d  마지막 2026-10-07" in b[2] and "실패(RuntimeError)" in b[4]
        and "후보 A" in b[-1] and "AAPL" in b[-1] and "BAD" in b[-1]
    )
    print("  OK self-test" if ok else "  NG self-test\n" + "\n".join(a + b))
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
