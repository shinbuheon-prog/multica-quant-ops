"""ops/tickers.txt와 ops/fundamentals/universe.csv가 서로 어긋나지 않는지 확인한다.

왜 이 테스트가 있는가
---------------------
두 파일은 손으로 맞춰 왔다. tickers.txt는 일일 시세 갱신이 읽는 목록이고,
universe.csv는 채점 유니버스다. 2026-09-03에 44종목으로 같이 채웠는데, 그 뒤 유니버스가
59종목으로 늘어나는 동안 tickers.txt는 44에 머물렀다. **아무것도 실패하지 않았다** —
새로 편입된 15종목(AAOI·ALAB·ANET·BEAM·CRWD·FORM·JPM·MSFT·ORCL·PFE·PLTR·QBTS·
RGTI·RKLB·TEM)의 시세를 그냥 안 받아 왔을 뿐이고, 그건 오류가 아니라 **조용한 누락**이라
2026-09-07에 사람이 두 파일을 나란히 세어 보고서야 드러났다.

그래서 손으로 맞추던 것을 검사로 바꾼다. 목록을 이 파일에 박지 않는다 — 두 파일을
그때그때 읽어 비교하므로, 종목이 더 늘어도 이 테스트는 고칠 필요가 없다.

tickers.txt에만 있고 유니버스에 없는 종목은 **실패로 보지 않는다.** 시세만 받아 두고
채점은 안 하는 종목이 있을 수 있고(관심종목 등), 그건 의도된 상태다. 반대 방향 ——
채점하는데 시세를 안 받는 것 —— 만 사고다.
"""

from __future__ import annotations

import csv
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TICKERS = REPO / "ops" / "tickers.txt"
UNIVERSE = REPO / "ops" / "fundamentals" / "universe.csv"


def _tickers_txt() -> set[str]:
    out: set[str] = set()
    for line in TICKERS.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        # 비미국 종목은 Stooq 접미사를 달고 있다 (예: 7203.jp) -- 접미사를 떼고 비교한다.
        out.add(line.split(".")[0].upper())
    return out


def _universe() -> set[str]:
    with UNIVERSE.open(encoding="utf-8-sig", newline="") as fh:
        return {row["ticker"].strip().upper() for row in csv.DictReader(fh) if row.get("ticker")}


def test_every_scored_ticker_has_a_daily_price_line() -> None:
    missing = sorted(_universe() - _tickers_txt())
    assert not missing, (
        "채점 유니버스에 있는데 ops/tickers.txt에 없는 종목: "
        f"{missing}. 이 종목들은 일일 시세 갱신에서 조용히 빠진다(오류가 안 난다). "
        "미국 상장이면 접미사 없이 한 줄씩 추가하고, 비미국 상장이면 "
        "https://stooq.com/q/d/l/?s=<sym>&i=d 로 심볼을 확인한 뒤 접미사를 붙여 추가한다."
    )


def test_ticker_file_has_no_duplicates() -> None:
    lines = [
        ln.strip()
        for ln in TICKERS.read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]
    dupes = sorted({t for t in lines if lines.count(t) > 1})
    assert not dupes, f"ops/tickers.txt에 같은 줄이 두 번 있다: {dupes}"


def test_header_ticker_count_matches_the_file() -> None:
    """헤더에 적힌 종목 수가 실제 줄 수와 같은지 본다.

    헤더는 'universe.csv (N tickers, ...)'라고 스스로 밝힌다. 그 N을 안 고치면
    문서가 조용히 거짓말을 하게 된다 -- 실제로 44에 머물러 있었다.
    """
    import re

    text = TICKERS.read_text(encoding="utf-8")
    m = re.search(r"universe\.csv \((\d+) tickers", text)
    assert m, "헤더에 'universe.csv (N tickers' 문구가 없다 -- 형식이 바뀌었으면 이 검사를 고칠 것"
    declared = int(m.group(1))
    actual = len(_tickers_txt())
    assert declared == actual, (
        f"헤더는 {declared}종목이라고 적고 있는데 실제로는 {actual}줄이다."
    )
