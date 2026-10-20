#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""장기 가격 이력 백필 — 한 번 돌려 잃어버린 가격 저장소를 다시 만든다.

왜 이것이 있나 (2026-09-18)
---------------------------
Cowork 세션 컨테이너가 초기화되면서 파이프라인의 가격 저장소(`prices_long/*.csv`,
59종목 × 500~1000거래일 수정주가)가 사라졌다. 그 저장소는 컨테이너 안에만 있었고
어디에도 백업이 없다. 날마다 도는 `refresh_daily_prices.py`는 **그날 하루치**를
쌓는 도구라(미국 종목은 Alpha Vantage 무료 티어에 이력 API가 없어 사실상 한 줄씩)
잃어버린 과거를 되찾지 못한다 — 2026-09-18 실측으로 `prices_av_backup.csv`의
종목당 관측치 중앙값은 2일이었다.

이 스크립트는 그 한 번을 메운다. 날마다 도는 경로는 **건드리지 않는다**:
- 출력 파일이 다르다 (`prices_long_history.csv` ≠ `prices_av_backup.csv`).
  `s0_prices_av_sync.py`는 후자의 헤더가 바뀌면 SystemExit로 죽는다 — 그래서 섞지 않는다.
- 같은 append-only·중복거부 규율을 따른다. 이미 있는 (종목, 날짜)는 덮어쓰지 않는다.

수정주가에 대해
---------------
파이프라인 1층의 규칙 ③은 "수정주가(adjclose)를 쓴다"이다. 종가만 쓰면 배당이
수익률에서 빠지기 때문이다. yfinance는 `auto_adjust=False`로 부르면 원본 OHLC와
`Adj Close`를 함께 준다. 둘 다 적는다 — 원본을 버리지 않으면 나중에 무엇이든 다시
계산할 수 있고, `adj_close`가 비어 있으면 그 행은 **수정되지 않은 것**이다.
비었다고 종가로 채우지 않는다(빈 값이 지어낸 값보다 낫다).

Yahoo에 대한 정직한 단서
-----------------------
Yahoo는 공식 API가 아니다. yfinance는 브라우저가 쓰는 엔드포인트를 긁고, 해마다
몇 번은 깨졌다가 패키지 갱신으로 돌아온다(레포의 `providers/yahoo.py` 머리말과 같은
입장). 그래서 이 스크립트는 종목 단위로 실패를 흡수하고, 실패한 종목은 **건너뛰고
보고**한다. 한 종목이 실패해도 나머지는 저장된다.

실행
----
    python3 tools/backfill_prices.py --self-test          # 네트워크 없이 로직만 검증
    python3 tools/backfill_prices.py --dry-run --limit 3  # 실제 조회, 파일은 안 씀
    python3 tools/backfill_prices.py --days 1500          # 본 실행

네트워크가 막힌 곳(Cowork 컨테이너·데스크톱 작업공간)에서는 Yahoo에 닿지 못한다
(2026-09-18 실측, 프록시 403). 본 실행은 GitHub Actions에서 한다 — 거기서는 도쿄
9종목 수집이 이미 같은 경로로 돌고 있다.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmarks  # 벤치마크 전용 목록 읽기 — 종목 목록과 분리

# 장중 봉 판정은 매일 시세와 **같은 표**를 쓴다(providers/yahoo.py SESSION_CLOSE_UTC) — 두 벌이면 어긋난다.
# 그 모듈은 표준 라이브러리만 쓴다(yfinance는 다운로더 안에서만 부른다) — 파이프라인 venv에서도 읽힌다.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from multica_quant_ops.data.providers.yahoo import is_session_closed, load_symbol_overrides, yahoo_symbol

HEADER = ["ticker", "timestamp", "open", "high", "low", "close", "adj_close", "volume"]


@dataclass(frozen=True)
class Bar:
    """하루치 봉. adj_close가 None이면 그 행은 수정되지 않은 것이다."""

    day: date
    open: float
    high: float
    low: float
    close: float
    adj_close: float | None
    volume: int


# 다운로더는 (야후심볼, 일수) -> 봉 목록. 기본은 yfinance, 시험은 가짜를 주입한다.
Downloader = Callable[[str, int], list[Bar]]


