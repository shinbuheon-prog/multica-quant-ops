#!/usr/bin/env python3
"""웹 대시보드 렌더러 — 레포 산출물(Actions가 커밋한 CSV·JSON)을 정적 HTML 5탭(오늘 · 개요 · 큐 · 종목 표 · 운영)으로 굽는다.

## 왜 필요한가 (2026-09-30, W1-1)

대시보드 정본은 기기 HTML이었고 조립 층 7개가 유실돼 레포로 다시 만들 수 없었다. 게시본은 세션
컨테이너의 옛 CSV를 입력으로 써서 레포보다 5일 낡았고, 종목 수 assert(69/16/85)가 유니버스와 어긋났다.
이 렌더러는 **레포 산출물만** 읽고, 낡거나 빈 입력이면 조용히 옛 값을 보이지 않고 **실패**한다.
설계: `docs/AI투자시스템_3층구조_설계도_20260929.md` §2-1(입력 계약) · §2-3(검사) · §3-2(구성) · §17 ⑨(캐시·빌드 표시).

## 검사 (§2-3)

| 무엇 | 결과 |
|---|---|
| 입력 파일 없음 · 0바이트 · 데이터 행 없음 | 실패 |
| 필수 열(`INPUTS[..]["cols"]`)이 하나라도 없음 | 실패 |
| 계약에 없는 **새 열** | 경고 — `build.json`의 `warnings`와 개요 신선도 띠에 남긴다 |
| 기준일을 못 읽음 | 실패 |
| 기준일이 오늘보다 `STALE_DAYS`일 이상 오래됨 | 「낡음」 배지 · 빌드는 성공 |
| 종목 표의 고유 티커 집합 ≠ 유니버스의 고유 티커 집합 | 실패 (종목 수는 **고유 티커**로 센다 — 하드코딩 없음) |
| 보조 입력(건전성)에 빠진 유니버스 티커 | 경고 — 화면에 티커를 적는다 |
| 산출물에 포지션 열 · 이메일 · 토큰 모양 문자열 | 실패 (§5 결정 ② · §3-3) |

신선도는 **계산일**로 잰다. 계산일이 없는 입력(`kill_status.csv` — 날짜 열 없음)과 가진 날짜가 계산일이
아닌 입력(`health_generated.csv` — `asof`는 재무 기준일)은 같은 워크플로(run-pipeline)의 `run_summary.json`
`measured_on`을 빌리고 화면에 「(run_summary 기준 · 돌았는지의 날짜이며 기준선 통과 아님)」으로 밝히며,
원래 날짜는 옆에 병기한다(설계 §2-3 일반 규칙).

## 사람 값과 계산 값

`COLUMN_KIND`가 화면에 나가는 모든 열을 식별 · 사람 · 계산 · 수집 중 하나로 **근거와 함께** 적는다.
사람 값이 보이는 표(종목 표 · 우선순위 큐)에는 채점일을 「n일 전 · 사람」으로 붙인다 — 큐는 candidates에
채점일이 없어 종목 표에서 티커로 붙인다.
표에 없는 열은 「미분류」로 보인다 — 조용히 계산으로 치지 않는다. 시험이 실제 입력의 모든 열이
분류돼 있는지 센다(`tests/test_build_web_dash.py`).

## 산출물 (`web/dist/`, 커밋하지 않음)

    index.html        5탭(오늘 · 개요 · 우선순위 큐 · 종목 표 · 운영 캘린더 — 「오늘」은 2026-10-10 조건 카드 · 그 맨 위 「홈」은 2026-10-16 시장 카드·차트·실적 일정·코어 종목(직전 수집 종가, 실시간 아님) · 개요의 「집중도」는 2026-10-13 concentration.csv 그대로). 표는 여기서 미리 그린다 —
                      JS는 탭 전환 · 정렬 · 필터만 하고 외부 CDN이 없어 파일로 열어도 보인다
    data/*.json       탭별 입력 스냅샷(키 정렬)
    build.json        input_sha(입력 **내용만**으로 계산 — 같은 입력이면 같은 값) · 입력별 sha256 ·
                      기준일 · 행 수 · 경고 · 종목 수, 그리고 **따로** built_at · git_sha
    _headers          Cloudflare Pages 헤더 — 페이지 · data/* · build.json을 no-cache로 재검증(§17 ⑨)

## 쓰는 법

    python3 tools/build_web_dash.py --check          # 입력 검사만(쓰지 않음). 실패면 종료코드 1
    python3 tools/build_web_dash.py                  # web/dist/ 에 굽는다
    python3 tools/build_web_dash.py --self-test      # 합성 입력으로 규칙 자체검사
    python3 tools/build_web_dash.py --today 2026-10-20   # 낡음 판정의 「오늘」을 바꿔 본다(시험용)

표준 라이브러리만 쓴다(pandas 없음). 이 도구는 레포에 아무것도 쓰지 않는다 — `--out` 밖을 건드리지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TEMPLATES = REPO / "web" / "templates"
STALE_DAYS = 10
# 「오늘」(2026-10-10 사용자 지시) — 첫 탭. 조건 카드 상태만 보인다(로드맵 「탭 추가 금지」의 예외는 사람이 정했다)
TABS = [("today", "오늘"), ("overview", "개요"), ("queue", "우선순위 큐"), ("stocks", "종목 표"), ("ops", "운영 캘린더")]

KILL_DATE_NOTE = "(run_summary 기준 · 돌았는지의 날짜이며 기준선 통과 아님)"

# ── 입력 계약 (§2-1) ────────────────────────────────────────────────────────
# cols = 렌더러가 실제로 쓰는 **필수 열** — 하나라도 없으면 실패.
# known = 쓰지는 않지만 계약 시점(2026-09-30 실제 헤더)에 있던 열. cols ∪ known 밖의 열이 「새 열」 경고다.
# date = 기준일을 읽는 방법: ("col_max", 열) · ("key", 키) · ("borrow", 다른 입력 키)
INPUTS: dict[str, dict] = {
    "universe": {
        "path": "ops/quant/universe_generated.csv", "kind": "csv", "label": "유니버스",
        "cols": ["ticker", "name", "sector", "status", "px_last"],
        "known": ["cik", "fye_month", "watch_added", "list_date", "exit_date", "fin_first", "fin_last", "fin_quarters", "px_first", "px_obs", "px_source", "periodic_filer", "note"],
        "date": ("col_max", "px_last"), "date_label": "px_last 최대",
    },
    "sheet_export": {
        "path": "ops/quant/sheet_export_generated.csv", "kind": "csv", "label": "종목 지표",
        "cols": ["티커", "종목명", "섹터", "바구니", "가격일", "기준종가", "50일선괴리", "현재가여력",
                 "판정", "투자점수", "매력도", "건전성v2", "건전성v2등급", "핵심배수", "채점일",
                 "목표주가", "투자기간", "킬상태", "코어상태", "관심신호"],
        "known": ["구글심볼", "공시신호", "건전성공란사유", "밸류신선도", "최근공시일", "재무경과일", "거래비용bp", "감시시작", "50일선", "수정주가", "가격관측치", "신뢰도", "매매기간성향", "주간관측", "최근변화", "예측정확도", "재빌드대기", "코어게이트", "기준가괴리", "컨센서스괴리", "건전성등급", "건전성점수", "건전성v2근거", "논지", "킬기준", "스킬점수", "심층분석", "최근의견", "ARK편입수", "ESG관찰",
                  # R-1 리스크 열(2026-10-09) — tools/risk_metrics.py가 맨 뒤에 붙인다. 없는 회차도 있어 필수가 아니다
                  "변동성60%", "변동성120%", "베타", "52주낙폭%", "최대낙폭%", "리스크기준일", "리스크메모"],
        "date": ("col_max", "가격일"), "date_label": "가격일 최대",
    },
    "candidates": {
        "path": "ops/quant/candidates.csv", "kind": "csv", "label": "투자대기",
        "cols": ["구분", "티커", "종목명", "투자점수", "매력도", "건전성v2등급", "판정", "관심신호",
                 "킬상태", "52주낙폭%", "50일선%", "200일선%", "P/S백분위", "P/E백분위",
                 "컨센서스목표주가", "기준종가", "가격일", "태그"],
        "known": ["건전성등급", "사업질", "내재가치여력%", "목표주가(보수)", "P/S", "P/E", "이력메모", "코어게이트", "코어상태", "구글심볼", "기준종가일", "컨센서스최저", "컨센서스최고", "컨센서스n", "컨센서스수집일",
                  # N10(2026-10-19) — tools/candidates.py TOOL_COLS가 가격전용 행에 붙이는 레포 일별 시세. 그 전 회차 파일에는 없어 필수가 아니다
                  "최근종가", "최근종가일"],
        "date": ("col_max", "가격일"), "date_label": "가격일 최대",
    },
    "kill_status": {
        "path": "ops/quant/kill_status.csv", "kind": "csv", "label": "킬 기준",
        "cols": ["ticker", "id", "kind", "status"],
        "known": ["metric", "detail", "source_text"],
        "date": ("borrow", "run_summary"), "date_label": "run_summary.measured_on " + KILL_DATE_NOTE,
    },
    "health": {
        "path": "ops/quant/health_generated.csv", "kind": "csv", "label": "건전성 v2",
        "cols": ["ticker", "asof", "health_v2", "grade_v2"],
        "known": ["n_items", "basis", "note", "v1", "diff"],
        # asof는 계산한 날이 아니라 **재무제표 기준일**(분기말)이라 신선도로 쓰면 늘 낡음이 뜬다.
        # 같은 워크플로(run-pipeline)가 만드므로 kill_status처럼 run_summary 날짜를 빌리고, 재무 기준일은 따로 보인다.
        "date": ("borrow", "run_summary"), "date_label": "run_summary.measured_on " + KILL_DATE_NOTE,
        "extra_date": ("asof", "재무 기준일 최대"),
    },
    "changes": {
        "path": "ops/signals/local_change_events.csv", "kind": "csv", "label": "최근 변화",
        "cols": ["run_date", "ticker", "event"],
        "known": [],
        "date": ("col_max", "run_date"), "date_label": "run_date 최대",
    },
    "run_summary": {
        "path": "ops/quant/run_summary.json", "kind": "json", "label": "파이프라인 요약",
        "cols": ["measured_on", "ok", "ng", "died", "ran", "skipped", "steps"],
        "date": ("key", "measured_on"), "date_label": "measured_on",
    },
    "loop_health": {
        "path": "ops/ledgers/loop_health.json", "kind": "json", "label": "루틴 상태",
        "cols": ["checked_on", "루틴"],
        "date": ("key", "checked_on"), "date_label": "checked_on",
    },
}
# ── 선택 입력 (W1-4 퍼널 띠) ───────────────────────────────────────────────
# 사람 소유 파일의 **레포 사본**이다. 기기 원본과 다르거나 없을 수 있으므로 필수가 아니다:
# 없음 · 빈 파일 · 필수 열 부족이면 그 단계를 「—」로 보이고 경고에 남긴다(빌드는 성공).
# cols = 퍼널이 쓰는 필수 열(부분집합 규칙은 INPUTS와 같다) · known = 계약 시점의 나머지 열.
# stale_badge = 낡음 배지를 다는가 — core_watch의 since는 편입일이라 오래됐다고 낡은 것이 아니다.
OPTIONAL_INPUTS: dict[str, dict] = {
    "core_watch": {
        "path": "ops/ledgers/core_watch.csv", "kind": "csv", "label": "코어 명단",
        "cols": ["ticker", "status", "since"], "known": ["memo"], "legacy_encoding": True,
        "date": ("col_max", "since"), "date_label": "마지막 편입일", "stale_badge": False,
    },
    "priceonly": {
        "path": "ops/ledgers/watchlist_priceonly.csv", "kind": "csv", "label": "가격전용 명단",
        "cols": ["ticker", "name", "ref_price_date"],
        "known": ["name_ko", "exchange", "gf_symbol", "currency", "basket", "basket_name", "ref_price",
                  "ref_price_note", "target_price", "target_price_date", "target_price_note", "note",
                  "skill_score", "deep_analysis", "nbim_flag"],
        "date": ("col_max", "ref_price_date"), "date_label": "가격일", "stale_badge": True,
        "legacy_encoding": True,
    },
    "deep_index": {
        "path": "ops/ledgers/deep_analysis_index.csv", "kind": "csv", "label": "심층분석 승인(누적)",
        "cols": ["ticker", "analyzed_on"], "known": ["skill_score", "skill_verdict", "file", "note"],
        "date": ("col_max", "analyzed_on"), "date_label": "마지막 분석일", "stale_badge": True,
        "legacy_encoding": True,
    },
}
COPY_NOTE = "레포 사본 기준"

# ── 시세 입력 (W2-4 첫 조각 · 2026-10-08) ─────────────────────────────────────
# 종목 탭의 「가격전용 관심종목」 표가 쓴다. Actions가 매일 커밋하는 기계 산출물이라 사람 사본 표시는 없다.
# 선택 입력이다 — 없음 · 빈 파일 · 열 부족이면 그 칸을 「—」로 보이고 경고만 남긴다(빌드는 성공).
PRICE_INPUTS: dict[str, dict] = {
    "daily_prices": {
        "path": "ops/prices/daily_prices.csv", "kind": "csv", "label": "매일 시세",
        "cols": ["ticker", "date", "close", "stale", "currency"],
        "known": ["open", "high", "low", "volume", "updated_at", "source"],
        "date": ("col_max", "date"), "date_label": "date 최대",
    },
    "long_history": {
        "path": "ops/prices/prices_long_history.csv", "kind": "csv", "label": "시세 이력",
        "cols": ["ticker", "timestamp", "close"], "known": ["open", "high", "low", "adj_close", "volume"],
        "date": ("col_max", "timestamp"), "date_label": "timestamp 최대",
    },
}
# 대장의 exchange 값 → 화면 이름. 표에 없는 값은 그대로 보인다(지어내지 않는다).
MARKET_NAMES = {"TYO": "일본·도쿄", "HKG": "홍콩", "SHA": "중국·상해", "KRX": "한국·코스피",
                "KOSDAQ": "한국·코스닥", "NASDAQ": "미국·나스닥", "NYSE": "미국·뉴욕"}
PO_COLS = ["티커", "종목명", "시장", "통화", "종가", "가격일", "50일선%", "200일선%", "52주낙폭%", "바구니", "심층분석일"]
PO_CORE = set(PO_COLS)
MA_SHORT, MA_LONG, DRAWDOWN_DAYS, DRAWDOWN_MIN_OBS = 50, 200, 365, 120

# ── 종목 상세 (W2-1 · 2026-10-08) ─────────────────────────────────────────────
# 종목 탭의 티커를 누르면 열리는 상세 — 새 탭이 아니라 대화상자다(로드맵 §7 「탭 추가 금지」).
# 이미 레포에 있는 근거만 모은다: 킬 기준 · 건전성 v2 · 사업질 · 심층분석 · 월가 대조 · 공시 원문.
# 상세 입력은 전부 선택이다 — 없거나 못 읽으면 그 절이 「없음」이고 빌드는 성공한다.
DETAIL_FILES = {
    "ir": "ops/ir/ir_index.csv",
    "quality_approved": "ops/ledgers/quality_approved.csv",
    "quality_dir": "ops/analysis/quality",
    "street_dir": "ops/analysis/street",
    "deep_dir": "ops/analysis/deep",
}

# 관문 도구(roadmap_gate)가 읽는 파일 — 없으면 그 관문이 「미측정」이 된다. input_sha에도 들어간다.
GATE_FILES = ["ops/ledgers/loop_health.json", "ops/ledgers/routines.json",
              "ops/ledgers/assets.jsonl", "ops/ledgers/manual_time_log.csv",
              "ops/ledgers/decision_inbox.csv"]

# ── 열 분류 — 사람 · 계산 · 수집 · 식별 (근거 필수) ────────────────────────────
# 원천: fundamentals_pipeline/s9_sheet_export.py COLS와 각 열을 채우는 코드, tools/candidates.py.
# 그 파일의 「3단: 사람 손」에는 계산값(건전성v2 · 매력도)이 섞여 있어 그대로 쓰지 않는다.
HUMAN, CALC, COLLECT, IDENT, UNCLASSIFIED = "사람", "계산", "수집", "식별", "미분류"
COLUMN_KIND: dict[str, tuple[str, str]] = {
    # 식별
    "티커": (IDENT, "종목 키"), "종목명": (IDENT, "유니버스 이름"), "섹터": (IDENT, "유니버스 섹터"),
    "구글심볼": (IDENT, "시트 GOOGLEFINANCE 심볼"), "구분": (IDENT, "시장 구분(US · TYO · KRX …)"),
    # 사람 — 사람이 매기거나 고른 값(사람 소유 파일에서 온다)
    "바구니": (HUMAN, "바구니 분류 — F2 분류는 사람(바구니 씨앗)"),
    "감시시작": (HUMAN, "사람이 관심종목에 넣은 날(add_ticker)"),
    "판정": (HUMAN, "judgment_scores.csv verdict"),
    "투자점수": (HUMAN, "judgment_scores.csv judgment_score"),
    "건전성등급": (HUMAN, "judgment_scores.csv health_grade(v1, 사람 채점)"),
    "건전성점수": (HUMAN, "judgment_scores.csv health_points(v1)"),
    "핵심배수": (HUMAN, "judgment_scores.csv key_multiple — 채점 때 사람이 적은 문장"),
    "채점일": (HUMAN, "judgment_scores.csv scored_on"),
    "목표주가": (HUMAN, "밸류에이션 목표주가 — 사람 채점"),
    "목표주가(보수)": (HUMAN, "밸류에이션 보수 목표가 — 사람 채점"),
    "투자기간": (HUMAN, "밸류에이션 투자기간 — 사람 채점"),
    "논지": (HUMAN, "밸류에이션 논지 — 사람 문장"),
    "킬기준": (HUMAN, "밸류에이션 킬 기준 원문 — 사람 문장"),
    "코어상태": (HUMAN, "core_watch.csv status(사람 소유)"),
    "스킬점수": (HUMAN, "deep_analysis_index.csv skill_score(사람 승인 뒤 append)"),
    "심층분석": (HUMAN, "deep_analysis_index.csv 파일(사람 승인)"),
    "최근의견": (HUMAN, "feedback_log.csv(사람 소유)"),
    "사업질": (HUMAN, "quality_approved.csv — 사람이 승인한 사업질 판정"),
    # 계산 — 파이프라인·도구가 만든 값(사람 값을 규칙으로 조합한 파생 포함)
    "공시신호": (CALC, "s9 공시 감지"), "건전성공란사유": (CALC, "s9 건전성 공란 사유"),
    "밸류신선도": (CALC, "s9 밸류에이션 경과"), "최근공시일": (CALC, "SEC 공시 수집 → 최신 공시일"),
    "재무경과일": (CALC, "재무 기준일 경과"), "거래비용bp": (CALC, "s5 거래비용"),
    "기준종가": (CALC, "최근 종가(시세 수집)"), "가격일": (CALC, "최근 종가 날짜"),
    "기준종가일": (CALC, "최근 종가 날짜"),
    # N10(2026-10-19) — 가격전용 행: ops/prices/daily_prices.csv(평일 수집, stale 제외) 최신 close · 날짜. 기준종가(사람 손값 ref_price)와 별개
    "최근종가": (CALC, "tools/candidates.py — daily_prices.csv 최신 close(가격전용 행)"), "최근종가일": (CALC, "tools/candidates.py — daily_prices.csv 최신 close 날짜(없으면 「시세 없음」)"),
    "50일선": (CALC, "시세에서 계산"), "50일선괴리": (CALC, "시세에서 계산"),
    "50일선%": (CALC, "시세에서 계산"), "200일선%": (CALC, "시세에서 계산"),
    "52주낙폭%": (CALC, "시세에서 계산"),
    # R-1 리스크 열 — tools/risk_metrics.py(prices_long_history adj_close). 보유·비중은 쓰지 않는다
    "변동성60%": (CALC, "tools/risk_metrics.py — 60일 수익률 표준편차 연환산(√252)"),
    "변동성120%": (CALC, "tools/risk_metrics.py — 120일 수익률 표준편차 연환산(√252)"),
    "베타": (CALC, "tools/risk_metrics.py — 벤치마크(SPY · 1306 · 069500) 대비 252일 베타, 이력 없으면 빈칸"),
    "최대낙폭%": (CALC, "tools/risk_metrics.py — 전체 이력 최대낙폭"),
    "리스크기준일": (CALC, "tools/risk_metrics.py asof — 계산에 쓴 마지막 수정주가 날짜"),
    "리스크메모": (CALC, "tools/risk_metrics.py note — 빈칸 사유(관측 부족 · 벤치마크 없음)"),
    "수정주가": (CALC, "수정주가 품질"), "가격관측치": (CALC, "가격 관측 수"), "신뢰도": (CALC, "신뢰도 축"),
    "매매기간성향": (CALC, "3b층 — 모멘텀·저변동 z-score 기계 분류"),
    "주간관측": (CALC, "주간 관측 규칙"), "최근변화": (CALC, "local_change_events"),
    "예측정확도": (CALC, "예측 대조"), "재빌드대기": (CALC, "재빌드 대기열"),
    "코어게이트": (CALC, "core_gate.json 규칙"), "현재가여력": (CALC, "목표가 대비 현재가"),
    "기준가괴리": (CALC, "채점 기준가 대비 현재가"), "컨센서스괴리": (CALC, "컨센서스 대비 현재가"),
    "매력도": (CALC, "투자점수·판정·건전성·신뢰도를 규칙표로 조합한 파생 등급(s9 · 새 원점수 아님)"),
    "건전성v2": (CALC, "tools/health_score.py(health_rubric.json)"),
    "건전성v2등급": (CALC, "tools/health_score.py"), "건전성v2근거": (CALC, "tools/health_score.py"),
    "킬상태": (CALC, "tools/kill_check.py(kill_rules.json)"), "관심신호": (CALC, "s9an 신호"),
    "내재가치여력%": (CALC, "밸류에이션 계산"), "P/S": (CALC, "hist_multiples"),
    "P/S백분위": (CALC, "hist_multiples"), "P/E": (CALC, "hist_multiples"),
    "P/E백분위": (CALC, "hist_multiples"), "이력메모": (CALC, "hist_multiples note"),
    "태그": (CALC, "tools/candidates.py 태그 3축(candidate_rules.json)"),
    # 수집 — 외부 자료를 옮겨 온 값(사람 판단도 계산도 아님)
    "컨센서스목표주가": (COLLECT, "analyst_consensus.csv — 세션 검색 스냅샷"),
    "컨센서스최저": (COLLECT, "analyst_consensus.csv"), "컨센서스최고": (COLLECT, "analyst_consensus.csv"),
    "컨센서스n": (COLLECT, "analyst_consensus.csv"), "컨센서스수집일": (COLLECT, "analyst_consensus.csv"),
    "ARK편입수": (COLLECT, "ARK 보유 스냅샷"), "ESG관찰": (COLLECT, "NBIM 제외 목록 스냅샷"),
    # 가격전용 관심종목 표(W2-4) — 대장 · 시세 · 심층분석 색인에서 온다
    "시장": (IDENT, "watchlist_priceonly.csv exchange → 시장 이름(MARKET_NAMES)"),
    "통화": (IDENT, "daily_prices.csv currency(없으면 대장 currency)"),
    "종가": (COLLECT, "daily_prices.csv close — Alpha Vantage · Yahoo 매일 수집"),
    "심층분석일": (HUMAN, "deep_analysis_index.csv analyzed_on(사람 승인 뒤 append) 최대"),
    # 나란히 표(2026-10-15 N2) — tools/fundamentals_lineup.py가 SEC 팩트 · mcap.csv로 계산한 열을 티커로 붙인다
    "PER": (CALC, "tools/fundamentals_lineup.py — 주가 ÷ EPS_TTM(적자면 빈칸 → 「—」)"),
    "PBR": (CALC, "tools/fundamentals_lineup.py — 시가총액 ÷ 기말 자본(자본 ≤ 0이면 빈칸 → 「—」)"),
    "ROE": (CALC, "tools/fundamentals_lineup.py — 순이익TTM ÷ 평균 자본(%)"),
    "영업이익률": (CALC, "tools/fundamentals_lineup.py — 영업이익TTM ÷ 매출TTM(%)"),
    "기준선상태": (CALC, "tools/fundamentals_lineup.py — valuation_lines 파일의 상태(확정 기준선 / 제안 기준선)를 그대로"),
    "나란히주가일": (COLLECT, "fundamentals_lineup.csv 주가일 — PER · PBR의 가격이 어느 날 것인지(시트 가격일과 다를 수 있다)"),
    "기준선충족": (CALC, "tools/fundamentals_lineup.py — valuation_lines.json 기준선 중 충족 n/m. 순위 · 추천 아님, 기준선 상태(제안/확정)는 칸에 그대로 적는다"),
}


def column_kind(col: str) -> str:
    return COLUMN_KIND.get(col, (UNCLASSIFIED, ""))[0]


# ── 포지션 · 비밀값 금지 (§5 결정 ② · §3-3) ─────────────────────────────────
# mcap.csv의 shares는 발행주식수라 여기 넣지 않는다(이 렌더러는 그 파일을 읽지도 않는다).
FORBIDDEN_COLUMNS = ["position", "positions", "포지션", "보유수량", "보유주식수", "보유수", "평단",
                     "평균단가", "매입단가", "avg_cost", "cost_basis", "qty", "quantity", "평가금액",
                     "평가손익", "market_value", "unrealized_pnl", "realized_pnl", "손익"]
FORBIDDEN_TEXT = [
    (re.compile(r"positions_export"), "포지션 파일 이름"),
    (re.compile(r"섀넌(검토|리밸런싱|설정)"), "섀넌 탭 이름(수량 · 금액은 시트 안에만)"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9.-]*[A-Za-z]{2,}"), "이메일 주소"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"), "GitHub 토큰"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"), "GitHub PAT"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), "API 키 모양"),
]


class BuildError(Exception):
    """입력이 계약을 어겼다 — 빌드를 멈춘다."""


@dataclass
class Input:
    key: str
    path: str
    label: str
    raw: bytes
    header: list[str] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)
    data: dict = field(default_factory=dict)
    asof: date | None = None
    date_label: str = ""
    new_cols: list[str] = field(default_factory=list)
    encoding: str = "utf-8-sig"

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.raw).hexdigest()


# ── 읽기 · 검사 ─────────────────────────────────────────────────────────────
_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def parse_date(v) -> date | None:
    m = _DATE.search(str(v or ""))
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _read(root: Path, key: str, spec: dict) -> Input:
    p = root / spec["path"]
    if not p.is_file():
        raise BuildError(f"{spec['path']}: 입력 파일이 없다")
    raw = p.read_bytes()
    if not raw.strip():
        raise BuildError(f"{spec['path']}: 빈 파일(0바이트)")
    inp = Input(key, spec["path"], spec["label"], raw, date_label=spec["date_label"])
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        # 사람 소유 파일은 사람의 도구가 저장한다 — Excel이 CP949로 저장한 전례가 있다
        # (fundamentals_pipeline/s9z_human_loop.py). 필수 입력(기계 산출물)은 UTF-8이 아니면 실패로 둔다.
        if not spec.get("legacy_encoding"):
            raise BuildError(f"{spec['path']}: UTF-8이 아니다") from None
        try:
            text = raw.decode("cp949")
        except UnicodeDecodeError:
            raise BuildError(f"{spec['path']}: UTF-8도 CP949도 아니다") from None
        inp.encoding = "cp949"
    if spec["kind"] == "csv":
        reader = csv.reader(io.StringIO(text, newline=""))
        rows = list(reader)
        inp.header = [h.strip() for h in rows[0]] if rows else []
        body = [r for r in rows[1:] if any(c.strip() for c in r)]
        if not body:
            raise BuildError(f"{spec['path']}: 데이터 행이 없다")
        inp.rows = [dict(zip(inp.header, r)) for r in body]
    else:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise BuildError(f"{spec['path']}: JSON을 못 읽는다 ({e})") from e
        if not isinstance(data, dict) or not data:
            raise BuildError(f"{spec['path']}: 빈 JSON")
        inp.data = data
        inp.header = list(data)
    missing = [c for c in spec["cols"] if c not in inp.header]
    if missing:
        raise BuildError(f"{spec['path']}: 필수 열이 없다 {missing}")
    if spec["kind"] == "csv":
        allowed = set(spec["cols"]) | set(spec.get("known", []))
        inp.new_cols = [c for c in inp.header if c not in allowed]
    return inp


def _asof(inp: Input, spec: dict, got: dict[str, Input]) -> date | None:
    how, arg = spec["date"]
    if how == "col_max":
        ds = [d for d in (parse_date(r.get(arg)) for r in inp.rows) if d]
        return max(ds) if ds else None
    if how == "key":
        return parse_date(inp.data.get(arg))
    if how == "borrow":
        return got[arg].asof if arg in got else None
    raise ValueError(how)


def extra_date(inp: Input, col: str) -> str:
    ds = [d for d in (parse_date(r.get(col)) for r in inp.rows) if d]
    return max(ds).isoformat() if ds else "—"


def tickers(rows: list[dict], col: str) -> set[str]:
    """고유 티커 — 종목 수는 행 수가 아니라 이것으로 센다."""
    return {(r.get(col) or "").strip() for r in rows if (r.get(col) or "").strip()}


def load_inputs(root: Path) -> tuple[dict[str, Input], list[str]]:
    """모든 입력을 읽고 §2-3 검사를 한다. 실패는 BuildError, 경고는 목록으로 돌려준다."""
    got: dict[str, Input] = {}
    warnings: list[str] = []
    # borrow는 빌려 오는 쪽이 먼저 읽혀야 한다
    order = sorted(INPUTS, key=lambda k: INPUTS[k]["date"][0] == "borrow")
    for key in order:
        spec = INPUTS[key]
        inp = _read(root, key, spec)
        inp.asof = _asof(inp, spec, got)
        if inp.asof is None:
            raise BuildError(f"{spec['path']}: 기준일({spec['date_label']})을 읽지 못했다")
        if inp.new_cols:
            warnings.append(f"{spec['path']}: 계약에 없는 새 열 {len(inp.new_cols)}개 — 화면에는 분류대로 보인다")
        got[key] = inp

    uni = tickers(got["universe"].rows, "ticker")
    sx = tickers(got["sheet_export"].rows, "티커")
    if sx != uni:
        raise BuildError(
            f"종목 표와 유니버스의 고유 티커가 다르다 — 유니버스 {len(uni)} · 종목 표 {len(sx)} · "
            f"표에만 {sorted(sx - uni)} · 유니버스에만 {sorted(uni - sx)}")
    if len(got["sheet_export"].rows) != len(sx):
        warnings.append(f"{got['sheet_export'].path}: 티커가 겹치는 행이 있다 "
                        f"(행 {len(got['sheet_export'].rows)} · 고유 {len(sx)})")
    hmiss = sorted(uni - tickers(got["health"].rows, "ticker"))
    if hmiss:
        warnings.append(f"{got['health'].path}: 유니버스 중 {len(hmiss)}종목 없음 {hmiss}")
    return got, warnings


def load_optional(root: Path) -> tuple[dict[str, Input | None], dict[str, str], list[str]]:
    """선택 입력을 읽는다. 못 읽어도 실패하지 않는다 — 이유를 남기고 그 입력은 None.

    돌려주는 것: (입력 또는 None, 못 읽은 이유, 경고). 기준일을 못 읽으면 입력은 살리되 asof=None이다.
    """
    got: dict[str, Input | None] = {}
    why: dict[str, str] = {}
    warnings: list[str] = []
    for key, spec in OPTIONAL_INPUTS.items():
        try:
            inp = _read(root, key, spec)
        except BuildError as e:
            got[key] = None
            why[key] = str(e).split(": ", 1)[-1]
            warnings.append(f"{spec['path']}: 선택 입력을 못 읽었다 ({why[key]}) — 퍼널의 그 단계를 「—」로 보인다")
            continue
        inp.asof = _asof(inp, spec, {})
        if inp.encoding != "utf-8-sig":
            warnings.append(f"{spec['path']}: UTF-8이 아니라 {inp.encoding}로 읽었다 — 사람 파일이 다른 도구로 저장됐다")
        if inp.asof is None:
            warnings.append(f"{spec['path']}: 기준일({spec['date_label']})을 못 읽었다 — 숫자는 보이되 기준일은 「불명」")
        if inp.new_cols:
            warnings.append(f"{spec['path']}: 계약에 없는 새 열 {len(inp.new_cols)}개 — 퍼널은 쓰지 않는다")
        got[key] = inp
    return got, why, warnings


def load_prices(root: Path) -> tuple[dict[str, Input | None], dict[str, str], list[str]]:
    """시세 입력을 읽는다(선택). 못 읽으면 None과 이유 — 가격전용 표의 그 칸이 「—」가 된다."""
    got: dict[str, Input | None] = {}
    why: dict[str, str] = {}
    warnings: list[str] = []
    for key, spec in PRICE_INPUTS.items():
        try:
            inp = _read(root, key, spec)
        except BuildError as e:
            got[key] = None
            why[key] = str(e).split(": ", 1)[-1]
            warnings.append(f"{spec['path']}: 시세 입력을 못 읽었다 ({why[key]}) — 가격전용 표의 그 칸을 「—」로 보인다")
            continue
        inp.asof = _asof(inp, spec, {})
        if inp.new_cols:
            warnings.append(f"{spec['path']}: 계약에 없는 새 열 {len(inp.new_cols)}개 — 가격전용 표는 쓰지 않는다")
        got[key] = inp
    return got, why, warnings


def _asof_iso(inp: Input | None) -> str | None:
    return inp.asof.isoformat() if inp is not None and inp.asof else None


def _asof_iso_d(d: date | None) -> str | None:
    return d.isoformat() if d else None


def _float(v) -> float | None:
    try:
        x = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return x if 0 < x < float("inf") else None   # NaN · 0 · 음수 · 무한대는 값이 아니다


def _pct(a: float, b: float) -> str:
    return f"{(a / b - 1) * 100:+.1f}"


def priceonly_rows(opt: dict[str, Input | None], prices: dict[str, Input | None]) -> list[dict] | None:
    """가격전용 관심종목 한 줄씩 — 대장(사람) × 매일 시세 × 시세 이력 × 심층분석 색인.

    대장이 없으면 None(표 자체가 「—」). 시세가 없거나 이력이 모자라면 그 칸만 「—」 — 지어내지 않는다.
    50·200일선은 이력 종가의 단순평균이고 관측이 그 일수보다 적으면 비운다. 52주 낙폭은 마지막 이력일부터
    365일 안의 최고 종가 대비이며 관측이 120개 미만이면 비운다. 비교하는 종가는 매일 시세가 이력보다 새로우면 그것.
    """
    po = opt.get("priceonly")
    if po is None:
        return None
    latest: dict[str, tuple[date, dict]] = {}
    dp, lh, di = prices.get("daily_prices"), prices.get("long_history"), opt.get("deep_index")
    if dp is not None:
        for r in dp.rows:
            t, d = (r.get("ticker") or "").strip(), parse_date(r.get("date"))
            if t and d and (t not in latest or d > latest[t][0]):
                latest[t] = (d, r)
    hist: dict[str, list[tuple[date, float]]] = {}
    if lh is not None:
        for r in lh.rows:
            t, d, c = (r.get("ticker") or "").strip(), parse_date(r.get("timestamp")), _float(r.get("close"))
            if t and d and c:
                hist.setdefault(t, []).append((d, c))
    deep: dict[str, str] = {}
    if di is not None:
        for r in di.rows:
            t, on = (r.get("ticker") or "").strip(), (r.get("analyzed_on") or "").strip()
            if t and parse_date(on) and on > deep.get(t, ""):
                deep[t] = on
    out: list[dict] = []
    for r in po.rows:
        t = (r.get("ticker") or "").strip()
        if not t:
            continue
        ex = (r.get("exchange") or "").strip()
        series = sorted(hist.get(t, []))
        closes = [c for _, c in series]
        day: date | None = None
        close: float | None = None
        stale = False
        lr: dict = {}
        if t in latest:
            day, lr = latest[t]
            close, stale = _float(lr.get("close")), (lr.get("stale") or "").strip().lower() == "true"
        if series and (close is None or day is None or series[-1][0] > day):
            close, day, stale = series[-1][1], series[-1][0], False
        row = {"티커": t, "종목명": (r.get("name_ko") or "").strip() or (r.get("name") or "").strip(),
               "시장": MARKET_NAMES.get(ex, ex), "통화": (lr.get("currency") or r.get("currency") or "").strip(),
               "종가": f"{close:.2f}" if close else "", "가격일": day.isoformat() if day else "",
               "50일선%": "", "200일선%": "", "52주낙폭%": "", "바구니": (r.get("basket") or "").strip(),
               "심층분석일": deep.get(t, ""), "_stale": stale, "_market": ex}
        if close:
            if len(closes) >= MA_SHORT:
                row["50일선%"] = _pct(close, sum(closes[-MA_SHORT:]) / MA_SHORT)
            if len(closes) >= MA_LONG:
                row["200일선%"] = _pct(close, sum(closes[-MA_LONG:]) / MA_LONG)
            if series:
                window = [c for d, c in series if (series[-1][0] - d).days < DRAWDOWN_DAYS]
                if len(window) >= DRAWDOWN_MIN_OBS:
                    row["52주낙폭%"] = _pct(close, max(window + [close]))
        out.append(row)
    return out


def _soft_csv(path: Path) -> list[dict] | None:
    """상세용 CSV — 없거나 못 읽으면 None. 사람 도구가 CP949로 저장한 전례가 있어 그것도 읽는다."""
    if not path.is_file():
        return None
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        return None
    rows = list(csv.DictReader(io.StringIO(text, newline="")))
    return [{(k or "").strip(): (v or "") for k, v in r.items()} for r in rows]


def repo_web(root: Path) -> str | None:
    """레포의 GitHub 주소 — 상세의 파일 링크가 쓴다. Actions에서는 GITHUB_REPOSITORY, 아니면 origin."""
    slug = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not slug:
        try:
            url = subprocess.run(["git", "-C", str(root), "remote", "get-url", "origin"], capture_output=True,
                                 text=True, timeout=10, check=False).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            url = ""
        mo = re.search(r"github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?$", url)
        slug = mo.group(1) if mo else ""
    return f"https://github.com/{slug}" if re.fullmatch(r"[\w.-]+/[\w.-]+", slug) else None


def load_details(root: Path) -> dict:
    """상세 근거를 티커별로 모은다. 키마다 「못 읽음」은 None, 「읽었는데 그 티커 행이 없음」은 빈 목록."""
    out: dict = {"ir": {}, "quality_approved": {}, "quality_draft": {}, "street": {}, "deep_files": set(),
                 "present": {}}
    ir = _soft_csv(root / DETAIL_FILES["ir"])
    out["present"]["ir"] = ir is not None
    for r in ir or []:
        out["ir"].setdefault(r.get("ticker", "").strip(), []).append(r)
    qa = _soft_csv(root / DETAIL_FILES["quality_approved"])
    out["present"]["quality_approved"] = qa is not None
    for r in qa or []:
        out["quality_approved"].setdefault(r.get("ticker", "").strip(), []).append(r)
    qd = root / DETAIL_FILES["quality_dir"]
    out["present"]["quality_draft"] = qd.is_dir()
    for p in sorted(qd.glob("*.json")) if qd.is_dir() else []:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict):
            out["quality_draft"][str(d.get("ticker") or p.stem).strip()] = dict(d, _path=p.relative_to(root).as_posix())
    sd = root / DETAIL_FILES["street_dir"]
    out["present"]["street"] = sd.is_dir()
    for p in sorted(sd.glob("*.csv")) if sd.is_dir() else []:
        for r in _soft_csv(p) or []:
            out["street"].setdefault(r.get("ticker", "").strip(), []).append(dict(r, _path=p.relative_to(root).as_posix()))
    dd = root / DETAIL_FILES["deep_dir"]
    out["deep_files"] = {p.name for p in dd.glob("*") if p.is_file()} if dd.is_dir() else set()
    return out


# ── 계산 (개요 타일 — 전부 입력에서) ────────────────────────────────────────
TAG_AXES = ["조정", "저평가", "추세"]


def tag_axes(tag: str) -> list[str]:
    hit = [a for a in TAG_AXES if a in (tag or "")]
    return hit or ["기타"]


def compute_measures(got: dict[str, Input]) -> dict[str, int]:
    """개요 타일의 숫자. 키는 화면의 data-measure와 같다 — 시험이 입력에서 다시 세어 맞댄다."""
    m: dict[str, int] = {}
    m["universe.n"] = len(tickers(got["universe"].rows, "ticker"))
    cand = got["candidates"].rows
    m["queue.n"] = len(tickers(cand, "티커"))
    for axis in TAG_AXES + ["기타"]:
        m[f"queue.tag.{axis}"] = len({r["티커"] for r in cand if axis in tag_axes(r.get("태그", ""))})
    kill = got["kill_status"].rows
    m["kill.tickers"] = len(tickers(kill, "ticker"))
    m["kill.fired"] = len({r["ticker"] for r in kill if (r.get("status") or "").strip() == "발동"})
    for st in sorted({(r.get("status") or "").strip() for r in kill} - {""}):
        m[f"kill.status.{st}"] = sum(1 for r in kill if (r.get("status") or "").strip() == st)
    uni = tickers(got["universe"].rows, "ticker")
    for r in got["health"].rows:
        if r["ticker"] in uni:
            g = (r.get("grade_v2") or "").strip() or "없음"
            m[f"health.grade.{g}"] = m.get(f"health.grade.{g}", 0) + 1
    rs = got["run_summary"].data
    for k in ("ok", "ng", "died", "ran", "skipped", "steps"):
        m[f"pipeline.{k}"] = int(rs[k])
    for r in got["loop_health"].data.get("루틴", []):
        st = r.get("상태") or "없음"
        m[f"routine.{st}"] = m.get(f"routine.{st}", 0) + 1
    m["routine.n"] = len(got["loop_health"].data.get("루틴", []))
    ch = got["changes"].rows
    last = max(parse_date(r["run_date"]) for r in ch if parse_date(r["run_date"]))
    m["changes.latest"] = sum(1 for r in ch if parse_date(r["run_date"]) == last)
    return m


# 코어 = status가 「편입」·「보유」인 것만이다 — fundamentals_pipeline/s9ac_core_screen.py의 CORE_STATUS와 같은 정의.
# 사람은 관찰 · 대기 종목도 같은 파일에 적는다. 행 수(22)를 코어로 세면 코어가 아닌 것이 코어로 보인다(그쪽에서
# 이미 한 번 잡은 버그). 시험이 두 정의가 같은지 그 파일에서 읽어 맞댄다.
CORE_STATUS = ("편입", "보유")
KNOWN_STATUS = CORE_STATUS + ("대기", "관찰", "제외")     # 그쪽이 아는 값. 빈 값도 허용(미기재)
NO_STATUS = "미기재"


def core_status_map(rows: list[dict]) -> dict[str, str]:
    """티커 → status. 같은 티커가 겹치면 마지막 행이 이긴다(s9ac의 read_by_ticker와 같은 규칙)."""
    out: dict[str, str] = {}
    for r in rows:
        t = (r.get("ticker") or "").strip()
        if t:
            out[t] = (r.get("status") or "").strip()
    return out


def status_order(present: set[str]) -> list[str]:
    """화면·계산 순서: 코어 값 → 나머지 아는 값 → 미기재 → 정의 밖 값(가나다)."""
    known = [x for x in KNOWN_STATUS if x in present]
    other = sorted(present - set(KNOWN_STATUS) - {NO_STATUS})
    return known + ([NO_STATUS] if NO_STATUS in present else []) + other


def core_statuses(opt: dict[str, Input | None]) -> dict[str, str] | None:
    """티커 → status(미기재는 「미기재」). 못 읽은 입력이면 None."""
    inp = opt.get("core_watch")
    if not inp:
        return None
    return {t: (st or NO_STATUS) for t, st in core_status_map(inp.rows).items()}


def funnel_sets(got: dict[str, Input], opt: dict[str, Input | None]) -> dict[str, set[str] | None]:
    """퍼널 단계별 고유 티커 집합. 못 읽은 선택 입력은 None(0이 아니다 — 「입력 없음」과 「0종목」을 섞지 않는다).

    core = 편입·보유, core_other = 그 밖의 status(대기 · 관찰 · 제외 · 미기재 · 정의 밖) — 분류에 세지 않는다.
    티커는 문자열 그대로 센다 — 도쿄·서울 코드의 앞자리 0(`009540`)을 숫자로 바꾸지 않는다.
    """
    def ts(k: str) -> set[str] | None:
        return tickers(opt[k].rows, "ticker") if opt.get(k) else None
    cs = core_statuses(opt)
    return {"universe": tickers(got["universe"].rows, "ticker"),
            "core": None if cs is None else {t for t, st in cs.items() if st in CORE_STATUS},
            "core_other": None if cs is None else {t for t, st in cs.items() if st not in CORE_STATUS},
            "priceonly": ts("priceonly"), "deep": ts("deep_index")}


def funnel_measures(got: dict[str, Input], opt: dict[str, Input | None]) -> dict[str, int]:
    """퍼널 띠의 숫자. 읽지 못한 단계의 키는 **만들지 않는다**(화면은 「—」).

    코어 = status가 편입·보유인 고유 티커 · 상태 분포 = 티커별 status(대기 · 관찰은 분류에 세지 않는다).
    등록 = 유니버스 ∪ 가격전용 — 가격전용은 유니버스에 없는 종목이라 유니버스만으로는 등록을 다 못 센다.
    분류 = (코어 ∪ 가격전용) ∩ 등록 · 미분류 = 등록 − 분류. 분모가 가격전용에 기대므로 두 명단이 다 있어야 잰다.
    """
    sets = funnel_sets(got, opt)
    uni, core, po, deep = sets["universe"], sets["core"], sets["priceonly"], sets["deep"]
    assert uni is not None
    m: dict[str, int] = {"funnel.universe": len(uni)}
    cs = core_statuses(opt)
    if core is not None and cs is not None:
        m["funnel.core"] = len(core)
        m["funnel.core.excluded"] = len(sets["core_other"] or set())
        for st in status_order(set(cs.values())):
            m[f"funnel.core.status.{st}"] = sum(1 for v in cs.values() if v == st)
    if po is not None:
        m["funnel.priceonly"] = len(po)
    if deep is not None:
        m["funnel.approved"] = len(deep)
    if po is not None:
        reg = uni | po
        m["funnel.registered"] = len(reg)
        if core is not None:
            cls = (core | po) & reg
            m["funnel.classified"] = len(cls)
            m["funnel.unclassified"] = len(reg - cls)
    return m


def funnel_warnings(got: dict[str, Input], opt: dict[str, Input | None]) -> list[str]:
    """코어 명단의 이상을 경고로 남긴다 — 정의 밖 status · 겹친 티커 · 등록 밖 코어.

    심층분석 승인은 누적이라 등록과의 교집합을 계산하지 않는다 — 등록에서 빠진 종목도 승인 수에 그대로 든다.
    """
    out: list[str] = []
    inp = opt.get("core_watch")
    if inp:
        path = OPTIONAL_INPUTS["core_watch"]["path"]
        cs = core_statuses(opt) or {}
        strange = sorted({v for v in cs.values() if v not in KNOWN_STATUS and v != NO_STATUS})
        if strange:
            who = sorted(t for t, v in cs.items() if v in strange)
            out.append(f"{path}: 정의 밖 status 값 {strange} ({len(who)}종목 {who}) — 코어에 세지 않는다"
                       f"(아는 값: {' · '.join(KNOWN_STATUS)})")
        tks = [(r.get("ticker") or "").strip() for r in inp.rows if (r.get("ticker") or "").strip()]
        dup = sorted({t for t in tks if tks.count(t) > 1})
        if dup:
            out.append(f"{path}: 티커가 겹치는 행 {dup} — 마지막 행의 status를 쓴다")
    sets = funnel_sets(got, opt)
    uni, po, core = sets["universe"], sets["priceonly"], sets["core"]
    if uni is not None and po is not None and core is not None:
        extra = sorted(core - (uni | po))
        if extra:
            out.append(f"코어 명단에 등록(유니버스 ∪ 가격전용) 밖 티커 {len(extra)}개 {extra} — 분류에서는 뺀다(코어 수에는 든다)")
    return out


def gate_rows(root: Path, today: date | None = None) -> tuple[list[dict], str | None]:
    """관문 표 — roadmap_gate를 그대로 부른다. 입력 파일이 없으면 그 관문은 「미측정」이다."""
    tool = REPO / "tools" / "roadmap_gate.py"
    try:
        spec = importlib.util.spec_from_file_location("roadmap_gate", tool)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        m = mod.measure(root, today)
        return [{"stage": g.stage, "label": g.label, "threshold": g.threshold, "value": g.value,
                 "verdict": g.verdict, "note": g.note} for g in mod.judge(m)], m.get("기준일")
    except Exception as e:  # 도구가 없거나 깨졌으면 재지 못한 것 — 통과로 치지 않는다
        return [{"stage": 0, "label": f"관문 도구를 못 읽음 ({type(e).__name__})", "threshold": "—",
                 "value": "—", "verdict": "미측정", "note": str(tool.relative_to(REPO))}], None


# ── 그리기 ──────────────────────────────────────────────────────────────────
def esc(v) -> str:
    return html.escape("" if v is None else str(v), quote=True)


def age_text(d: date | None, today: date) -> str:
    return "—" if d is None else f"{(today - d).days}일 전"


def is_stale(d: date | None, today: date) -> bool:
    return d is not None and (today - d).days >= STALE_DAYS


def render_template(name: str, **vals: str) -> str:
    text = (TEMPLATES / f"{name}.html").read_text(encoding="utf-8")

    def sub(mo: re.Match) -> str:
        k = mo.group(1)
        if k not in vals:
            raise BuildError(f"템플릿 {name}.html의 자리 {{{{{k}}}}}에 넣을 값이 없다")
        return vals[k]

    out = re.sub(r"\{\{\s*([a-z_]+)\s*\}\}", sub, text)
    unused = set(vals) - set(re.findall(r"\{\{\s*([a-z_]+)\s*\}\}", text))
    if unused:
        raise BuildError(f"템플릿 {name}.html에 자리가 없는 값 {sorted(unused)}")
    return out


def human_age_cell(v: str, today: date) -> str:
    """사람 값의 나이 — 「n일 전 · 사람」(설계 §2-3). 채점일이 없으면 「—」(미채점)."""
    d = parse_date(v)
    return f'{esc(v)} <span class="age">{age_text(d, today)} · 사람</span>' if d else "—"


def kind_chip(kind: str) -> str:
    cls = {HUMAN: "human", CALC: "calc", COLLECT: "collect", IDENT: "ident"}.get(kind, "unclassified")
    return f'<span class="chip k-{cls}">{esc(kind)}</span>'


def freshness_band(got: dict[str, Input], warnings: list[str], today: date, keys=None, extra=()) -> str:
    """입력별 기준일 · 낡음 배지. keys로 INPUTS 일부만, extra=[(key, 이름, 경로, 기준일)]로 계약 밖 입력을 더한다(「오늘」 탭)."""
    items = []
    for key, label, path, asof in extra:
        stale = asof is None or is_stale(asof, today)
        items.append(
            f'<li class="fresh{" is-stale" if stale else ""}" data-input="{esc(key)}">'
            f'<b>{esc(label)}</b> <code>{esc(path)}</code> '
            f'<span>{esc(asof or "불명")}</span> · <span class="muted">{age_text(asof, today)}</span>'
            + ('<span class="badge stale">낡음</span>' if stale else "") + "</li>")
    for key in (keys if keys is not None else INPUTS):
        inp = got[key]
        stale = is_stale(inp.asof, today)
        badge = '<span class="badge stale">낡음</span>' if stale else ""
        note = f' <span class="muted">{esc(KILL_DATE_NOTE)}</span>' if INPUTS[key]["date"][0] == "borrow" else ""
        if "extra_date" in INPUTS[key]:
            col, label = INPUTS[key]["extra_date"]
            note += f' <span class="muted">· {esc(label)} {esc(extra_date(inp, col))}</span>'
        items.append(
            f'<li class="fresh{" is-stale" if stale else ""}" data-input="{esc(key)}">'
            f'<b>{esc(inp.label)}</b> <code>{esc(inp.path)}</code> '
            f'<span>{esc(inp.asof)}</span> · <span class="muted">{age_text(inp.asof, today)}</span>'
            f'{badge}{note}</li>')
    warn = "".join(f'<li class="warn">⚠ {esc(w)}</li>' for w in warnings)
    return f'<ul class="freshness">{"".join(items)}</ul>' + (f'<ul class="warnings">{warn}</ul>' if warn else "")


def tile(label: str, key: str, m: dict[str, int], sub: str = "") -> str:
    return (f'<div class="tile"><div class="t-label">{esc(label)}</div>'
            f'<div class="t-num" data-measure="{esc(key)}">{m.get(key, 0)}</div>'
            + (f'<div class="t-sub">{sub}</div>' if sub else "") + "</div>")


def measure_span(key: str, m: dict[str, int], label: str) -> str:
    return f'{esc(label)} <b data-measure="{esc(key)}">{m.get(key, 0)}</b>'


TAG_OVERLAP_NOTE = "한 종목이 여러 태그에 속할 수 있음"


def queue_tag_sub(m: dict[str, int]) -> str:
    """투자대기 아래 태그 표기. 투자대기는 고유 종목 수이고 태그는 종목마다 세므로, 한 종목이 태그를
    둘 이상 가지면 태그 합이 투자대기를 넘는다 — 그때만 그 뜻을 덧붙인다(합이 같으면 문구를 붙이지 않는다)."""
    parts = " · ".join(measure_span(f"queue.tag.{a}", m, a) for a in TAG_AXES + ["기타"])
    if sum(m.get(f"queue.tag.{a}", 0) for a in TAG_AXES + ["기타"]) > m.get("queue.n", 0):
        parts += f' <span class="muted" data-note="queue.tag.overlap">({esc(TAG_OVERLAP_NOTE)})</span>'
    return parts


def _src_line(spec: dict, inp: Input | None, why: str, today: date, *, copy: bool = True) -> str:
    """단계 숫자 옆의 원천 · 기준일. 선택 입력이 없으면 이유를 적는다."""
    path = f'<code>{esc(spec["path"])}</code>'
    tail = f" · {COPY_NOTE}" if copy else ""
    if inp is None:
        return f'<div class="f-src">{path} · <span class="f-miss">입력 없음</span> ({esc(why)}){tail}</div>'
    if inp.asof is None:
        date_txt = f'{esc(spec["date_label"])} 불명'
        badge = ""
    else:
        date_txt = f'{esc(spec["date_label"])} {esc(inp.asof)} · {age_text(inp.asof, today)}'
        badge = '<span class="badge stale">낡음</span>' if spec.get("stale_badge", True) and is_stale(inp.asof, today) else ""
    return f'<div class="f-src">{path} · {date_txt}{badge}{tail}</div>'


def _num(m: dict[str, int], key: str) -> str:
    """단계 숫자 — 키가 없으면(읽지 못함) 0이 아니라 「—」."""
    if key not in m:
        return '<b class="f-num f-na">—</b>'
    return f'<b class="f-num" data-measure="{esc(key)}">{m[key]}</b>'


def _tlist(label_html: str, tks: set[str] | None, names: dict[str, str]) -> str:
    """종목 표에 없는 단계의 목록 — 그 단계 안에서 펼친다(새 탭 · 열 계약 변경 없음)."""
    if not tks:
        return ""
    items = "".join(f'<li><code>{esc(t)}</code> {esc(names.get(t) or "—")}</li>' for t in sorted(tks))
    return f'<details class="f-list"><summary>{label_html}</summary><ul>{items}</ul></details>'


def render_funnel(got: dict[str, Input], opt: dict[str, Input | None], why: dict[str, str],
                  m: dict[str, int], today: date) -> str:
    sets = funnel_sets(got, opt)
    names = {r["ticker"]: r.get("name", "") for r in got["universe"].rows}
    if opt.get("priceonly"):
        for r in opt["priceonly"].rows:
            names.setdefault(r["ticker"], (r.get("name_ko") or r.get("name") or "").strip())
    u_spec, c_spec = INPUTS["universe"], INPUTS["candidates"]
    o = {k: (OPTIONAL_INPUTS[k], opt.get(k), why.get(k, "")) for k in OPTIONAL_INPUTS}
    have_po = "funnel.registered" in m

    # ① 등록 — 종목 표에는 유니버스만 있다(가격전용은 ②에서 펼친다)
    if have_po:
        reg_num = _num(m, "funnel.registered")
        reg_sub = (f'유니버스 {_num(m, "funnel.universe")} + 가격전용 {_num(m, "funnel.priceonly")} '
                   f'<span class="muted">· 종목 표는 유니버스만</span>')
    else:
        reg_num = f'<b class="f-num" data-measure="universe.n">{m["universe.n"]}</b>'
        reg_sub = '<span class="f-miss">가격전용 사본 없음 — 유니버스만 센 값</span>'
    s1 = ('<li class="stage" data-stage="registered">'
          f'<a class="f-head" href="#stocks-table" data-goto="stocks" data-target="stocks-table">'
          f'<span class="f-name">등록</span> {reg_num}</a>'
          f'<div class="f-sub">{reg_sub}</div>'
          f'{_src_line(u_spec, got["universe"], "", today, copy=False)}'
          f'{_src_line(*o["priceonly"], today)}</li>')

    # ② 분류 — 분모(등록)와 미분류를 같이 보인다
    if "funnel.classified" in m:
        head2 = (f'{_num(m, "funnel.classified")} <span class="f-of">/ {_num(m, "funnel.registered")} · '
                 f'미분류 {_num(m, "funnel.unclassified")}</span>')
    else:
        head2 = '<b class="f-num f-na">—</b> <span class="f-miss">코어·가격전용 두 명단이 있어야 잰다</span>'
    core_a = (f'<a href="#stocks-table" data-goto="stocks" data-target="stocks-table">코어 {_num(m, "funnel.core")}</a>')
    # 코어 = 편입·보유. 대기·관찰 등은 분류에 세지 않는다 — 분포를 옆에 보이고 빠진 종목은 펼쳐서 보인다
    cs = core_statuses(opt)
    core_dist = core_out = ""
    if cs is not None:
        order = status_order(set(cs.values()))
        parts = [f'<span class="f-out">{esc(st)} {_num(m, f"funnel.core.status.{st}")}</span>' if st not in CORE_STATUS
                 else f'{esc(st)} {_num(m, f"funnel.core.status.{st}")}' for st in order]
        left = [esc(st) for st in order if st not in CORE_STATUS]
        note = f' <span class="f-out">— 분류에 세지 않음: {"·".join(left)}</span>' if left else ""
        core_dist = f'<div class="f-dist">상태 {" · ".join(parts)}{note}</div>'
        if left:
            rank = {st: i for i, st in enumerate(order)}
            items = "".join(
                f'<li><code>{esc(t)}</code> {esc(names.get(t) or "—")} <span class="muted">· {esc(cs[t])}</span></li>'
                for t in sorted(sets["core_other"] or set(), key=lambda t: (rank[cs[t]], t)))
            core_out = (f'<details class="f-list"><summary>분류에서 빠진 코어 명단 {_num(m, "funnel.core.excluded")}종목 '
                        f'({"·".join(left)})</summary><ul>{items}</ul></details>')
    s2 = ('<li class="stage" data-stage="classified">'
          f'<div class="f-head"><span class="f-name">분류</span> {head2}</div>'
          f'<div class="f-sub">{core_a} · 가격전용 {_num(m, "funnel.priceonly")}</div>'
          + core_dist + core_out
          + _tlist(f'가격전용 {_num(m, "funnel.priceonly")}종목 목록', sets["priceonly"], names)
          + _src_line(*o["core_watch"], today) + _src_line(*o["priceonly"], today) + '</li>')

    # ③ 투자대기 — 큐 탭
    tags = queue_tag_sub(m)
    s3 = ('<li class="stage" data-stage="queue">'
          '<a class="f-head" href="#queue-table" data-goto="queue" data-target="queue-table">'
          f'<span class="f-name">투자대기</span> <b class="f-num" data-measure="queue.n">{m["queue.n"]}</b></a>'
          f'<div class="f-sub">{tags}</div>'
          f'{_src_line(c_spec, got["candidates"], "", today, copy=False)}</li>')

    # ④ 심층분석 승인(누적) — 종목 표에 없다 → 목록을 그 안에서 펼친다
    s4 = ('<li class="stage" data-stage="approved">'
          f'<div class="f-head"><span class="f-name">심층분석 승인(누적)</span> {_num(m, "funnel.approved")}</div>'
          + _tlist(f'승인 {_num(m, "funnel.approved")}종목 목록', sets["deep"], names)
          + _src_line(*o["deep_index"], today) + '</li>')

    # ⑤ 보유 — 웹은 포지션을 읽지 않는다(설계 §5 결정 ②). 계산도 입력도 없다.
    s5 = ('<li class="stage" data-stage="held">'
          '<div class="f-head"><span class="f-name">보유</span> <b class="f-num f-na">—</b></div>'
          '<div class="f-sub muted">웹은 포지션을 읽지 않는다 (설계 §5 결정 ②)</div></li>')
    return f'<ol class="funnel" aria-label="종목 퍼널">{s1}{s2}{s3}{s4}{s5}</ol>'


# ── 거시 방향 타일 (2026-10-13 S3) ──────────────────────────────────────────
MACRO_DIR = "ops/macro"


def _cm():
    spec = importlib.util.spec_from_file_location("collect_macro_for_dash", REPO / "tools" / "collect_macro.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(spec.name, mod)
    spec.loader.exec_module(mod)
    return mod


def load_macro(root: Path) -> dict | None:
    """최신 ops/macro/regime_<YYYY-MM>.json의 카드 3칸(방향 · 기준일)만. 없으면 None. 판정어가 있으면 빌드를 멈춘다."""
    d = root / MACRO_DIR
    files = sorted(d.glob("regime_????-??.json")) if d.is_dir() else []
    if not files:
        return None
    p = files[-1]
    doc = json.loads(p.read_text(encoding="utf-8"))
    cm = _cm()
    try:
        cm.check_forbidden("\n".join(cm.card_lines(doc)))
    except cm.ns.ForbiddenWordError as e:
        raise BuildError(f"{p.relative_to(root).as_posix()}: {e}") from e
    card = {cell: [{k: m.get(k, "") for k in ("지표", "방향", "기준일")} for m in members]
            for cell, members in (doc.get("카드") or {}).items()}
    return {"path": p.relative_to(root).as_posix(), "collected_on": str(doc.get("수집일", "")), "card": card}


def macro_tile(macro: dict | None) -> str:
    label = '<div class="t-label">거시 방향 (월 1회)</div>'
    if macro is None:
        return (f'<div class="tile" data-tile="macro">{label}<div class="t-macro">자료 부족</div>'
                f'<div class="t-sub"><code>{esc(MACRO_DIR)}/regime_*.json</code> 없음</div></div>')
    cells = "".join(
        f'<div data-macro="{esc(cell)}"><b>{esc(cell.replace(" 방향", ""))}</b> '
        + " · ".join(f'<span class="macro-dir">{esc(m["지표"])} {esc(m["방향"])}</span>' for m in members) + "</div>"
        for cell, members in macro["card"].items())
    asofs = " · ".join(f'{esc(m["지표"])} {esc(m["기준일"] or "—")}'
                       for members in macro["card"].values() for m in members)
    return (f'<div class="tile" data-tile="macro">{label}<div class="t-macro">{cells}</div>'
            f'<div class="t-sub">기준일 {asofs} · 수집 {esc(macro["collected_on"])} · '
            f'<code>{esc(macro["path"])}</code> · 방향만(해석 없음)</div></div>')


def render_overview(got, opt, why, m, gates, gate_asof, warnings, today, macro: dict | None = None,
                    conc: dict | None = None) -> str:
    kill_sub = " · ".join(measure_span(k, m, k.split(".")[-1]) for k in sorted(m) if k.startswith("kill.status."))
    grade_sub = " · ".join(measure_span(k, m, k.split(".")[-1]) for k in sorted(m) if k.startswith("health.grade."))
    routine_sub = " · ".join(measure_span(k, m, k.split(".")[-1]) for k in sorted(m)
                             if k.startswith("routine.") and k != "routine.n")
    tiles = "".join([
        tile("유니버스 종목", "universe.n", m, f"고유 티커 · {esc(got['universe'].path)}"),
        tile("투자대기", "queue.n", m, queue_tag_sub(m)),
        tile("킬 발동 종목", "kill.fired", m, f"조건 {kill_sub} {esc(KILL_DATE_NOTE)}"),
        tile("건전성 v2 (유니버스)", "health.grade.A", m, "등급 A · " + grade_sub),
        tile("파이프라인 OK", "pipeline.ok", m, " · ".join(measure_span(f"pipeline.{k}", m, k)
                                                          for k in ("ng", "died", "ran", "skipped", "steps"))),
        tile("루틴", "routine.n", m, routine_sub),
        macro_tile(macro),
        *[tile(f"관문 {s - 1}→{s} 통과", f"gate.s{s}.pass", m,
               f'전체 {measure_span(f"gate.s{s}.n", m, "")}개 중 · 미측정은 통과 아님')
          for s in sorted({g["stage"] for g in gates}) if s >= 1],
    ])
    gate_tr = "".join(
        f'<tr class="v-{esc(g["verdict"])}"><td>{g["stage"] - 1}→{g["stage"]}</td><td>{esc(g["label"])}</td>'
        f'<td>{esc(g["threshold"])}</td><td>{esc(g["value"])}</td>'
        f'<td><span class="verdict">{esc(g["verdict"])}</span></td><td class="muted">{esc(g["note"])}</td></tr>'
        for g in gates)
    ch = got["changes"]
    latest = [r for r in ch.rows if parse_date(r["run_date"]) == ch.asof]
    changes = "".join(f"<li><b>{esc(r['ticker'])}</b> {esc(r['event'])}</li>" for r in latest)
    return render_template(
        "overview",
        freshness=freshness_band(got, warnings, today),
        funnel=render_funnel(got, opt, why, m, today),
        tiles=tiles,
        gate_rows=gate_tr,
        gate_asof=esc(gate_asof or "미측정"),
        changes=changes,
        changes_asof=esc(ch.asof),
        changes_count=f'<span data-measure="changes.latest">{m["changes.latest"]}</span>',
        concentration=render_concentration(conc, str(got["run_summary"].asof or "")),
    )


# ── 집중도 (가상 · 코어 동일가중) — 2026-10-13 ─────────────────────────────────
# 옛 85종목 아티팩트(동결)의 「집중모니터링」을 웹으로 옮긴 첫 조각. tools/concentration.py가 run-pipeline에서 쓰는
# ops/quant/concentration.csv를 **그대로** 보인다 — 새로 계산하지 않는다. 지역 줄은 본사 지역 대장(issuer_hq_region.csv)
# 기준이고 같은 발행자(이중 상장)를 한 번만 센다. 지역 목표(IPS §3.1)와의 비교 · 경고는 하지 않는다(조정 폭 미정).
# 선택 입력이다 — 없거나 열이 모자라면 「자료 없음」으로 보이고 빌드는 성공한다.
CONCENTRATION_FILE = "ops/quant/concentration.csv"
CONCENTRATION_COLS = ["단위", "이름", "가상비중", "종목수", "상태", "종목"]
CONCENTRATION_UNITS = [("바구니", "바구니 · 40% 초과면 「집중 주의」"), ("섹터", "섹터 · 40% 초과면 「집중 주의」"),
                       ("지역", "본사 지역 · 같은 발행자는 한 번만 · 참고(경고 없음)")]


def load_concentration(root: Path) -> dict | None:
    """concentration.csv를 단위별로 묶는다. 없음 · 빈 파일 · 열 부족이면 None(그 자리는 「자료 없음」)."""
    p = root / CONCENTRATION_FILE
    if not p.is_file() or p.stat().st_size == 0:
        return None
    with p.open(encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        if not rd.fieldnames or any(c not in rd.fieldnames for c in CONCENTRATION_COLS):
            return None
        rows = list(rd)
    units: dict[str, list[dict]] = {}
    for r in rows:
        units.setdefault(r["단위"], []).append({c: r[c] for c in CONCENTRATION_COLS})
    core_n = len(units.get("종목", []))
    return {"path": CONCENTRATION_FILE, "units": units, "core_n": core_n}


def render_concentration(conc: dict | None, measured_on: str) -> str:
    if conc is None:
        return (f'<p class="muted" data-conc="none">자료 없음 — <code>{esc(CONCENTRATION_FILE)}</code>가 없거나 열이 모자란다'
                ' (run-pipeline의 tools/concentration.py가 쓴다)</p>')
    blocks = []
    for unit, note in CONCENTRATION_UNITS:
        rows = conc["units"].get(unit, [])
        if not rows:
            blocks.append(f'<div class="conc-block" data-conc-unit="{esc(unit)}"><h3>{esc(unit)}</h3>'
                          f'<p class="muted">이 회차에는 {esc(unit)} 줄이 없다</p></div>')
            continue
        items = []
        for r in rows:
            try:
                w = max(0.0, min(100.0, float(r["가상비중"])))
            except ValueError:
                w = 0.0
            st = r["상태"]
            cls = "c-warn" if st == "집중 주의" else ("c-miss" if st == "매핑 없음" else "c-ok")
            items.append(
                f'<li data-conc-row="{esc(unit)}|{esc(r["이름"])}"><div class="conc-line">'
                f'<span class="conc-name" title="{esc(r["이름"])}">{esc(r["이름"])}</span>'
                f'<span class="conc-bar" aria-hidden="true"><span style="width:{w:.2f}%"></span></span>'
                f'<span class="num conc-pct">{esc(r["가상비중"])}%</span>'
                f'<span class="conc-st {cls}">{esc(st)}</span></div>'
                f'<div class="conc-tk muted">{esc(r["종목수"])}종목 · {esc(r["종목"])}</div></li>')
        blocks.append(f'<div class="conc-block" data-conc-unit="{esc(unit)}"><h3>{esc(unit)}</h3>'
                      f'<p class="asof">{esc(note)}</p><ul class="conc-list">{"".join(items)}</ul></div>')
    ucits = conc["units"].get("UCITS", [])
    u = (f' · UCITS 5/10/40 요약: {esc(ucits[0]["상태"])}(동일가중이면 종목 수만으로 정해져 경고로 쓰지 않는다)' if ucits else "")
    return (f'<p class="asof" data-conc="ok">코어(편입 · 보유) <b data-conc-core>{conc["core_n"]}</b>종목을 똑같이 담았다고 가정한 '
            f'<b>가상 비중</b>이다 — 실제 보유 비중이 아니다 · <code>{esc(conc["path"])}</code> · run-pipeline 회차 {esc(measured_on)}'
            f'{esc(KILL_DATE_NOTE)}{u}</p><div class="conc">{"".join(blocks)}</div>')


# ── 테마 「시대의 주식」 한 장 (2026-11-27) ─────────────────────────────────
# 탭을 늘리지 않는다(TABS는 그대로 5개) — 장표와 같은 틀의 별도 페이지 era.html로 굽고 꼬리말에서 잇는다.
# tools/era_theme.py가 run-pipeline에서 쓴 산출물을 **그대로** 그린다. 여기서 다시 대조 · 계산하지 않는다.
ERA_FILES = ["ops/quant/era_theme.csv", "ops/quant/era_theme.json", "ops/quant/era_theme_history.csv",
             "ops/ledgers/theme_era_slides.json"]


def _era():
    spec = importlib.util.spec_from_file_location("era_theme_for_dash", REPO / "tools" / "era_theme.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(spec.name, mod)
    spec.loader.exec_module(mod)
    return mod


def render_era_page(root: Path) -> str | None:
    """산출물이 다 있으면 한 장의 HTML, 하나라도 없으면 None(페이지를 만들지 않고 꼬리말 링크도 없다)."""
    return _era().page_from_outputs(root)


def table(rows: list[dict], cols: list[str], *, core: set[str], row_attrs=None, cell=None) -> str:
    th = "".join(
        f'<th class="k-{_kcls(c)}{" core" if c in core else ""}" data-col="{esc(c)}" '
        f'title="{esc(COLUMN_KIND.get(c, (UNCLASSIFIED, "분류표에 없는 열"))[1])}">'
        f'{esc(c)} {kind_chip(column_kind(c))}</th>' for c in cols)
    body = []
    for r in rows:
        attrs = row_attrs(r) if row_attrs else ""
        tds = []
        for c in cols:
            v = r.get(c, "")
            shown = cell(c, r) if cell else esc(v)
            attr = f' data-v="{esc(v)}"' if shown != esc(v) else ""
            if len(str(v)) > 24:
                attr += f' title="{esc(v)}"'
            tds.append(f'<td class="k-{_kcls(c)}{" core" if c in core else ""}"{attr}>{shown}</td>')
        body.append(f"<tr{attrs}>{''.join(tds)}</tr>")
    return f'<table class="sortable"><thead><tr>{th}</tr></thead><tbody>{"".join(body)}</tbody></table>'


def _kcls(c: str) -> str:
    return {HUMAN: "human", CALC: "calc", COLLECT: "collect", IDENT: "ident"}.get(column_kind(c), "unclassified")


# 채점일은 candidates.csv에 없다 — 종목 표(sheet_export)에서 티커로 붙인다. 판정·투자점수가 사람 값이라
# 그 나이(「n일 전 · 사람」)를 옆에 보이지 않으면 오래된 판단이 지금 값처럼 보인다(설계 §2-3 · 리뷰 P2, 2026-09-30).
QUEUE_COLS = ["티커", "종목명", "구분", "태그", "판정", "투자점수", "채점일", "매력도", "건전성v2등급", "킬상태",
              "관심신호", "52주낙폭%", "50일선%", "200일선%", "P/S백분위", "P/E백분위", "기준종가",
              "최근종가",   # N10(2026-10-19) 가격전용 행의 레포 일별 시세 — 이전 회차 candidates.csv에는 없어 빈칸으로 보인다
              "컨센서스목표주가"]


def queue_rows(got: dict[str, Input]) -> list[dict]:
    """큐 행 — candidates 원행에 종목 표의 채점일을 티커로 붙인 것. 종목 표에 없는 티커는 빈 값(미채점)."""
    scored = {r["티커"]: r.get("채점일", "") for r in got["sheet_export"].rows}
    return [dict(r, 채점일=scored.get(r["티커"], "")) for r in got["candidates"].rows]


def render_queue(got, today) -> str:
    cand = got["candidates"]
    kill_by: dict[str, dict[str, int]] = {}
    for r in got["kill_status"].rows:
        kill_by.setdefault(r["ticker"], {}).setdefault(r["status"], 0)
        kill_by[r["ticker"]][r["status"]] += 1
    markets = sorted({r["구분"] for r in cand.rows})

    def attrs(r):
        return (f' data-market="{esc(r["구분"])}" data-tags="{esc(" ".join(tag_axes(r.get("태그", ""))))}"')

    rows = queue_rows(got)

    def cell(c, r):
        v = r.get(c, "")
        if c == "채점일":
            return human_age_cell(v, today)
        if c == "킬상태" and r["티커"] in kill_by:
            detail = " · ".join(f"{k} {n}" for k, n in sorted(kill_by[r["티커"]].items()))
            return f'{esc(v) or "—"} <span class="muted">({esc(detail)})</span>'
        return esc(v)

    opts = "".join(f'<option value="{esc(mk)}">{esc(mk)}</option>' for mk in markets)
    chips = "".join(f'<button type="button" class="tagchip" data-tag="{a}" aria-pressed="false">{a}</button>'
                    for a in TAG_AXES + ["기타"])
    return render_template(
        "queue",
        asof=esc(cand.asof), age=age_text(cand.asof, today),
        stale='<span class="badge stale">낡음</span>' if is_stale(cand.asof, today) else "",
        market_options=opts, tag_chips=chips,
        table=table(rows, QUEUE_COLS, core=set(QUEUE_COLS), row_attrs=attrs, cell=cell),
        count=f'<span data-measure="queue.n">{len(tickers(cand.rows, "티커"))}</span>',
    )


STOCK_CORE = ["티커", "종목명", "판정", "투자점수", "매력도", "채점일", "건전성v2등급", "킬상태",
              "가격일", "기준종가", "50일선괴리", "현재가여력", "PER", "PBR", "ROE", "영업이익률", "기준선충족"]

# 나란히 표(2026-10-15 N2) — 선택 입력이다. 없음 · 빈 파일 · 열 부족이면 5열 모두 「—」이고 빌드는 성공한다.
LINEUP_FILE = "ops/quant/fundamentals_lineup.csv"
LINEUP_COLS = ["PER", "PBR", "ROE", "영업이익률", "기준선충족"]


def load_lineup(root: Path) -> dict[str, dict] | None:
    """fundamentals_lineup.csv를 티커로 묶는다. 없음 · 못 읽음 · 필수 열 부족이면 None."""
    rows = _soft_csv(root / LINEUP_FILE)
    if not rows or any(c not in rows[0] for c in ["티커", "기준선상태", *LINEUP_COLS]):
        return None
    return {r["티커"].strip(): r for r in rows if r.get("티커", "").strip()}


def render_priceonly(rows: list[dict] | None, prices: dict[str, Input | None], why: dict[str, str],
                     today: date) -> str:
    """종목 탭 둘째 표 — 가격전용 관심종목(SEC 채점 밖). 새 탭이 아니라 종목 탭 안의 절이다."""
    if rows is None:
        return ('<h3>가격전용 관심종목 — <span class="f-miss">입력 없음</span></h3>'
                f'<p class="muted"><code>{esc(OPTIONAL_INPUTS["priceonly"]["path"])}</code>을 못 읽어 「—」로 둔다</p>')
    dp = prices.get("daily_prices")
    if dp is not None:
        src = (f'<code>{esc(dp.path)}</code> · 가격일 최대 {esc(dp.asof)} · {age_text(dp.asof, today)} · 수집'
               + ('<span class="badge stale">낡음</span>' if is_stale(dp.asof, today) else ""))
    else:
        src = (f'<code>{esc(PRICE_INPUTS["daily_prices"]["path"])}</code> · <span class="f-miss">입력 없음</span> '
               f'({esc(why.get("daily_prices", ""))})')
    lh = prices.get("long_history")
    hist = (f'이동평균·낙폭은 <code>{esc(lh.path)}</code>(마지막 {esc(lh.asof)}) 종가로 계산 — 관측이 모자라면 비운다'
            if lh is not None else "시세 이력이 없어 이동평균·낙폭은 비운다")

    def attrs(r):
        return f' data-market="{esc(r["_market"])}"' + (' class="is-stale"' if r["_stale"] else "")

    def cell(c, r):
        v = r.get(c, "")
        if c == "가격일" and v:
            d = parse_date(v)
            badge = '<span class="badge stale">낡음</span>' if (r["_stale"] or is_stale(d, today)) else ""
            return f'{esc(v)} <span class="age">{age_text(d, today)}</span>{badge}'
        if c == "심층분석일":
            return human_age_cell(v, today)
        if c == "티커":
            return tk_cell(v)
        return esc(v) if v != "" else "—"

    n = len({r["티커"] for r in rows})
    return (f'<h3>가격전용 관심종목 — <span data-measure="priceonly.rows">{n}</span>종목 · 시세만 보는 종목(SEC 채점 밖)</h3>'
            f'<p class="asof">{src} · 명단 <code>{esc(OPTIONAL_INPUTS["priceonly"]["path"])}</code>({COPY_NOTE})</p>'
            f'<p class="muted">{hist}. 통화가 섞여 있어 종가끼리는 비교하지 않는다.</p>'
            f'<div class="scroll" id="priceonly-table">{table(rows, PO_COLS, core=PO_CORE, row_attrs=attrs, cell=cell)}</div>')


def _link(web: str | None, rel: str, label: str) -> str:
    """레포 파일 링크. 주소를 모르면 경로만 글자로 — 지어낸 주소를 만들지 않는다."""
    if not web:
        return f"<code>{esc(rel)}</code>"
    return (f'<a href="{esc(web)}/blob/main/{esc(urllib.parse.quote(rel))}" target="_blank" rel="noopener">'
            f"{esc(label)}</a>")


def _ext(url: str, label: str) -> str:
    u = (url or "").strip()
    return f'<a href="{esc(u)}" target="_blank" rel="noopener noreferrer">{esc(label)}</a>' if u.startswith("https://") else esc(label)


def _sec(title: str, src: str, body: str, n: int | None) -> str:
    count = "" if n is None else f' <span class="muted">· {n}건</span>'
    inner = body if body else '<p class="muted d-none">이 종목 행 없음</p>'
    return f'<section class="d-sec"><h4>{esc(title)}{count}</h4><p class="d-src">{src}</p>{inner}</section>'


def _mini(rows: list[list[str]], head: list[str]) -> str:
    th = "".join(f"<th>{esc(h)}</th>" for h in head)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="scroll"><table class="mini"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


def detail_counts(t: str, got, opt, det) -> dict[str, int | None]:
    """상세 각 절의 행 수 — 화면과 data/detail.json이 같은 값을 쓴다. 입력이 없으면 None."""
    di = opt.get("deep_index")
    return {
        "kill": sum(1 for r in got["kill_status"].rows if r["ticker"] == t),
        "health": sum(1 for r in got["health"].rows if r["ticker"] == t),
        "quality": (len(det["quality_approved"].get(t, [])) + (1 if t in det["quality_draft"] else 0))
        if (det["present"]["quality_approved"] or det["present"]["quality_draft"]) else None,
        "deep": sum(1 for r in di.rows if r.get("ticker", "").strip() == t) if di is not None else None,
        "street": len(det["street"].get(t, [])) if det["present"]["street"] else None,
        "ir": len(det["ir"].get(t, [])) if det["present"]["ir"] else None,
    }


def render_detail(t: str, head: dict, got, opt, det, web: str | None, today: date) -> str:
    """한 종목의 상세(템플릿 안에 숨겨 두고 대화상자가 꺼내 보인다)."""
    n = detail_counts(t, got, opt, det)
    facts = "".join(f"<div><dt>{esc(k)}</dt><dd>{v}</dd></div>" for k, v in head.items() if v not in ("", None))
    kill = [r for r in got["kill_status"].rows if r["ticker"] == t]
    secs = [_sec("킬 기준", f'<code>{esc(got["kill_status"].path)}</code> · 계산(kill_check.py) · '
                 f'{esc(KILL_DATE_NOTE)}',
                 _mini([[esc(r["id"]), esc(r["kind"]), esc(r["status"]), esc(r.get("metric", "")),
                         esc(r.get("detail", ""))] for r in kill], ["id", "종류", "상태", "지표", "값"]) if kill else "",
                 n["kill"])]
    hr = [r for r in got["health"].rows if r["ticker"] == t]
    secs.append(_sec("건전성 v2 근거", f'<code>{esc(got["health"].path)}</code> · 계산(health_score.py) · asof는 재무 기준일',
                     _mini([[esc(r["grade_v2"]), esc(r["health_v2"]), esc(r["asof"]), esc(r.get("n_items", "")),
                             esc(r.get("basis", "")), esc(r.get("note", ""))] for r in hr],
                           ["등급", "점수", "재무 기준일", "항목", "근거", "메모"]) if hr else "", n["health"]))
    qa, qd = det["quality_approved"].get(t, []), det["quality_draft"].get(t)
    qbody = ""
    if qa:
        qbody += _mini([[esc(r.get("quality", "")), human_age_cell(r.get("approved_on", ""), today),
                         esc(r.get("axes", "")), esc(r.get("verdict", ""))] for r in qa],
                       ["사업질", "승인일", "6축", "판정"])
    if qd:
        qbody += (f'<p class="d-note">초안 · {esc(qd.get("status", ""))} · {esc(qd.get("drafted_on", ""))} — '
                  f'{esc(str(qd.get("summary", ""))[:400])} · {_link(web, qd["_path"], "초안 파일")}</p>')
    secs.append(_sec("사업질", f'<code>{esc(DETAIL_FILES["quality_approved"])}</code>(사람 승인) · '
                     f'<code>{esc(DETAIL_FILES["quality_dir"])}/</code>(초안 — 점수 아님)', qbody, n["quality"]))
    di = opt.get("deep_index")
    deep = [r for r in di.rows if r.get("ticker", "").strip() == t] if di is not None else []
    drows = []
    for r in deep:
        f = (r.get("file") or "").strip()
        fl = (_link(web, f'{DETAIL_FILES["deep_dir"]}/{f}', f) if f in det["deep_files"]
              else (f'{esc(f)} <span class="muted">(레포에 없음 — 기기 보관)</span>' if f else "—"))
        drows.append([human_age_cell(r.get("analyzed_on", ""), today), esc(r.get("skill_score", "")),
                      esc(r.get("skill_verdict", "")), fl, esc(r.get("note", ""))])
    secs.append(_sec("심층분석", f'<code>{esc(OPTIONAL_INPUTS["deep_index"]["path"])}</code>({COPY_NOTE}) · 보고서는 '
                     f'<code>{esc(DETAIL_FILES["deep_dir"])}/</code>',
                     _mini(drows, ["분석일", "스킬점수", "판정", "보고서", "메모"]) if drows else "", n["deep"]))
    st = det["street"].get(t, [])
    secs.append(_sec("월가 대조 스냅샷", f'<code>{esc(DETAIL_FILES["street_dir"])}/</code> · 수집(세션 검색 스냅샷 · 등급은 출처 신뢰도)',
                     _mini([[esc(r.get("collected_on", "")), esc(r.get("kind", "")), esc(r.get("source_name", "")),
                             esc(r.get("item_date", "")), _ext(r.get("source_url", ""), r.get("item", "")),
                             esc(f'{r.get("value", "")} {r.get("unit", "")}'.strip()), esc(r.get("source_grade", ""))]
                            for r in st], ["수집일", "종류", "출처", "날짜", "항목", "값", "등급"]) if st else "",
                     n["street"]))
    ir = det["ir"].get(t, [])
    irows = []
    for r in ir:
        f = (r.get("file") or "").strip()
        doc = _link(web, f"ops/ir/{f}", f) if f else f'<span class="muted">{esc(r.get("status", ""))}</span>'
        irows.append([esc(r.get("doc_type", "")), esc(r.get("period", "")), esc(r.get("filed", "")), doc,
                      _ext(r.get("source_url", ""), "원천"), esc(r.get("fetched_on", ""))])
    secs.append(_sec("공시 원문", f'<code>{esc(DETAIL_FILES["ir"])}</code> · 수집(collect-ir) · 원문은 .txt.gz',
                     _mini(irows, ["종류", "기간", "제출일", "파일", "원천", "받은 날"]) if irows else "", n["ir"]))
    return (f'<template id="d-{esc(t)}"><article class="detail"><header class="d-head"><h3>{esc(t)} '
            f'<span class="muted">{esc(head.get("종목명", ""))}</span></h3><dl class="d-facts">{facts}</dl></header>'
            + "".join(secs) + "</article></template>")


def render_details(got, opt, det, po_rows, web, today) -> tuple[str, dict]:
    """종목 탭 두 표의 모든 티커 상세 + data/detail.json용 행 수."""
    out, counts = [], {}
    for r in got["sheet_export"].rows:
        t = r["티커"]
        head = {"종목명": r.get("종목명", ""), "구분": "SEC 채점", "섹터": esc(r.get("섹터", "")),
                "기준종가": esc(r.get("기준종가", "")), "가격일": esc(r.get("가격일", "")),
                "판정": esc(r.get("판정", "")), "투자점수": esc(r.get("투자점수", "")),
                "채점일": human_age_cell(r.get("채점일", ""), today), "건전성v2": esc(r.get("건전성v2등급", "")),
                "킬상태": esc(r.get("킬상태", "")), "코어상태": esc(r.get("코어상태", ""))}
        out.append(render_detail(t, head, got, opt, det, web, today))
        counts[t] = detail_counts(t, got, opt, det)
    for r in po_rows or []:
        t = r["티커"]
        if t in counts:
            continue
        head = {"종목명": r["종목명"], "구분": "가격전용", "시장": esc(r["시장"]),
                "종가": esc(f'{r["종가"]} {r["통화"]}'.strip()), "가격일": esc(r["가격일"]),
                "바구니": esc(r["바구니"])}
        out.append(render_detail(t, head, got, opt, det, web, today))
        counts[t] = detail_counts(t, got, opt, det)
    return "".join(out), counts


def tk_cell(t: str) -> str:
    """티커 칸 — 누르면 상세가 열린다. 정렬·검색은 글자(data-v)로 그대로 된다."""
    return f'<button type="button" class="tk" data-t="{esc(t)}" aria-haspopup="dialog">{esc(t)}</button>'


def lineup_rows(sx_rows: list[dict], lineup: dict[str, dict] | None) -> list[dict]:
    """종목 표 행에 나란히 표 5열(+기준선상태 · 주가일)을 티커로 붙인다. 없으면 빈 값 — 화면은 「—」."""
    out = []
    for r in sx_rows:
        li = (lineup or {}).get(r.get("티커", "").strip(), {})
        out.append(dict(r, **{c: li.get(c, "") for c in LINEUP_COLS}, 기준선상태=li.get("기준선상태", ""),
                        나란히주가일=li.get("주가일", "")))
    return out


LINEUP_EXTRA = ["기준선상태", "나란히주가일"]   # 화면 열은 아니지만 stocks.json 행에는 실린다(스냅샷이 화면과 같은 값을 갖게)


def lineup_asof(lineup: dict[str, dict] | None) -> date | None:
    """나란히 표 주가일 최대 — 시트 가격일과 따로 보이기 위해."""
    ds = [d for d in (parse_date(r.get("주가일")) for r in (lineup or {}).values()) if d]
    return max(ds) if ds else None


def render_stocks(got, today, priceonly: str = "", details: str = "", lineup: dict[str, dict] | None = None) -> str:
    sx = got["sheet_export"]
    cols = sx.header + [c for c in LINEUP_COLS if c not in sx.header]
    rows = lineup_rows(sx.rows, lineup)

    def cell(c, r):
        v = r.get(c, "")
        if c in LINEUP_COLS:
            if not v.strip():
                return "—"
            px = parse_date(r.get("나란히주가일"))
            if c in ("PER", "PBR") and is_stale(px, today):   # 가격이 낡은 배수는 값 옆에 날짜를 보인다
                return f'{esc(v)} <span class="badge stale" title="나란히 표 주가일 {esc(px)}">낡음 {esc(px)}</span>'
            if c == "기준선충족" and r.get("기준선상태"):
                return f'{esc(v)} <span class="muted">({esc(r["기준선상태"])})</span>'
            return esc(v)
        if c == "채점일":
            return human_age_cell(v, today)
        if c == "티커" and details:
            return tk_cell(v)
        return esc(v)

    unclassified = [c for c in cols if column_kind(c) == UNCLASSIFIED]
    la = lineup_asof(lineup)
    lineup_stale = '' if la is None or not is_stale(la, today) else ' <span class="badge stale">낡음</span>'
    lineup_note = ("" if lineup is None else
                   f'<p class="asof">나란히 표 열(PER · PBR · ROE · 영업이익률 · 기준선충족) · <code>{esc(LINEUP_FILE)}</code> · '
                   f'주가일 최대 {esc(la) if la else "불명"}{(" · " + age_text(la, today)) if la else ""} · 계산{lineup_stale}'
                   f' — 시트 가격일과 다를 수 있다</p>')
    note = lineup_note + ((f'<p class="warn">⚠ 미분류 열 {len(unclassified)}개: {esc(" · ".join(unclassified))} — '
            f'COLUMN_KIND에 근거와 함께 넣을 때까지 「미분류」로 보인다</p>') if unclassified else "")
    return render_template(
        "stocks",
        asof=esc(sx.asof), age=age_text(sx.asof, today),
        stale='<span class="badge stale">낡음</span>' if is_stale(sx.asof, today) else "",
        count=f'<span data-measure="universe.n">{len(tickers(sx.rows, "티커"))}</span>',
        ncols=str(len(cols)), unclassified=note,
        table=table(rows, cols, core=set(STOCK_CORE), cell=cell),
        priceonly=priceonly,
        details=details,
    )


ROUTINE_COLS = ["이름", "주기", "마지막_실행", "경과일", "다음_예정", "상태", "증거"]

# 결정함 결과(W2-2 · 2026-10-08) — 시트 「결정함」 탭이 Drive로 내보낸 것의 레포 사본. **결과만** 보인다(입력 폼 없음 · 설계 §4).
# 선택 입력이다 — 없거나 머리글이 다르면 그 절이 「아직 없음」이고 빌드는 성공한다.
INBOX_PATH = "ops/ledgers/decision_inbox.csv"
INBOX_HEADER_V1 = ["proposed_on", "source", "ticker", "kind", "proposal", "evidence_path", "decision", "decided_on", "note"]
INBOX_HEADER = INBOX_HEADER_V1 + ["confidence", "expected"]   # v2(R-4) — 새 두 열은 표시하지 않는다(옛 9열도 읽는다)
INBOX_DECISIONS = ("승인", "기각", "보류")
INBOX_KEYS = {"승인": "approved", "기각": "rejected", "보류": "deferred"}   # 측정값 열쇠는 영문 · 「held」는 퍼널 보유 단계 전용이라 쓰지 않는다
INBOX_SHOW = 10
INBOX_COLS = ["decided_on", "decision", "ticker", "kind", "proposal", "note"]


def load_inbox(root: Path) -> list[dict] | None:
    """결정함 사본 — 없거나 · 못 읽거나 · 머리글이 INBOX_HEADER(v2)도 INBOX_HEADER_V1(옛 9열)도 아니면 None(그 절은 「아직 없음」)."""
    p = root / INBOX_PATH
    rows = _soft_csv(p)
    if rows is None:
        return None
    try:
        head = next(csv.reader(io.StringIO(p.read_bytes().decode("utf-8-sig"))), [])
    except UnicodeDecodeError:
        return None
    return rows if [h.strip() for h in head] in (INBOX_HEADER, INBOX_HEADER_V1) else None


def inbox_measures(rows: list[dict] | None) -> dict[str, int]:
    if rows is None:
        return {}
    done = [r for r in rows if r["decision"].strip() in INBOX_DECISIONS]
    return {"inbox.rows": len(rows), "inbox.done": len(done),
            "inbox.pending": sum(1 for r in rows if not r["decision"].strip()),
            **{f"inbox.{INBOX_KEYS[d]}": sum(1 for r in done if r["decision"].strip() == d) for d in INBOX_DECISIONS}}


def inbox_recent(rows: list[dict] | None) -> list[dict]:
    done = [r for r in (rows or []) if r["decision"].strip() in INBOX_DECISIONS]
    done.sort(key=lambda r: r["decided_on"], reverse=True)
    return [{c: r[c] for c in INBOX_COLS} for r in done[:INBOX_SHOW]]


def render_inbox(rows: list[dict] | None, m: dict[str, int]) -> str:
    if rows is None:
        return ('<p class="asof">' + esc(INBOX_PATH) + ' 없음 — 시트 「결정함」 탭을 Drive로 내보내고 06에 받은 뒤 '
                'backup-ledgers로 가져오면 여기에 결과가 보인다</p>')
    labels = [("done", "처리"), ("pending", "대기")] + [(INBOX_KEYS[d], d) for d in INBOX_DECISIONS]
    counts = " · ".join(measure_span(f"inbox.{k}", m, lbl) for k, lbl in labels)
    recent = inbox_recent(rows)
    body = "".join("<tr>" + "".join(f"<td>{esc(r[c] or '—')}</td>" for c in INBOX_COLS) + "</tr>" for r in recent)
    table_html = ('<div class="scroll"><table><thead><tr>' + "".join(f"<th>{esc(c)}</th>" for c in INBOX_COLS)
                  + f"</tr></thead><tbody>{body}</tbody></table></div>") if recent else "<p>처리한 행 없음</p>"
    return (f'<span id="ops-inbox"></span><p class="asof">{esc(INBOX_PATH)}(기기 06 사본 · {COPY_NOTE}) — 사람이 시트에서 고른 결과만 보인다. '
            f'고르는 곳은 시트 「결정함」 탭이다</p><p>{counts}</p>'
            + table_html)


def render_ops(got, m, today, inbox: list[dict] | None = None) -> str:
    lh = got["loop_health"]
    rows = "".join(
        f'<tr class="st-{esc(r.get("상태"))}">' + "".join(
            f'<td>{esc(r.get(c) if r.get(c) is not None else "—")}</td>' for c in ROUTINE_COLS) + "</tr>"
        for r in lh.data.get("루틴", []))
    head = "".join(f"<th>{esc(c)}</th>" for c in ROUTINE_COLS)
    unk = "".join(f'<li><b>{esc(x.get("id"))}</b> {esc(x.get("상태"))} — 안 온 것: '
                  f'{esc(" · ".join(x.get("안_온_것", [])))}</li>' for x in lh.data.get("확인불가", []))
    rs = got["run_summary"]
    died = "".join(f"<li><code>{esc(x)}</code></li>" for x in rs.data.get("died_layers", []))
    ng = "".join(f"<li><code>{esc(k)}</code> {esc(v)}</li>" for k, v in sorted(rs.data.get("ng_layers", {}).items()))
    pipe = " · ".join(measure_span(f"pipeline.{k}", m, k) for k in ("steps", "ran", "skipped", "ok", "ng", "died"))
    return render_template(
        "ops",
        lh_asof=esc(lh.asof), lh_age=age_text(lh.asof, today),
        lh_stale='<span class="badge stale">낡음</span>' if is_stale(lh.asof, today) else "",
        routine_head=head, routine_rows=rows, unknown=unk or "<li>없음</li>",
        rs_asof=esc(rs.asof), rs_age=age_text(rs.asof, today),
        rs_stale='<span class="badge stale">낡음</span>' if is_stale(rs.asof, today) else "",
        pipeline=pipe, died=died or "<li>없음</li>", ng=ng or "<li>없음</li>",
        inbox=render_inbox(inbox, m),
    )


# ── 「오늘」 탭 (2026-10-10) — 종목별 조건 카드의 상태만 보인다 ──────────────────
# 입력은 tools/condition_cards.py 산출 두 개와 컨센서스 스냅샷(신선도 띠 · 낡음 판정). 전부 선택 입력이다 —
# 없으면 그 블록이 「입력 없음」이고 빌드는 성공한다. 집계(충족 n/m · 확인 불가 · 구간 · 점검)는 condition_cards의
# summarize · entry_text를 그대로 부른다 — 화면과 알림이 같은 숫자를 보게(두 벌 금지).
# 문구는 상태 어휘만 쓴다. 패널 글자 전체를 notify_signals 금칙어(상태 구절만 지움)로 검사해 걸리면 빌드 실패.
TODAY_FILES = {"cards": "ops/quant/condition_cards.csv", "signals": "ops/quant/today_signals.csv",
               "consensus": "ops/quant/analyst_consensus.csv"}
TODAY_NOTE = "조건은 세션 제안 기본값 — condition_overrides로 바꿀 수 있음"
TODAY_ENTRY = [("A1", "A1 밸류(이력)"), ("A2", "A2 밸류(컨센서스)"), ("A3", "A3 가격 위치"), ("A4", "A4 건전성"), ("A5", "A5 논지(킬)")]
TODAY_MARK = {"충족": ("●", "met"), "미충족": ("○", "not"), "확인 불가": ("?", "unk"), "해당 없음": ("–", "na")}
TODAY_CHANGE_CLS = {"새로 충족": "met", "해제": "off", "이익실현 구간 도달": "zone", "이익실현 구간 이탈": "off",
                    "점검 사유 발생": "check"}
# 블록마다 기대는 입력 — 하나라도 STALE_DAYS 넘게 낡으면 그 블록 제목에 「입력 낡음」
TODAY_DEPENDS = {"signals": ("cards",), "entry": ("cards", "candidates", "consensus", "kill_status"),
                 "profit": ("cards", "candidates", "consensus"), "check": ("cards", "kill_status")}


def _cc():
    spec = importlib.util.spec_from_file_location("condition_cards", REPO / "tools" / "condition_cards.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("condition_cards", mod)
    spec.loader.exec_module(mod)
    return mod


def load_today(root: Path) -> dict:
    """→ {cards: [행] | None, signals: [행] | None, consensus_asof: date | None, cards_asof: date | None}.
    today_signals는 머리글만 있어도 정상(바뀐 것 0행)이다."""
    cards = _soft_csv(root / TODAY_FILES["cards"])
    signals = _soft_csv(root / TODAY_FILES["signals"])
    cons = _soft_csv(root / TODAY_FILES["consensus"])
    cdates = [d for d in (parse_date(r.get("collected_on")) for r in cons or []) if d]
    adates = [d for d in (parse_date(r.get("asof")) for r in cards or []) if d]
    return {"cards": cards or None, "signals": signals, "consensus_asof": max(cdates) if cdates else None,
            "cards_asof": max(adates) if adates else None}


def today_asofs(got: dict[str, Input], td: dict) -> dict[str, date | None]:
    return {"cards": td["cards_asof"], "candidates": got["candidates"].asof, "consensus": td["consensus_asof"],
            "kill_status": got["kill_status"].asof}


def today_measures(td: dict, inbox_m: dict[str, int]) -> dict[str, int]:
    if td["cards"] is None:
        return {}
    S = _cc().summarize(td["cards"])
    m = {"today.signals": len(td["signals"] or []),
         "today.sec.n": sum(1 for s in S.values() if s["kind"] == "SEC"),
         "today.po.n": sum(1 for s in S.values() if s["kind"] != "SEC"),
         "today.zone": sum(1 for s in S.values() if s["zone"]),
         "today.check": sum(1 for s in S.values() if s["checks"]),
         "today.unk.sec": sum(1 for s in S.values() if s["kind"] == "SEC" and s["unk"]),
         "today.unk.po": sum(1 for s in S.values() if s["kind"] != "SEC" and s["unk"])}
    if "inbox.pending" in inbox_m:
        m["today.inbox.pending"] = inbox_m["inbox.pending"]
    return m


def _stale_badge(block: str, asofs: dict[str, date | None], today: date) -> str:
    old = [k for k in TODAY_DEPENDS[block] if asofs.get(k) is None or is_stale(asofs[k], today)]
    if not old:
        return ""
    return f' <span class="badge stale" title="{esc(" · ".join(old))}">입력 낡음</span>'


def _tsrc(path: str, asof: date | None, today: date, tail: str = "") -> str:
    when = f" · 기준일 {esc(asof)} · {age_text(asof, today)}" if asof else " · 기준일 불명"
    return f'<div class="t-src"><code>{esc(path)}</code>{when}{tail}</div>'


def entry_table(cards: list[dict], kind: str) -> str:
    cc = _cc()
    S = cc.summarize(cards)
    by = {(r["티커"], r["조건ID"]): r for r in cards}
    ts = sorted((t for t, s in S.items() if (s["kind"] == "SEC") == (kind == "SEC")),
                key=lambda t: (-S[t]["met"], S[t]["unk"], t))
    head = "".join(f"<th>{esc(h)}</th>" for h in ["티커", "종목명", "충족", "확인 불가"] + [lbl for _, lbl in TODAY_ENTRY]
                   + ["다음 실적"])
    # 종목 단위 열(condition_cards.EARNINGS_COLS) — 어느 조건 행이든 같은 값이라 첫 행에서 읽는다
    nxt = {}
    for r in cards:
        nxt.setdefault(r["티커"], (r.get("next_earnings") or "", r.get("earnings_note") or ""))
    body = []
    for t in ts:
        s = S[t]
        cells = []
        for cid, _ in TODAY_ENTRY:
            r = by.get((t, cid)) or {}
            mark, cls = TODAY_MARK.get(r.get("상태", ""), ("—", "na"))
            cells.append(f'<td class="st st-{cls}" data-v="{esc(r.get("상태", ""))}" '
                         f'title="{esc(r.get("상태", ""))} · {esc(r.get("근거값", ""))} · 기준 {esc(r.get("기준", ""))}">{mark}</td>')
        ne, note = nxt.get(t, ("", ""))
        cells.append(f'<td data-v="{esc(ne)}" title="{esc(note or "실적 브리프 없음")}">{esc(ne or "—")}</td>')
        body.append(f'<tr data-t="{esc(t)}"><td>{esc(t)}</td><td>{esc(s["name"])}</td>'
                    f'<td data-v="{s["met"]}"><b>{s["met"]}/{s["m"]}</b></td><td>{s["unk"]}</td>{"".join(cells)}</tr>')
    return (f'<div class="scroll"><table class="sortable"><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def render_today(got: dict[str, Input], td: dict, m: dict[str, int], today: date) -> str:
    asofs = today_asofs(got, td)
    cpath = TODAY_FILES["cards"]
    band_extra = [("cards", "조건 카드", cpath, td["cards_asof"]),
                  ("consensus", "컨센서스", TODAY_FILES["consensus"], td["consensus_asof"])]
    band = freshness_band(got, [], today, keys=("candidates", "kill_status"), extra=band_extra)
    title = (f'<h2>오늘 — 조건 상태 <span class="muted" style="font-weight:400">기준일 {esc(td["cards_asof"] or "불명")}</span></h2>')
    if td["cards"] is None:
        return (title + band + f'<div class="blk"><h3>조건 카드 — <span class="f-miss">입력 없음</span></h3>'
                f'<div class="t-src"><code>{esc(cpath)}</code> 없음 — tools/condition_cards.py가 아직 안 돌았다'
                ' (run-pipeline 「레포에 커밋」 단계)</div></div>')
    cc = _cc()
    cards = td["cards"]
    S = cc.summarize(cards)
    srcs = {r.get("기준출처", "") for r in cards} - {""}
    note = TODAY_NOTE
    if "사람 확정" in srcs:
        note = "기본값은 사람 확정(condition_defaults.json) — 종목별로는 condition_overrides로 바꿀 수 있음"
    n_over = len({r["티커"] for r in cards if r.get("기준출처") == "사람 덮어쓰기"})
    note += (f" · 사람 덮어쓰기 {n_over}종목" if n_over else "") + " · 상태만 보인다(지시 아님) · 확인 불가는 충족으로 세지 않는다"

    # ② 오늘 바뀐 신호 — 상단 고정
    sig = td["signals"] or []
    prev = next((r.get("직전asof") for r in sig if r.get("직전asof")), "")
    if sig:
        rows = "".join(
            f'<tr><td>{esc(r["티커"])}</td><td>{esc(r.get("종목명", ""))}</td>'
            f'<td><span class="sg sg-{TODAY_CHANGE_CLS.get(r.get("변화", ""), "off")}">{esc(r.get("변화", ""))}</span></td>'
            f'<td>{esc(r.get("조건ID", ""))} {esc(r.get("조건", ""))}</td>'
            f'<td>{esc(r.get("직전상태") or "없음")} → {esc(r.get("상태", ""))}</td>'
            f'<td title="{esc(r.get("근거값", ""))}">{esc(r.get("요약", ""))}</td></tr>' for r in sig)
        sig_body = ('<div class="scroll"><table><thead><tr><th>티커</th><th>종목명</th><th>변화</th><th>조건</th>'
                    f'<th>직전 → 지금</th><th>요약</th></tr></thead><tbody>{rows}</tbody></table></div>')
    else:
        sig_body = '<p class="d-none muted">직전 회차 대비 바뀐 것 없음 — 직전 카드가 없던 첫 회차(기준선)도 0행이다</p>'
    blk_sig = (f'<div class="blk pinned" id="today-signals"><h3>오늘 바뀐 신호 '
               f'<b data-measure="today.signals">{m["today.signals"]}</b>{_stale_badge("signals", asofs, today)}</h3>'
               + _tsrc(TODAY_FILES["signals"], td["cards_asof"], today, f" · 직전 {esc(prev)}" if prev else "") + sig_body + "</div>")

    # ③ 진입 조건표 — SEC · 가격전용 두 표
    legend = " · 정렬: 충족 수 → 확인 불가 적은 순 · ● 충족 ○ 미충족 ? 확인 불가 – 해당 없음"
    st_e = _stale_badge("entry", asofs, today)
    blk_sec = (f'<div class="blk"><h3>진입 조건 — SEC <b data-measure="today.sec.n">{m["today.sec.n"]}</b>종목{st_e}</h3>'
               + _tsrc(cpath, td["cards_asof"], today, legend + f' · 확인 불가가 있는 종목 <b data-measure="today.unk.sec">{m["today.unk.sec"]}</b>')
               + entry_table(cards, "SEC") + "</div>")
    blk_po = (f'<div class="blk"><h3>진입 조건 — 가격전용 <b data-measure="today.po.n">{m["today.po.n"]}</b>종목{st_e}</h3>'
              + _tsrc(cpath, td["cards_asof"], today, " · 재무 조건(A1 · A4)은 해당 없음 · 분모에서 뺀다"
                      + f' · 확인 불가가 있는 종목 <b data-measure="today.unk.po">{m["today.unk.po"]}</b>')
              + entry_table(cards, "가격전용") + "</div>")

    # ④ 이익실현 구간 · ⑤ 논지 점검
    def lines(group: str, pick) -> str:
        out = []
        for t in sorted(t for t, s in S.items() if pick(s)):
            hits = [r for r in cards if r["티커"] == t and r["묶음"] == group and r["상태"] == "충족"]
            out.append(f'<li><b>{esc(t)}</b> {esc(S[t]["name"])} — '
                       + " · ".join(f'{esc(r["조건ID"])} {esc(r["근거값"])}' for r in hits) + "</li>")
        return f'<ul class="plain">{"".join(out)}</ul>' if out else '<p class="d-none muted">없음</p>'

    blk_profit = (f'<div class="blk" id="today-zone"><h3>이익실현 구간 도달 <b data-measure="today.zone">{m["today.zone"]}</b>'
                  f'{_stale_badge("profit", asofs, today)}</h3>'
                  + _tsrc(cpath, td["cards_asof"], today, " · B1~B3 중 하나라도 충족 · 구간 표시만")
                  + lines("이익실현 구간", lambda s: s["zone"]) + "</div>")
    pend = (f'<b data-measure="today.inbox.pending">{m["today.inbox.pending"]}</b>' if "today.inbox.pending" in m
            else '<b class="f-na">—</b>')
    blk_check = (f'<div class="blk" id="today-check"><h3>논지 점검 필요 <b data-measure="today.check">{m["today.check"]}</b> · 결정함 대기 {pend}'
                 f'{_stale_badge("check", asofs, today)}</h3>'
                 + _tsrc(cpath, td["cards_asof"], today, f" · C1~C5 · 결정함 <code>{esc(INBOX_PATH)}</code>({COPY_NOTE})")
                 + lines("논지 점검", lambda s: s["checks"]) + "</div>")
    return (title + f'<p class="t-note" data-note="today.defaults">{esc(note)}</p>' + band + blk_sig + blk_sec + blk_po
            + f'<div class="two">{blk_profit}{blk_check}</div>')


# ── 시장별 모니터링 (N13 · 2026-10-15) ────────────────────────────────────────
# 「오늘」 탭 아래 구역 — 미국 · 일본 · 한국 · 중국 · 홍콩 시장마다 한 패널. 새로 계산하는 것은 없다:
# candidates.csv(가격 · 태그 · 킬상태) + 조건 카드(충족 수) + 본사 지역 대장 + 가격전용 대장(바구니)을 **그대로** 보인다.
# 정렬은 「먼저 볼 순서」다 — 충족 수 → 킬상태(발동 · 근접이 위) → 52주 낙폭 큰 순. 순위 · 지시가 아니다.
# 설계: docs/시장별모니터링_설계_20261014.md
MONITOR_PANELS = [("미국", ("US", "NASDAQ", "NYSE")), ("일본", ("TYO",)), ("한국", ("KRX", "KOSDAQ")),
                  ("중국", ("SHA", "SHE")), ("홍콩", ("HKG",))]
MONITOR_KILL_ORDER = {"발동": 0, "근접": 1, "판정불가": 2, "확인 대기": 3, "정성": 4, "미구조화": 5, "미발동": 6}
MONITOR_KILL_ICON = {"발동": ("◆", "fire"), "근접": ("◇", "near"), "미발동": ("✓", "ok")}
MONITOR_DRAWDOWN_FULL = 80.0     # 막대 가득 = 낙폭 80% (그보다 깊어도 가득)
HQ_FILE = "ops/ledgers/issuer_hq_region.csv"
# 리스크 단위(전략 설계 M1, 2026-10-15) — tools/risk_units.py 산출. 시세만으로 정해진 값이라 보유와 무관하다. 없으면 「—」(빌드는 성공)
RISK_UNITS_FILE = "ops/quant/risk_units.csv"
# 패널마다 열 너비를 같게 — 시장끼리 눈으로 맞대어 볼 수 있게
MONITOR_COLGROUP = ("<colgroup>" + "".join(f'<col style="width:{w}">' for w in
                    ("68px", "auto", "74px", "54px", "190px", "92px", "176px", "84px", "84px", "96px", "88px", "104px")) + "</colgroup>")


def load_risk_units(root: Path) -> dict[str, dict]:
    """{티커: risk_units.csv 행} — 파일이 없으면 빈 표(열은 「—」)."""
    rows = _soft_csv(root / RISK_UNITS_FILE) or []
    return {(r.get("ticker") or "").strip(): r for r in rows if (r.get("ticker") or "").strip()}


def load_hq_regions(root: Path) -> dict[str, str]:
    """{티커: 본사 지역} — 대장이 없으면 빈 표(라벨을 달지 않는다, 지어내지 않는다)."""
    rows = _soft_csv(root / HQ_FILE) or []
    return {(r.get("ticker") or "").strip(): (r.get("hq_region") or "").strip() for r in rows if (r.get("ticker") or "").strip()}


def _mm_num(v) -> float | None:
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def _mm_sort_key(r: dict, S: dict):
    s = S.get(r["티커"])
    dd = _mm_num(r.get("52주낙폭%"))
    return (-(s["met"] if s else -1), MONITOR_KILL_ORDER.get((r.get("킬상태") or "").strip(), 9),
            dd if dd is not None else 1.0, r["티커"])


def _mm_row(r: dict, panel: str, S: dict, hq: dict[str, str], today: date, ru: dict[str, dict] | None = None) -> str:
    t = r["티커"]
    s = S.get(t)
    ex = r["구분"]
    kind = ("채점됨" if ex == "US" else "가격만") if panel == "미국" else ex
    hqr = hq.get(t, "")
    same = hqr == panel or (hqr == "중국+홍콩" and panel in ("중국", "홍콩"))
    hq_lab = f' <span class="mm-hq" title="본사 지역 대장 기준">본사 {esc(hqr)}</span>' if hqr and not same else ""
    met = (f'<td data-v="{s["met"]}" title="진입 조건 충족 {s["met"]}/{s["m"]} · 확인 불가 {s["unk"]}">'
           f'<b>{s["met"]}/{s["m"]}</b></td>') if s else '<td data-v="-1" title="조건 카드에 없는 종목">—</td>'
    tags = "".join(f'<span class="tg tg-{esc(tag_axes(x)[0])}">{esc(x)}</span>'
                   for x in [x.strip() for x in (r.get("태그") or "").split("·")] if x) or "—"
    ks = (r.get("킬상태") or "").strip()
    if ks:
        ico, cls = MONITOR_KILL_ICON.get(ks, ("·", "na"))
        kill = f'<td data-v="{esc(ks)}"><span class="ki ki-{cls}" aria-hidden="true">{ico}</span> {esc(ks)}</td>'
    else:
        kill = '<td data-v="" title="가격전용 — 킬 규칙 없음" class="muted">—</td>'
    dd = _mm_num(r.get("52주낙폭%"))
    day = parse_date(r.get("가격일"))
    if dd is not None:
        w = min(abs(dd) / MONITOR_DRAWDOWN_FULL * 100, 100)
        bar = (f'<td data-v="{dd}"><span class="dd"><i style="width:{w:.0f}%"></i></span>'
               f'<span class="dd-n">{("0.0" if abs(dd) < 0.05 else f"{dd:+.1f}")}%</span></td>')
    else:
        bar = (f'<td data-v="" class="muted">{"가격 이력 없음" if day is None else "관측 부족"}</td>')

    def ma(k: str) -> str:
        v = _mm_num(r.get(k))
        if v is None:
            return '<td data-v="" class="muted">—</td>'
        return f'<td data-v="{v}" class="num">{"▲" if v >= 0 else "▼"} {abs(v):.1f}%</td>'

    u = (ru or {}).get(t)
    stop = _mm_num(u.get("stop2_pct")) if u else None
    if stop is None:
        stop_td = '<td data-v="" class="muted" title="리스크 단위 없음(시세 이력 부족 또는 입력 없음)">—</td>'
    else:
        st3 = _mm_num(u.get("stop3_pct"))
        tip = (f'ATR14 {esc(u.get("atr14_pct", ""))}% × 2 = {stop:.1f}%'
               + (f' · × 3 = {st3:.1f}%' if st3 is not None else "")
               + f' · 기준일 {esc(u.get("asof", ""))} · 시세만으로 잰 변동 폭(지시 아님)')
        stop_td = f'<td data-v="{stop}" class="num" title="{tip}">{stop:.1f}%</td>'
    tr = (u.get("trend") or "").strip() if u else ""
    trend_td = (f'<td data-v="{esc(tr)}" title="종가 · 50일선 · 200일선 배열(상승 · 하락 · 혼조)">{esc(tr)}</td>'
                if tr and tr != "관측 부족" else '<td data-v="" class="muted">—</td>')
    stale = '<span class="badge stale">낡음</span>' if (day and is_stale(day, today)) else ""
    dtxt = f'{esc(day.isoformat())}{stale}' if day else "—"
    return (f'<tr data-mt="{esc(t)}"><td>{tk_cell(t)}</td><td>{esc(r.get("종목명", ""))}{hq_lab}</td>'
            f'<td><span class="mm-kind">{esc(kind)}</span></td>{met}<td>{tags}</td>{kill}{bar}{ma("50일선%")}{ma("200일선%")}{stop_td}{trend_td}'
            f'<td data-v="{esc(r.get("가격일", ""))}">{dtxt}</td></tr>')


def render_market_monitor(got: dict[str, Input], td: dict, po_rows: list[dict] | None,
                          hq: dict[str, str], today: date, ru: dict[str, dict] | None = None) -> str:
    rows = got["candidates"].rows
    S = _cc().summarize(td["cards"]) if td.get("cards") else {}
    basket = {r["티커"]: r.get("바구니", "") for r in (po_rows or [])}
    known = {ex for _, exs in MONITOR_PANELS for ex in exs}
    panels = list(MONITOR_PANELS)
    if any(r["구분"] not in known for r in rows):      # 표에 없는 거래소도 센다 — 합이 대장과 어긋나지 않게
        panels.append(("기타", tuple(sorted({r["구분"] for r in rows} - known))))
    head = "".join(f"<th>{h}</th>" for h in ["티커", "종목명", "구분", "충족", "가격 태그", "킬상태", "52주 낙폭", "50일선", "200일선", "스톱 거리", "추세", "가격일"])
    out = []
    for name, exs in panels:
        pr = sorted((r for r in rows if r["구분"] in exs), key=lambda r: _mm_sort_key(r, S))
        if not pr:
            out.append(f'<div class="blk mm-panel" data-panel="{esc(name)}" data-n="0"><h3>{esc(name)} — 0종목</h3>'
                       '<p class="d-none muted">이 시장의 종목이 없다</p></div>')
            continue
        n_sec = sum(1 for r in pr if r["구분"] == "US")
        counts = {a: sum(1 for r in pr if a in tag_axes(r.get("태그", ""))) for a in TAG_AXES + ["기타"]}
        tag_line = " · ".join(f"{a} {c}" for a, c in counts.items() if c)
        days = [d for d in (parse_date(r.get("가격일")) for r in pr) if d]
        latest = max(days) if days else None
        fresh = (f'가격일 최대 {esc(latest.isoformat())} · {age_text(latest, today)}'
                 + ('<span class="badge stale">낡음</span>' if is_stale(latest, today) else "")) if latest else "가격 이력 없음"
        if n_sec:
            fin = f'채점됨 {n_sec} · 가격만 {len(pr) - n_sec}' if n_sec != len(pr) else f'채점됨 {n_sec}'
            if n_sec != len(pr):
                fin += ' · 가격만 행은 재무 축 없음'
        else:
            fin = "재무 미연결 — 가격 2축(조정 · 추세)만 있다"
        if name == "일본":      # 바구니별로 다시 묶는다 — 22종목이 한 줄로 늘어서면 읽히지 않는다
            groups: dict[str, list[dict]] = {}
            for r in pr:
                groups.setdefault(basket.get(r["티커"], "") or "바구니 미정", []).append(r)
            body = "".join(
                f'<tr class="mm-grp"><td colspan="12">바구니 {esc(b)} · {len(g)}종목</td></tr>'
                + "".join(_mm_row(r, name, S, hq, today, ru) for r in g)
                for b, g in sorted(groups.items(), key=lambda kv: (kv[0] == "바구니 미정", kv[0])))
        else:
            body = "".join(_mm_row(r, name, S, hq, today, ru) for r in pr)
        ex_note = " · ".join(sorted({r["구분"] for r in pr if r["구분"] != "US"}))
        out.append(
            f'<div class="blk mm-panel" data-panel="{esc(name)}" data-n="{len(pr)}"><h3>{esc(name)} — {len(pr)}종목'
            f'{f" <span class=muted style=font-weight:400>({esc(ex_note)})</span>" if ex_note and name != "미국" else ""}</h3>'
            f'<div class="t-src">{fresh} · {esc(tag_line) or "태그 없음"} · {esc(fin)}</div>'
            f'<div class="scroll"><table class="mm">{MONITOR_COLGROUP}<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div></div>')
    n = len({r["티커"] for r in rows})
    intro = ('먼저 볼 순서 = 충족 조건 수 → 킬상태(발동 · 근접이 위) → 52주 낙폭 큰 순 — 순위가 아니라 살펴볼 차례다. '
             '막대는 52주 고점에서 얼마나 내려왔는지(가득 = 80%). 스톱 거리 = 14일 평균 변동 폭(ATR)의 2배(%) — 시세로 잰 값이고 가설 배수다. 상태만 보인다(지시 아님)')
    return (f'<div class="blk pinned" id="market-monitor" data-n="{n}"><h3>시장별 모니터링 — {n}종목 · {len(panels)}개 시장</h3>'
            f'<div class="t-src">입력 <code>{esc(got["candidates"].path)}</code> · <code>{esc(TODAY_FILES["cards"])}</code> · '
            f'<code>{esc(HQ_FILE)}</code>({COPY_NOTE}) · <code>{esc(RISK_UNITS_FILE)}</code> · 새로 계산하지 않는다 · 시트는 건드리지 않는다</div>'
            f'<p class="t-note">{esc(intro)}</p>{"".join(out)}</div>')


def today_forbidden(panel_html: str) -> list[str]:
    """패널 글자와 title 속성(마우스를 올리면 보이는 근거값)에 금칙어가 있는가 — 상태 구절은 지우고 본다."""
    titles = " ".join(re.findall(r'title="([^"]*)"', panel_html))
    text = html.unescape(re.sub(r"<[^>]+>", " ", panel_html) + " " + titles)
    try:
        _cc().check_forbidden(text)
    except Exception as e:  # ForbiddenWordError — 모듈마다 다른 클래스라 이름으로 본다
        if type(e).__name__ != "ForbiddenWordError":
            raise
        return [str(e).split("\n", 1)[0]]
    return []


# ── 빌드 ────────────────────────────────────────────────────────────────────
def input_sha(root: Path, got: dict[str, Input]) -> str:
    """입력 **내용만**으로 만든 해시. 빌드 시각 · 커밋 SHA는 섞지 않는다 — 같은 입력이면 같은 값(§17 ⑦)."""
    h = hashlib.sha256()
    parts = {inp.path: inp.sha256 for inp in got.values()}
    detail = [DETAIL_FILES["ir"], DETAIL_FILES["quality_approved"]] + sorted(
        p.relative_to(root).as_posix() for d in ("quality_dir", "street_dir", "deep_dir")
        for p in (root / DETAIL_FILES[d]).glob("*") if p.is_file())
    for rel in GATE_FILES + ERA_FILES + [CONCENTRATION_FILE, LINEUP_FILE] + list(TODAY_FILES.values()) + [RISK_UNITS_FILE] + [sp["path"] for sp in (*OPTIONAL_INPUTS.values(), *PRICE_INPUTS.values())] + detail:
        p = root / rel
        parts.setdefault(rel, hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "없음")
    for rel in sorted(parts):
        h.update(f"{rel}\0{parts[rel]}\n".encode())
    return h.hexdigest()


def git_sha(root: Path) -> str | None:
    try:
        out = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True,
                             text=True, check=True, timeout=10)
        return out.stdout.strip() or None
    except Exception:
        return None


HEADERS_FILE = """# Cloudflare Pages 헤더 — tools/build_web_dash.py가 만든다(§17 ⑨).
# 낡은 data/*.json이 캐시에서 보이면 「끊기지 않음」이 깨진다 — 매번 재검증한다.
/*
  X-Robots-Tag: noindex, nofollow
  Referrer-Policy: no-referrer
  X-Content-Type-Options: nosniff
/
  Cache-Control: no-cache
/index.html
  Cache-Control: no-cache
/era.html
  Cache-Control: no-cache
/build.json
  Cache-Control: no-cache
/data/*
  Cache-Control: no-cache
"""


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=1)


# ── 홈 (2026-10-16) — 「오늘」 탭 맨 위 ───────────────────────────────────────
# 증권사 앱의 홈처럼 한눈에 보는 구역: 시장 카드(벤치마크 ETF) · 차트 · 유니버스 상승/하락 수 · 실적 일정 · 소식 · 코어 종목.
# 새 탭이 아니다(탭 목록은 시험이 고정한다) — 「오늘」 패널의 첫 구역이다.
# ★ 실시간이 아니다: 레포에 있는 **직전 수집 종가**만 쓴다. 카드마다 기준일을 적고, 지수 자체가 아니라 ETF 대용임을 밝힌다.
# ★ 지어내지 않는다: 입력이 없으면 그 칸은 「—」 · 「없음」이고, 분할 · 결측이 의심되는 변동(±40% 초과)은 값을 숨긴다.
# 새 계산은 전일 대비 등락률 하나뿐이다(같은 종목의 마지막 두 종가) — 판단 · 점수 · 순위가 아니다.
HOME_BENCH = [("SPY", "미국", "S&P 500 ETF (SPY)"), ("1306", "일본", "TOPIX ETF (1306)"),
              ("069500", "한국", "KODEX 200 (069500)")]
HOME_CHART_DAYS, HOME_SPARK_DAYS = 90, 30
HOME_JUMP_MAX = 40.0          # 하루 ±40% 초과는 분할 · 결측 의심 — 값을 보이지 않는다
HOME_FLAT = 0.005             # 보합 판정(%) — 소수점 둘째 자리 반올림이 같으면 보합
HOME_CAL_DAYS, HOME_CAL_N, HOME_NEWS_N, HOME_NEWS_LEN = 60, 6, 5, 64
HOME_CUR = {"USD": "$", "JPY": "¥", "KRW": "₩", "CNY": "¥", "HKD": "HK$"}
HOME_PANEL_OF = (("미국", "미국"), ("일본", "일본"), ("한국", "한국"), ("중국", "중국"), ("홍콩", "홍콩"))
HOME_CAL_FILE, HOME_NEWS_FILE = "ops/earnings/calendar.csv", "ops/news/headlines_latest.csv"


def home_series(prices: dict[str, Input | None], wanted: set[str]) -> dict[str, list[tuple[date, float]]]:
    """{티커: [(날짜, 종가)…]} 날짜순 — 시세 이력 위에 매일 시세(더 새로움)를 덮는다."""
    acc: dict[str, dict[date, float]] = {t: {} for t in wanted}
    for key, dcol in (("long_history", "timestamp"), ("daily_prices", "date")):
        inp = prices.get(key)
        if not inp:
            continue
        for r in inp.rows:
            t = (r.get("ticker") or "").strip()
            if t not in acc:
                continue
            d, v = parse_date(r.get(dcol)), _float(r.get("close"))
            if d is not None and v is not None and v > 0:
                acc[t][d] = v
    return {t: sorted(v.items()) for t, v in acc.items()}


def home_change(series: list[tuple[date, float]]) -> dict | None:
    """마지막 두 종가의 전일 대비. 한 점뿐이면 None."""
    if len(series) < 2:
        return None
    (_d0, p0), (d1, p1) = series[-2], series[-1]
    pct = (p1 / p0 - 1) * 100
    return {"date": d1, "last": p1, "prev": p0, "chg": p1 - p0, "pct": pct, "suspect": abs(pct) > HOME_JUMP_MAX}


def _home_dir(pct: float) -> str:
    return "flat" if abs(round(pct, 2)) < HOME_FLAT else ("up" if pct > 0 else "down")


def _home_px(v: float, cur: str) -> str:
    sym = HOME_CUR.get(cur, "")
    return f"{sym}{v:,.0f}" if cur in ("JPY", "KRW") or v >= 10000 else f"{sym}{v:,.2f}"


def _home_chg_html(ch: dict | None, cur: str) -> str:
    if ch is None:
        return '<span class="hm-chg flat">—</span>'
    if ch["suspect"]:
        return ('<span class="hm-chg flat" title="하루 변동이 ±40%를 넘어 분할 · 결측 의심 — 값을 보이지 않는다">—</span>')
    k = _home_dir(ch["pct"])
    arrow = {"up": "▲", "down": "▼", "flat": "–"}[k]
    return (f'<span class="hm-chg {k}">{arrow} {_home_px(abs(ch["chg"]), cur)} ({ch["pct"]:+.2f}%)</span>')


def home_svg(series: list[tuple[date, float]], big: bool) -> str:
    """종가 선 그래프(SVG) — 마지막 N 거래일. 가로축은 거래일 순서(달력 간격 아님)."""
    pts = series[-(HOME_CHART_DAYS if big else HOME_SPARK_DAYS):]
    if len(pts) < 2:
        return ""
    w, h, pad = (600, 220, 30) if big else (84, 28, 2)
    padr = 62 if big else pad          # 큰 차트는 오른쪽에 축 라벨 자리
    lo, hi = min(p for _d, p in pts), max(p for _d, p in pts)
    span = (hi - lo) or 1.0
    xs = [pad + (w - pad - padr) * i / (len(pts) - 1) for i in range(len(pts))]
    ys = [h - pad - (h - 2 * pad) * (p - lo) / span for _d, p in pts]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
    k = _home_dir((pts[-1][1] / pts[0][1] - 1) * 100)
    if not big:
        return f'<svg class="hm-spark {k}" viewBox="0 0 {w} {h}" aria-hidden="true"><polyline points="{line}"/></svg>'
    area = f"{xs[0]:.1f},{h - pad} {line} {xs[-1]:.1f},{h - pad}"
    grid = "".join(
        f'<line class="grid" x1="{pad}" x2="{w - padr + 8}" y1="{y:.1f}" y2="{y:.1f}"/>'
        f'<text x="{w - 2}" y="{y - 3:.1f}" text-anchor="end">{v:,.2f}</text>'
        for v, y in ((lo + span * f, h - pad - (h - 2 * pad) * f) for f in (0, 0.5, 1)))
    return (f'<svg class="hm-big {k}" viewBox="0 0 {w} {h}" role="img" aria-label="최근 {len(pts)}거래일 종가">'
            f'{grid}<polygon class="area" points="{area}"/><polyline points="{line}"/>'
            f'<circle cx="{xs[-1]:.1f}" cy="{ys[-1]:.1f}" r="3.5"/>'
            f'<text x="{pad}" y="{h - 6}">{esc(pts[0][0].isoformat())}</text>'
            f'<text x="{w - padr}" y="{h - 6}" text-anchor="end">{esc(pts[-1][0].isoformat())}</text></svg>')


HOME_EXCHANGE_PANEL = {"NASDAQ": "미국", "NYSE": "미국", "TYO": "일본", "KRX": "한국", "KOSDAQ": "한국",
                       "SHA": "중국", "SHE": "중국", "HKG": "홍콩"}


def _home_market_of(label: str) -> str:
    """가격전용 표의 시장 글자(「일본·도쿄」) 또는 거래소 코드(「SHE」)를 시장 칸으로. 모르면 빈 문자열."""
    for pre, panel in HOME_PANEL_OF:
        if label.startswith(pre):
            return panel
    return HOME_EXCHANGE_PANEL.get(label.strip(), "")


# ── 오늘 볼 것 띠 (2026-10-16) ─────────────────────────────────────────────────
# 홈 맨 위 한 줄 — 이미 계산돼 있는 값만 모아 보인다(새로 계산하지 않는다). 칩을 누르면 그 값이 있는 구역으로 간다.
# 숫자 0도 그대로 보인다(0이라는 것도 정보다). 지시·추천이 아니라 「볼 곳」 안내다.
FOCUS_EARN_DAYS = 7


def render_focus(got: dict[str, Input], m: dict[str, int], td: dict | None, earn: list[str], today: date) -> str:
    kill = [r for r in got["kill_status"].rows if r.get("status") in ("발동", "근접")]
    fired = sorted({r["ticker"] for r in kill if r["status"] == "발동"})
    near = sorted({r["ticker"] for r in kill if r["status"] == "근접"})
    chips: list[tuple[str, str, str, int | None, str, str]] = []   # (라벨, 값 문구, 이동 탭, 개수, 대상 id, 제목)
    if "today.signals" in m:
        chips.append(("바뀐 신호", f'{m["today.signals"]}', "today", m["today.signals"], "today-signals", "직전 회차 대비 조건 상태가 바뀐 종목"))
        chips.append(("이익실현 구간", f'{m["today.zone"]}', "today", m["today.zone"], "today-zone", "B1~B3 중 하나라도 충족한 종목 — 구간 표시만"))
        chips.append(("논지 점검", f'{m["today.check"]}', "today", m["today.check"], "today-check", "C1~C5 조건에 걸린 종목"))
    chips.append(("킬 발동·근접", f'{len(fired)}·{len(near)}', "today", len(fired) + len(near), "today-monitor",
                  "발동: " + (", ".join(fired) or "없음") + " / 근접: " + (", ".join(near) or "없음")))
    if "today.inbox.pending" in m:
        chips.append(("결정함 대기", f'{m["today.inbox.pending"]}', "ops", m["today.inbox.pending"], "ops-inbox", "사람이 승인·기각·보류를 고를 제안 행"))
    chips.append((f"실적 D-{FOCUS_EARN_DAYS}", f'{len(earn)}', "today", len(earn), "hm-cal",
                  (", ".join(sorted(set(earn))) or "없음") + " · 미국 종목만 있다"))
    old = [] if td is None else sorted(k for k, d in today_asofs(got, td).items() if d is None or is_stale(d, today))
    chips.append(("낡은 입력", f'{len(old)}', "today", len(old), "today-signals",
                  (" · ".join(old) or "없음") + f" — 기준일이 {STALE_DAYS}일 이상 오래된 입력 · 해당 블록 제목에 배지가 붙는다"))
    body = "".join(
        f'<a href="#{esc(tid)}" class="hm-focus-chip{" on" if (n or 0) else ""}" data-goto="{esc(tab)}" data-target="{esc(tid)}" title="{esc(ttl)}">'
        f'<span class="k">{esc(lab)}</span><b>{esc(val)}</b></a>' for lab, val, tab, n, tid, ttl in chips)
    return (f'<div class="hm-focus"><span class="hm-focus-h">오늘 볼 곳</span>{body}</div>'
            '<p class="hm-note">이미 계산된 값을 모아 보인다 · 누르면 그 구역으로 간다 · 지시가 아니라 볼 곳 안내다</p>')


def render_home(got: dict[str, Input], opt: dict[str, Input | None], prices: dict[str, Input | None],
                po_rows: list[dict] | None, root: Path, today: date,
                m: dict[str, int] | None = None, td: dict | None = None) -> str:
    # ── 대상 종목 · 시장 · 이름 ──
    names: dict[str, str] = {}
    market: dict[str, str] = {}
    cur_of: dict[str, str] = {}
    for r in got["sheet_export"].rows:
        t = (r.get("티커") or "").strip()
        if t:
            names[t], market[t] = r.get("종목명", "") or t, "미국"
    for r in po_rows or []:
        t = (r.get("티커") or "").strip()
        if t:
            names[t] = r.get("종목명", "") or t
            market[t] = _home_market_of(r.get("시장", "")) or market.get(t, "")
            cur_of[t] = r.get("통화", "")
    core = core_statuses(opt)
    core_list = sorted(t for t, s in (core or {}).items() if s in CORE_STATUS)
    for t in core_list:
        names.setdefault(t, t)
    wanted = set(market) | set(core_list) | {b[0] for b in HOME_BENCH}
    ser = home_series(prices, wanted)
    chg = {t: home_change(s) for t, s in ser.items()}
    dp = prices.get("daily_prices")
    if dp:
        for r in dp.rows:
            t = (r.get("ticker") or "").strip()
            if t and r.get("currency"):
                cur_of.setdefault(t, r["currency"].strip())

    # ── 시장 카드 + 큰 차트 ──
    cards, charts = [], []
    for i, (tk, region, label) in enumerate(HOME_BENCH):
        s, ch = ser.get(tk, []), chg.get(tk)
        if ch is None:
            cards.append(f'<div class="hm-card off"><div class="hm-k">{esc(region)} <span class="muted">{esc(label)}</span></div>'
                         '<div class="hm-v">—</div><div class="hm-d muted">시세 입력 없음</div></div>')
            continue
        cur = {"SPY": "USD", "1306": "JPY", "069500": "KRW"}.get(tk, "")
        late = ' <span class="badge stale">낡음</span>' if is_stale(ch["date"], today) else ""
        cards.append(
            f'<button type="button" class="hm-card" data-hm="{esc(tk)}" aria-pressed="{"true" if not charts else "false"}">'
            f'<div class="hm-k">{esc(region)} <span class="muted">{esc(label)}</span></div>'
            f'<div class="hm-v">{_home_px(ch["last"], cur)}</div>{_home_chg_html(ch, cur)}'
            f'<div class="hm-d muted">{esc(ch["date"].isoformat())} 종가{late}</div>{home_svg(s, False)}</button>')
        yr = [p for d, p in s if (ch["date"] - d).days <= 365]
        lo52, hi52 = min(yr), max(yr)
        pos = 50.0 if hi52 == lo52 else (ch["last"] - lo52) / (hi52 - lo52) * 100
        rng = (f'<div class="hm-52" title="종가 기준 — 장중 최저 · 최고가 아니다"><span>52주 최저 {_home_px(lo52, cur)}</span>'
               f'<span class="bar"><i style="left:{pos:.0f}%"></i></span><span>최고 {_home_px(hi52, cur)}</span></div>')
        charts.append(f'<div class="hm-chart" data-hm-for="{esc(tk)}"{"" if len(charts) == 0 else " hidden"}>'
                      f'<h3>{esc(region)} · {esc(label)}</h3>{home_svg(s, True)}{rng}</div>')
    chart_html = "".join(charts) or '<div class="slot">차트를 그릴 시세 입력이 없다</div>'

    # ── 유니버스 상승 · 보합 · 하락 수(시장별) ──
    cnt = {p: {"up": 0, "flat": 0, "down": 0, "na": 0} for p, _ in HOME_PANEL_OF}
    for t, p in market.items():
        if p not in cnt:
            continue
        ch = chg.get(t)
        cnt[p]["na" if ch is None or ch["suspect"] else _home_dir(ch["pct"])] += 1
    rows = "".join(
        f'<tr><td>{esc(p)}</td><td class="up">{c["up"]}</td><td class="flat">{c["flat"]}</td><td class="down">{c["down"]}</td>'
        f'<td class="muted">{c["na"]}</td></tr>' for p, c in cnt.items() if sum(c.values()))
    n_all = sum(sum(c.values()) for c in cnt.values())
    status = (f'<div class="hm-box"><h3>유니버스 등락 <span class="muted">전일 대비 · {n_all}종목</span></h3>'
              '<table class="hm-mini"><thead><tr><th></th><th>상승</th><th>보합</th><th>하락</th><th>계산불가</th></tr></thead>'
              f'<tbody>{rows}</tbody></table>'
              '<p class="hm-note">시장 전체가 아니라 이 시스템이 보는 종목만 센다 · 같은 종목의 마지막 두 종가 비교 · '
              '±40% 초과는 분할 · 결측 의심이라 계산불가</p></div>') if n_all else ""

    # ── 실적 일정 ──
    cal = [r for r in (_soft_csv(root / HOME_CAL_FILE) or []) if parse_date(r.get("report_date"))
           and 0 <= (parse_date(r["report_date"]) - today).days <= HOME_CAL_DAYS]
    cal.sort(key=lambda r: (r["report_date"], r.get("ticker", "")))
    cal_n7 = [r.get("ticker", "") for r in cal if (parse_date(r["report_date"]) - today).days <= FOCUS_EARN_DAYS]
    cal_li = "".join(f'<li><span class="hm-date">{esc(r["report_date"][5:])}</span> <b>{esc(r.get("ticker", ""))}</b> '
                     f'<span class="muted">{esc(names.get(r.get("ticker", ""), ""))}</span></li>' for r in cal[:HOME_CAL_N])
    cal_html = (f'<div class="hm-box" id="hm-cal"><h3>실적 발표 일정 <span class="muted">향후 {HOME_CAL_DAYS}일</span></h3>'
                f'<ul class="hm-list">{cal_li or "<li class=muted>예정 없음</li>"}</ul>'
                '<p class="hm-note">미국 종목만 있다 — 일본 · 한국은 발표일 입력이 없다</p></div>')

    # ── 최근 소식 ──
    news = (_soft_csv(root / HOME_NEWS_FILE) or [])[:HOME_NEWS_N]
    news_li = "".join(
        '<li><b>{t}</b> <span class="muted">{d}</span><br>{a}</li>'.format(
            t=esc(r.get("ticker", "")), d=esc(r.get("date", "")),
            a=(_ext(r["url"], (r.get("title", "")[:HOME_NEWS_LEN] + ("…" if len(r.get("title", "")) > HOME_NEWS_LEN else "")))
               if re.match(r"https://", r.get("url", "")) else esc(r.get("title", "")[:HOME_NEWS_LEN]))) for r in news)
    news_html = (f'<div class="hm-box"><h3>최근 공시</h3><ul class="hm-list">{news_li or "<li class=muted>없음</li>"}</ul>'
                 '<p class="hm-note">SEC 공시 제목 그대로(요약 아님) · 도쿄 · 한국은 수집 안 함</p></div>')

    # ── 코어 종목 ──
    if core is None:
        mine = '<div class="slot">코어 명단 입력이 없다</div>'
    else:
        li = []
        for t in core_list:
            ch, cur = chg.get(t), cur_of.get(t, "USD" if market.get(t) == "미국" else "")
            px = _home_px(ch["last"], cur) if ch else "—"
            s_t = ser.get(t, [])
            yr = [p for d, p in s_t if ch and (ch["date"] - d).days <= 365]
            pos = ""
            if ch and len(yr) >= 2 and max(yr) > min(yr):
                at = (ch["last"] - min(yr)) / (max(yr) - min(yr)) * 100
                pos = (f'<span class="hm-52s" title="52주 범위 안 위치(종가 기준) {at:.0f}%"><i style="left:{at:.0f}%"></i></span>')
            li.append(f'<li><span class="hm-nm"><b>{esc(names.get(t, t))}</b> <span class="muted">{esc(t)}</span>{pos}</span>'
                      f'{home_svg(s_t, False)}'
                      f'<span class="hm-px">{px}{_home_chg_html(ch, cur)}</span></li>')
        mine = (f'<div class="hm-box"><h3>코어 종목 <span class="muted">{len(core_list)}종목</span></h3>'
                f'<ul class="hm-list hm-mine">{"".join(li) or "<li class=muted>없음</li>"}</ul>'
                '<p class="hm-note">코어 명단 사본 기준 · 가격은 직전 수집 종가 · 선은 최근 30거래일 · 막대는 52주 범위 안 위치</p></div>')

    seen: dict[str, dict[date, int]] = {}
    for t, p in market.items():
        ch = chg.get(t)
        if ch is not None:
            seen.setdefault(p, {})[ch["date"]] = seen.get(p, {}).get(ch["date"], 0) + 1
    last = {p: max(c, key=lambda d: (c[d], d)) for p, c in seen.items()}   # 최빈 날짜(같으면 더 새것)
    chips = "".join(
        f'<span class="hm-chip{" late" if is_stale(last[p], today) else ""}"><i></i>{esc(p)} <span class="muted">종가 {last[p].strftime("%m-%d")}</span></span>'
        for p, _ in HOME_PANEL_OF if p in last)
    brief = ('<div class="slot hm-brief"><b>투자 브리핑</b> — 아직 없음. 영업 모닝 브리프와는 별개인 투자용 아침 브리핑 자리이며, '
             '예약 작업을 새로 만들어야 채워진다(지금은 빈 자리).</div>')
    head = (f'<h2>홈 <span class="muted" style="font-weight:400">실시간 아님 — 직전 수집 종가</span></h2>'
            f'<div class="hm-status">{chips}</div>{render_focus(got, m or {}, td, cal_n7, today)}')
    return (f'<div class="hm">{head}<div class="hm-grid"><div class="hm-main">'
            f'<div class="hm-cards">{"".join(cards)}</div>'
            f'<div class="hm-row">{chart_html}{status}</div>{brief}</div>'
            f'<aside class="hm-side">{cal_html}{news_html}{mine}</aside></div></div>')


def build(root: Path, out: Path | None, today: date, now: datetime | None = None) -> dict:
    """입력을 검사하고, out이 있으면 굽는다. build.json 내용을 돌려준다."""
    got, warnings = load_inputs(root)
    opt, why, opt_warnings = load_optional(root)
    prices, pwhy, price_warnings = load_prices(root)
    warnings = warnings + opt_warnings + price_warnings + funnel_warnings(got, opt)
    po_rows = priceonly_rows(opt, prices)
    m = compute_measures(got)
    m.update(funnel_measures(got, opt))
    if po_rows is not None:
        m["priceonly.rows"] = len({r["티커"] for r in po_rows})
    gates, gate_asof = gate_rows(root, today)
    for g in gates:   # 관문 타일 — 단계별 통과 수(미측정 · 측정불가는 통과가 아니다)
        m[f"gate.s{g['stage']}.n"] = m.get(f"gate.s{g['stage']}.n", 0) + 1
        m[f"gate.s{g['stage']}.pass"] = m.get(f"gate.s{g['stage']}.pass", 0) + (g["verdict"] == "통과")
    det = load_details(root)
    inbox = load_inbox(root)
    m.update(inbox_measures(inbox))
    td = load_today(root)
    m.update(today_measures(td, m))
    macro = load_macro(root)
    conc = load_concentration(root)
    lineup = load_lineup(root)
    uni_n = m["universe.n"]
    meta = {
        "schema": 1,
        "input_sha": input_sha(root, got),
        "universe_n": uni_n,
        "stale_days": STALE_DAYS,
        "today": today.isoformat(),
        "warnings": warnings,
        "inputs": {
            k: {"path": i.path, "sha256": i.sha256, "rows": len(i.rows) if i.rows else None,
                "asof": i.asof.isoformat() if i.asof else None, "asof_from": i.date_label,
                "age_days": (today - i.asof).days if i.asof else None, "stale": is_stale(i.asof, today),
                "new_cols": i.new_cols}
            for k, i in got.items()},
        "optional_inputs": {
            k: ({"path": OPTIONAL_INPUTS[k]["path"], "present": True, "sha256": i.sha256, "rows": len(i.rows),
                 "asof": i.asof.isoformat() if i.asof else None, "asof_from": i.date_label,
                 "age_days": (today - i.asof).days if i.asof else None,
                 "stale": (is_stale(i.asof, today) if OPTIONAL_INPUTS[k].get("stale_badge", True) else None),
                 "new_cols": i.new_cols, "note": COPY_NOTE}
                if i else {"path": OPTIONAL_INPUTS[k]["path"], "present": False, "why": why[k], "note": COPY_NOTE})
            for k, i in opt.items()},
        "price_inputs": {
            k: ({"path": PRICE_INPUTS[k]["path"], "present": True, "sha256": i.sha256, "rows": len(i.rows),
                 "asof": i.asof.isoformat() if i.asof else None, "asof_from": i.date_label,
                 "age_days": (today - i.asof).days if i.asof else None, "stale": is_stale(i.asof, today),
                 "new_cols": i.new_cols}
                if i else {"path": PRICE_INPUTS[k]["path"], "present": False, "why": pwhy[k]})
            for k, i in prices.items()},
        "priceonly_n": None if po_rows is None else len({r["티커"] for r in po_rows}),
        "measures": m,
    }
    if out is None:
        return meta
    now = now or datetime.now(timezone.utc)
    meta["built_at"] = now.isoformat(timespec="seconds")
    meta["git_sha"] = git_sha(root)

    detail_html, detail_counts_by = render_details(got, opt, det, po_rows, repo_web(root), today)
    panels = {
        "today": render_home(got, opt, prices, po_rows, root, today, m, td) + render_today(got, td, m, today)
                 + '<div id="today-monitor">' + render_market_monitor(got, td, po_rows, load_hq_regions(root), today, load_risk_units(root)) + "</div>",
        "overview": render_overview(got, opt, why, m, gates, gate_asof, warnings, today, macro, conc),
        "queue": render_queue(got, today),
        "stocks": render_stocks(got, today, render_priceonly(po_rows, prices, pwhy, today), detail_html, lineup),
        "ops": render_ops(got, m, today, inbox),
    }
    nav = "".join(
        f'<button type="button" role="tab" id="tab-{k}" aria-controls="panel-{k}" '
        f'aria-selected="{"true" if i == 0 else "false"}" data-tab="{k}">{esc(label)}</button>'
        for i, (k, label) in enumerate(TABS))
    body = "".join(
        f'<section role="tabpanel" id="panel-{k}" aria-labelledby="tab-{k}"{"" if i == 0 else " hidden"}>'
        f"{panels[k]}</section>" for i, (k, _label) in enumerate(TABS))
    footer = (f'빌드 <span id="built-at">{esc(meta["built_at"])}</span> · 커밋 '
              f'<code id="git-sha">{esc((meta["git_sha"] or "알 수 없음")[:12])}</code> · 입력 해시 '
              f'<code id="input-sha">{esc(meta["input_sha"][:12])}</code> · 낡음 기준 {STALE_DAYS}일 · '
              f'<a href="build.json">build.json</a>')
    era_page = render_era_page(root)
    if era_page is not None:
        footer += ' · <a href="era.html" id="era-link">테마 「시대의 주식」</a>'
        # 꼬리말만으로는 찾기 어렵다(2026-11-27 대표 지적) — 개요 탭 맨 위에도 한 줄 둔다. 탭은 늘리지 않는다.
        banner = ('<p class="asof" id="era-banner">테마 모니터링 — <a href="era.html" style="color:var(--accent);font-weight:600">「시대의 주식」 '
                  '(AI + 지속적인 이익 + 주주환원) 장표 명단 · 실측 대조 →</a></p>')
        body = body.replace('id="panel-overview" aria-labelledby="tab-overview" hidden>',
                            'id="panel-overview" aria-labelledby="tab-overview" hidden>' + banner, 1)
        if 'id="era-banner"' not in body:
            raise BuildError("개요 탭 머리에 테마 링크를 넣을 자리를 못 찾았다")
    page = render_template("base", nav=nav, panels=body, footer=footer,
                           universe_n=f'<span data-measure="universe.n">{uni_n}</span>')

    snapshots = {
        "overview.json": {"measures": m, "gates": gates, "gate_asof": gate_asof, "macro": macro, "concentration": conc,
                          "changes": [r for r in got["changes"].rows
                                      if parse_date(r["run_date"]) == got["changes"].asof]},
        "queue.json": {"asof": got["candidates"].asof.isoformat(),
                       "columns": {c: column_kind(c) for c in QUEUE_COLS},
                       "rows": [{c: r.get(c, "") for c in QUEUE_COLS} for r in queue_rows(got)]},
        "stocks.json": {"asof": got["sheet_export"].asof.isoformat(),
                        "lineup_asof": _asof_iso_d(lineup_asof(lineup)),
                        "columns": {c: column_kind(c) for c in
                                    got["sheet_export"].header + [c for c in LINEUP_COLS if c not in got["sheet_export"].header] + LINEUP_EXTRA},
                        "rows": lineup_rows(got["sheet_export"].rows, lineup),
                        "priceonly": None if po_rows is None else {
                            "asof": _asof_iso(prices.get("daily_prices")),
                            "columns": {c: column_kind(c) for c in PO_COLS},
                            "rows": [{c: r[c] for c in PO_COLS} | {"stale": r["_stale"]} for r in po_rows]}},
        "ops.json": {"loop_health": got["loop_health"].data, "run_summary": got["run_summary"].data,
                     "decision_inbox": None if inbox is None else {
                         "path": INBOX_PATH, "counts": inbox_measures(inbox), "recent": inbox_recent(inbox)}},
        "detail.json": {"present": det["present"], "counts": detail_counts_by},
        "today.json": None if td["cards"] is None else {
            "asof": _asof_iso_d(td["cards_asof"]), "consensus_asof": _asof_iso_d(td["consensus_asof"]),
            "summary": {t: {k: v for k, v in sm.items()} for t, sm in sorted(_cc().summarize(td["cards"]).items())},
            "signals": td["signals"] or []},
    }
    outputs = {"index.html": page, "build.json": dumps(meta), "_headers": HEADERS_FILE}
    if era_page is not None:
        outputs["era.html"] = era_page
    outputs.update({f"data/{k}": dumps(v) for k, v in snapshots.items()})
    problems = forbidden_findings(outputs) + today_forbidden(panels["today"])
    if problems:
        raise BuildError("산출물에 올리면 안 되는 것이 있다: " + " · ".join(problems))

    if out.exists():
        shutil.rmtree(out)
    (out / "data").mkdir(parents=True)
    for rel, text in outputs.items():
        (out / rel).write_text(text, encoding="utf-8", newline="\n")
    return meta


def _json_keys(obj, acc: set[str]) -> set[str]:
    if isinstance(obj, dict):
        for k, v in obj.items():
            acc.add(str(k))
            _json_keys(v, acc)
    elif isinstance(obj, list):
        for v in obj:
            _json_keys(v, acc)
    return acc


def forbidden_findings(outputs: dict[str, str]) -> list[str]:
    """포지션 열 · 비밀값 모양 문자열을 찾는다. 열 이름은 JSON 키 · 표 머리 · data-col에서 본다."""
    bad = {c.lower() for c in FORBIDDEN_COLUMNS}
    found: list[str] = []
    for rel, text in outputs.items():
        names: set[str] = set()
        if rel.endswith(".json"):
            names = _json_keys(json.loads(text), set())
        elif rel.endswith(".html"):
            names = set(re.findall(r'data-col="([^"]*)"', text))
            names |= {re.sub(r"<[^>]+>", "", t).strip() for t in re.findall(r"<th[^>]*>(.*?)</th>", text, re.S)}
        for n in names:
            first = n.split()[0].lower() if n.split() else ""
            if first in bad:
                found.append(f"{rel}: 열 「{n}」")
        for rx, what in FORBIDDEN_TEXT:
            mo = rx.search(text)
            if mo:
                found.append(f"{rel}: {what} 「{mo.group(0)[:24]}…」")
    return sorted(set(found))


# ── 자체검사 ────────────────────────────────────────────────────────────────
def make_fixture(root: Path, asof: date) -> None:
    """계약을 지키는 최소 합성 입력. 시험과 --self-test가 같이 쓴다."""
    d = asof.isoformat()

    def wcsv(rel: str, header: list[str], rows: list[list]) -> None:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\r\n")
        w.writerow(header)
        w.writerows(rows)
        p.write_text(buf.getvalue(), encoding="utf-8-sig", newline="")

    def wjson(rel: str, obj) -> None:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")

    ts = ["AAA", "BBB", "CCC"]
    wcsv(INPUTS["universe"]["path"], INPUTS["universe"]["cols"],
         [[t, f"{t} Inc", "infra", "active", d] for t in ts])
    sx_cols = INPUTS["sheet_export"]["cols"]
    sx_rows = []
    for i, t in enumerate(ts):
        row = {c: "" for c in sx_cols}
        row.update({"티커": t, "종목명": f"{t} Inc", "가격일": d, "판정": "중립", "투자점수": str(5 + i),
                    "채점일": d, "건전성v2등급": "AB"[i % 2]})
        sx_rows.append([row[c] for c in sx_cols])
    wcsv(INPUTS["sheet_export"]["path"], sx_cols, sx_rows)
    cc = INPUTS["candidates"]["cols"]
    cand = []
    for t, tag, mk in [("AAA", "조정 · 추세", "US"), ("BBB", "저평가(이력)", "US"), ("7203", "가격 이력 없음", "TYO")]:
        row = {c: "" for c in cc}
        row.update({"구분": mk, "티커": t, "태그": tag, "가격일": d})
        cand.append([row[c] for c in cc])
    wcsv(INPUTS["candidates"]["path"], cc, cand)
    wcsv(INPUTS["kill_status"]["path"], INPUTS["kill_status"]["cols"],
         [["AAA", "K1", "quant", "발동"], ["AAA", "K2", "qual", "정성"], ["BBB", "K1", "quant", "미발동"]])
    wcsv(INPUTS["health"]["path"], INPUTS["health"]["cols"],
         [["AAA", d, "80", "A"], ["BBB", d, "60", "C"]])
    wcsv(INPUTS["changes"]["path"], INPUTS["changes"]["cols"],
         [[d, "AAA", "50일선 상향돌파"], [d, "BBB", "급변 +20%"], ["2000-01-01", "CCC", "옛 변화"]])
    wjson(INPUTS["run_summary"]["path"],
          {"measured_on": d, "ok": 10, "ng": 1, "died": 0, "ran": 5, "skipped": 1, "steps": 6,
           "died_layers": [], "ng_layers": {"s1.py": 1}})
    wjson(INPUTS["loop_health"]["path"],
          {"checked_on": d, "루틴": [{"id": "r1", "이름": "시세", "주기": "daily", "상태": "정상"},
                                     {"id": "r2", "이름": "백업", "주기": "weekly", "상태": "기록없음"},
                                     {"id": "r3", "이름": "정산", "주기": "weekly", "상태": "수동확인"}],
           "확인불가": []})
    # 선택 입력 — 가격전용 「0056」은 앞자리 0이 살아 있어야 하는 코드
    wcsv(OPTIONAL_INPUTS["core_watch"]["path"], ["ticker", "status", "since", "memo"],
         [["AAA", "편입", d, ""], ["BBB", "대기", d, ""], ["CCC", "보유", d, ""]])
    wcsv(OPTIONAL_INPUTS["priceonly"]["path"], ["ticker", "name", "name_ko", "ref_price_date"],
         [["0056", "Yuanta High Dividend", "원타 고배당", d]])
    wcsv(OPTIONAL_INPUTS["deep_index"]["path"], ["ticker", "analyzed_on", "skill_score"],
         [["AAA", d, "7.0"], ["0056", d, "6.0"]])
    # 시세 — 0056은 이력 210일(종가 100→309)로 50·200일선과 낙폭이 계산되고, 매일 시세는 같은 날 종가 300
    wcsv(PRICE_INPUTS["daily_prices"]["path"], PRICE_INPUTS["daily_prices"]["cols"],
         [["0056", d, "300.0000", "false", "TWD"]])
    wcsv(PRICE_INPUTS["long_history"]["path"], PRICE_INPUTS["long_history"]["cols"],
         [["0056", (asof - timedelta(days=209 - i)).isoformat(), f"{100 + i}.0000"] for i in range(210)])


def self_test() -> int:
    ok = ng = 0

    def chk(name, a, b):
        nonlocal ok, ng
        good = a == b
        print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
        ok += good
        ng += not good

    def fails(root: Path) -> str:
        try:
            build(root, None, date.fromisoformat("2026-09-30"))
        except BuildError as e:
            return str(e)
        return ""

    base_day = date.fromisoformat("2026-09-30")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "r"
        make_fixture(root, base_day)
        meta = build(root, Path(tmp) / "dist", base_day)
        chk("합성 입력으로 빌드된다", (Path(tmp) / "dist" / "index.html").is_file(), True)
        chk("종목 수는 고유 티커", meta["universe_n"], 3)
        chk("킬 발동 종목 1", meta["measures"]["kill.fired"], 1)
        chk("최근 변화는 최신 회차만", meta["measures"]["changes.latest"], 2)
        chk("킬 기준일은 run_summary에서 빌림", meta["inputs"]["kill_status"]["asof"], base_day.isoformat())
        chk("건전성에 빠진 티커 경고", any("CCC" in w for w in meta["warnings"]), True)
        chk("오늘이면 낡음 아님", meta["inputs"]["sheet_export"]["stale"], False)
        later = build(root, None, date.fromisoformat("2026-10-10"))
        chk("10일 뒤면 낡음(빌드는 성공)", later["inputs"]["sheet_export"]["stale"], True)
        chk("input_sha는 오늘 · 시각에 안 흔들림", later["input_sha"], meta["input_sha"])

        p = root / INPUTS["sheet_export"]["path"]
        orig = p.read_bytes()
        p.write_bytes(orig.replace("판정".encode(), "판결".encode(), 1))
        chk("필수 열이 없으면 실패", "필수 열" in fails(root), True)
        head, rest = orig.split(b"\r\n", 1)
        p.write_bytes(head + ",새열\r\n".encode() + b"".join(
            line + b",\r\n" for line in rest.split(b"\r\n") if line))
        meta2 = build(root, None, base_day)
        chk("새 열은 경고", any("새 열" in w for w in meta2["warnings"]), True)
        chk("새 열은 build.json에 남음", meta2["inputs"]["sheet_export"]["new_cols"], ["새열"])
        p.write_bytes(b"")
        chk("빈 파일은 실패", "빈 파일" in fails(root), True)
        p.write_bytes(orig)

        u = root / INPUTS["universe"]["path"]
        uorig = u.read_bytes()
        u.write_bytes(uorig + "DDD,DDD Inc,infra,active,2026-09-30\r\n".encode())
        chk("유니버스와 종목 표 티커가 다르면 실패", "고유 티커가 다르다" in fails(root), True)
        u.write_bytes(uorig)

        c = root / INPUTS["changes"]["path"]
        corig = c.read_bytes()
        c.write_bytes(corig.replace(b"2026-09-30", b"").replace(b"2000-01-01", b""))
        chk("기준일이 없으면 실패", "기준일" in fails(root), True)
        c.write_bytes(corig)

        chk("포지션 열 검출", bool(forbidden_findings({"data/x.json": json.dumps({"보유수량": 1})})), True)
        chk("이메일 검출", bool(forbidden_findings({"index.html": "<p>me@example.com</p>"})), True)
        chk("발행주식수 shares는 허용", forbidden_findings({"data/x.json": json.dumps({"shares": 1})}), [])
    print(f"자체검사 OK {ok} · NG {ng}")
    return 1 if ng else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--root", type=Path, default=REPO)
    ap.add_argument("--out", type=Path, default=REPO / "web" / "dist")
    ap.add_argument("--check", action="store_true", help="입력 검사만 — 아무것도 쓰지 않는다")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--today", type=date.fromisoformat, help="낡음 판정의 오늘(기본: 오늘, UTC)")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    today = args.today or datetime.now(timezone.utc).date()
    try:
        meta = build(args.root, None if args.check else args.out, today)
    except BuildError as e:
        print(f"실패: {e}", file=sys.stderr)
        return 1
    print(f"{'검사' if args.check else '빌드'} 통과 — 종목 {meta['universe_n']} · 입력 {len(meta['inputs'])} · "
          f"낡음 {sum(i['stale'] for i in meta['inputs'].values())} · 경고 {len(meta['warnings'])}")
    for w in meta["warnings"]:
        print(f"  경고: {w}")
    if not args.check:
        print(f"  → {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
