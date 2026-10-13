#!/usr/bin/env python3
"""종목별 조건 카드 — 관심종목마다 조건을 자동으로 만들고 「조건 충족 상태」만 적는다 (2026-10-10 신설).

## 운영 모델

  사람은 관심종목을 지정하고(tools/add_ticker.py), 신호를 보고 직접 정한다. 이 도구는 종목마다 조건 세 묶음을 만들어
  매 파이프라인 회차에 상태를 잰다. 승인을 기다리는 단계는 없다 — 임계값은 세션 제안(condition_defaults.제안_<날짜>.json)이
  바로 쓰이고, 사람은 바꾸고 싶을 때만 덮어쓴다(condition_overrides.csv 종목별 · condition_defaults.json 전 종목).

## 세 묶음 (조건마다 상태 넷: 충족 · 미충족 · 확인 불가 · 해당 없음)

  진입    A1 밸류(자기 이력) P/E백분위 ≤ val_pct_max 또는 P/S백분위 ≤ val_pct_max            — SEC만
          A2 밸류(컨센서스) 현재가 ≤ 컨센서스 최저 또는 ≤ 평균 × cons_mean_ratio — 원천은 분기 스냅샷 하나
             (ops/analysis/street/snapshot/ · tools/street_snapshot.py · 2026-10-12). 스냅샷에 없는 종목은 해당 없음(컨센서스
             원천 없음 — 분모 제외) · 기준일이 street_stale_days 넘으면 확인 불가(낡음) · 통화가 상장 통화와 다르면 확인 불가
          A3 가격 위치 52주낙폭 ≤ dd52_max 이면서 200일선 ≥ ma200_min                         — 가격전용도
          A4 건전성 v2 등급 ∈ health_grades                                                   — SEC만
          A5 논지 정량 킬 기준 미발동 — 정량(quant) 규칙만 본다. 정량 규칙이 없으면 해당 없음(정성 규칙만) · 정량인데
             판정불가 · 확인 대기 · 데이터 부족이 있으면 확인 불가 (2026-10-10 수정 — 전엔 미구조화 · 정성까지 확인 불가로 세어 전 종목이 확인 불가였다)
  이익실현 B1 현재가 ≥ 컨센서스 최고 · B2 P/E백분위 ≥ pe_pct_profit_min(SEC만) · B3 현재가 ≥ 관심종목 대장 target_price(있을 때)
          하나라도 충족이면 「이익실현 구간 도달」. 구간 표시만 한다 — 분할 · 수량은 만들지 않는다.
  논지 점검 C1 정량 킬 발동 · 근접 · C2 건전성 등급 하락(직전 회차 카드 대비) · C3 정량 킬 확인 예정일 kill_due_days 이내
          · C4 프리모템 check_by 도래 · C5 심층분석 deep_stale_days 경과 · C6 정성 · 미구조화 킬 기준의 확인 예정일
          (정본 kill_rules.json에 없으면 제안본 kill_rules.*제안*.json의 「확인_예정」 — 근거값에 「제안본」이라 적는다)

  「또는」 · 「이면서」는 세 값 논리(Kleene)다: 충족 OR 확인 불가 = 충족 · 미충족 OR 확인 불가 = 확인 불가 ·
  미충족 AND 확인 불가 = 미충족 · 충족 AND 확인 불가 = 확인 불가. 미측정 · 낡음 · 판정불가는 절대 충족으로 세지 않는다.
  분모 m = 해당 없음을 뺀 진입 조건 수. 화면은 「진입 조건 충족 n/m」과 확인 불가 수를 따로 보인다.

## 입력 (전부 읽기만)

  ops/quant/candidates.csv(구분 US = SEC, 그 밖 = 가격전용) · ops/prices/prices_long_history.csv(현재가는 close,
  낙폭 · 이동평균은 adj_close — candidates.py와 같은 식) · ops/quant/kill_status.csv · ops/ledgers/kill_rules.json(확인 예정일)
  · ops/analysis/street/snapshot/consensus_*.csv(A2 · B1) · ops/ledgers/watchlist_priceonly.csv(target_price — B3 · 거래 통화) · ops/ledgers/deep_analysis_index.csv
  · ops/ledgers/decision_premortem_*.csv(+ 같은 열쇠의 decision_inbox_proposed_*.csv로 티커를 찾는다) · ops/quant/run_summary.json
  · ops/earnings/calendar.csv · ops/analysis/earnings/<티커>_<YYYYQn>.md(실적 열만 — tools/collect_earnings.py가 읽는다, 2026-10-13)
  보유 · 포지션 파일은 읽지 않는다. 날짜는 입력에서만 — 전체 기준일(asof) = 가격 이력의 마지막 날짜.

## 출력

  ops/quant/condition_cards.csv  종목 × 조건 × 상태 · 근거값 · 기준 · 기준출처 · asof
                                 + 종목 단위 next_earnings · earnings_note(EARNINGS_COLS — 2026-10-13, 상태 계산에는 안 씀)
  ops/quant/today_signals.csv    직전 카드 대비 바뀐 것만 — 새로 충족 · 해제 · 이익실현 구간 도달/이탈 · 점검 사유 발생
    · 직전 카드 파일이 없으면 기준선 회차 — 신호 0행(첫 회차 폭주 방지).
    · 같은 asof로 다시 돌면(같은 날 재실행) 이미 적힌 같은 asof 신호를 지우지 않고 합친다.
  문구는 상태 어휘만 쓴다. tools/notify_signals.py의 FORBIDDEN을 그대로 쓰고, 상태 구절(STATE_PHRASES)만 지운 뒤 검사한다.

## 매일 가벼운 회차 (--prices-only · 2026-10-10)

  refresh-daily-prices가 성공하면 condition-cards-daily.yml이 이 모드로 돈다. 장기 이력(목요일에만 늚)에 ops/prices/daily_prices.csv의
  더 새로운 봉을 얹어(overlay_daily) 가격 계열(A2 · A3 · B1 · B3)과 날짜 계열
  (C3 · C4 · C5 · C6)만 새로 재고, 재무 계열(FIN_IDS — A1 밸류 백분위 · A4 건전성 · A5 킬 · B2 · C1 · C2)은 직전 카드
  값을 그대로 옮긴다(목요일 파이프라인 값). 직전 카드가 없으면 전체를 잰다.
  신호는 ops/quant/condition_signal_log.csv에도 쌓는다(열쇠 asof · 티커 · 조건ID · 변화로 중복 없이, notify_signals.RETAIN_DAYS만큼).
  today_signals.csv는 다음 회차가 새로 쓰지만, 알림 발송이 실패해 아직 못 보낸 변화도 이 로그에 남아 다음 발송이 다시 고른다.

## 쓰는 법

  python3 tools/condition_cards.py                # 기본 경로로 카드 · 신호를 쓴다
  python3 tools/condition_cards.py --prices-only  # 매일 회차 — 재무 계열은 직전 카드 값
  python3 tools/condition_cards.py --self-test

종료코드: 0 정상 · 1 입력 오류(기본값 파일 없음 등) · 2 금칙어
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import io
import json
import re
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LEDGERS = "ops/ledgers"
CANDIDATES_REL = "ops/quant/candidates.csv"
PRICES_REL = "ops/prices/prices_long_history.csv"
KILL_REL = "ops/quant/kill_status.csv"
KILL_RULES_REL = "ops/ledgers/kill_rules.json"
WATCH_REL = "ops/ledgers/watchlist_priceonly.csv"
DEEP_REL = "ops/ledgers/deep_analysis_index.csv"
RUN_SUMMARY_REL = "ops/quant/run_summary.json"
OVERRIDES_REL = "ops/ledgers/condition_overrides.csv"
DEFAULTS_HUMAN = "condition_defaults.json"
DEFAULTS_PROPOSED_RE = re.compile(r"^condition_defaults\.제안_(\d{8})\.json$")
CARDS_REL = "ops/quant/condition_cards.csv"
SIGNALS_REL = "ops/quant/today_signals.csv"
SIGNAL_LOG_REL = "ops/quant/condition_signal_log.csv"
DAILY_REL = "ops/prices/daily_prices.csv"
KILL_PROPOSALS_GLOB = "kill_rules.*제안*.json"

MET, NOT, UNK, NA = "충족", "미충족", "확인 불가", "해당 없음"
STATUSES = (MET, NOT, UNK, NA)
ENTRY, PROFIT, CHECK = "진입 조건", "이익실현 구간", "논지 점검"
SEC, PRICE_ONLY = "SEC", "가격전용"
SRC_PROPOSED, SRC_HUMAN, SRC_OVERRIDE = "세션 제안", "사람 확정", "사람 덮어쓰기"

CARD_COLS = ["asof", "티커", "종목명", "분류", "묶음", "조건ID", "조건", "상태", "근거값", "기준", "기준출처", "근거asof",
             "next_earnings", "earnings_note"]
# 종목 단위 열(2026-10-13) — 그 종목의 모든 조건 행에 같은 값. 조건 상태 · 신호 계산에는 쓰지 않는다.
#   next_earnings  ops/earnings/calendar.csv(tools/collect_earnings.py — AV EARNINGS_CALENDAR)의 기준일 이후 가장 가까운 발표일
#   earnings_note  ops/analysis/earnings/<티커>_<YYYYQn>.md(earnings-brief 스킬) 최신 분기의 「**결과 한 줄**:」
EARNINGS_COLS = ("next_earnings", "earnings_note")
SIGNAL_COLS = ["asof", "직전asof", "티커", "종목명", "분류", "묶음", "변화", "조건ID", "조건", "직전상태", "상태", "요약", "근거값"]

# 조건ID → (묶음, 이름). 이름은 화면 · 알림에 그대로 나간다(금칙어 검사 대상).
CONDITIONS = {
    "A1": (ENTRY, "밸류(자기 이력) P/E·P/S 백분위"),
    "A2": (ENTRY, "밸류(컨센서스) 현재가 위치"),
    "A3": (ENTRY, "가격 위치 52주 낙폭 · 200일선"),
    "A4": (ENTRY, "건전성 v2 등급"),
    "A5": (ENTRY, "논지 킬 기준 미발동"),
    "B1": (PROFIT, "현재가 ≥ 컨센서스 최고"),
    "B2": (PROFIT, "P/E 백분위 상단"),
    "B3": (PROFIT, "현재가 ≥ 관심종목 대장 target_price"),
    "C1": (CHECK, "킬 기준 발동 · 근접"),
    "C2": (CHECK, "건전성 등급 하락(직전 회차 대비)"),
    "C3": (CHECK, "킬 기준 확인 예정일 임박"),
    "C4": (CHECK, "프리모템 check_by 도래"),
    "C5": (CHECK, "심층분석 경과일"),
    "C6": (CHECK, "정성 킬 기준 확인 예정일"),
}
# 매일 회차(--prices-only)에서 직전 카드 값을 그대로 옮기는 재무 계열 — 목요일 파이프라인만 바꾼다
FIN_IDS = ("A1", "A4", "A5", "B2", "C1", "C2")
GRADE_ORDER = {"A": 0, "B": 1, "C": 2, "D": 3, "E": 4, "F": 5}
# 2026-10-12: 「확인 대기」(confirm_by 전 · 문턱은 넘음)와 「데이터 부족」(방향 조건의 직전 분기 없음)도 미판정이다 —
#   발동으로 세지 않되(A5 충족 아님) 미발동으로도 세지 않는다(C1 미충족 아님) → 둘 다 확인 불가
KILL_UNJUDGED = ("미구조화", "정성", "판정불가", "확인 대기", "데이터 부족")


class InputError(RuntimeError):
    """입력이 모자라 카드를 만들 수 없다."""


def _load_tool(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, mod)
    spec.loader.exec_module(mod)
    return mod


def _load_notify():
    return _load_tool("notify_signals")


_ns = _load_notify()
_ss = _load_tool("street_snapshot")
_ce = _load_tool("collect_earnings")
FORBIDDEN = _ns.FORBIDDEN
STATE_PHRASES = _ns.STATE_PHRASES
ForbiddenWordError = _ns.ForbiddenWordError


def check_forbidden(text: str) -> None:
    _ns.check_forbidden(text, STATE_PHRASES)


# ── 세 값 논리 ────────────────────────────────────────────────────────────────
def k_or(*xs: str) -> str:
    return MET if MET in xs else UNK if UNK in xs else NOT


def k_and(*xs: str) -> str:
    return NOT if NOT in xs else UNK if UNK in xs else MET


def cmp(v: float | None, op: str, thr: float) -> str:
    if v is None:
        return UNK
    return MET if {"<=": v <= thr, ">=": v >= thr}[op] else NOT


# ── 읽기 ──────────────────────────────────────────────────────────────────────
def num(v) -> float | None:
    try:
        s = str(v).strip().replace(",", "")
        return float(s) if s else None
    except (TypeError, ValueError):
        return None


def iso(v) -> date | None:
    m = re.match(r"\s*(\d{4}-\d{2}-\d{2})", str(v or ""))
    try:
        return date.fromisoformat(m.group(1)) if m else None
    except ValueError:
        return None


def read_csv(path: Path) -> list[dict]:
    """UTF-8(BOM 포함)이 아니면 CP949로 읽는다 — 사람 소유 파일(관심종목 대장 · 심층분석 색인)을 한국어 윈도 도구가
    CP949로 저장한 전례가 있다(build_web_dash._read와 같은 규칙). 둘 다 아니면 InputError."""
    if not path.is_file():
        return []
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise InputError(f"{path.name}: UTF-8도 CP949도 아니다")
    # 머리글보다 칸이 많은 행(따옴표 없는 쉼표)의 넘친 칸은 DictReader가 None 열쇠에 목록으로 담는다 — 버린다
    return [{k.strip(): (v or "").strip() for k, v in r.items() if isinstance(k, str) and not isinstance(v, list)}
            for r in csv.DictReader(io.StringIO(text, newline=""))]


def load_prices(path: Path) -> dict[str, list[tuple[str, float | None, float | None]]]:
    """{ticker: [(date, close, adj_close)] 오름차순}."""
    P: dict[str, list] = defaultdict(list)
    for r in read_csv(path):
        c, a = num(r.get("close")), num(r.get("adj_close"))
        if c is None and a is None:
            continue
        P[r["ticker"]].append((r["timestamp"], c, a if a is not None else c))
    for rows in P.values():
        rows.sort()
    return P


def find_defaults(ledgers: Path) -> tuple[Path, str]:
    """사람 확정본(condition_defaults.json)이 있으면 그것, 없으면 가장 최근 세션 제안본."""
    human = ledgers / DEFAULTS_HUMAN
    if human.is_file():
        return human, SRC_HUMAN
    props = sorted(p for p in ledgers.glob("condition_defaults.제안_*.json") if DEFAULTS_PROPOSED_RE.match(p.name))
    if not props:
        raise InputError(f"{ledgers}에 condition_defaults.json도 condition_defaults.제안_<날짜>.json도 없다")
    return props[-1], SRC_PROPOSED


def load_defaults(path: Path) -> dict:
    params = json.loads(path.read_text(encoding="utf-8"))["params"]
    return {k: v["value"] for k, v in params.items()}


def _coerce(raw: str, like):
    """기본값과 같은 모양으로 읽는다 — 목록은 「|」로 나눈다(예: A|B · 0.2|5)."""
    if isinstance(like, list):
        parts = [x.strip() for x in raw.split("|") if x.strip()]
        return [float(x) for x in parts] if like and isinstance(like[0], (int, float)) else parts
    return float(raw)


def load_overrides(path: Path, defaults: dict) -> dict[str, dict]:
    """{ticker: {param: value}} — 모르는 param · 읽을 수 없는 값은 InputError(조용히 무시하지 않는다)."""
    out: dict[str, dict] = defaultdict(dict)
    for i, r in enumerate(read_csv(path), start=2):
        t, p, v = r.get("ticker", ""), r.get("param", ""), r.get("value", "")
        if not (t and p and v):
            continue
        if p not in defaults:
            raise InputError(f"{path.name} {i}행: 모르는 param {p!r} — 쓸 수 있는 것: {', '.join(sorted(defaults))}")
        try:
            out[t][p] = _coerce(v, defaults[p])
        except ValueError:
            raise InputError(f"{path.name} {i}행: {p} 값 {v!r}를 읽지 못했다") from None
    return out


def kill_due_dates(path: Path, proposals: list[Path] | None = None) -> dict[str, dict[str, tuple[date, str]]]:
    """{ticker: {규칙ID: (확인 예정일, 출처)}} — 정본 kill_rules.json의 「확인_예정」 · check_by가 먼저, 없으면 제안본
    (kill_rules.*제안*.json, 이름 순으로 나중 파일이 이긴다)의 「확인_예정」. 출처는 「정본」 · 「제안본」. 날짜가 어디에도
    없으면 그 규칙은 빠진다 — 지어내지 않는다."""
    out: dict[str, dict[str, tuple[date, str]]] = defaultdict(dict)
    for p in sorted(proposals or []):
        for r in json.loads(p.read_text(encoding="utf-8")).get("rules", []):
            d = iso(r.get("확인_예정") or r.get("check_by"))
            if d:
                out[r.get("ticker", "")][r.get("id", "")] = (d, "제안본")
    if path.is_file():
        for r in json.loads(path.read_text(encoding="utf-8")).get("rules", []):
            d = iso(r.get("확인_예정") or r.get("check_by"))
            if d:
                out[r.get("ticker", "")][r.get("id", "")] = (d, "정본")
    return out


def premortem_by_ticker(ledgers: Path) -> dict[str, list[tuple[str, date]]]:
    """프리모템 행 → 같은 열쇠(proposed_on · source · kind · proposal)의 결정함 제안 행에서 티커를 찾는다. 티커가 빈 제안은 건너뛴다."""
    tick: dict[tuple, str] = {}
    for p in sorted(ledgers.glob("decision_inbox_proposed_*.csv")):
        for r in read_csv(p):
            if r.get("ticker"):
                tick[(r.get("proposed_on"), r.get("source"), r.get("kind"), r.get("proposal"))] = r["ticker"]
    out: dict[str, list] = defaultdict(list)
    for p in sorted(ledgers.glob("decision_premortem_*.csv")):
        for r in read_csv(p):
            t = tick.get((r.get("proposed_on"), r.get("source"), r.get("kind"), r.get("proposal")))
            d = iso(r.get("check_by"))
            if t and d:
                out[t].append((r.get("kind", ""), d))
    return out


def load_context(root: Path) -> dict:
    ledgers = root / LEDGERS
    dpath, dsrc = find_defaults(ledgers)
    defaults = load_defaults(dpath)
    kill_rows: dict[str, list[dict]] = defaultdict(list)
    for r in read_csv(root / KILL_REL):
        kill_rows[r["ticker"]].append(r)
    deep: dict[str, date] = {}
    for r in read_csv(root / DEEP_REL):
        d = iso(r.get("analyzed_on"))
        if d and (r["ticker"] not in deep or d > deep[r["ticker"]]):
            deep[r["ticker"]] = d
    run_sum = root / RUN_SUMMARY_REL
    pipe_asof = iso(json.loads(run_sum.read_text(encoding="utf-8")).get("measured_on")) if run_sum.is_file() else None
    return {
        "defaults": defaults, "defaults_src": dsrc, "defaults_path": dpath.relative_to(root).as_posix(),
        "overrides": load_overrides(root / OVERRIDES_REL, defaults),
        "prices": load_prices(root / PRICES_REL),
        "kill": kill_rows, "kill_due": kill_due_dates(root / KILL_RULES_REL, list(ledgers.glob(KILL_PROPOSALS_GLOB))),
        "street": _ss.load_snapshot(root),
        "watch": {r["ticker"]: r for r in read_csv(root / WATCH_REL)},
        "deep": deep, "premortem": premortem_by_ticker(ledgers), "pipe_asof": pipe_asof,
    }


# ── 값 ────────────────────────────────────────────────────────────────────────
def overlay_daily(prices: dict, rows: list[dict], band: tuple[float, float] | None = None,
                  suspect: dict[str, str] | None = None) -> int:
    """매일 회차 — daily_prices.csv(종목당 최신 하루)의 봉이 장기 이력 마지막 날보다 새로우면 끝에 얹는다(리뷰 #133 P1).
    수정주가가 없는 행이라 마지막 이력 봉의 adj/close 비율로 맞춘다. stale=true인 행은 쓰지 않는다. 얹은 수를 돌려준다.
    새 종가 ÷ 마지막 이력 종가가 band(daily_jump_band) 밖이면 분할 · 병합 의심 — 얹지 않고 suspect[티커]에 사유를 적는다
    (그 비율로 맞추면 가짜 급락이 된다 · 리뷰 #134). cards_for가 그 종목의 A3를 확인 불가로 둔다."""
    n = 0
    for r in rows:
        t, d, c = r.get("ticker", ""), r.get("date", ""), num(r.get("close"))
        if not (t and iso(d) and c) or r.get("stale", "").lower() == "true":
            continue
        s = prices.setdefault(t, [])
        if s and d <= s[-1][0]:
            continue
        if band and s and s[-1][1] and not band[0] <= c / s[-1][1] <= band[1]:
            if suspect is not None:
                suspect[t] = f"{s[-1][0]} {f1(s[-1][1])} → {d} {f1(c)}(×{c / s[-1][1]:.2f}) — 분할 · 병합 의심, 목요일 백필 뒤 다시"
            continue
        k = (s[-1][2] / s[-1][1]) if (s and s[-1][1] and s[-1][2]) else 1.0
        s.append((d, c, c * k))
        n += 1
    return n


def price_view(series: list, P: dict, asof: date) -> dict:
    """현재가(close) · 52주 낙폭 · 200일선(adj_close). 봉이 모자라거나 낡으면 None + 사유."""
    if not series:
        return {"last": None, "date": None, "n": 0, "dd52": None, "ma200": None, "why": "가격 이력 없음"}
    d = iso(series[-1][0])
    last = series[-1][1] if series[-1][1] is not None else series[-1][2]
    adj = [x[2] for x in series if x[2] is not None]
    n = len(adj)
    v = {"last": last, "date": d, "n": n, "dd52": None, "ma200": None, "why": ""}
    if d is None or (asof - d).days > P["price_stale_days"]:
        v.update(last=None, why=f"가격 낡음({series[-1][0]} · 기준일 {asof}보다 {(asof - d).days if d else '?'}일 전)")
        return v
    if n >= P["min_bars_52w"]:
        v["dd52"] = (adj[-1] / max(adj[-int(P["min_bars_52w"]):]) - 1) * 100
    if n >= P["min_bars_200"]:
        w = adj[-int(P["min_bars_200"]):]
        v["ma200"] = (adj[-1] / (sum(w) / len(w)) - 1) * 100
    return v


def f1(v: float | None, unit: str = "") -> str:
    return "—" if v is None else f"{v:+.1f}{unit}" if unit == "%" else f"{v:,.2f}".rstrip("0").rstrip(".")


def params_for(ctx: dict, ticker: str) -> tuple[dict, dict]:
    """→ (값, 출처). 종목 덮어쓰기가 기본값을 이긴다."""
    P, src = dict(ctx["defaults"]), {k: ctx["defaults_src"] for k in ctx["defaults"]}
    for k, v in ctx["overrides"].get(ticker, {}).items():
        P[k], src[k] = v, SRC_OVERRIDE
    return P, src


def _src(src: dict, *keys: str) -> str:
    vals = {src[k] for k in keys}
    return SRC_OVERRIDE if SRC_OVERRIDE in vals else next(iter(vals))


# ── 카드 ──────────────────────────────────────────────────────────────────────
def cards_for(c: dict, ctx: dict, asof: date, prev: dict[tuple[str, str], dict]) -> list[dict]:
    """candidates.csv 한 행 → 조건 13행."""
    t = c["티커"]
    kind = SEC if c.get("구분") == "US" else PRICE_ONLY
    P, src = params_for(ctx, t)
    pv = price_view(ctx["prices"].get(t, []), P, asof)
    pct_asof = iso(c.get("가격일"))
    rows: list[dict] = []

    def add(cid, status, evidence, rule, keys, ev_asof):
        rows.append({"asof": asof.isoformat(), "티커": t, "종목명": c.get("종목명", ""), "분류": kind,
                     "묶음": CONDITIONS[cid][0], "조건ID": cid, "조건": CONDITIONS[cid][1], "상태": status,
                     "근거값": evidence, "기준": rule, "기준출처": _src(src, *keys) if keys else "",
                     "근거asof": ev_asof.isoformat() if isinstance(ev_asof, date) else (ev_asof or "")})

    pct_stale = pct_asof is None or (asof - pct_asof).days > P["price_stale_days"]
    pe = None if pct_stale else num(c.get("P/E백분위"))
    ps = None if pct_stale else num(c.get("P/S백분위"))
    stale_note = f" (candidates 가격일 {c.get('가격일') or '없음'} — 낡음)" if pct_stale else ""

    # A1 · B2 — 자기 이력 백분위(SEC만)
    vm = P["val_pct_max"]
    if kind == SEC:
        st = k_or(cmp(pe, "<=", vm), cmp(ps, "<=", vm))
        add("A1", st, f"P/E백분위 {f1(pe)} · P/S백분위 {f1(ps)}{stale_note}", f"P/E 또는 P/S 백분위 ≤ {vm:g}",
            ["val_pct_max"], pct_asof)
    else:
        add("A1", NA, "재무 팩트 없음(가격전용)", f"P/E 또는 P/S 백분위 ≤ {vm:g}", ["val_pct_max"], "")

    # A2 · B1 — 컨센서스. 원천은 분기 스냅샷 하나(2026-10-12 — 세션 웹검색 · 대장 메모를 읽지 않는다). 종목마다 기준일이 가장 새 행.
    #   행이 없으면 해당 없음(컨센서스 원천 없음 — 분모에서 뺀다 · 10-10 기본안). 기준일이 street_stale_days 넘으면 확인 불가(낡음).
    #   통화가 상장 거래 통화와 다르거나 모르면 확인 불가. 최저가 없으면(원천이 평균만 줌) A2는 평균 조건만 · B1은 해당 없음.
    cs = ctx["street"].get(t)
    w = ctx["watch"].get(t) or {}
    lo = hi = mean = None
    cs_why, cs_date, cs_src, no_source, mean_only = "", None, "컨센서스", False, False
    if not cs:
        no_source, cs_why = True, "컨센서스 원천 없음"
    else:
        cs_date = iso(cs.get("asof"))
        lo, mean, hi = num(cs.get("target_low")), num(cs.get("target_mean")), num(cs.get("target_high"))
        mean_only = lo is None
        cs_src = f"스냅샷 {cs.get('_file', '')}".strip()
        need, have = _ss.trade_currency(c.get("구분", ""), w), (cs.get("currency") or "").strip().upper()
        lo_s, hi_s = P["cons_ratio_sanity"]
        if cs_date is None or (asof - cs_date).days > P["street_stale_days"]:
            cs_why = f"컨센서스 낡음(기준일 {cs.get('asof') or '?'} · {P['street_stale_days']:g}일 초과 · {cs_src})"
        elif mean is None:
            cs_why = f"스냅샷에 평균 없음({cs_src})"
        elif not need or have != need:
            cs_why = f"통화 불일치(스냅샷 {have or '?'} · 상장 {need or '?'}) — 단위 · 통화 확인"
        elif pv["last"] is not None and not lo_s <= pv["last"] / mean <= hi_s:
            cs_why = f"현재가÷평균 {pv['last'] / mean:.2f} — 단위 · 통화 의심"
        if cs_why:
            lo = mean = hi = None
    last = pv["last"]
    r = P["cons_mean_ratio"]
    if no_source:
        a2 = NA
    elif last is None or cs_why:
        a2 = UNK
    elif mean_only:          # 원천이 평균만 준다 — 최저 조건은 원천에 없는 것이지 빈칸이 아니다
        a2 = cmp(last, "<=", mean * r)
    else:
        a2 = k_or(cmp(last, "<=", lo) if lo is not None else UNK,
                  cmp(last, "<=", mean * r) if mean is not None else UNK)
    if cs_why:
        ev = f"현재가 {f1(last)} — {cs_why}"
    elif mean_only:
        ev = f"현재가 {f1(last)} · 컨센서스 평균 {f1(mean)}×{r:g}={f1(mean * r)}(최저 없음) · {cs_src}"
    else:
        ev = (f"현재가 {f1(last)} · 컨센서스 최저 {f1(lo)} · 평균 {f1(mean)}×{r:g}={f1(mean * r if mean else None)}"
              f" · {cs_src}")
    if last is None:
        ev += f" — {pv['why'] or '현재가 없음'}"
    add("A2", a2, ev, f"현재가 ≤ 컨센서스 최저 또는 ≤ 평균×{r:g}", ["cons_mean_ratio"], cs_date)

    # A3 — 가격 위치
    dmax, mmin = P["dd52_max"], P["ma200_min"]
    jump = ctx.get("daily_suspect", {}).get(t)
    if jump:
        a3, ev = UNK, jump
    elif pv["why"]:
        a3, ev = UNK, pv["why"]
    else:
        a3 = k_and(cmp(pv["dd52"], "<=", dmax), cmp(pv["ma200"], ">=", mmin))
        short = [] if pv["dd52"] is not None else [f"봉 {pv['n']}개 < {P['min_bars_52w']:g}(52주)"]
        short += [] if pv["ma200"] is not None else [f"봉 {pv['n']}개 < {P['min_bars_200']:g}(200일)"]
        ev = f"52주낙폭 {f1(pv['dd52'], '%')} · 200일선 {f1(pv['ma200'], '%')}" + (f" — {' · '.join(short)}" if short else "")
    add("A3", a3, ev, f"52주낙폭 ≤ {dmax:g}% 이면서 200일선 ≥ {mmin:g}%", ["dd52_max", "ma200_min"], pv["date"])

    # A4 · C2 — 건전성 v2(SEC만)
    grades = P["health_grades"]
    g = (c.get("건전성v2등급") or "").strip().upper()
    if kind == SEC:
        a4 = UNK if g not in GRADE_ORDER else MET if g in grades else NOT
        add("A4", a4, f"v2 등급 {g or '없음'}", "v2 등급 " + "·".join(grades), ["health_grades"], ctx["pipe_asof"])
        pg = (prev.get((t, "A4")) or {}).get("근거값", "").replace("v2 등급 ", "").strip()
        if pg not in GRADE_ORDER or g not in GRADE_ORDER:
            c2, ev = UNK, f"직전 {pg or '기록 없음'} → 지금 {g or '없음'}"
        else:
            c2, ev = (MET if GRADE_ORDER[g] > GRADE_ORDER[pg] else NOT), f"직전 {pg} → 지금 {g}"
        add("C2", c2, ev, "등급이 직전 회차보다 낮아짐", [], ctx["pipe_asof"])
    else:
        add("A4", NA, "재무 팩트 없음(가격전용)", "v2 등급 " + "·".join(grades), ["health_grades"], "")
        add("C2", NA, "재무 팩트 없음(가격전용)", "등급이 직전 회차보다 낮아짐", [], "")

    # A5 · C1 · C3 · C6 — 킬 기준. 진입 조건 · 발동 감시는 정량 규칙만, 정성 · 미구조화는 C6에 확인 예정일과 함께
    ks = ctx["kill"].get(t, [])
    quant = [k for k in ks if k.get("kind") == "quant"]
    other = [k for k in ks if k.get("kind") != "quant"]
    dues = ctx["kill_due"].get(t, {})
    tail = (" · 정성 · 미구조화 " + str(len(other)) + "건은 C6") if other else ""
    if not quant:
        a5 = c1 = NA
        ev = ("킬 기준 없음" if not ks else f"정량 규칙 없음(정성 규칙만 — {' · '.join(k['id'] + ' ' + k['status'] for k in other)})")
    else:
        qs = [k["status"] for k in quant]
        fired, unj = "발동" in qs, any(x in KILL_UNJUDGED for x in qs)
        a5 = NOT if fired else UNK if unj else MET
        c1 = MET if (fired or "근접" in qs) else UNK if unj else NOT
        ev = " · ".join(f"{k['id']} {k['status']}" for k in quant) + tail
    add("A5", a5, ev, "정량 킬 기준 하나도 발동 안 함(정량 규칙 전부 판정됨)", [], ctx["pipe_asof"])
    add("C1", c1, ev, "정량 킬 기준 발동 또는 근접", [], ctx["pipe_asof"])

    days = P["kill_due_days"]

    def due_status(rules: list[dict]) -> tuple[str, str]:
        dated = [(k["id"], *dues[k["id"]]) for k in rules if k["id"] in dues]
        if not dated:
            return UNK, "확인 예정일 없음(정본 · 제안본 모두) — " + " · ".join(k["id"] for k in rules)
        near = [x for x in dated if x[1] <= asof + timedelta(days=days)]
        show = sorted(near or [min(dated, key=lambda x: x[1])], key=lambda x: x[1])
        undated = len(rules) - len(dated)
        return (MET if near else (UNK if undated else NOT),
                " · ".join(f"{i} 확인 예정 {d}({src})" for i, d, src in show) + (f" · 날짜 없음 {undated}건" if undated else ""))

    c3, ev3 = (NA, "정량 규칙 없음") if not quant else due_status(quant)
    add("C3", c3, ev3, f"정량 규칙 확인 예정일까지 {days:g}일 이내(지난 것 포함)", ["kill_due_days"], asof)
    c6, ev6 = (NA, "정성 · 미구조화 규칙 없음") if not other else due_status(other)
    add("C6", c6, ev6, f"정성 규칙 확인 예정일까지 {days:g}일 이내 — 사람이 원문을 본다", ["kill_due_days"], asof)

    # B1 · B2 · B3 — 이익실현 구간
    if no_source:
        b1, ev = NA, cs_why
    elif last is None or cs_why:
        b1, ev = UNK, (cs_why or pv["why"] or "현재가 없음")
    elif hi is None:         # 원천이 최고를 주지 않았다 — 빈칸이 아니라 원천에 없는 조건
        b1, ev = NA, f"컨센서스 최고 없음 — {cs_src}에 평균만"
    else:
        b1, ev = cmp(last, ">=", hi), f"현재가 {f1(last)} = 컨센서스 최고 {f1(hi)}의 {last / hi * 100:.0f}%"
    add("B1", b1, ev, "현재가 ≥ 컨센서스 최고", [], cs_date)
    pmin = P["pe_pct_profit_min"]
    if kind == SEC:
        add("B2", cmp(pe, ">=", pmin), f"P/E백분위 {f1(pe)}{stale_note}", f"P/E 백분위 ≥ {pmin:g}", ["pe_pct_profit_min"], pct_asof)
    else:
        add("B2", NA, "재무 팩트 없음(가격전용)", f"P/E 백분위 ≥ {pmin:g}", ["pe_pct_profit_min"], "")
    w = ctx["watch"].get(t) or {}
    tp, tpd = num(w.get("target_price")), iso(w.get("target_price_date"))
    if tp is None:
        add("B3", NA, "target_price 없음", "현재가 ≥ target_price", [], "")
    elif tpd is None or (asof - tpd).days > P["consensus_stale_days"]:
        add("B3", UNK, f"target_price {f1(tp)} 낡음(기록일 {w.get('target_price_date') or '?'})", "현재가 ≥ target_price",
            ["consensus_stale_days"], tpd)
    elif last is None:
        add("B3", UNK, pv["why"] or "현재가 없음", "현재가 ≥ target_price", [], tpd)
    else:
        add("B3", cmp(last, ">=", tp), f"현재가 {f1(last)} = target_price {f1(tp)}의 {last / tp * 100:.0f}%",
            "현재가 ≥ target_price", [], tpd)

    # C4 — 프리모템
    pms = ctx["premortem"].get(t, [])
    if not pms:
        add("C4", NA, "이 종목 프리모템 없음", "check_by ≤ 기준일", [], "")
    else:
        due = [d for _, d in pms if d <= asof]
        add("C4", MET if due else NOT, " · ".join(f"{k} check_by {d}" for k, d in pms), "check_by ≤ 기준일", [], asof)

    # C5 — 심층분석
    dd = ctx["deep"].get(t)
    sd = P["deep_stale_days"]
    if dd is None:
        add("C5", NA, "심층분석 기록 없음", f"마지막 분석 후 {sd:g}일 경과", ["deep_stale_days"], "")
    else:
        add("C5", MET if (asof - dd).days > sd else NOT, f"마지막 분석 {dd} · {(asof - dd).days}일 전",
            f"마지막 분석 후 {sd:g}일 경과", ["deep_stale_days"], dd)

    order = list(CONDITIONS)
    rows.sort(key=lambda x: order.index(x["조건ID"]))
    return rows


def run_asof(prices: dict) -> date:
    days = [iso(s[-1][0]) for s in prices.values() if s]
    days = [d for d in days if d]
    if not days:
        raise InputError("가격 이력이 비었다 — 기준일을 정할 수 없다")
    return max(days)


def build_cards(candidates: list[dict], ctx: dict, asof: date, prev_rows: list[dict]) -> list[dict]:
    prev = {(r["티커"], r["조건ID"]): r for r in prev_rows}
    out: list[dict] = []
    for c in candidates:
        if c.get("티커"):
            out += cards_for(c, ctx, asof, prev)
    for r in out:
        check_forbidden(" ".join(str(r[k]) for k in ("종목명", "조건", "근거값", "기준")))
    return out


# ── 요약 · 변화 ───────────────────────────────────────────────────────────────
def summarize(cards: list[dict]) -> dict[str, dict]:
    """{ticker: {met, m, unk, zone, profit_hits, checks, kind, name}} — 화면 · 알림 · 신호가 같이 쓴다."""
    S: dict[str, dict] = {}
    for r in cards:
        s = S.setdefault(r["티커"], {"met": 0, "m": 0, "unk": 0, "zone": False, "profit_hits": [], "checks": [],
                                    "kind": r["분류"], "name": r["종목명"]})
        if r["묶음"] == ENTRY and r["상태"] != NA:
            s["m"] += 1
            s["met"] += r["상태"] == MET
            s["unk"] += r["상태"] == UNK
        elif r["묶음"] == PROFIT and r["상태"] == MET:
            s["zone"] = True
            s["profit_hits"].append(r["조건ID"])
        elif r["묶음"] == CHECK and r["상태"] == MET:
            s["checks"].append(r["조건ID"])
    return S


def entry_text(s: dict) -> str:
    return f"진입 조건 충족 {s['met']}/{s['m']}" + (f" · 확인 불가 {s['unk']}" if s["unk"] else "")


def diff_signals(prev_rows: list[dict], cards: list[dict], asof: date) -> list[dict]:
    """직전 카드 대비 바뀐 것. 직전에 없던 종목(새 관심종목)은 직전 상태를 빈칸으로 보고 지금 충족된 것만 적는다."""
    prev = {(r["티커"], r["조건ID"]): r for r in prev_rows}
    prev_asof = prev_rows[0]["asof"] if prev_rows else ""
    Snow, Sprev = summarize(cards), summarize(prev_rows)
    out: list[dict] = []

    def sig(r, change, pst, evidence=None):
        out.append({"asof": asof.isoformat(), "직전asof": prev_asof, "티커": r["티커"], "종목명": r["종목명"], "분류": r["분류"],
                    "묶음": r["묶음"], "변화": change, "조건ID": r["조건ID"], "조건": r["조건"], "직전상태": pst,
                    "상태": r["상태"], "요약": entry_text(Snow[r["티커"]]), "근거값": evidence or r["근거값"]})

    for r in cards:
        p = prev.get((r["티커"], r["조건ID"]))
        pst = p["상태"] if p else ""
        if r["묶음"] == ENTRY and r["상태"] == MET and pst != MET:
            sig(r, "새로 충족", pst)
        elif r["묶음"] == ENTRY and pst == MET and r["상태"] != MET:
            sig(r, "해제", pst)
        elif r["묶음"] == CHECK and r["상태"] == MET and pst != MET:
            sig(r, "점검 사유 발생", pst)
    seen: set[str] = set()
    for r in cards:
        t = r["티커"]
        if r["묶음"] != PROFIT or t in seen:
            continue
        seen.add(t)
        now, before = Snow[t]["zone"], (Sprev.get(t) or {}).get("zone", False)
        if now == before:
            continue
        hits = [x for x in cards if x["티커"] == t and x["묶음"] == PROFIT and x["상태"] == MET]
        lost = [x for x in prev_rows if x["티커"] == t and x["묶음"] == PROFIT and x["상태"] == MET]
        base = (hits or lost)[0]
        row = dict(base, 조건ID="·".join(x["조건ID"] for x in (hits or lost)), 조건="이익실현 구간")
        sig(row, "이익실현 구간 도달" if now else "이익실현 구간 이탈", "구간 밖" if now else "구간 안",
            " · ".join(x["근거값"] for x in (hits or [x for x in cards if x["티커"] == t and x["묶음"] == PROFIT])))
        out[-1]["상태"] = "구간 안" if now else "구간 밖"
    for s in out:
        check_forbidden(" ".join(str(s[k]) for k in ("변화", "조건", "요약", "근거값")))
    return out


def merge_same_asof(old: list[dict], new: list[dict], asof: date) -> list[dict]:
    """같은 asof 재실행이면 이미 적힌 신호를 지우지 않는다(같은 티커 · 조건 · 변화는 새 것으로)."""
    keep = [r for r in old if r.get("asof") == asof.isoformat()]
    def key(r: dict) -> tuple:
        return (r["티커"], r["조건ID"], r["변화"])
    have = {key(r) for r in new}
    return [r for r in keep if key(r) not in have] + new


def write_csv(path: Path, cols: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def carry_fin(cards: list[dict], prev_rows: list[dict], asof: date) -> list[dict]:
    """매일 회차 — 재무 계열(FIN_IDS) 행을 직전 카드 값으로 바꾼다(asof만 오늘 회차로). 직전에 없던 종목 · 조건은 새로 잰 값."""
    prev = {(r["티커"], r["조건ID"]): r for r in prev_rows}
    out = []
    for r in cards:
        p = prev.get((r["티커"], r["조건ID"]))
        out.append(dict(p, asof=asof.isoformat()) if (r["조건ID"] in FIN_IDS and p) else r)
    return out


def add_earnings(cards: list[dict], root: Path, asof: date) -> list[dict]:
    """종목 단위 실적 열을 채운다(매 회차 새로 — 직전 카드 값을 옮기지 않는다). 메모는 금칙어 검사를 거친다."""
    nxt = _ce.next_earnings(root, asof)
    notes = _ce.earnings_notes(root)
    for n in notes.values():
        check_forbidden(n)
    return [dict(r, next_earnings=nxt.get(r["티커"], ""), earnings_note=notes.get(r["티커"], "")) for r in cards]


def append_log(path: Path, signals: list[dict], asof: date) -> list[dict]:
    """신호 로그 — 열쇠(asof · 티커 · 조건ID · 변화)로 중복 없이 덧붙이고 RETAIN_DAYS보다 오래된 행은 버린다."""
    cutoff = (asof - timedelta(days=_ns.RETAIN_DAYS)).isoformat()
    rows = [r for r in read_csv(path) if r.get("asof", "") >= cutoff]
    have = {(r["asof"], r["티커"], r["조건ID"], r["변화"]) for r in rows}
    rows += [s for s in signals if (s["asof"], s["티커"], s["조건ID"], s["변화"]) not in have]
    write_csv(path, SIGNAL_COLS, rows)
    return rows


def run(root: Path, prices_only: bool = False) -> dict:
    """한 회차: 카드를 만들고 직전 카드 대비 신호를 쓴다. → 집계 dict. prices_only면 재무 계열은 직전 카드 값."""
    candidates = read_csv(root / CANDIDATES_REL)
    if not candidates:
        raise InputError(f"{CANDIDATES_REL}가 없거나 비었다")
    ctx = load_context(root)
    if prices_only:          # 매일 회차는 장기 이력(목요일에만 늚)에 그날 시세를 얹어 잰다
        ctx["daily_suspect"] = {}
        ctx["daily_overlaid"] = overlay_daily(ctx["prices"], read_csv(root / DAILY_REL),
                                              tuple(ctx["defaults"]["daily_jump_band"]), ctx["daily_suspect"])
    asof = run_asof(ctx["prices"])
    prev_rows = read_csv(root / CARDS_REL)
    cards = build_cards(candidates, ctx, asof, prev_rows)
    if prices_only and prev_rows:
        cards = carry_fin(cards, prev_rows, asof)
    cards = add_earnings(cards, root, asof)
    baseline = not prev_rows
    signals = [] if baseline else diff_signals(prev_rows, cards, asof)
    if prev_rows and prev_rows[0]["asof"] == asof.isoformat():
        signals = merge_same_asof(read_csv(root / SIGNALS_REL), signals, asof)
    write_csv(root / CARDS_REL, CARD_COLS, cards)
    write_csv(root / SIGNALS_REL, SIGNAL_COLS, signals)
    append_log(root / SIGNAL_LOG_REL, signals, asof)
    return {"asof": asof, "cards": cards, "signals": signals, "baseline": baseline, "ctx": ctx, "prices_only": prices_only}


def report(res: dict) -> str:
    S = summarize(res["cards"])
    lines = [f"■ 조건 카드 — 기준일 {res['asof']} · 종목 {len(S)} · 조건 {len(res['cards'])}행 · 기준 {res['ctx']['defaults_src']}"
             f"({res['ctx']['defaults_path']})" + (" · 덮어쓰기 " + str(sum(len(v) for v in res["ctx"]["overrides"].values())) + "건"
                                                   if res["ctx"]["overrides"] else "")]
    for kind in (SEC, PRICE_ONLY):
        ss = [s for s in S.values() if s["kind"] == kind]
        dist = defaultdict(int)
        for s in ss:
            dist[f"{s['met']}/{s['m']}"] += 1
        lines.append(f"   {kind} {len(ss)}: 진입 조건 충족 분포 " + " · ".join(f"{k} {v}" for k, v in sorted(dist.items()))
                     + f" · 확인 불가가 있는 종목 {sum(1 for s in ss if s['unk'])}"
                     + f" · 이익실현 구간 {sum(1 for s in ss if s['zone'])} · 논지 점검 {sum(1 for s in ss if s['checks'])}")
    lines.append(f"   신호 {len(res['signals'])}행" + (" (기준선 회차 — 직전 카드 없음)" if res["baseline"] else ""))
    return "\n".join(lines)


# ── 자체검사 ──────────────────────────────────────────────────────────────────
def self_test() -> int:
    """손계산 한 벌(tests/test_condition_cards.py가 더 넓게 본다)."""
    ok = ng = 0

    def chk(name, a, b):
        nonlocal ok, ng
        good = a == b
        print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
        ok += good
        ng += not good

    print("■ 자체검사")
    chk("OR: 충족∨확인불가=충족 · 미충족∨확인불가=확인불가", (k_or(MET, UNK), k_or(NOT, UNK), k_or(NOT, NOT)), (MET, UNK, NOT))
    chk("AND: 미충족∧확인불가=미충족 · 충족∧확인불가=확인불가", (k_and(NOT, UNK), k_and(MET, UNK), k_and(MET, MET)), (NOT, UNK, MET))
    P = {"price_stale_days": 7, "min_bars_52w": 252, "min_bars_200": 200}
    d0 = date(2026, 1, 1)
    ser = [((d0 + timedelta(days=i)).isoformat(), 100.0, 100.0) for i in range(52)] + \
          [((d0 + timedelta(days=52 + i)).isoformat(), 70.0, 70.0) for i in range(200)]
    v = price_view(ser, P, d0 + timedelta(days=251))
    chk("52주 낙폭 = 70/100−1 = −30% · 200일선 = 0%", (round(v["dd52"], 6), round(v["ma200"], 6)), (-30.0, 0.0))
    v = price_view(ser[-30:], P, d0 + timedelta(days=251))
    chk("봉 30개면 52주 · 200일 값 없음(있는 만큼으로 대신하지 않음)", (v["dd52"], v["ma200"], v["n"]), (None, None, 30))
    v = price_view(ser, P, d0 + timedelta(days=270))
    chk("마지막 시세가 기준일보다 7일 넘게 늦으면 현재가 없음(낡음)", (v["last"], v["why"].startswith("가격 낡음")), (None, True))
    try:
        check_forbidden("진입 조건 충족 2/4 · 이익실현 구간 도달")
        chk("상태 구절은 금칙어로 걸리지 않음", True, True)
    except ForbiddenWordError:
        chk("상태 구절은 금칙어로 걸리지 않음", False, True)
    try:
        check_forbidden("지금 진입하세요")
        chk("구절 밖 「진입」은 걸림", False, True)
    except ForbiddenWordError:
        chk("구절 밖 「진입」은 걸림", True, True)
    print(f"  OK {ok} · NG {ng}")
    return 0 if ng == 0 else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--root", type=Path, default=REPO)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--prices-only", action="store_true", help="매일 회차 — 재무 계열(FIN_IDS)은 직전 카드 값을 옮긴다")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    try:
        res = run(a.root.resolve(), a.prices_only)
    except InputError as e:
        print(f"::error::{e}", file=sys.stderr)
        return 1
    except ForbiddenWordError as e:
        print(f"::error::{e}", file=sys.stderr)
        return 2
    print(report(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