def row_key(symbol: str) -> str:
    """CSV에 적을 종목 키. 도쿄 `2802.T`는 시트·대시보드가 쓰는 `2802`로 적는다.

    홍콩 `.HK`·상해 `.SS`·선전 `.SZ`(2026-10-13)도 뗀다(2026-10-08) — 매일 시세(providers/yahoo.py row_key)가 이미 떼고 적으므로
    여기만 붙여 두면 같은 종목이 두 키로 갈린다."""
    return symbol.split(".")[0] if symbol.endswith((".T", ".KS", ".KQ", ".HK", ".SS", ".SZ")) else symbol


def _num(value: object) -> float | None:
    try:
        out = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return None if out != out else out  # NaN 거르기


def yfinance_downloader(symbol: str, days: int) -> list[Bar]:
    import yfinance as yf

    frame = yf.Ticker(symbol).history(period=f"{max(days, 5)}d", interval="1d", auto_adjust=False)
    bars: list[Bar] = []
    for index, row in frame.iterrows():
        close = _num(row.get("Close"))
        if close is None or close <= 0:
            continue
        day = index.date() if hasattr(index, "date") else date.fromisoformat(str(index)[:10])
        adj = _num(row.get("Adj Close"))
        bars.append(
            Bar(
                day=day,
                open=_num(row.get("Open")) or close,
                high=_num(row.get("High")) or close,
                low=_num(row.get("Low")) or close,
                close=close,
                adj_close=adj if (adj is not None and adj > 0) else None,
                volume=int(_num(row.get("Volume")) or 0),
            )
        )
    return bars


def drop_unclosed(symbol: str, bars: list[Bar], now: datetime) -> tuple[list[Bar], list[date]]:
    """장이 아직 안 끝난 날의 봉을 뗀다 — 2026-10-09.

    야후는 장중에도 오늘 봉을 준다. 파이프라인이 01:45 UTC(도쿄 장중)에 돌아 2802의 10-09 봉이
    거래량 1,065,800(평소의 절반쯤)인 채로 들어갔고, 이 파일은 같은 날짜를 다시 받지 않으므로
    그 값이 영원히 남는다. 마감 시각은 매일 시세와 같은 표(providers/yahoo.py)를 쓴다.
    """
    kept = sorted(bars, key=lambda b: b.day)
    dropped: list[date] = []
    while kept and not is_session_closed(symbol, kept[-1].day, now):
        dropped.append(kept.pop().day)
    return kept, dropped


def read_tickers(path: Path) -> list[str]:
    """한 줄에 한 종목. '#'로 시작하는 줄과 빈 줄은 건너뛴다(레포의 기존 관례)."""
    out: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        token = line.split("#", 1)[0].strip()
        if token:
            out.append(token)
    return out


