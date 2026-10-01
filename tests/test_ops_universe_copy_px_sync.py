"""수집기가 읽는 사본(ops/fundamentals/universe.csv)의 px_obs가 시세 이력과 같은지 대조한다.

왜 이 테스트가 있는가
---------------------
사본의 px_*·fin_* 열은 run-pipeline.yml이 0층 산출물을 되쓰기 전까지 2026-09-08 값에
멈춰 있었다. 11종목(ABT·AVGO·CCJ·ENPH·ISRG·MP·NTSK·PATH·SOFI·TENB·XOM)은 px_obs가 0인데
prices_long_history.csv에는 이력이 이미 있었다. 아무것도 실패하지 않은 채 값만 낡았다.

실행 뒤 산출물을 읽는 시험이 아니라 **두 CSV를 읽어 비교**한다. 종목 목록을 코드에 박지 않는다 —
px_obs가 0인 종목은 그때그때 사본에서 찾는다.
"""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
COPY = REPO / "ops" / "fundamentals" / "universe.csv"
PRICES = REPO / "ops" / "prices" / "prices_long_history.csv"


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _long_counts() -> Counter[str]:
    return Counter(r["ticker"] for r in _rows(PRICES) if (r.get("timestamp") or "").strip())


def test_사본의_px_obs가_시세이력의_티커별_행수와_같다() -> None:
    행수 = _long_counts()
    어긋남 = [
        (r["ticker"], r["px_obs"], 행수.get(r["ticker"], 0))
        for r in _rows(COPY)
        if r["px_obs"].strip().isdigit() and int(r["px_obs"]) != 행수.get(r["ticker"], 0)
    ]
    assert 어긋남 == [], f"사본 px_obs가 prices_long과 다릅니다 (티커, 사본, 실측): {어긋남}"


def test_시세이력이_있는_종목의_px_obs는_0이_아니다() -> None:
    행수 = _long_counts()
    비어_있음 = [
        r["ticker"] for r in _rows(COPY) if 행수.get(r["ticker"], 0) > 0 and r["px_obs"].strip() in ("", "0")
    ]
    assert 비어_있음 == [], f"이력이 있는데 px_obs가 0인 종목: {비어_있음}"
