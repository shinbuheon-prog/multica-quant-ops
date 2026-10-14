#!/usr/bin/env python3
"""신호 알림(B-1) + 결정함 연결(B-2) — 지난 회차 대비 **새로 생긴 것만** 「확인 요청」으로 보낸다 (2026-10-09 신설).

## 무엇을 보나

  · ops/signals/local_change_events.csv — 50/200일선 교차 · 급변 (열: run_date · ticker · event)
  · ops/quant/kill_status.csv           — 킬 기준 판정 중 「발동」 · 「근접」만
  · ops/quant/today_signals.csv         — 조건 카드(tools/condition_cards.py)의 직전 회차 대비 변화
                                          (새로 충족 · 해제 · 이익실현 구간 도달/이탈 · 점검 사유 발생, 2026-10-10)
  · ops/earnings/calendar.csv           — 코어 종목 실적 발표 예정일(tools/collect_earnings.py, 2026-10-13).
                                          발표 7일 전 창(D-7: 4~7일)과 3일 전 창(D-3: 0~3일)에 한 번씩 「확인 요청」.
                                          코어 명단은 core_watch.csv(편입 · 보유)에서 그때그때 읽는다 — 코드에 박지 않는다.

## 흐름 (운영 마스터플랜 §5 B-1 · B-2)

  ① 세 파일에서 이벤트 열쇠를 만든다 — 변화: chg|<run_date>|<ticker>|<event> · 킬: kill|<ticker>|<id>|<status>
     · 조건: cond|<asof>|<ticker>|<조건ID>|<변화> · 어닝: earn|<발표일>|<ticker>|D-7 또는 D-3
  ② ops/signals/notify_state.json(지난 회차까지 본 열쇠)에 없는 것만 새 이벤트다.
  ③ 문구를 만들어 금칙어(매매 지시형 · 보유 언급)를 검사한다 — 걸리면 보내지 않고 멈춘다.
  ④ 공시 알림과 같은 발송기(fundamentals/notify.deliver — DISCORD_WEBHOOK_URL · TELEGRAM_* Secrets)로 보낸다.
  ⑤ 보낸(또는 Secrets가 없어 건너뛴) 이벤트를 ops/ledgers/decision_inbox_proposed_<Asia/Seoul 날짜>.csv에
     source=signal · kind=확인요청 행으로 적는다 → 사람이 시트에서 승인/기각.
     **조건 변화(cond)는 보내기만 하고 결정함 행을 만들지 않는다** — 조건 카드 운영 모델은 「승인을 기다리는 단계를
     만들지 않는다」(사람은 신호를 보고 직접 정한다). 발송 실패 시 상태를 안 쓰는 규칙은 같다.
  ⑥ 상태를 저장한다. **발송이 실패하면 상태도 결정함 행도 쓰지 않는다** — 다음 회차가 같은 이벤트를 다시 시도한다.

## 지키는 것

  · 문구는 「확인 요청」 고정. 매수 · 매도 · 목표가 · 도달 같은 지시형 낱말을 쓰지 않는다(FORBIDDEN, 시험이 검사).
    조건 카드의 상태 구절(STATE_PHRASES — 「진입 조건」 · 「이익실현 구간 도달/이탈」)만 지운 뒤 검사한다.
  · 보유 · 평단 · 수량을 읽지도 쓰지도 않는다 — 입력은 위 두 파일뿐.
  · 이벤트 문장은 정해진 어휘(정규식)로만 옮긴다 — 파일의 자유 문장을 그대로 싣지 않는다.
  · 새 비밀값 없음. 상태 파일은 열쇠(티커 · 이벤트 종류)만 담는다.
  · 상태 파일이 없으면 이번 입력을 **기준선으로만 저장**하고 보내지 않는다(첫 회차 폭주 방지).
  · 두 채널을 모두 설정했는데 하나만 성공해도 실패로 본다(상태 미저장) — 성공한 채널에 중복이 갈 수는 있어도 잃지는 않는다.

## 쓰는 법

  PYTHONPATH=src python3 tools/notify_signals.py                # 실제 발송 + 상태 · 결정함 기록
  PYTHONPATH=src python3 tools/notify_signals.py --dry-run      # 문구만 출력, 아무것도 쓰지 않음
  PYTHONPATH=src python3 tools/notify_signals.py --baseline     # 지금 입력을 기준선으로만 저장

종료코드: 0 정상(보낼 것이 없거나 보냄/건너뜀) · 1 발송 실패(상태 미저장) · 2 금칙어/입력 오류(전문 출력)
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from multica_quant_ops.fundamentals.notify import deliver

EVENTS_REL = "ops/signals/local_change_events.csv"
KILL_REL = "ops/quant/kill_status.csv"
COND_REL = "ops/quant/today_signals.csv"
COND_LOG_REL = "ops/quant/condition_signal_log.csv"
EARN_REL = "ops/earnings/calendar.csv"
EARN_WINDOWS = (("D-3", 0, 3), ("D-7", 4, 7))   # (이름, 발표까지 남은 날 최소, 최대) — 창마다 한 번   # condition_cards가 RETAIN_DAYS만큼 쌓는다 — 발송 실패분도 남는다
STATE_REL = "ops/signals/notify_state.json"
LEDGERS_REL = "ops/ledgers"
LOCAL_TZ = ZoneInfo("Asia/Seoul")

# 「확인 대기」(kill_check confirm_by 전)는 일부러 뺀다 — 대표가 확인일까지 발동으로 세지 않기로 했다(2026-10-12 B-3 2차).
# confirm_by가 지나 「발동」으로 바뀌면 그때 새 열쇠(kill|…|발동)로 알린다.
KILL_NOTIFY = ("발동", "근접")
CHANNELS = ["discord", "telegram"]
RETAIN_DAYS = 120          # 변화 이벤트 열쇠를 상태에 남기는 기간(파일에 아직 있는 것은 늘 남긴다)
MESSAGE_MAX = 1800         # Discord 한도 2000자 아래
PROPOSAL_MAX = 300

# 지시형 낱말 · 보유 언급 — 문구 어디에도 있어서는 안 된다(tests/test_notify_signals.py가 검사).
FORBIDDEN = (
    "매수", "매도", "사세요", "파세요", "사라", "팔아", "목표가", "목표주가", "도달", "추천", "진입", "청산",
    "손절", "익절", "비중", "보유", "평단", "수량", "주문", "buy", "sell",
)

# 조건 카드(tools/condition_cards.py)의 상태 어휘 — 금칙어 「진입」 · 「도달」을 품지만 지시가 아니라 상태를 말하는 고정 구절.
# 검사 전에 이 구절만 지운다. 구절 밖의 「진입」 · 「도달」은 그대로 걸린다(tests/test_condition_cards.py가 검사).
STATE_PHRASES = ("진입 조건", "이익실현 구간 도달", "이익실현 구간 이탈")

_CROSS = re.compile(r"(50|200)일선 (상향|하향)돌파")
_JUMP = re.compile(r"급변 ([+-]\d+(?:\.\d+)?)%")


class ForbiddenWordError(RuntimeError):
    """문구에 금칙어가 있다 — 보내지 않고 멈춘다."""


def _load_inbox():
    spec = importlib.util.spec_from_file_location("decision_inbox", REPO / "tools" / "decision_inbox.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("decision_inbox", mod)
    spec.loader.exec_module(mod)
    return mod


inbox = _load_inbox()


@dataclass(frozen=True)
class Item:
    key: str
    kind: str            # "chg" | "kill" | "cond" | "earn"
    ticker: str
    text: str            # 사람이 읽는 한 줄(고정 어휘)
    run_date: str = ""


def _read_csv(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    text = path.read_bytes().decode("utf-8-sig")
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)] if text else []


def describe_event(event: str) -> str:
    """event 원문 → 고정 어휘 한 줄. 알아보는 조각만 옮기고, 하나도 못 알아보면 원문 확인을 부탁한다."""
    parts = [f"{m.group(1)}일선 {m.group(2)}돌파" for m in _CROSS.finditer(event)]
    parts += [f"급변 {m.group(1)}%" for m in _JUMP.finditer(event)]
    return " · ".join(parts) if parts else "변화 감지(원문 확인)"


def change_items(root: Path) -> list[Item]:
    items = []
    for r in _read_csv(root / EVENTS_REL):
        run_date, ticker, event = r.get("run_date", ""), r.get("ticker", ""), r.get("event", "")
        if not (run_date and ticker and event):
            continue
        items.append(Item(f"chg|{run_date}|{ticker}|{event}", "chg", ticker, describe_event(event), run_date))
    return items


def kill_items(root: Path) -> list[Item]:
    items = []
    for r in _read_csv(root / KILL_REL):
        status = r.get("status", "")
        if status not in KILL_NOTIFY:
            continue
        t, rid = r.get("ticker", ""), r.get("id", "")
        detail = f" — {r.get('metric', '')} {r.get('detail', '')}".rstrip() if r.get("detail") else ""
        items.append(Item(f"kill|{t}|{rid}|{status}", "kill", t, f"킬 기준 {rid} {status}{detail}"))
    return items


def cond_items(root: Path) -> list[Item]:
    """조건 카드 변화 — today_signals.csv와 신호 로그(condition_signal_log.csv)의 합집합, 한 행이 한 이벤트.
    today_signals는 다음 회차가 새로 쓰므로, 발송이 실패한 회차의 변화는 로그에서 다시 고른다(리뷰 #132 P2).
    문장은 그 파일의 고정 어휘(변화 · 조건ID · 조건 · 요약)만 옮긴다."""
    items: list[Item] = []
    seen: set[str] = set()
    for r in _read_csv(root / COND_LOG_REL) + _read_csv(root / COND_REL):
        asof, t, cid, change = r.get("asof", ""), r.get("티커", ""), r.get("조건ID", ""), r.get("변화", "")
        if not (asof and t and cid and change):
            continue
        name = f" {r['종목명']}" if r.get("종목명") else ""
        text = f"{change} — {cid} {r.get('조건', '')} ({r.get('요약', '')})"
        key = f"cond|{asof}|{t}|{cid}|{change}"
        if key not in seen:
            seen.add(key)
            items.append(Item(key, "cond", t + name, text, asof))
    return items


def _load_earnings():
    spec = importlib.util.spec_from_file_location("collect_earnings", REPO / "tools" / "collect_earnings.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("collect_earnings", mod)
    spec.loader.exec_module(mod)
    return mod


def earn_items(root: Path, today: date) -> list[Item]:
    """코어 종목의 발표 예정일이 D-7 · D-3 창에 들면 한 건. 같은 (발표일 · 티커 · 창)은 상태 열쇠가 한 번만 보낸다."""
    ce = _load_earnings()
    core = set(ce.core_tickers(root))
    items: list[Item] = []
    for r in _read_csv(root / EARN_REL):
        t, d = r.get("ticker", ""), r.get("report_date", "")
        if t not in core:
            continue
        try:
            left = (date.fromisoformat(d) - today).days
        except ValueError:
            continue
        for name, lo, hi in EARN_WINDOWS:
            if lo <= left <= hi:
                # 열쇠에는 창 이름(D-3 · D-7 — 중복 발송 억제용), 사람이 읽는 라벨에는 실제 남은 날(N4: 「D-3 … 남은 0일」 방지)
                label = "발표 당일" if left == 0 else f"D-{left}"
                text = f"어닝 {label} — 발표 예정 {d} (남은 {left}일 · 원천 {r.get('source') or '캘린더'})"
                items.append(Item(f"earn|{d}|{t}|{name}", "earn", t, text, d))
    return items


# ── 상태 ─────────────────────────────────────────────────────────────────────
def load_state(root: Path) -> set[str] | None:
    """상태 파일의 열쇠 집합. 파일이 없으면 None(기준선 회차). 깨졌으면 덮지 않고 멈춘다."""
    p = root / STATE_REL
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        keys = data["keys"]
        if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
            raise ValueError("keys가 문자열 목록이 아니다")
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise SystemExit(f"{STATE_REL}를 읽지 못했다 — 덮지 않고 멈춘다: {type(e).__name__}: {e}")
    return set(keys)


def next_state_keys(prev: set[str], items: list[Item], today: date) -> list[str]:
    """다음 상태 열쇠. 킬은 지금 걸린 것만(풀렸다가 다시 걸리면 다시 알린다), 변화 · 조건은 RETAIN_DAYS 동안 + 파일에 있는 것."""
    current = {i.key for i in items}
    cutoff = (today - timedelta(days=RETAIN_DAYS)).isoformat()
    keep = {k for k in prev if k.startswith(("chg|", "cond|", "earn|")) and k.split("|", 2)[1] >= cutoff}
    return sorted(keep | current)


def save_state(root: Path, keys: list[str], today: date) -> None:
    p = root / STATE_REL
    p.parent.mkdir(parents=True, exist_ok=True)
    body = {"version": 1, "updated_on": today.isoformat(), "keys": keys}
    p.write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# ── 문구 ─────────────────────────────────────────────────────────────────────
def check_forbidden(text: str, allowed: tuple[str, ...] = ()) -> None:
    """금칙어가 있으면 ForbiddenWordError. allowed(보통 STATE_PHRASES)에 든 고정 구절은 지운 뒤에 본다."""
    low = text.lower()
    for phrase in allowed:
        low = low.replace(phrase.lower(), " ")
    hits = [w for w in FORBIDDEN if w in low]
    if hits:
        raise ForbiddenWordError(f"금칙어 {hits}가 문구에 있다 — 보내지 않는다. 전문:\n{text}")


def build_message(new: list[Item], today: date) -> str:
    chg = [i for i in new if i.kind == "chg"]
    kill = [i for i in new if i.kind == "kill"]
    cond = [i for i in new if i.kind == "cond"]
    earn = [i for i in new if i.kind == "earn"]
    lines = [f"[신호 확인 요청] {today.isoformat()} — 지난 회차 이후 새로 생긴 변화 {len(new)}건"]
    if kill:
        lines.append("■ 킬 기준 상태 — 원문을 확인해 주세요")
        lines += [f"- {i.ticker}: {i.text[len('킬 기준 '):]}" for i in kill]
    if chg:
        lines.append("■ 이동평균선 · 급변 — 차트를 확인해 주세요")
        lines += [f"- {i.ticker} ({i.run_date}): {i.text}" for i in chg]
    if cond:
        lines.append("■ 조건 상태 변화 — 종목 카드(웹 「오늘」 탭)를 확인해 주세요")
        lines += [f"- {i.ticker} ({i.run_date}): {i.text}" for i in cond]
    if earn:
        lines.append("■ 실적 발표 일정(코어) — 직전 분기 브리프(ops/analysis/earnings) · 공시 원문을 확인해 주세요")
        lines += [f"- {i.ticker}: {i.text}" for i in earn]
    lines.append("판단은 결정함(시트)에서 사람이 합니다. 이 알림은 확인 요청이며 지시가 아닙니다.")
    msg = "\n".join(lines)
    if len(msg) > MESSAGE_MAX:
        cut = msg[:MESSAGE_MAX].rsplit("\n", 1)[0]
        shown = cut.count("\n- ") + (1 if cut.startswith("- ") else 0)
        msg = cut + f"\n… 외 {max(len(new) - shown, 0)}건은 결정함 제안 파일 · 웹 「오늘」 탭에서 확인하세요."
    check_forbidden(msg, STATE_PHRASES)
    return msg


# ── 결정함 행 (B-2) ───────────────────────────────────────────────────────────
def proposal_rows(new: list[Item], today: date) -> list[dict]:
    """킬은 (티커·ID)마다, 변화는 티커마다 한 행. proposal은 한 줄 · 300자 이내 · 티커를 문장에 넣는다(row_key에 ticker가 없다)."""
    rows: list[dict] = []
    for i in (x for x in new if x.kind == "kill"):
        rows.append(_row(today, i.ticker, f"{i.ticker} {i.text} — 판정 근거를 확인해 주세요", KILL_REL))
    by_t: dict[str, list[Item]] = {}
    for i in (x for x in new if x.kind == "chg"):
        by_t.setdefault(i.ticker, []).append(i)
    for t, its in sorted(by_t.items()):
        what = "; ".join(f"{i.run_date} {i.text}" for i in its)
        rows.append(_row(today, t, f"{t} 신호 변화 — {what}. 차트를 확인해 주세요", EVENTS_REL))
    for i in (x for x in new if x.kind == "earn"):
        rows.append(_row(today, i.ticker, f"{i.ticker} {i.text} — 직전 분기 브리프 · 공시 원문 확인 요청", EARN_REL))
    for r in rows:
        check_forbidden(r["proposal"])
    return rows


def _row(today: date, ticker: str, proposal: str, evidence: str) -> dict:
    if len(proposal) > PROPOSAL_MAX:
        proposal = proposal[: PROPOSAL_MAX - 1] + "…"
    return {"proposed_on": today.isoformat(), "source": "signal", "ticker": ticker, "kind": "확인요청",
            "proposal": proposal, "evidence_path": evidence}


# ── 한 회차 ───────────────────────────────────────────────────────────────────
def run(root: Path, today: date, env: dict[str, str], channels: list[str] | None = None,
        dry_run: bool = False, baseline: bool = False) -> int:
    channels = channels or CHANNELS
    items = kill_items(root) + change_items(root) + cond_items(root) + earn_items(root, today)
    prev = load_state(root)

    if baseline or prev is None:
        why = "--baseline" if baseline else "상태 파일 없음"
        if dry_run:
            print(f"[dry-run] 기준선만 저장하게 된다({why}) — 열쇠 {len(items)}개, 보내지 않음")
            return 0
        save_state(root, next_state_keys(prev or set(), items, today), today)
        print(f"기준선 저장({why}): 열쇠 {len(items)}개 — 보내지 않았다")
        return 0

    new = [i for i in items if i.key not in prev]
    if not new:
        keys = next_state_keys(prev, items, today)
        if not dry_run and set(keys) != prev:
            save_state(root, keys, today)
            print("새 이벤트 없음 — 풀린 킬 열쇠 · 오래된 열쇠만 정리했다")
        else:
            print("새 이벤트 없음 — 보내지 않았다")
        return 0

    try:
        message = build_message(new, today)
        rows = proposal_rows(new, today)
    except ForbiddenWordError as e:
        print(f"::error::{e}", file=sys.stderr)
        return 2

    if dry_run:
        print(message)
        print(f"\n[dry-run] 결정함 제안 {len(rows)}행 · 상태·결정함 파일은 쓰지 않음")
        return 0

    result = deliver(message, channels, env, label="signal")
    if result.failed:
        print(f"::error::발송 실패({', '.join(result.failed)}) — 상태와 결정함 행을 쓰지 않는다. 다음 회차가 다시 시도한다.",
              file=sys.stderr)
        return 1
    if not result.sent:
        print("보낼 채널(Secrets)이 없어 발송을 건너뛰었다 — 결정함 행만 적는다.")

    prop = root / LEDGERS_REL / f"decision_inbox_proposed_{today.strftime('%Y%m%d')}.csv"
    added = inbox.merge_proposed(prop, rows)
    save_state(root, next_state_keys(prev, items, today), today)
    print(f"새 이벤트 {len(new)}건 — 결정함 {prop.relative_to(root)}에 {added}행 · 상태 저장")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--root", type=Path, default=REPO)
    ap.add_argument("--today", type=date.fromisoformat, help="기준일(생략하면 Asia/Seoul 오늘)")
    ap.add_argument("--channel", action="append", choices=CHANNELS, dest="channels")
    ap.add_argument("--dry-run", action="store_true", help="문구만 출력, 아무것도 보내거나 쓰지 않음")
    ap.add_argument("--baseline", action="store_true", help="지금 입력을 기준선으로만 저장(보내지 않음)")
    a = ap.parse_args(argv)
    today = a.today or datetime.now(LOCAL_TZ).date()
    return run(a.root.resolve(), today, dict(os.environ), a.channels, a.dry_run, a.baseline)


if __name__ == "__main__":
    sys.exit(main())