def load_existing(path: Path) -> dict[tuple[str, str], list[str]]:
    """{(종목, 날짜): 행}. 파일이 없으면 빈 것에서 시작한다."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        head = next(reader, None)
        if head is None:
            return {}
        if [c.strip() for c in head] != HEADER:
            raise SystemExit(
                f"{path} 의 헤더가 {head} 입니다 — 기대: {HEADER}. "
                "다른 파일이거나 형식이 바뀐 것이니 그대로 두고 확인하십시오."
            )
        rows: dict[tuple[str, str], list[str]] = {}
        for row in reader:
            if len(row) == len(HEADER) and row[0].strip() and row[1].strip():
                rows[(row[0].strip(), row[1].strip())] = row
        return rows


def merge(
    existing: dict[tuple[str, str], list[str]],
    symbol: str,
    bars: Iterable[Bar],
) -> int:
    """이미 있는 (종목, 날짜)는 절대 덮지 않는다. 새로 넣은 행 수를 돌려준다."""
    key = row_key(symbol)
    added = 0
    for bar in bars:
        ident = (key, bar.day.isoformat())
        if ident in existing:
            continue
        existing[ident] = [
            key,
            bar.day.isoformat(),
            f"{bar.open:.4f}",
            f"{bar.high:.4f}",
            f"{bar.low:.4f}",
            f"{bar.close:.4f}",
            "" if bar.adj_close is None else f"{bar.adj_close:.4f}",
            str(int(bar.volume)),
        ]
        added += 1
    return added


def days_for(symbol: str, store: dict[tuple[str, str], list[str]], days: int, deep_days: int, deep_below: int) -> int:
    """종목마다 요청할 일수 — 이미 받은 봉이 deep_below개 미만이면 deep_days(벤치마크와 같은 장기), 아니면 증분 days.

    2026-10-10: 가격전용 목록(한국 · 홍콩 · 상해 · 가격전용 미국 · 뒤늦게 든 도쿄)은 10-08에 생겨 처음부터 증분
    30일만 받았다 — 봉 30개로는 52주 낙폭 · 200일선을 잴 수 없다(condition_cards A3가 「확인 불가」). 손 백필을
    기다리지 않고 짧은 종목만 길게 받는다. 상장이 짧아 정말 봉이 적은 종목(예: 신규 상장)은 매 회차 길게 요청하지만
    추가 전용이라 이미 있는 날짜는 다시 쓰지 않는다. deep_days <= 0이면 끈다(옛 동작)."""
    if deep_days <= 0:
        return days
    key = row_key(symbol)
    have = sum(1 for (t, _) in store if t == key)
    return max(days, deep_days) if have < deep_below else days


def write(path: Path, rows: dict[tuple[str, str], list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(rows.values(), key=lambda r: (r[0], r[1]))
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADER)
        writer.writerows(ordered)


def self_test() -> int:
    """네트워크를 타지 않고 로직만 검증한다. 가짜 다운로더를 주입한다."""
    import tempfile

    ok = ng = 0

    def check(name: str, got: object, want: object) -> None:
        nonlocal ok, ng
        good = got == want
        print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({got!r} vs {want!r})"))
        ok += good
        ng += not good

    base = date(2026, 9, 1)
    fake = [
        Bar(base, 10.0, 11.0, 9.5, 10.5, 10.2, 1000),
        Bar(base + timedelta(days=1), 10.5, 12.0, 10.4, 11.8, 11.5, 2000),
    ]

    check("도쿄 심볼의 행 키는 접미사를 뗀다", row_key("2802.T"), "2802")
    check("미국 심볼은 그대로 쓴다", row_key("AAPL"), "AAPL")
    check("한국 심볼도 접미사를 뗀다", row_key("005930.KS"), "005930")
    check("홍콩 심볼도 접미사를 뗀다", row_key("9880.HK"), "9880")
    check("상해 심볼도 접미사를 뗀다", row_key("688521.SS"), "688521")
    check("선전 심볼도 접미사를 뗀다", row_key("002594.SZ"), "002594")

    check("벤치마크 키 규칙이 row_key와 같다", [benchmarks.key_of(x) == row_key(x) for x in
          ("SPY", "1306.T", "069500.KS", "0700.HK", "688521.SS")], [True] * 5)

    store: dict[tuple[str, str], list[str]] = {}
    check("처음 병합은 2행을 넣는다", merge(store, "AAPL", fake), 2)
    check("같은 것을 다시 넣으면 0행", merge(store, "AAPL", fake), 0)
    check("수정주가가 그대로 적힌다", store[("AAPL", "2026-09-01")][6], "10.2000")

    no_adj = [Bar(base, 10.0, 11.0, 9.5, 10.5, None, 1000)]
    store2: dict[tuple[str, str], list[str]] = {}
    merge(store2, "TEST", no_adj)
    check("수정주가가 없으면 종가로 채우지 않고 비운다", store2[("TEST", "2026-09-01")][6], "")

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "h.csv"
        write(path, store)
        back = load_existing(path)
        check("쓰고 다시 읽으면 행 수가 같다", len(back), len(store))
        check("빈 파일 경로는 빈 것으로 읽힌다", load_existing(Path(tmp) / "none.csv"), {})
        merged_again = merge(back, "AAPL", fake)
        check("파일을 거쳐도 중복은 여전히 거부된다", merged_again, 0)

    # 이미 있는 날짜는 값이 달라도 덮지 않는다 — 출처의 정정이 조용히 이력을 바꾸면 안 된다.
    changed = [Bar(base, 99.0, 99.0, 99.0, 99.0, 99.0, 9)]
    merge(store, "AAPL", changed)
    check("출처가 값을 바꿔 와도 기존 행은 그대로", store[("AAPL", "2026-09-01")][5], "10.5000")

    # 장중 봉 — 도쿄 15:30 JST(06:30 UTC) 전이면 오늘 봉은 뗀다. 미국 봉은 그날 21:00 UTC 뒤에야 확정.
    jp = [Bar(date(2026, 10, 8), 1, 1, 1, 5293, 5293, 1892600), Bar(date(2026, 10, 9), 1, 1, 1, 5354, 5354, 1065800)]
    at_0145 = datetime(2026, 10, 9, 1, 45, tzinfo=UTC)
    kept, dropped = drop_unclosed("2802.T", jp, at_0145)
    check("도쿄 장중(01:45 UTC)에는 오늘 봉을 뗀다", ([b.day for b in kept], dropped),
          ([date(2026, 10, 8)], [date(2026, 10, 9)]))
    check("도쿄 마감 뒤(07:00 UTC)에는 그대로 둔다",
          len(drop_unclosed("2802.T", jp, datetime(2026, 10, 9, 7, 0, tzinfo=UTC))[0]), 2)
    us = [Bar(date(2026, 10, 8), 1, 1, 1, 340.42, 340.42, 1)]
    check("미국 전날 봉은 다음 날 01:45 UTC에 확정이다", len(drop_unclosed("AAPL", us, at_0145)[0]), 1)
    check("미국 봉은 그날 장중(15:00 UTC)에는 뗀다",
          drop_unclosed("AAPL", us, datetime(2026, 10, 8, 15, 0, tzinfo=UTC))[1], [date(2026, 10, 8)])

    # 장기 요청 대상 — 봉이 문턱 미만인 종목만 길게(2026-10-10)
    short = {("009540", f"2026-08-{d:02d}"): [] for d in range(1, 31)}
    longh = {("AAPL", f"d{i}"): [] for i in range(1200)}
    both = {**short, **longh}
    check("짧은 가격전용(봉 30)은 1500일을 요청", days_for("009540.KS", both, 30, 1500, 1000), 1500)
    check("이미 긴 종목은 증분 30일", days_for("AAPL", both, 30, 1500, 1000), 30)
    check("이력에 없는 새 종목도 장기", days_for("NEW1.T", both, 30, 1500, 1000), 1500)
    check("deep_days 0이면 옛 동작(증분)", days_for("009540.KS", both, 30, 0, 1000), 30)

    print(f"\n  OK {ok} · NG {ng}")
    return 1 if ng else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tickers-file", action="append", default=[], metavar="PATH",
                        help="종목 목록 파일. 여러 번 줄 수 있다(미국+도쿄).")
    parser.add_argument("--benchmarks-file", metavar="PATH", default="",
                        help="벤치마크 전용 목록(ops/benchmarks.txt). 종목 목록 뒤에 덧붙여 받는다 — "
                             "종목 목록(ops/tickers*.txt)에는 섞지 않는다.")
    parser.add_argument("--benchmarks-only", action="store_true",
                        help="--benchmarks-file의 벤치마크만 받는다(종목 목록은 읽지 않는다).")
    parser.add_argument("--output", default="ops/prices/prices_long_history.csv")
    parser.add_argument("--days", type=int, default=1500, help="요청할 달력 일수 (기본 1500 ≈ 1000거래일)")
    parser.add_argument("--deep-days", type=int, default=0,
                        help="이미 받은 봉이 --deep-below개 미만인 종목만 이 일수로 요청한다(가격전용 장기 이력 · 0이면 끔)")
    parser.add_argument("--deep-below", type=int, default=1000, help="--deep-days를 적용할 봉 수 문턱(기본 1000)")
    parser.add_argument("--limit", type=int, default=0, help="앞에서 N종목만 (연기 시험용)")
    parser.add_argument("--dry-run", action="store_true", help="조회는 하되 파일은 쓰지 않는다")
    parser.add_argument("--self-test", action="store_true", help="네트워크 없이 로직만 검증")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()

    if args.benchmarks_only and not args.benchmarks_file:
        parser.error("--benchmarks-only는 --benchmarks-file이 필요합니다")
    files = [] if args.benchmarks_only else args.tickers_file or ["ops/tickers.txt", "ops/tickers_jp.txt", "ops/tickers_hk.txt", "ops/tickers_cn.txt",
                                  "ops/tickers_kr.txt", "ops/tickers_us_po.txt"]
    symbols: list[str] = []
    for name in files:
        path = Path(name)
        if not path.exists():
            print(f"  · 종목 목록 없음, 건너뜀: {path}")
            continue
        found = read_tickers(path)
        print(f"  · {path}: {len(found)}종목")
        symbols.extend(found)
    if args.benchmarks_file:
        bench = benchmarks.load(args.benchmarks_file)    # 형식이 틀리면 ValueError로 멈춘다(조용히 넘기지 않는다)
        print(f"  · {args.benchmarks_file}: 벤치마크 {len(bench)}종 ({' '.join(b.symbol for b in bench)})")
        symbols.extend(b.symbol for b in bench if b.symbol not in symbols)
    if args.limit:
        symbols = symbols[: args.limit]
    if not symbols:
        print("종목이 하나도 없습니다 — 아무것도 하지 않고 끝냅니다.")
        return 1

    out = Path(args.output)
    store = load_existing(out)
    print(f"\n기존 이력 {len(store)}행 · 대상 {len(symbols)}종목 · 요청 {args.days}일\n")

    added_total = 0
    failed: list[tuple[str, str]] = []
    no_adj: list[str] = []
    partial: list[str] = []
    now = datetime.now(UTC)
    wants = {s: days_for(s, store, args.days, args.deep_days, args.deep_below) for s in symbols}   # 병합 전 이력으로 정한다
    overrides = load_symbol_overrides()   # ops/ledgers/yahoo_symbol_overrides.json — 없으면 빈 dict(행 키는 목록 심볼 그대로)
    deep = [s for s in symbols if wants[s] > args.days]
    if deep:
        print(f"장기 요청({args.deep_days}일 · 봉 {args.deep_below}개 미만 {len(deep)}종목): {' '.join(row_key(s) for s in deep)}\n")
    for index, symbol in enumerate(symbols, 1):
        try:
            bars = yfinance_downloader(yahoo_symbol(symbol, overrides), wants[symbol])   # N11: PSTG → P 같은 심볼 변경
        except Exception as exc:  # 종목 하나가 실패해도 나머지는 살린다
            failed.append((symbol, f"{type(exc).__name__}: {exc}"[:120]))
            print(f"  [{index:>3}/{len(symbols)}] {symbol:<12} 실패 — 건너뜀")
            continue
        bars, dropped = drop_unclosed(symbol, bars, now)
        if dropped:
            partial.append(f"{row_key(symbol)}({', '.join(d.isoformat() for d in dropped)})")
        if not bars:
            failed.append((symbol, "봉이 하나도 오지 않음"))
            print(f"  [{index:>3}/{len(symbols)}] {symbol:<12} 빈 응답 — 건너뜀")
            continue
        if all(b.adj_close is None for b in bars):
            no_adj.append(row_key(symbol))
        added = merge(store, symbol, bars)
        added_total += added
        span = f"{bars[0].day.isoformat()}~{bars[-1].day.isoformat()}"
        print(f"  [{index:>3}/{len(symbols)}] {symbol:<12} {len(bars):>4}봉 {span} · 신규 {added}")

    print(f"\n신규 {added_total}행 · 합계 {len(store)}행 · 실패 {len(failed)}종목")
    if partial:
        print(f"장 마감 전이라 뗀 봉({len(partial)}종목 — 다음 회차가 확정값으로 받는다): {' '.join(partial[:20])}"
              + (" …" if len(partial) > 20 else ""))
    if no_adj:
        print(f"수정주가 없음({len(no_adj)}종목, adj_close 공란): {' '.join(no_adj[:20])}"
              + (" …" if len(no_adj) > 20 else ""))
    for symbol, why in failed:
        print(f"  실패 {symbol}: {why}")

    if args.dry_run:
        print("\n--dry-run 이므로 파일을 쓰지 않았습니다.")
        return 0
    if added_total == 0:
        print("\n새로 넣을 행이 없어 파일을 그대로 둡니다.")
        return 0
    write(out, store)
    print(f"\n{out} 에 {len(store)}행을 썼습니다.")
    return 1 if len(failed) == len(symbols) else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
