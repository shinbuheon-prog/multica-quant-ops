#!/usr/bin/env python3
"""Alpha Vantage OVERVIEW · EARNINGS_ESTIMATES 수집기 — 나란히 표의 빈칸(가격전용 손익 · 배수)과 컨센서스 입력 (2026-10-14, night_queue N1).

★ 왜
  ops/quant/fundamentals_lineup.csv(나란히 표)는 SEC 팩트로만 PER · PBR · ROE를 만들어 가격전용 종목은 「재무 없음」이고,
  예상 EPS · 예상 매출 · EPS 수정 건수 · 애널리스트 목표가는 어디에도 없다(대표 요청 2026-10-13). 무료 Alpha Vantage 키로
  두 엔드포인트를 **예산 안에서 조금씩** 받아 두 파일에 종목별 최신값만 남긴다. 값은 원천 문자열 그대로(반올림 · 환산 · 계산 안 함).
  이 산출물은 **2차 원천**이다 — SEC 원문과 대조 전에는 「AV(2차)」로 본다. 추천 · 목표가 지시가 아니다(check_forbidden으로 막는다).

★ 예산 (ops/ledgers/av_budget.json 「개요_주간」 블록 — 숫자는 거기에만 있다)
  · 하루 한도 = budgets.json#alpha-vantage-daily 「값」 − 공유 카운터(ops/prices/alphavantage_usage.json)의 오늘(UTC) 값.
    시세 수집(refresh-daily-prices · 평일 21:30 UTC · 약 20회) · 실적(일요일) · 거시(토요일)와 **같은 카운터**를 쓴다.
  · 이번 회차 허용 = min(「일_상한」, 하루 한도 − 오늘 사용 − 「예비」). 평일(UTC 월~금)은 시세 수집 몫이 먼저 나가므로
    「시세수집일_호출」이 false면 부르지 않는다(기본). 주(ISO)에는 「주_상한」. 상한에 닿으면 「건너뜀(예산)」으로 적고 끝낸다(종료코드 0).
  · 실적 수집의 「주_상한」 · 「사용_기록」에 섞지 않는다 — 이 블록 안의 「사용_기록」만 센다(거시_월간과 같은 이유).

★ 명단 · 커서
  대상 = ops/quant/fundamentals_lineup.csv의 티커 중 미국 심볼(영문 · 「.」 허용)만. 숫자 코드(도쿄 · 코스피 · 상하이)는 AV가
  이 두 엔드포인트로 주지 않으므로 부르지 않고 산출물에 「미지원(비미국 코드)」 한 줄만 둔다(지어내지 않는다).
  커서(ops/quant/overview_cursor.json)가 가리키는 종목부터 돈다 — 순서는 SEC 채점 종목(candidates.csv 구분 「US」) 먼저, 그다음 명단 순서. 종목마다 EARNINGS_ESTIMATES(우선 1) → OVERVIEW(우선 2).
  저장본이 「재수집_최소_간격_일」 안이면 그 엔드포인트는 건너뛴다(둘째 바퀴부터는 ESTIMATES만 자주, OVERVIEW는 드물게).
  허용 횟수를 다 쓰면 커서를 **아직 끝내지 못한 종목**에 두고 멈춘다 — 다음 회차가 이어 받는다.

★ 산출 (종목별 최신값 한 줄 — 새로 받은 행이 같은 티커를 이긴다)
  ops/quant/overview_latest.csv    티커 · 수집일 · 통화 · PER · 선행PER · PBR · EPS · ROE · 영업이익률 · 순이익률 · 매출TTM ·
                                   애널리스트목표가 · 발행주식수 · 시가총액 · 원천 · 메모
  ops/quant/estimates_latest.csv   티커 · 수집일 · 구간(current/next fiscal quarter/year) · 결산일 · 예상EPS_평균 · 예상EPS_고 · 예상EPS_저 ·
                                   EPS_애널리스트수 · 예상EPS_7일전 · 예상EPS_30일전 · EPS상향_7일 · EPS하향_7일 · EPS상향_30일 · EPS하향_30일 ·
                                   예상매출_평균 · 매출_애널리스트수 · 원천
  ops/quant/overview_cursor.json   {"다음": 티커, "바퀴": n, "updated_on": 날짜} — 커서만(값 없음)
  ops/ledgers/av_budget.json       「개요_주간.사용_기록」에 호출 · 건너뜀(예산) · 실패를 한 줄씩(RETAIN_DAYS만 남긴다)

★ 필드 이름 (EARNINGS_ESTIMATES는 2026-10-14 세션이 JPM 1건으로 확인한 이름 — 응답에 없는 필드는 빈칸으로 두고 지어내지 않는다.
  한 종목의 EPS 필드가 전부 빈칸이면 「실패: 필드 불일치」로 적어 눈에 띄게 한다)

★ 쓰는 법
  python3 tools/collect_overview.py                    # Actions(collect-overview.yml)가 매일 돈다(평일은 예산 규칙으로 0회)
  python3 tools/collect_overview.py --dry-run          # 계획 · 예산만 보고 아무것도 쓰거나 부르지 않는다
  python3 tools/collect_overview.py --self-test        # 가짜 응답으로 파서 · 예산 · 커서 검사(네트워크 없음)

종료코드: 0 정상(예산으로 건너뜀 포함) · 1 원천 실패(받은 것은 쓴다) · 2 입력 · 설정 오류
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import tempfile
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import ModuleType

REPO = Path(__file__).resolve().parents[1]

BLOCK = "개요_주간"
LINEUP_REL = "ops/quant/fundamentals_lineup.csv"
CANDIDATES_REL = "ops/quant/candidates.csv"            # 구분 「US」 = SEC 채점 종목 — 바퀴 안에서 먼저 돈다
OVERVIEW_REL = "ops/quant/overview_latest.csv"
ESTIMATES_REL = "ops/quant/estimates_latest.csv"
CURSOR_REL = "ops/quant/overview_cursor.json"
EP_EST, EP_OVW = "EARNINGS_ESTIMATES", "OVERVIEW"
CALLED, SKIPPED, FAILED = "호출", "건너뜀(예산)", "실패"
RETAIN_DAYS = 120
AV_INTERVAL = 1.2
US_SYMBOL = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")
UNSUPPORTED = "미지원(비미국 코드) — AV OVERVIEW · EARNINGS_ESTIMATES는 미국 심볼만. 값을 지어내지 않는다"
SRC_OVW = "Alpha Vantage OVERVIEW (2차 원천)"
SRC_EST = "Alpha Vantage EARNINGS_ESTIMATES (2차 원천 · 컨센서스는 참고값)"

OVW_COLS = ["티커", "수집일", "통화", "PER", "선행PER", "PBR", "EPS", "ROE", "영업이익률", "순이익률", "매출TTM",
            "애널리스트목표가", "발행주식수", "시가총액", "원천", "메모"]
OVW_MAP = {"통화": "Currency", "PER": "PERatio", "선행PER": "ForwardPE", "PBR": "PriceToBookRatio", "EPS": "EPS",
           "ROE": "ReturnOnEquityTTM", "영업이익률": "OperatingMarginTTM", "순이익률": "ProfitMargin", "매출TTM": "RevenueTTM",
           "애널리스트목표가": "AnalystTargetPrice", "발행주식수": "SharesOutstanding", "시가총액": "MarketCapitalization"}
EST_COLS = ["티커", "수집일", "구간", "결산일", "예상EPS_평균", "예상EPS_고", "예상EPS_저", "EPS_애널리스트수", "예상EPS_7일전",
            "예상EPS_30일전", "EPS상향_7일", "EPS하향_7일", "EPS상향_30일", "EPS하향_30일", "예상매출_평균", "매출_애널리스트수", "원천"]
EST_MAP = {"구간": "horizon", "결산일": "date", "예상EPS_평균": "eps_estimate_average", "예상EPS_고": "eps_estimate_high",
           "예상EPS_저": "eps_estimate_low", "EPS_애널리스트수": "eps_estimate_analyst_count",
           "예상EPS_7일전": "eps_estimate_average_7_days_ago", "예상EPS_30일전": "eps_estimate_average_30_days_ago",
           "EPS상향_7일": "eps_estimate_revision_up_trailing_7_days", "EPS하향_7일": "eps_estimate_revision_down_trailing_7_days",
           "EPS상향_30일": "eps_estimate_revision_up_trailing_30_days", "EPS하향_30일": "eps_estimate_revision_down_trailing_30_days",
           "예상매출_평균": "revenue_estimate_average", "매출_애널리스트수": "revenue_estimate_analyst_count"}
EST_EPS_KEYS = ("예상EPS_평균", "예상EPS_고", "예상EPS_저")
NULLS = {"", "None", "none", "-", "null", "N/A"}

Getter = Callable[[dict], str]


class OverviewError(RuntimeError):
    """설정 · 입력 오류 — 부르지 않고 멈춘다."""


def _load(name: str, rel: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


ce = _load("collect_earnings_for_overview", "tools/collect_earnings.py")   # 예산 · 공유 카운터 · redact · AV 거절 판별 · CSV
ns = _load("notify_signals_for_overview", "tools/notify_signals.py")       # check_forbidden(매매 낱말)


# ── 명단 ─────────────────────────────────────────────────────────────────────
def lineup_tickers(root: Path) -> list[str]:
    """나란히 표의 티커, 파일 순서 그대로(중복 제거)."""
    out: list[str] = []
    for r in ce._read_csv(root / LINEUP_REL):
        t = r.get("티커", "")
        if t and t not in out:
            out.append(t)
    return out


def scored_first(root: Path, us: list[str]) -> list[str]:
    """SEC 채점 종목(candidates.csv 구분 「US」)을 앞으로, 나머지는 뒤로 — 각 묶음 안의 순서는 명단 그대로(안정).

    한 바퀴가 약 5주라 명단 순서만 따르면 채점 종목이 첫 바퀴 끝(명단 68번째)까지 4주를 기다린다.
    candidates.csv가 없거나 비면 순서를 바꾸지 않는다(지어내지 않는다). 호출 횟수는 늘지 않는다 — 순서만 바뀐다."""
    scored = {r.get("티커", "") for r in ce._read_csv(root / CANDIDATES_REL) if r.get("구분") == "US"}
    return [t for t in us if t in scored] + [t for t in us if t not in scored]


def split_symbols(tickers: list[str]) -> tuple[list[str], list[str]]:
    """(AV 대상 미국 심볼, 미지원 코드)."""
    us = [t for t in tickers if US_SYMBOL.match(t)]
    return us, [t for t in tickers if t not in us]


# ── 예산 ─────────────────────────────────────────────────────────────────────
def block(budget: dict) -> dict:
    b = budget.get(BLOCK)
    need = ("일_상한", "예비", "시세수집일_호출", "주_상한", "엔드포인트")
    if not isinstance(b, dict) or any(k not in b for k in need):
        raise OverviewError(f"{ce.BUDGET_REL}에 「{BLOCK}」 블록({' · '.join(need)})이 없다")
    b.setdefault("사용_기록", [])
    return b


def is_price_day(utc_day: date) -> bool:
    """시세 수집(refresh-daily-prices)이 도는 날 — 평일(UTC 월~금). cron '30 21 * * 1-5'와 같은 정의."""
    return utc_day.weekday() < 5


def allowance(root: Path, budget: dict, today: date, utc_day: date) -> tuple[int, str]:
    """이번 회차에 부를 수 있는 횟수와 그 이유 한 줄."""
    b = block(budget)
    if is_price_day(utc_day) and not bool(b["시세수집일_호출"]):
        return 0, f"시세 수집일(UTC {utc_day} {'월화수목금토일'[utc_day.weekday()]}) — 「시세수집일_호출」 false"
    used, limit = ce.shared_used(root, budget, utc_day), ce.daily_limit(root, budget)
    day_left = limit - used - int(b["예비"])
    week = ce.iso_week(today)
    wk = sum(1 for r in b["사용_기록"] if r.get("주") == week and ce._spent(r))
    week_left = int(b["주_상한"]) - wk
    n = max(0, min(int(b["일_상한"]), day_left, week_left))
    return n, (f"하루 한도 {limit} − 오늘 사용 {used} − 예비 {b['예비']} = {day_left} · 일_상한 {b['일_상한']}"
               f" · 주 {week} 남은 {week_left}/{b['주_상한']} → 허용 {n}")


def record(budget: dict, today: date, endpoint: str, symbol: str, result: str, why: str = "") -> None:
    block(budget)["사용_기록"].append({"날짜": today.isoformat(), "주": ce.iso_week(today), "엔드포인트": endpoint,
                                    "종목": symbol, "결과": result, "사유": why})


def save(root: Path, budget: dict, today: date) -> None:
    b = block(budget)
    cutoff = (today - timedelta(days=RETAIN_DAYS)).isoformat()
    b["사용_기록"] = [r for r in b["사용_기록"] if r.get("날짜", "") >= cutoff]
    ce.save_budget(root, budget, today)


# ── 파서 ─────────────────────────────────────────────────────────────────────
def _val(v: object) -> str:
    s = str(v).strip() if v is not None else ""
    return "" if s in NULLS else s


def parse_overview(doc: dict, ticker: str, today: date) -> dict:
    """OVERVIEW JSON → 한 줄. 응답 Symbol이 다르면 거절(다른 종목 값을 붙이지 않는다)."""
    sym = _val(doc.get("Symbol"))
    if sym and sym.upper() != ticker.upper():
        raise RuntimeError(f"응답 Symbol {sym} ≠ {ticker}")
    row = {"티커": ticker, "수집일": today.isoformat(), "원천": SRC_OVW, "메모": ""}
    for col, key in OVW_MAP.items():
        row[col] = _val(doc.get(key))
    if not any(row[c] for c in ("PER", "PBR", "EPS", "매출TTM", "발행주식수")):
        raise RuntimeError("필드 불일치 — PER · PBR · EPS · RevenueTTM · SharesOutstanding이 모두 비었다")
    return row


def parse_estimates(doc: dict, ticker: str, today: date) -> list[dict]:
    """EARNINGS_ESTIMATES JSON → 구간별 행. estimates가 비거나 EPS 필드가 전부 빈칸이면 거절(필드 불일치를 숨기지 않는다)."""
    sym = _val(doc.get("symbol") or doc.get("Symbol"))
    if sym and sym.upper() != ticker.upper():
        raise RuntimeError(f"응답 symbol {sym} ≠ {ticker}")
    ests = doc.get("estimates")
    if not isinstance(ests, list) or not ests:
        raise RuntimeError("estimates가 비었다")
    rows = []
    for e in ests:
        if not isinstance(e, dict):
            continue
        row = {"티커": ticker, "수집일": today.isoformat(), "원천": SRC_EST}
        for col, key in EST_MAP.items():
            row[col] = _val(e.get(key))
        rows.append(row)
    if not any(r[k] for r in rows for k in EST_EPS_KEYS):
        raise RuntimeError("필드 불일치 — eps_estimate_* 가 전부 비었다(필드 이름을 원천과 대조)")
    return rows


# ── 저장본 · 커서 ──────────────────────────────────────────────────────────────
def latest_by(rows: list[dict], key: str = "티커") -> dict[str, str]:
    """티커 → 수집일(가장 최근)."""
    out: dict[str, str] = {}
    for r in rows:
        t, d = r.get(key, ""), r.get("수집일", "")
        if t and d > out.get(t, ""):
            out[t] = d
    return out


def due(last: str, today: date, min_days: int) -> bool:
    return not last or (today - date.fromisoformat(last)).days >= min_days


def merge_rows(old: list[dict], new: list[dict], tickers_new: set[str], cols: list[str]) -> list[dict]:
    """새로 받은 티커의 옛 행을 모두 빼고 새 행을 넣는다(종목별 최신값만)."""
    kept = [r for r in old if r.get("티커") not in tickers_new]
    return [{c: r.get(c, "") for c in cols} for r in kept + new]


def load_cursor(root: Path) -> dict:
    p = root / CURSOR_REL
    if not p.is_file():
        return {"다음": "", "바퀴": 0, "updated_on": ""}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        return {"다음": "", "바퀴": 0, "updated_on": ""}


def save_cursor(root: Path, cur: dict) -> None:
    p = root / CURSOR_REL
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cur, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def plan(us: list[str], cursor: dict, last_est: dict[str, str], last_ovw: dict[str, str], b: dict, today: date,
         n_allow: int) -> tuple[list[tuple[str, str]], str, bool]:
    """커서부터 한 바퀴 돌며 (엔드포인트 · 티커) 호출 계획을 n_allow개까지. 돌려주는 것: 계획 · 다음 커서 · 한 바퀴 돌았나."""
    if not us:
        return [], "", False
    start = us.index(cursor.get("다음")) if cursor.get("다음") in us else 0
    order = us[start:] + us[:start]
    eps = b["엔드포인트"]
    gap_est = int(eps.get(EP_EST, {}).get("재수집_최소_간격_일", 7))
    gap_ovw = int(eps.get(EP_OVW, {}).get("재수집_최소_간격_일", 28))
    out: list[tuple[str, str]] = []
    for i, t in enumerate(order):
        need = [ep for ep, ok in ((EP_EST, due(last_est.get(t, ""), today, gap_est)),
                                  (EP_OVW, due(last_ovw.get(t, ""), today, gap_ovw))) if ok]
        if len(out) + len(need) > n_allow:
            # 이 종목을 다 못 끝낸다 — 할 수 있는 만큼만 넣고 커서는 이 종목에 둔다
            out += [(ep, t) for ep in need[: max(0, n_allow - len(out))]]
            return out, t, False
        out += [(ep, t) for ep in need]
    return out, us[0], True                     # 한 바퀴 끝 — 커서는 명단 처음으로


# ── 수집 ─────────────────────────────────────────────────────────────────────
def collect(root: Path, today: date, get: Getter, *, secrets: list[str], utc_day: date | None = None,
            dry_run: bool = False, sleep: Callable[[float], None] = time.sleep) -> int:
    utc_day = utc_day or today
    budget = ce.load_budget(root)
    b = block(budget)
    tickers = lineup_tickers(root)
    if not tickers:
        raise OverviewError(f"{LINEUP_REL}에 티커가 없다")
    us, other = split_symbols(tickers)
    us = scored_first(root, us)
    old_ovw, old_est = ce._read_csv(root / OVERVIEW_REL), ce._read_csv(root / ESTIMATES_REL)
    last_est, last_ovw = latest_by(old_est), latest_by([r for r in old_ovw if r.get("원천") == SRC_OVW])
    cursor = load_cursor(root)
    n_allow, why_allow = allowance(root, budget, today, utc_day)
    todo, next_cur, wrapped = plan(us, cursor, last_est, last_ovw, b, today, n_allow)
    print(f"■ {BLOCK} — 명단 {len(tickers)}(미국 {len(us)} · 미지원 {len(other)}) · 커서 {cursor.get('다음') or '(처음)'}"
          f" · {why_allow}\n  계획 {len(todo)}회")
    if dry_run:
        for ep, t in todo:
            print(f"  [dry-run] {ep} {t}")
        if not todo:
            print(f"  [dry-run] 부를 것 없음 — {why_allow if n_allow == 0 else '저장본이 재수집 간격 안'}")
        return 0

    rc = 0
    new_ovw: list[dict] = []
    new_est: list[dict] = []
    done_tickers: list[str] = []
    if not todo and n_allow == 0:
        record(budget, today, "(전체)", "", SKIPPED, why_allow[:200])
    first = True
    for ep, t in todo:
        if not first:
            sleep(AV_INTERVAL)
        first = False
        ce.add_shared(root, budget, utc_day)
        try:
            text = get({"function": ep, "symbol": t})
            refused = ce.av_refusal(text)
            if refused:
                raise RuntimeError(f"AV 거절 응답 — {refused}")
            doc = json.loads(text)
            if ep == EP_OVW:
                new_ovw.append(parse_overview(doc, t, today))
            else:
                new_est += parse_estimates(doc, t, today)
            record(budget, today, ep, t, CALLED)
            done_tickers.append(t)
            print(f"  {CALLED}: {ep} {t}")
        except (OSError, ValueError, RuntimeError) as e:
            msg = ce.redact(f"{type(e).__name__}: {e}", secrets)
            record(budget, today, ep, t, FAILED, msg[:200])
            print(f"::error::{ep} {t} 실패 — {msg}", file=sys.stderr)
            rc = 1
            if "AV 거절 응답" in msg:
                next_cur = t                       # 한도 · 키 문제 — 이 종목부터 다시
                break

    # 산출물 — 종목별 최신값 + 미지원 한 줄(값 없음)
    ovw_rows = merge_rows(old_ovw, new_ovw, {r["티커"] for r in new_ovw} | set(other), OVW_COLS)
    ovw_rows += [{**{c: "" for c in OVW_COLS}, "티커": t, "수집일": today.isoformat(), "원천": "", "메모": UNSUPPORTED} for t in other]
    est_rows = merge_rows(old_est, new_est, {r["티커"] for r in new_est}, EST_COLS)
    ovw_rows.sort(key=lambda r: r["티커"])
    est_rows.sort(key=lambda r: (r["티커"], r["결산일"]))
    for rows in (ovw_rows, est_rows):
        ns.check_forbidden("\n".join(" ".join(r.values()) for r in rows))
    ce.write_csv(root / OVERVIEW_REL, OVW_COLS, ovw_rows)
    ce.write_csv(root / ESTIMATES_REL, EST_COLS, est_rows)
    if todo:
        save_cursor(root, {"다음": next_cur, "바퀴": int(cursor.get("바퀴", 0)) + (1 if wrapped else 0),
                           "updated_on": today.isoformat()})
    save(root, budget, today)
    print(f"  산출: {OVERVIEW_REL} {len(ovw_rows)}행 · {ESTIMATES_REL} {len(est_rows)}행 · 다음 커서 {next_cur or '(없음)'}")
    return rc


# ── 자체검사 (네트워크 없음) ────────────────────────────────────────────────────
FAKE_OVW = {"Symbol": "AAA", "Currency": "USD", "PERatio": "21.5", "ForwardPE": "18.2", "PriceToBookRatio": "3.1", "EPS": "4.20",
            "ReturnOnEquityTTM": "0.182", "OperatingMarginTTM": "0.25", "ProfitMargin": "0.19", "RevenueTTM": "12345000000",
            "AnalystTargetPrice": "110.5", "SharesOutstanding": "1000000000", "MarketCapitalization": "90000000000"}
FAKE_EST = {"symbol": "AAA", "estimates": [
    {"date": "2026-12-31", "horizon": "current fiscal quarter", "eps_estimate_average": "1.10", "eps_estimate_high": "1.20",
     "eps_estimate_low": "1.00", "eps_estimate_analyst_count": "12", "eps_estimate_average_7_days_ago": "1.08",
     "eps_estimate_average_30_days_ago": "1.05", "eps_estimate_revision_up_trailing_7_days": "3",
     "eps_estimate_revision_down_trailing_7_days": "1", "eps_estimate_revision_up_trailing_30_days": "5",
     "eps_estimate_revision_down_trailing_30_days": "2", "revenue_estimate_average": "3000000000", "revenue_estimate_analyst_count": "9"},
    {"date": "2027-12-31", "horizon": "next fiscal year", "eps_estimate_average": "5.00", "eps_estimate_analyst_count": "20"}]}


def _fake_repo(tmp: Path, *, used_today: int = 0, lineup: list[str] | None = None) -> Path:
    (tmp / "ops/quant").mkdir(parents=True)
    (tmp / "ops/ledgers").mkdir(parents=True)
    (tmp / "ops/prices").mkdir(parents=True)
    rows = "\n".join(f"SEC,{t},n,soft" for t in (lineup or ["AAA", "BBB", "7203", "CCC"]))
    (tmp / LINEUP_REL).write_text("구분,티커,종목명,섹터\n" + rows + "\n", encoding="utf-8")
    (tmp / ce.BUDGETS_REL).write_text(json.dumps({"항목": [{"id": "alpha-vantage-daily", "값": 25}]}), encoding="utf-8")
    (tmp / ce.BUDGET_REL).write_text(json.dumps({
        "일일_한도": {"참조": f"{ce.BUDGETS_REL}#alpha-vantage-daily"}, "공유_사용량_파일": "ops/prices/alphavantage_usage.json",
        "주_상한": 15, "엔드포인트": {}, "사용_기록": [],
        BLOCK: {"일_상한": 20, "예비": 1, "시세수집일_호출": False, "주_상한": 40,
                "엔드포인트": {EP_EST: {"우선": 1, "재수집_최소_간격_일": 7}, EP_OVW: {"우선": 2, "재수집_최소_간격_일": 28}},
                "사용_기록": []}}, ensure_ascii=False), encoding="utf-8")
    if used_today:
        (tmp / "ops/prices/alphavantage_usage.json").write_text(json.dumps({"2026-10-17": used_today}), encoding="utf-8")
    return tmp


class FakeAV:
    def __init__(self, refuse_at: int | None = None):
        self.calls: list[dict] = []
        self.refuse_at = refuse_at

    def __call__(self, params: dict) -> str:
        self.calls.append(dict(params))
        if self.refuse_at is not None and len(self.calls) >= self.refuse_at:
            return json.dumps({"Information": "rate limit"})
        if params["function"] == EP_OVW:
            return json.dumps(dict(FAKE_OVW, Symbol=params["symbol"]))
        return json.dumps(dict(FAKE_EST, symbol=params["symbol"]))


def self_test() -> int:
    ok = ng = 0

    def chk(name: str, a: object, b: object) -> None:
        nonlocal ok, ng
        good = a == b
        print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
        ok += good
        ng += not good

    sat, sun, mon = date(2026, 10, 17), date(2026, 10, 18), date(2026, 10, 19)
    with tempfile.TemporaryDirectory() as d:
        root = _fake_repo(Path(d))
        # 1) 토요일 · 사용 0 → 허용 min(20, 25−0−1, 40) = 20. 미국 3종목 × 2 = 6회 → 한 바퀴
        av = FakeAV()
        rc = collect(root, sat, av, secrets=[], sleep=lambda s: None)
        chk("rc 0", rc, 0)
        chk("호출 6회(미국 3 × 2 · 7203 제외)", len(av.calls), 6)
        chk("첫 호출은 ESTIMATES(우선 1)", (av.calls[0]["function"], av.calls[0]["symbol"]), (EP_EST, "AAA"))
        ovw = ce._read_csv(root / OVERVIEW_REL)
        est = ce._read_csv(root / ESTIMATES_REL)
        chk("overview 4행(미국 3 + 미지원 1)", len(ovw), 4)
        chk("7203은 미지원 한 줄 · 값 없음", next((r["메모"], r["PER"]) for r in ovw if r["티커"] == "7203"), (UNSUPPORTED, ""))
        chk("AAA PER 원천 문자열 그대로", next(r["PER"] for r in ovw if r["티커"] == "AAA"), "21.5")
        chk("estimates 6행(3종목 × 구간 2)", len(est), 6)
        chk("EPS상향_7일", next(r["EPS상향_7일"] for r in est if r["티커"] == "BBB" and r["구간"] == "current fiscal quarter"), "3")
        chk("필드 없는 구간은 빈칸", next(r["예상매출_평균"] for r in est if r["티커"] == "BBB" and r["구간"] == "next fiscal year"), "")
        cur = load_cursor(root)
        chk("한 바퀴 → 커서 처음 · 바퀴 1", (cur["다음"], cur["바퀴"]), ("AAA", 1))
        bud = ce.load_budget(root)
        chk("사용_기록 호출 6 (개요_주간 블록)", sum(1 for r in bud[BLOCK]["사용_기록"] if r["결과"] == CALLED), 6)
        chk("실적 수집 사용_기록은 건드리지 않음", bud["사용_기록"], [])
        chk("공유 카운터 +6", ce.shared_used(root, bud, sat), 6)
        # 2) 다음날(일요일) 다시 — 재수집 간격 안이라 부를 것 없음 · 쓰기는 하되 호출 0
        av2 = FakeAV()
        rc = collect(root, sun, av2, secrets=[], sleep=lambda s: None)
        chk("간격 안 → 호출 0 · rc 0", (len(av2.calls), rc), (0, 0))
        # 3) 월요일(시세 수집일) → 허용 0 · 건너뜀(예산) 기록
        av3 = FakeAV()
        rc = collect(root, mon, av3, secrets=[], sleep=lambda s: None)
        bud = ce.load_budget(root)
        chk("평일 → 호출 0", len(av3.calls), 0)
        chk("평일 건너뜀 사유에 「시세 수집일」", any(r["결과"] == SKIPPED and "시세 수집일" in r["사유"] for r in bud[BLOCK]["사용_기록"]), True)
    with tempfile.TemporaryDirectory() as d:
        # 4) 허용이 모자라면 커서가 끝내지 못한 종목에 선다: 사용 21 → 25−21−1 = 3 → ESTIMATES AAA · OVERVIEW AAA · ESTIMATES BBB
        root = _fake_repo(Path(d), used_today=21)
        av = FakeAV()
        collect(root, sat, av, secrets=[], utc_day=sat, sleep=lambda s: None)
        chk("허용 3 → 호출 3", [(c["function"], c["symbol"]) for c in av.calls], [(EP_EST, "AAA"), (EP_OVW, "AAA"), (EP_EST, "BBB")])
        chk("커서는 BBB(아직 OVERVIEW 남음)", load_cursor(root)["다음"], "BBB")
        # 다음 회차(같은 토요일로 가정 · 사용 리셋) → BBB는 ESTIMATES 간격 안이라 OVERVIEW만, 그다음 CCC 둘
        (root / "ops/prices/alphavantage_usage.json").write_text("{}", encoding="utf-8")
        av = FakeAV()
        collect(root, sat, av, secrets=[], utc_day=sat, sleep=lambda s: None)
        chk("이어 받기: OVERVIEW BBB → CCC 둘", [(c["function"], c["symbol"]) for c in av.calls], [(EP_OVW, "BBB"), (EP_EST, "CCC"), (EP_OVW, "CCC")])
        chk("한 바퀴 끝 → 커서 AAA", load_cursor(root)["다음"], "AAA")
    with tempfile.TemporaryDirectory() as d:
        # 5) AV 거절(한도 · 키) → 그 자리에서 멈추고 실패 기록 · 커서는 그 종목 · rc 1
        root = _fake_repo(Path(d))
        av = FakeAV(refuse_at=3)
        rc = collect(root, sat, av, secrets=[], sleep=lambda s: None)
        bud = ce.load_budget(root)
        chk("거절 → rc 1 · 호출 3에서 멈춤", (rc, len(av.calls)), (1, 3))
        chk("실패 기록 1 · 호출 2", (sum(1 for r in bud[BLOCK]["사용_기록"] if r["결과"] == FAILED),
                                 sum(1 for r in bud[BLOCK]["사용_기록"] if r["결과"] == CALLED)), (1, 2))
        chk("커서는 거절된 종목 BBB", load_cursor(root)["다음"], "BBB")
        chk("받은 AAA는 썼다", [r["티커"] for r in ce._read_csv(root / ESTIMATES_REL) if r["티커"] == "AAA"] != [], True)
    # 6) 파서 — 필드 불일치는 숨기지 않는다 · 다른 종목 응답은 거절
    for name, fn in (("estimates 빈 응답 거절", lambda: parse_estimates({"symbol": "AAA", "estimates": []}, "AAA", sat)),
                     ("eps 필드 전부 빈칸 거절", lambda: parse_estimates({"symbol": "AAA", "estimates": [{"date": "2026-12-31"}]}, "AAA", sat)),
                     ("overview Symbol 불일치 거절", lambda: parse_overview(dict(FAKE_OVW, Symbol="ZZZ"), "AAA", sat)),
                     ("overview 핵심 필드 전부 빈칸 거절", lambda: parse_overview({"Symbol": "AAA", "Name": "x"}, "AAA", sat))):
        try:
            fn()
            chk(name, "통과함", "거절")
        except RuntimeError:
            chk(name, True, True)
    chk("None은 빈칸", parse_overview(dict(FAKE_OVW, ForwardPE="None"), "AAA", sat)["선행PER"], "")
    chk("미국 심볼 판정", split_symbols(["AAPL", "BRK.B", "7203", "005930", "0700", "BABA", "688521"]), (["AAPL", "BRK.B", "BABA"], ["7203", "005930", "0700", "688521"]))
    # 7) 명단 순서 — SEC 채점 종목(candidates.csv 구분 US)이 앞, 안쪽 순서는 명단 그대로 · 파일이 없으면 그대로
    with tempfile.TemporaryDirectory() as d:
        root = _fake_repo(Path(d))
        chk("candidates 없음 → 순서 그대로", scored_first(root, ["AAA", "BBB", "CCC"]), ["AAA", "BBB", "CCC"])
        (root / CANDIDATES_REL).write_text("구분,티커\nUS,CCC\nTYO,7203\nUS,AAA\nNASDAQ,BBB\n", encoding="utf-8")
        chk("채점(US) 먼저 · 안쪽은 명단 순서", scored_first(root, ["AAA", "BBB", "CCC"]), ["AAA", "CCC", "BBB"])
        av = FakeAV()
        collect(root, sat, av, secrets=[], sleep=lambda s: None)
        chk("첫 호출은 채점 종목 AAA · 그다음 CCC · 마지막 BBB",
            [c["symbol"] for c in av.calls if c["function"] == EP_EST], ["AAA", "CCC", "BBB"])
    print(f"self-test OK {ok} · NG {ng}")
    return 0 if ng == 0 else 1


def main(argv: list[str] | None = None, get: Getter | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--root", type=Path, default=REPO)
    ap.add_argument("--today", type=date.fromisoformat, help="기준일(생략하면 UTC 오늘 — 공유 카운터와 같은 날짜)")
    ap.add_argument("--dry-run", action="store_true", help="계획 · 예산만 출력, 아무것도 쓰거나 부르지 않음")
    ap.add_argument("--self-test", action="store_true", help="가짜 응답으로 자체검사(네트워크 없음)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    root = a.root.resolve()
    today = a.today or datetime.now(UTC).date()
    key = os.environ.get("ALPHAVANTAGE_API_KEY", "")
    if not key and not a.dry_run and get is None:
        print("::error::ALPHAVANTAGE_API_KEY가 없다 — GitHub Secrets에만 둔다. 수집을 하지 않았다.", file=sys.stderr)
        return 2
    try:
        return collect(root, today, get or ce.http_getter(key), secrets=[key], dry_run=a.dry_run)
    except (ce.BudgetError, OverviewError) as e:
        print(f"::error::{e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
