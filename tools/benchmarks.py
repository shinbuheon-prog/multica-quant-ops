"""벤치마크 전용 목록(ops/benchmarks.txt) 읽기 — 표준 라이브러리만 쓴다 (2026-10-09).

형식: `야후심볼 | 시장 | 용도`, '#' 이후는 주석. 읽는 곳은 backfill_prices.py(수집)와
risk_metrics.py(베타 기준) 둘뿐이다. 종목 목록(ops/tickers*.txt)과 섞지 않는다.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

DEFAULT_PATH = "ops/benchmarks.txt"
MARKETS = ("US", "JP", "KR")
_STRIP_SUFFIXES = (".T", ".KS", ".KQ", ".HK", ".SS", ".SZ")   # backfill_prices.row_key와 같다 (시험이 맞춘다)


@dataclass(frozen=True)
class Benchmark:
    symbol: str     # 야후 심볼 (1306.T)
    market: str     # US · JP · KR
    purpose: str
    key: str        # prices_long_history.csv의 ticker 키 (1306)


def key_of(symbol: str) -> str:
    return symbol.split(".")[0] if symbol.endswith(_STRIP_SUFFIXES) else symbol


def load(path: str | Path = DEFAULT_PATH) -> list[Benchmark]:
    """목록을 읽는다. 열이 모자라거나 시장이 모르는 값이거나 시장이 겹치면 ValueError (조용히 넘기지 않는다)."""
    out: list[Benchmark] = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        body = line.split("#", 1)[0].strip()
        if not body:
            continue
        parts = [p.strip() for p in body.split("|")]
        if len(parts) != 3 or not all(parts):
            raise ValueError(f"{path}:{n} 「심볼 | 시장 | 용도」 3열이어야 합니다: {line!r}")
        symbol, market, purpose = parts
        if market not in MARKETS:
            raise ValueError(f"{path}:{n} 시장 {market!r}은(는) {MARKETS} 중 하나여야 합니다")
        if any(b.market == market for b in out):
            raise ValueError(f"{path}:{n} 시장 {market}에 벤치마크가 둘입니다 — 시장당 하나")
        out.append(Benchmark(symbol, market, purpose, key_of(symbol)))
    return out


def by_market(path: str | Path = DEFAULT_PATH) -> dict[str, str]:
    """{시장: 이력 키} — risk_metrics가 베타 기준으로 쓴다."""
    return {b.market: b.key for b in load(path)}
