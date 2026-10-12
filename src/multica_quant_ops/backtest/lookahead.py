"""공시일 as-of 검사 — 백테스트가 읽는 재무 값이 `panel_pit.csv`의 공시일(known_date) **이후에만** 쓰였는지 (2026-10-12).

백테스트 패널(`factors_panel.csv`)의 한 행은 (종목, 기준일)이고, 재무 값(가시 분기 수 · TTM 매출 · TTM 순이익 ·
자본)은 그 기준일까지 **공시된** 행으로만 만들어져야 한다. 기간말이 지났어도 공시 전이면 그날은 모르는 값이다.

이 모듈은 `fundamentals_pipeline/pipeline/factorlib.py`를 import하지 않고 **따로** 다시 계산한다.
같은 코드로 검사하면 같은 실수를 같이 한다 — 두 구현이 같은 값을 낼 때만 믿는다(2b층 ⑤와 같은 원칙).

어긋난 값은 두 가지로 나눈다.
- `룩어헤드`: 공시일을 무시하고 기간말만 보면 그 값이 나온다 — 공시 전 값을 썼다는 뜻이다.
- `불일치`: 공시일로도 기간말로도 재현되지 않는다 — 룩어헤드는 아니지만 원천과 다르다.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

# 패널 열 → 재계산 방법. 이름은 s2b_panel.py가 쓰는 열 그대로다.
CHECKED_FIELDS = ("n_visible_q", "ttm_rev", "ttm_ni", "equity")
_TTM_SOURCE = {"ttm_rev": "revenue", "ttm_ni": "net_income"}


@dataclass(frozen=True)
class Violation:
    ticker: str
    asof: str
    field: str
    used: float | None
    expected: float | None
    reason: str          # 룩어헤드 | 불일치


def _f(v: object) -> float | None:
    try:
        s = str(v).strip()
        return float(s) if s else None
    except ValueError:
        return None


def _sorted_pit(pit_rows: Iterable[Mapping[str, str]]) -> dict[str, list[Mapping[str, str]]]:
    by: dict[str, list[Mapping[str, str]]] = defaultdict(list)
    for r in pit_rows:
        by[r["ticker"]].append(r)
    for rows in by.values():   # 기간말 오름차순, 같은 날이면 분기(Q)를 뒤로 — 최근 값이 맨 뒤
        rows.sort(key=lambda r: (r["period_end"], r.get("period_type") == "Q"))
    return dict(by)


def _value(rows: list[Mapping[str, str]], field: str) -> float | None:
    """보이는 행 목록 → 패널 열 하나의 기대값."""
    qs = [r for r in rows if r.get("period_type") == "Q"]
    if field == "n_visible_q":
        return float(len(qs))
    if field in _TTM_SOURCE:
        vs = [_f(r.get(_TTM_SOURCE[field])) for r in qs[-4:]]
        if len(vs) < 4 or any(v is None for v in vs):
            return None
        return sum(v for v in vs if v is not None)
    if field == "equity":
        for r in reversed(rows):
            v = _f(r.get("equity"))
            if v is not None:
                return v
        return None
    raise KeyError(field)


def _same(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= 1e-5 + 1e-9 * max(abs(a), abs(b))   # 패널은 소수 6자리로 저장된다


def known_by(asof: str) -> Callable[[Mapping[str, str]], bool]:
    return lambda r: bool(r.get("known_date")) and r["known_date"] <= asof


def check_asof(panel_rows: Iterable[Mapping[str, str]], pit_rows: Iterable[Mapping[str, str]],
               fields: Iterable[str] = CHECKED_FIELDS) -> list[Violation]:
    """패널의 재무 값이 공시일 기준으로 재현되는지 행마다 검사한다. 위반 목록을 돌려준다(빈 목록이면 통과)."""
    pit = _sorted_pit(pit_rows)
    out: list[Violation] = []
    for p in panel_rows:
        t, a = p["ticker"], p["asof"]
        rows = pit.get(t, [])
        seen = [r for r in rows if known_by(a)(r)]
        for fld in fields:
            if fld not in p:
                continue
            used, exp = _f(p[fld]), _value(seen, fld)
            if _same(used, exp):
                continue
            by_period = [r for r in rows if r["period_end"] <= a]   # 공시일을 무시한 「기간말 기준」
            leak = _same(used, _value(by_period, fld)) or _same(used, _value(rows, fld))
            out.append(Violation(t, a, fld, used, exp, "룩어헤드" if leak else "불일치"))
    return out
