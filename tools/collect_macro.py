#!/usr/bin/env python3
"""거시 4지표 월 1회 수집 → 「금리 방향 · 인플레 방향 · 고용 방향」 3칸 카드 (2026-10-13 신설, S3).

★ 무엇을 (무료 원천만 — Alpha Vantage 무료 키, 유료 원천은 쓰지 않는다)
  TREASURY_YIELD(10year · monthly) · FEDERAL_FUNDS_RATE(monthly) · CPI(monthly) · UNEMPLOYMENT — 한 달에 4호출.
  지표 이름 · 단위 · 상식 범위는 fundamentals_pipeline/macro_collect.py의 SERIES(세션이 MCP로 옮겨 적던 거시 적재기)를
  그대로 가져다 쓴다 — 두 벌로 두지 않는다. 그 적재기(macro_series.csv · LEI 26개월)는 그대로 둔다.

★ 출력  ops/macro/regime_<YYYY-MM>.json  (YYYY-MM = 수집한 달 · UTC)
  지표별: 최신값 · 전월값 · 방향 · 기준일 · 전월 기준일 · 출처 · 단위 · 수집일
  카드 3칸: 금리 방향(10년물 · 정책금리 각각) · 인플레 방향(CPI) · 고용 방향(실업률)
  방향은 상태 어휘(상승 · 하락 · 보합 · 자료 부족)만 쓴다. 해석 문장 · 판정어 · 권유는 쓰지 않는다 —
  쓰기 전에 tools/notify_signals.py의 FORBIDDEN(지시형 낱말)과 여기 MACRO_FORBIDDEN(판정어)으로 검사하고,
  걸리면 쓰지 않고 멈춘다(종료코드 2).

★ 방향 규칙 (새 숫자 규칙을 만들지 않는다 — 값 비교만)
  최신값과 바로 앞 달 값을 소수점 FLAT_DECIMALS째 자리에서 반올림(ROUND_HALF_UP)해 같으면 「보합」,
  크면 「상승」, 작으면 「하락」. 앞 달 값이 없거나(AV 결측 '.') 앞 관측이 바로 전 달이 아니면 「자료 부족」.

★ 월 1회 · 예산 (ops/ledgers/av_budget.json의 「거시_월간」 블록)
  · 이번 달(UTC) regime 파일이 이미 있으면 부르지 않고 「건너뜀(이번 달 받음)」으로 끝낸다 — cron은 매주 토요일,
    월 1회는 코드가 지킨다(첫 토요일에 받으면 나머지 토요일은 건너뛴다).
  · 하루 한도: budgets.json#alpha-vantage-daily 「값」 − 공유 카운터(ops/prices/alphavantage_usage.json)의 오늘(UTC) 값.
    실적 수집기(tools/collect_earnings.py)의 daily_limit · shared_used · add_shared를 그대로 부른다.
  · 월 상한: 블록의 「월_상한」(전체)과 엔드포인트별 「월_상한」 — 「거시_월간.사용_기록」의 호출을 센다.
  · 걸리면 「건너뜀(예산)」으로 적고 더 부르지 않는다(종료코드 0). 하나도 못 받았으면 regime 파일을 쓰지 않아 다음 토요일이
    이어 받고, 일부만 받았으면 못 받은 지표는 「자료 부족」으로 쓴다(그 달은 그것으로 끝 — 받은 호출을 버리지 않는다).
  · 실적 수집의 「사용_기록」 · 「주_상한」(15)에는 섞지 않는다 — 같은 ISO 주(토 · 일)에 돌아 실적 몫을 깎기 때문이다.

★ 비밀값: ALPHAVANTAGE_API_KEY는 환경변수(GitHub Secrets)에서만. 로그 · 사용_기록의 오류 문구는 apikey= 뒤를 지운다.
  세션 · 기기는 AV를 부르지 않는다 — 시험은 형식만 맞춘 가짜 응답을 쓴다.

★ 쓰는 법
  python3 tools/collect_macro.py              # Actions(collect-macro.yml)가 매주 토요일에 돈다
  python3 tools/collect_macro.py --dry-run    # 계획 · 예산만 보고 부르지도 쓰지도 않는다
  python3 tools/collect_macro.py --latest     # 최신 regime 카드 3칸만 출력(읽기만)

종료코드: 0 정상(이번 달 받음 · 예산으로 건너뜀 포함) · 1 원천 실패(받은 지표만 쓴다) · 2 입력 · 설정 오류 · 금지어
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
import urllib.error
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from types import ModuleType

REPO = Path(__file__).resolve().parents[1]
MACRO_DIR = "ops/macro"
BLOCK = "거시_월간"
FLAT_DECIMALS = 2              # 보합 문턱 — 이 자리에서 반올림해 같으면 보합(값 비교만, 새 숫자 규칙 아님)
RETAIN_MONTHS = 24             # 「거시_월간.사용_기록」을 남기는 기간
UP, DOWN, FLAT, NODATA = "상승", "하락", "보합", "자료 부족"
DIRECTIONS = (UP, DOWN, FLAT, NODATA)
CALLED, SKIPPED, FAILED = "호출", "건너뜀(예산)", "실패"
DONE_THIS_MONTH = "건너뜀(이번 달 받음)"

# 지표 id → (macro_collect.SERIES 키, AV 호출 인자). 이름 · 단위 · 상식 범위는 SERIES에서 읽는다.
INDICATORS: dict[str, tuple[str, dict]] = {
    "t10y": ("t10y", {"function": "TREASURY_YIELD", "interval": "monthly", "maturity": "10year"}),
    "fedfunds": ("fedfunds", {"function": "FEDERAL_FUNDS_RATE", "interval": "monthly"}),
    "cpi": ("cpi", {"function": "CPI", "interval": "monthly"}),
    "unemp": ("unemp", {"function": "UNEMPLOYMENT"}),
}
# 카드 3칸 — 칸 이름 → 그 칸에 들어가는 지표(짧은 이름). 칸 안의 지표를 하나로 합치지 않는다(합치는 규칙은 새 판정이다).
CARD = {
    "금리 방향": [("t10y", "10년물"), ("fedfunds", "정책금리")],
    "인플레 방향": [("cpi", "CPI")],
    "고용 방향": [("unemp", "실업률")],
}
# 판정어 · 전망어 — notify_signals.FORBIDDEN(지시형 낱말)에 더해 거시 카드에만 거는 것. 상태 어휘만 쓴다.
MACRO_FORBIDDEN = (
    "긴축", "완화", "매파", "비둘기", "침체", "과열", "호황", "불황", "경기", "둔화", "회복", "전망", "예상",
    "우려", "기대", "강세", "약세", "위험", "리스크", "유리", "불리", "호재", "악재", "신호", "판단", "해석",
)

Getter = Callable[[dict], str]


class MacroError(RuntimeError):
    """설정 · 입력 오류 — 부르지 않고 멈춘다."""


def _load(name: str, rel: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


ce = _load("collect_earnings_for_macro", "tools/collect_earnings.py")      # 예산 · 공유 카운터 · redact · AV 거절 판별
ns = _load("notify_signals_for_macro", "tools/notify_signals.py")          # FORBIDDEN · check_forbidden
mc = _load("macro_collect_for_macro", "fundamentals_pipeline/macro_collect.py")   # SERIES(이름 · 단위 · 상식 범위)


def series_meta(sid: str) -> dict:
    name, unit, fn, (lo, hi), _lei, _src = mc.SERIES[INDICATORS[sid][0]]
    return {"name": name, "unit": unit, "av_function": fn, "lo": lo, "hi": hi}


# ── 달 · 경로 ─────────────────────────────────────────────────────────────────
def month_of(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def prev_month(d: date) -> date:
    return date(d.year - 1, 12, 1) if d.month == 1 else date(d.year, d.month - 1, 1)


def regime_path(root: Path, month: str) -> Path:
    return root / MACRO_DIR / f"regime_{month}.json"


def latest_regime(root: Path) -> tuple[Path, dict] | None:
    """가장 최근 달의 regime 파일과 내용. 없으면 None."""
    d = root / MACRO_DIR
    files = sorted(d.glob("regime_????-??.json")) if d.is_dir() else []
    if not files:
        return None
    p = files[-1]
    return p, json.loads(p.read_text(encoding="utf-8"))


# ── 방향 ─────────────────────────────────────────────────────────────────────
def _dec(v: str) -> Decimal | None:
    s = (v or "").strip()
    if s in ("", "."):
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def direction(latest: str, prev: str) -> str:
    """최신값 vs 전월값 — FLAT_DECIMALS째 자리 반올림이 같으면 보합. 어느 한쪽이 없으면 자료 부족."""
    a, b = _dec(latest), _dec(prev)
    if a is None or b is None:
        return NODATA
    q = Decimal(1).scaleb(-FLAT_DECIMALS)
    ra, rb = a.quantize(q, rounding=ROUND_HALF_UP), b.quantize(q, rounding=ROUND_HALF_UP)
    return FLAT if ra == rb else UP if ra > rb else DOWN


def parse_series(text: str) -> list[tuple[date, str]]:
    """AV 경제 지표 JSON({name, interval, unit, data: [{date, value}]}) → (날짜, 원문 값) 최신순. 값은 원문 그대로."""
    doc = json.loads(text)
    out = []
    for r in doc.get("data") or []:
        try:
            d = date.fromisoformat(str(r.get("date", "")).strip())
        except ValueError:
            continue
        out.append((d, str(r.get("value", "")).strip()))
    if not out:
        raise ValueError("data가 비었다")
    return sorted(out, reverse=True)


def indicator_row(sid: str, recs: list[tuple[date, str]], collected_on: date) -> dict:
    """최신 관측(값이 있는 것)과 바로 앞 달 관측으로 한 줄. 상식 범위 밖이면 ValueError(옮겨 적기 · 단위 오류)."""
    meta = series_meta(sid)
    latest = next(((d, v) for d, v in recs if _dec(v) is not None), None)
    if latest is None:
        raise ValueError("값이 있는 관측이 없다")
    if not meta["lo"] <= float(latest[1]) <= meta["hi"]:
        raise ValueError(f"최신값 {latest[1]}이 상식 범위 {meta['lo']}~{meta['hi']} 밖")
    want = prev_month(latest[0].replace(day=1))
    prev = next(((d, v) for d, v in recs if d.replace(day=1) == want), None)
    prev_v = prev[1] if prev and _dec(prev[1]) is not None else ""
    return {"id": sid, "이름": meta["name"], "최신값": latest[1], "기준일": latest[0].isoformat(),
            "전월값": prev_v, "전월_기준일": prev[0].isoformat() if prev else "",
            "방향": direction(latest[1], prev_v), "단위": meta["unit"],
            "출처": f"Alpha Vantage {meta['av_function']} (monthly)", "수집일": collected_on.isoformat()}


def missing_row(sid: str, why: str, collected_on: date) -> dict:
    meta = series_meta(sid)
    return {"id": sid, "이름": meta["name"], "최신값": "", "기준일": "", "전월값": "", "전월_기준일": "",
            "방향": NODATA, "단위": meta["unit"], "출처": f"Alpha Vantage {meta['av_function']} (monthly)",
            "수집일": collected_on.isoformat(), "빈_이유": why}


def build_card(rows: dict[str, dict]) -> dict[str, list[dict]]:
    return {cell: [{"지표": label, "id": sid, "방향": rows[sid]["방향"], "기준일": rows[sid]["기준일"]}
                   for sid, label in members] for cell, members in CARD.items()}


def card_lines(doc: dict) -> list[str]:
    """카드 3칸을 한 줄씩 — 「금리 방향: 10년물 상승(2026-09-01) · 정책금리 보합(2026-09-01)」. 브리프 · 출력이 같이 쓴다."""
    out = []
    for cell, members in doc.get("카드", {}).items():
        out.append(f"{cell}: " + " · ".join(
            f"{m['지표']} {m['방향']}" + (f"({m['기준일']})" if m.get("기준일") else "") for m in members))
    return out


def check_forbidden(text: str) -> None:
    """지시형 낱말(notify_signals.FORBIDDEN) + 판정어(MACRO_FORBIDDEN). 걸리면 ns.ForbiddenWordError."""
    ns.check_forbidden(text)
    hits = [w for w in MACRO_FORBIDDEN if w in text]
    if hits:
        raise ns.ForbiddenWordError(f"판정어 {hits}가 거시 카드에 있다 — 쓰지 않는다")


# ── 예산 ─────────────────────────────────────────────────────────────────────
def block(budget: dict) -> dict:
    b = budget.get(BLOCK)
    if not isinstance(b, dict) or "엔드포인트" not in b or "월_상한" not in b:
        raise MacroError(f"{ce.BUDGET_REL}에 「{BLOCK}」 블록(엔드포인트 · 월_상한)이 없다")
    b.setdefault("사용_기록", [])
    return b


def budget_block(root: Path, budget: dict, endpoint: str, today: date, utc_day: date) -> str:
    """이 호출을 막는 이유(빈 문자열이면 허용). 하루(공유 카운터) → 월 전체 → 엔드포인트 월 순으로 본다."""
    used, limit = ce.shared_used(root, budget, utc_day), ce.daily_limit(root, budget)
    if used >= limit:
        return f"하루 한도 {used}/{limit} (공유 카운터 {utc_day.isoformat()} UTC)"
    b = block(budget)
    month = month_of(today)
    spent = [r for r in b["사용_기록"] if r.get("월") == month and r.get("결과") == CALLED]
    if len(spent) >= int(b["월_상한"]):
        return f"월 상한 {len(spent)}/{b['월_상한']} ({month})"
    ep = b["엔드포인트"].get(endpoint)
    if ep is None:
        return f"{endpoint}는 「{BLOCK}」에 없는 엔드포인트"
    n = sum(1 for r in spent if r.get("엔드포인트") == endpoint)
    if n >= int(ep["월_상한"]):
        return f"{endpoint} 월 상한 {n}/{ep['월_상한']} ({month})"
    return ""


def record(budget: dict, today: date, endpoint: str, result: str, why: str = "") -> None:
    block(budget)["사용_기록"].append({"날짜": today.isoformat(), "월": month_of(today), "엔드포인트": endpoint,
                                    "결과": result, "사유": why})


def save(root: Path, budget: dict, today: date) -> None:
    b = block(budget)
    cut = today.replace(day=1)
    for _ in range(RETAIN_MONTHS):
        cut = prev_month(cut)
    b["사용_기록"] = [r for r in b["사용_기록"] if r.get("월", "") >= month_of(cut)]
    ce.save_budget(root, budget, today)


# ── 수집 ─────────────────────────────────────────────────────────────────────
def collect(root: Path, today: date, get: Getter, *, secrets: list[str], dry_run: bool = False,
            sleep: Callable[[float], None] = time.sleep) -> int:
    month = month_of(today)
    out = regime_path(root, month)
    if out.is_file():
        print(f"■ {DONE_THIS_MONTH} — {out.relative_to(root).as_posix()}가 있다. 부르지 않는다.")
        return 0
    try:
        budget = ce.load_budget(root)
        block(budget)
        limit = ce.daily_limit(root, budget)
    except ce.BudgetError as e:
        raise MacroError(str(e)) from e
    print(f"■ 거시 계획 {len(INDICATORS)}회 ({month}) — 하루 한도 {limit} · 오늘(UTC {today}) 공유 사용 "
          f"{ce.shared_used(root, budget, today)}")
    if dry_run:
        for sid, (_k, params) in INDICATORS.items():
            why = budget_block(root, budget, params["function"], today, today)
            print(f"  [dry-run] {params['function']} ({sid}) — {'막힘: ' + why if why else '허용'}")
        return 0

    rows: dict[str, dict] = {}
    rc, first, stopped = 0, True, ""
    for sid, (_k, params) in INDICATORS.items():
        ep = params["function"]
        if stopped:
            rows[sid] = missing_row(sid, stopped, today)
            continue
        why = budget_block(root, budget, ep, today, today)
        if why:
            record(budget, today, ep, SKIPPED, why)
            print(f"  {SKIPPED}: {ep} — {why}. 이번 회차는 더 부르지 않는다.")
            rows[sid] = missing_row(sid, SKIPPED, today)
            stopped = SKIPPED
            continue
        if not first:
            sleep(ce.AV_INTERVAL)
        first = False
        ce.add_shared(root, budget, today)
        try:
            text = get(dict(params))
            refused = ce.av_refusal(text)
            if refused:
                raise RuntimeError(f"AV 거절 응답 — {refused}")
            rows[sid] = indicator_row(sid, parse_series(text), today)
            record(budget, today, ep, CALLED)
            r = rows[sid]
            print(f"  {CALLED}: {ep} — {r['이름']} {r['최신값']}({r['기준일']}) · 전월 {r['전월값'] or '없음'} → {r['방향']}")
        except (urllib.error.URLError, OSError, ValueError, KeyError, RuntimeError) as e:
            msg = ce.redact(f"{type(e).__name__}: {e}", secrets)
            record(budget, today, ep, FAILED, msg[:200])
            # regime 파일에는 원천 문구를 옮기지 않는다(금지어 검사 대상 · 원문은 사용_기록에 있다)
            rows[sid] = missing_row(sid, f"{FAILED} — {ce.BUDGET_REL} 「{BLOCK}.사용_기록」 참조", today)
            print(f"::error::{ep} 실패 — {msg}", file=sys.stderr)
            rc = 1
            if "AV 거절 응답" in msg:              # 한도 · 키 문제 — 더 부르면 공유 카운터만 깎인다
                stopped = "앞 호출이 AV 거절로 멈췄다"

    if not any(r["최신값"] for r in rows.values()):
        # 하나도 못 받았으면 쓰지 않는다 — 다음 토요일이 다시 시도한다(예산으로만 건너뛰었으면 종료코드 0)
        print("■ 받은 지표가 없다 — regime 파일을 쓰지 않는다(다음 토요일이 다시 시도).")
        save(root, budget, today)
        return rc
    doc = {"수집월": month, "수집일": today.isoformat(), "보합_규칙": f"소수점 {FLAT_DECIMALS}째 자리 반올림이 같으면 보합",
           "방향_어휘": list(DIRECTIONS), "지표": rows, "카드": build_card(rows)}
    text = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
    try:
        check_forbidden(text)
    except ns.ForbiddenWordError as e:
        print(f"::error::{e}", file=sys.stderr)
        save(root, budget, today)
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    save(root, budget, today)
    print(f"■ {out.relative_to(root).as_posix()}")
    for ln in card_lines(doc):
        print(f"  {ln}")
    return rc


def main(argv: list[str] | None = None, get: Getter | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--root", type=Path, default=REPO)
    ap.add_argument("--today", type=date.fromisoformat, help="기준일(생략하면 UTC 오늘 — 공유 카운터와 같은 날짜)")
    ap.add_argument("--dry-run", action="store_true", help="계획 · 예산만 출력, 부르지도 쓰지도 않는다")
    ap.add_argument("--latest", action="store_true", help="최신 regime 카드 3칸만 출력")
    a = ap.parse_args(argv)
    root = a.root.resolve()
    if a.latest:
        got = latest_regime(root)
        if got is None:
            print(f"{NODATA} — {MACRO_DIR}/regime_*.json 없음")
            return 0
        print(got[0].relative_to(root).as_posix())
        print("\n".join(card_lines(got[1])))
        return 0
    today = a.today or datetime.now(UTC).date()
    key = os.environ.get("ALPHAVANTAGE_API_KEY", "")
    if not key and not a.dry_run and get is None and not regime_path(root, month_of(today)).is_file():
        print("::error::ALPHAVANTAGE_API_KEY가 없다 — GitHub Secrets에만 둔다. 거시 수집을 하지 않았다.", file=sys.stderr)
        return 2
    try:
        return collect(root, today, get or ce.http_getter(key), secrets=[key], dry_run=a.dry_run)
    except MacroError as e:
        print(f"::error::{e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
