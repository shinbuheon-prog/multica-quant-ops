"""백테스트 시도 원장 — 「몇 번 시도했나」를 실행마다 한 줄 남긴다 (2026-10-12, 마스터플랜 P-3).

왜: 백테스트를 여러 번 돌려 가장 좋은 것만 보면 샤프는 운으로도 높아진다(다중검정 · 선택편향).
Deflated Sharpe(Bailey & López de Prado, JPM 2014)는 그 운을 걷어 내는데, 입력이 **시도 횟수**와
**시도들의 샤프 분산**이다. 실행을 안 적으면 그 두 숫자를 나중에 지어낼 수밖에 없다.

규칙
- `ops/quant/backtest_trials.csv`는 append-only다. 이 모듈은 줄을 **더하기만** 하고 고치거나 지우지 않는다.
  머리행이 기대와 다르면 덧붙이지 않고 멈춘다(열이 어긋난 채 쌓이면 원장 전체를 못 믿는다).
- kind는 항상 `hypothetical`이다. 백테스트는 실적이 아니라 가정 수익이다(`DISCLAIMER`).
- `sharpe_per_period`는 **연환산하지 않은 기간당 샤프**(평균/표준편차)다. DSR 식은 이 값과 관측 수 `n_obs`를 쓴다.
  연환산이 필요하면 `periods_per_year`로 사람이 곱한다 — 원장은 원값만 둔다.
- 한 실행이 여러 설정(비율 3개 · 전략 n개)을 같이 평가하면 `variant_sharpes_json`에 **설정마다** 기간당 샤프를 남긴다.
  `trial_stats`는 줄이 아니라 이 설정 하나하나를 시도로 센다 — 한 줄 = 시도 1이면 10개를 비교한 실행이
  시도 1로 들어가 DSR이 바로 그 선택편향을 덜 깎는다(PR #155 리뷰).
- `deflated_sharpe`는 계산 자리만 있다. 문턱·통과 판정은 하지 않는다(판정은 사람의 일).
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import statistics
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# 보고 문구에 고정해 붙이는 표기. 바꾸면 tests/test_backtest_trials.py가 깨진다 — 일부러 그렇게 묶었다.
DISCLAIMER = "※ 백테스트 ≠ 실적 — 과거 자료로 계산한 가정 수익(hypothetical)이며 실제 운용 성과가 아니다."

KIND = "hypothetical"

FIELDS = [
    "run_at",            # 실행 시각 (UTC ISO 8601)
    "script",            # 실행한 스크립트 (레포 상대 경로)
    "params_hash",       # params_json의 sha256 앞 12자 — 같은 설정의 재실행을 묶는다
    "params_json",       # 파라미터 원문 (키 정렬 JSON)
    "sample_start",      # 표본 기간 시작
    "sample_end",        # 표본 기간 끝
    "n_tickers",         # 종목 수
    "cost_assumption",   # 비용 가정 (사람이 읽는 한 줄)
    "variants",          # 이 실행에서 같이 평가한 설정 수 (비율 3개 · 전략 n개 …)
    "variant_sharpes_json",  # 설정별 기간당 샤프 {설정: 값} — trial_stats가 시도로 세는 단위
    "summary_basis",     # 아래 결과 요약이 어느 설정·어떤 집계인지
    "ann_return_pct",    # 연수익 % (연환산하지 않는 스크립트는 빈칸 — note에 이유)
    "max_drawdown_pct",  # 최대낙폭 % (음수)
    "sharpe_per_period", # 기간당 샤프 — 연환산 안 함 (열 이름에 못박는다: 연 샤프로 읽으면 DSR이 틀린다)
    "n_obs",             # 샤프를 잰 관측 수
    "periods_per_year",  # 관측 빈도 (월 12 · 5거래일 50.4 …)
    "kind",              # 항상 hypothetical
    "note",
]


@dataclass(frozen=True)
class Trial:
    script: str
    params: Mapping[str, Any]
    sample_start: str
    sample_end: str
    n_tickers: int
    cost_assumption: str
    variants: int
    summary_basis: str
    ann_return_pct: float | None
    max_drawdown_pct: float | None
    sharpe_per_period: float | None
    n_obs: int
    periods_per_year: float
    note: str = ""
    variant_sharpes: Mapping[str, float | None] | None = None


def params_json(params: Mapping[str, Any]) -> str:
    return json.dumps(dict(params), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def params_hash(params: Mapping[str, Any]) -> str:
    return hashlib.sha256(params_json(params).encode("utf-8")).hexdigest()[:12]


def period_sharpe(returns: list[float]) -> float | None:
    """기간 수익률 목록 → 기간당 샤프(평균/표본표준편차). 2개 미만이거나 변동이 0이면 None."""
    if len(returns) < 2:
        return None
    sd = statistics.stdev(returns)
    return statistics.mean(returns) / sd if sd > 0 else None


def _num(v: float | None, nd: int) -> str:
    return "" if v is None else f"{v:.{nd}f}"


def to_row(trial: Trial, run_at: datetime | None = None) -> dict[str, str]:
    at = (run_at or datetime.now(UTC)).astimezone(UTC)
    return {
        "run_at": at.isoformat(timespec="seconds"),
        "script": trial.script,
        "params_hash": params_hash(trial.params),
        "params_json": params_json(trial.params),
        "sample_start": trial.sample_start,
        "sample_end": trial.sample_end,
        "n_tickers": str(trial.n_tickers),
        "cost_assumption": trial.cost_assumption,
        "variants": str(trial.variants),
        "variant_sharpes_json": "" if trial.variant_sharpes is None else json.dumps(
            {k: (None if v is None else round(v, 6)) for k, v in sorted(trial.variant_sharpes.items())},
            ensure_ascii=False, separators=(",", ":")),
        "summary_basis": trial.summary_basis,
        "ann_return_pct": _num(trial.ann_return_pct, 3),
        "max_drawdown_pct": _num(trial.max_drawdown_pct, 3),
        "sharpe_per_period": _num(trial.sharpe_per_period, 6),
        "n_obs": str(trial.n_obs),
        "periods_per_year": f"{trial.periods_per_year:g}",
        "kind": KIND,
        "note": trial.note,
    }


def append_trial(path: Path, trial: Trial, run_at: datetime | None = None) -> dict[str, str]:
    """원장 끝에 한 줄 더한다. 파일이 없으면 머리행부터 만든다. 기존 줄은 건드리지 않는다."""
    path = Path(path)
    row = to_row(trial, run_at)
    if path.exists() and path.stat().st_size > 0:
        with path.open(encoding="utf-8", newline="") as fh:
            head = next(csv.reader(fh), [])
        if head != FIELDS:
            raise ValueError(f"{path}: 머리행이 기대와 다르다 — 덧붙이지 않는다 ({head})")
        with path.open("a", encoding="utf-8", newline="") as fh:
            csv.DictWriter(fh, fieldnames=FIELDS).writerow(row)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=FIELDS)
            w.writeheader()
            w.writerow(row)
    return row


def read_trials(path: Path) -> list[dict[str, str]]:
    path = Path(path)
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


@dataclass(frozen=True)
class TrialStats:
    n_trials: int              # 샤프가 있는 시도(설정) 수
    sharpe_variance: float | None


def _row_sharpes(r: dict[str, str]) -> list[float]:
    """한 줄 → 그 실행이 평가한 설정들의 샤프. 설정별 값이 없으면 요약 샤프 하나."""
    raw = r.get("variant_sharpes_json") or ""
    if raw:
        return [float(v) for v in json.loads(raw).values() if v is not None]
    return [float(r["sharpe_per_period"])] if r.get("sharpe_per_period") else []


def trial_stats(rows: list[dict[str, str]], script: str | None = None) -> TrialStats:
    """원장 → (시도 수, 시도들 샤프의 표본분산). 시도는 줄이 아니라 **평가한 설정 하나**다.

    script를 주면 그 스크립트만 센다."""
    srs = [x for r in rows if script is None or r.get("script") == script for x in _row_sharpes(r)]
    return TrialStats(len(srs), statistics.variance(srs) if len(srs) > 1 else None)


_EULER_GAMMA = 0.5772156649015329


def expected_max_sharpe(n_trials: int, sharpe_variance: float) -> float:
    """독립 시도 N개의 샤프가 진짜 실력 0일 때 기대되는 최댓값 SR0 (Bailey & López de Prado 2014 식 근사).

    SR0 = √V · [(1−γ)·Φ⁻¹(1 − 1/N) + γ·Φ⁻¹(1 − 1/(N·e))]
    """
    if n_trials < 2:
        raise ValueError("시도가 2개 이상이어야 최댓값의 기대치를 말할 수 있다")
    if sharpe_variance < 0:
        raise ValueError("분산은 음수일 수 없다")
    z = statistics.NormalDist().inv_cdf
    return math.sqrt(sharpe_variance) * (
        (1 - _EULER_GAMMA) * z(1 - 1 / n_trials) + _EULER_GAMMA * z(1 - 1 / (n_trials * math.e))
    )


def deflated_sharpe(sharpe: float, n_trials: int, sharpe_variance: float, n_obs: int,
                    skew: float = 0.0, kurtosis: float = 3.0) -> float:
    """Deflated Sharpe — 관측 샤프가 「N번 시도의 운」인 SR0를 넘을 확률 Φ(·). **판정은 하지 않는다.**

    sharpe는 기간당(연환산 안 한) 값, n_obs는 그 관측 수다. 반환값은 0~1 확률 하나뿐이고
    문턱(예: 0.95)을 여기 두지 않는다 — 몇이면 믿을지는 사람이 정한다.
    """
    if n_obs < 2:
        raise ValueError("관측이 2개 이상이어야 한다")
    sr0 = expected_max_sharpe(n_trials, sharpe_variance)
    denom = 1 - skew * sharpe + (kurtosis - 1) / 4 * sharpe ** 2
    if denom <= 0:
        raise ValueError("왜도·첨도 조합이 분모를 0 이하로 만든다")
    return statistics.NormalDist().cdf((sharpe - sr0) * math.sqrt(n_obs - 1) / math.sqrt(denom))
