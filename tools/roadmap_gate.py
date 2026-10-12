#!/usr/bin/env python3
"""고도화 로드맵의 관문 상태를 이미 있는 산출물에서 **읽기만 해서** 낸다.

## 왜 필요한가 (2026-09-29)

로드맵(`docs/AI투자시스템_고도화_로드맵_20260929.md`)은 단계 사이에 관문을 둔다. 관문이 말로만 있으면
다음 단계를 열지 말지가 그때그때의 기분으로 정해진다. 그래서 관문을 **재는 도구**를 먼저 둔다.
이 도구는 새 데이터를 만들지 않는다 — `loop_health.json` · `routines.json` · `assets.jsonl`과
보고 파일이 있는지만 읽는다. 아무것도 쓰지 않는다.

## 로드맵 초안의 문턱값 둘을 고친 이유

초안은 「루틴 증거 없음 ≤ 2」와 「지금 없음 0」이었다. 실측해 보니 둘 다 틀린 문턱이었다.

- 증거 없음 7건 중 4건은 **설계상 비어 있고 사유가 적혀 있다**(사람이 보는 행동 · 분기 · 연 1회 · 시트 로그).
  고쳐야 하는 것은 「증거가 없다」가 아니라 **「증거가 없는데 왜 없는지도 안 적혀 있다」**(지금 3건)다.
- 「지금 없음」 65건은 되살릴 수 없는 산출물의 **기록**이다. 0으로 만들 대상이 아니다.
  세어야 하는 것은 그 65건 중 **뜻이 안 적힌 것**(지금 0건)이다.

## 판정 넷

| 판정 | 뜻 |
|---|---|
| 통과 | 재었고 문턱 안이다 |
| 미달 | 재었고 문턱 밖이다 |
| 미측정 | 재는 자료가 아직 없다 — 통과로 치지 않는다 |
| 측정불가 | 구조적으로 지금은 잴 수 없다(예: 판단 적중률은 2027-01 이후) |

`--strict`는 지정한 단계에 **미달이나 미측정이 하나라도 있으면** 종료코드 1이다. 미측정을 통과로
치지 않는 것이 이 도구의 요점이다 — 재지 않은 것을 「문제없음」이라고 부르지 않는다.
"""

import argparse
import csv
import json
import sys
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[1]

PASS, FAIL, UNMEASURED, UNMEASURABLE = "통과", "미달", "미측정", "측정불가"

# 주간 손작업 시간 기록(로드맵 P5). 원본은 기기 06_데이터·대장, 레포 사본은 backup-ledgers가 가져온다.
# 한 작업이 끝날 때마다 한 줄 — week_end는 그 주 금요일, kind는 「기계적」(명령 붙여넣기·복사 같은 손) 또는 「판단」(읽고 결정하는 시간).
# 관문은 기계적 분만 센다 — 판단 시간은 자동화 대상이 아니라서 줄이려는 값이 아니다.
MANUAL_LOG = "manual_time_log.csv"
MANUAL_HEADER = ["week_end", "date", "task", "minutes", "kind", "note"]
MANUAL_KINDS = ("기계적", "판단")
MANUAL_LIMIT_MIN = 30

# 결정함(W2-2 · 2026-10-08). 시트 「결정함」 탭이 Drive로 내보낸 것을 세션이 06에 받고, backup-ledgers가 레포 사본으로 가져온다.
# 머리글 · 어휘는 tools/decision_inbox.py와 같다(시험이 둘을 맞춰 본다). 사람이 decision을 고르고 decided_on이 찍힌 행만 센다.
INBOX_LOG = "decision_inbox.csv"
INBOX_HEADER_V1 = ["proposed_on", "source", "ticker", "kind", "proposal", "evidence_path",
                   "decision", "decided_on", "note"]
# v2(R-4 결정 저널) — confidence · expected 열이 뒤에 붙는다. 이 관문은 두 열을 읽지도 세지도 않는다(옛 9열도 계속 읽는다).
INBOX_HEADER = INBOX_HEADER_V1 + ["confidence", "expected"]
INBOX_DECISIONS = ("승인", "기각", "보류")
INBOX_WINDOW_DAYS = 7
LOCAL_TZ = ZoneInfo("Asia/Seoul")

# 「미측정」이 곧 관문 실패라는 뜻은 아니지만 통과도 아니다 — --strict가 막는다.
BLOCKING = {FAIL, UNMEASURED}


@dataclass(frozen=True)
class Gate:
    stage: int  # 이 관문이 여는 단계(0→1 관문이면 1)
    key: str
    label: str
    threshold: str
    value: str
    verdict: str
    note: str = ""


def _read_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _read_jsonl(path: Path) -> list[dict] | None:
    if not path.exists():
        return None
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def manual_minutes(path: Path) -> dict | None:
    """손작업 기록에서 **가장 최근 주(week_end 최대)**의 분 합계를 kind별로 낸다.

    파일이 없거나 · 헤더가 다르거나 · 셀 수 있는 행이 하나도 없으면 None(미측정). 잘못된 행(날짜·숫자·kind 아님)은
    세지 않고 `건너뜀`에 개수만 남긴다 — 조용히 0으로 치지 않으려는 것이다.
    """
    if not path.exists():
        return None
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != MANUAL_HEADER:
                return None
            rows = list(reader)
    except (OSError, ValueError):
        return None
    by_week: dict[date, dict[str, int]] = {}
    skipped = 0
    for r in rows:
        try:
            week = date.fromisoformat((r.get("week_end") or "").strip())
            minutes = int((r.get("minutes") or "").strip())
            kind = (r.get("kind") or "").strip()
            if minutes < 0 or kind not in MANUAL_KINDS:
                raise ValueError
        except ValueError:
            skipped += 1
            continue
        by_week.setdefault(week, {k: 0 for k in MANUAL_KINDS})[kind] += minutes
    if not by_week:
        return None
    latest = max(by_week)
    return {"week_end": latest.isoformat(), **by_week[latest], "주_수": len(by_week), "건너뜀": skipped}


def inbox_week(path: Path, today: date) -> dict | None:
    """결정함 사본에서 **today를 끝으로 한 7일** 안에 사람이 처리한 행을 센다.

    파일이 없거나 · 머리글이 다르거나 · 행이 하나도 없으면 None(미측정). decision이 어휘 밖이거나
    decided_on이 날짜가 아닌 처리 행은 세지 않고 `건너뜀`에 개수만 남긴다.
    """
    if not path.exists():
        return None
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if [h.strip() for h in (reader.fieldnames or [])] not in (INBOX_HEADER, INBOX_HEADER_V1):
                return None
            rows = list(reader)
    except (OSError, ValueError):
        return None
    if not rows:
        return None
    start = today - timedelta(days=INBOX_WINDOW_DAYS - 1)
    week = done = waiting = skipped = 0
    latest: date | None = None
    for r in rows:
        dec = (r.get("decision") or "").strip()
        if not dec:
            waiting += 1
            continue
        try:
            if dec not in INBOX_DECISIONS:
                raise ValueError
            d = date.fromisoformat((r.get("decided_on") or "").strip())
        except ValueError:
            skipped += 1
            continue
        done += 1
        latest = d if latest is None or d > latest else latest
        week += start <= d <= today
    return {"이번주": week, "처리": done, "대기": waiting, "건너뜀": skipped,
            "최근처리": latest.isoformat() if latest else None,
            "구간": f"{start.isoformat()}~{today.isoformat()}"}


def measure(root: Path, today: date | None = None) -> dict:
    """산출물에서 숫자를 뽑는다. 파일이 없으면 그 항목은 None — 조용히 0으로 치지 않는다.

    today는 결정함의 7일 구간 끝(생략하면 Asia/Seoul 오늘). 시험은 날짜를 넘겨 고정한다.
    """
    ledgers = root / "ops" / "ledgers"
    today = today or datetime.now(LOCAL_TZ).date()
    health = _read_json(ledgers / "loop_health.json")
    routines = _read_json(ledgers / "routines.json")
    assets = _read_jsonl(ledgers / "assets.jsonl")

    out: dict = {"기준일": None, "밀림_임박": None, "기록없음": None, "수동확인": None, "사유_미기재": None,
                 "자산": None, "의미_빈칸": None, "지금없음_의미_빈칸": None,
                 "손작업": manual_minutes(ledgers / MANUAL_LOG),
                 "결정함": inbox_week(ledgers / INBOX_LOG, today),
                 "진단_보고": 0, "진단_연속주": 0}

    if health is not None:
        out["기준일"] = health.get("checked_on")
        items = health.get("루틴", [])
        out["밀림_임박"] = sum(1 for r in items if r.get("상태") in ("밀림", "임박"))
        out["기록없음"] = sum(1 for r in items if r.get("상태") == "기록없음")
        out["수동확인"] = sum(1 for r in items if r.get("상태") == "수동확인")
        # 수동확인(2026-10-12 기록없음에서 갈라냄)도 증거가 없는 것이다 — 왜 없는지는 똑같이 적혀 있어야 한다
        no_record = [r["id"] for r in items if r.get("상태") in ("기록없음", "수동확인")]
        if routines is not None:
            reasons = {r["id"]: (r.get("기록_없는_이유") or "").strip()
                       for r in routines.get("루틴", [])}
            out["사유_미기재"] = sorted(i for i in no_record if not reasons.get(i))

    if assets is not None:
        out["자산"] = len(assets)
        blank = [a for a in assets if not ((a.get("human") or {}).get("meaning") or "").strip()]
        out["의미_빈칸"] = len(blank)
        out["지금없음_의미_빈칸"] = sum(
            1 for a in blank if (a.get("rule") or {}).get("tracked") is False
        )

    analysis = root / "ops" / "analysis"
    reports = sorted(analysis.glob("self_diagnosis_*.md")) if analysis.is_dir() else []
    out["진단_보고"] = len(reports)
    out["진단_연속주"] = consecutive_weeks(
        [d for d in (_report_date(p.name) for p in reports) if d is not None]
    )
    return out


def _report_date(name: str) -> date | None:
    """`self_diagnosis_20260929.md` → 2026-09-29. 날짜가 아니면 None(세지 않는다)."""
    stem = name.removesuffix(".md").removeprefix("self_diagnosis_")
    try:
        return datetime.strptime(stem, "%Y%m%d").date()
    except ValueError:
        return None


def consecutive_weeks(dates: list[date]) -> int:
    """가장 최근 보고에서 거슬러 올라가며 **이어진** 달력 주(월요일 시작) 수.

    한 주에 보고가 여러 개여도 한 주로 센다 — 재실행 · 수동 실행이 며칠 이어져도 하루치가 한 주가 되지
    않게(2026-10-08 PR #101 Codex 리뷰: 월~목 네 개가 「4주」로 세어졌다). 보고가 없는 주가 끼면 끊긴다.
    """
    if not dates:
        return 0
    weeks = sorted({d - timedelta(days=d.weekday()) for d in dates}, reverse=True)
    run = 1
    for newer, older in zip(weeks, weeks[1:], strict=False):
        if (newer - older).days != 7:
            break
        run += 1
    return run


def _gate(stage: int, key: str, label: str, threshold: str, value, ok: bool | None,
          note: str = "", *, unmeasurable: bool = False) -> Gate:
    if unmeasurable:
        verdict = UNMEASURABLE
    elif ok is None:
        verdict = UNMEASURED
    else:
        verdict = PASS if ok else FAIL
    shown = "—" if value is None else str(value)
    return Gate(stage, key, label, threshold, shown, verdict, note)


def judge(m: dict) -> list[Gate]:
    gates: list[Gate] = []
    lag = m["밀림_임박"]
    gates.append(_gate(1, "lag", "밀림 · 임박 루틴", "= 0", lag,
                       None if lag is None else lag == 0,
                       "loop_health.json — 밀린 루틴이 있으면 새 일을 얹기 전에 그것부터"))
    miss = m["사유_미기재"]
    gates.append(_gate(1, "reason", "증거 없음 · 사유 미기재", "= 0",
                       None if miss is None else f"{len(miss)} {miss}",
                       None if miss is None else len(miss) == 0,
                       "증거가 없는 것은 괜찮다. 왜 없는지 안 적힌 것이 문제다"))
    gone = m["지금없음_의미_빈칸"]
    gates.append(_gate(1, "gone", "지금 없음 자산 중 뜻 없는 것", "= 0", gone,
                       None if gone is None else gone == 0,
                       "되살릴 수 없는 산출물의 기록은 남겨 둔다 — 뜻만 있으면 된다"))
    blank = m["의미_빈칸"]
    gates.append(_gate(1, "blank", "의미 빈칸 자산", "= 0", blank,
                       None if blank is None else blank == 0))
    man = m["손작업"]
    if man is None:
        gates.append(_gate(1, "manual", "주간 손작업 시간(기계적)", f"≤ {MANUAL_LIMIT_MIN}분", None, None,
                           f"재는 자료가 없다 — 기기 06의 {MANUAL_LOG}에 금요일마다 적고 backup-ledgers로 가져온다"))
    else:
        mech = man["기계적"]
        note = (f"{man['week_end']} 마감 주 · 판단 {man['판단']}분은 세지 않음 · 기록 {man['주_수']}주"
                + (f" · 못 읽은 행 {man['건너뜀']}" if man["건너뜀"] else ""))
        gates.append(_gate(1, "manual", "주간 손작업 시간(기계적)", f"≤ {MANUAL_LIMIT_MIN}분", f"{mech}분",
                           mech <= MANUAL_LIMIT_MIN, note))

    n, run = m["진단_보고"], m["진단_연속주"]
    gates.append(_gate(2, "report", "자기진단 보고 연속 도착", "≥ 4주", f"{run}주 ({n}건)",
                       None if n == 0 else run >= 4,
                       "보고 파일 ops/analysis/self_diagnosis_<날짜>.md — 아직 없으면 1단계 산출물이 없다는 뜻"))
    inbox = m.get("결정함")
    if inbox is None:
        gates.append(_gate(2, "inbox", "결정함에서 사람이 처리한 행", "> 0 / 주", None, None,
                           f"재는 자료가 없다 — 시트 「결정함」 탭을 Drive {INBOX_LOG}로 내보내고 06에 받은 뒤 "
                           "backup-ledgers로 가져온다"))
    else:
        note = (f"{inbox['구간']} · 누적 처리 {inbox['처리']} · 대기 {inbox['대기']}"
                + (f" · 마지막 처리 {inbox['최근처리']}" if inbox["최근처리"] else "")
                + (f" · 못 읽은 행 {inbox['건너뜀']}" if inbox["건너뜀"] else ""))
        gates.append(_gate(2, "inbox", "결정함에서 사람이 처리한 행", "> 0 / 주", f"{inbox['이번주']}행",
                           inbox["이번주"] > 0, note))
    gates.append(_gate(3, "hit", "판단 적중률(실현수익률 대조)", "측정 가능", None, None,
                       "2027-01 이후에야 대조할 스냅샷이 쌓인다(제약 대장 outcome-axis-empty-until-2027)",
                       unmeasurable=True))
    return gates


def render(m: dict, gates: list[Gate], stage: int | None) -> str:
    lines = [f"로드맵 관문 — 기준일 {m['기준일'] or '알 수 없음'} (읽기 전용)"]
    for g in gates:
        if stage is not None and g.stage != stage:
            continue
        lines.append(f"  [{g.verdict}] {g.stage - 1}→{g.stage} {g.label}: {g.value} (문턱 {g.threshold})")
        if g.note:
            lines.append(f"        {g.note}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--root", type=Path, default=REPO)
    ap.add_argument("--stage", type=int, choices=(1, 2, 3),
                    help="이 단계를 여는 관문만(1 = 0→1). 생략하면 전부")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true",
                    help="지정 단계에 미달·미측정이 있으면 종료코드 1")
    args = ap.parse_args(argv)

    m = measure(args.root)
    gates = judge(m)
    if args.json:
        print(json.dumps({"측정": m, "관문": [asdict(g) for g in gates]},
                         ensure_ascii=False, indent=1))
    else:
        print(render(m, gates, args.stage))
    if args.strict:
        scope = [g for g in gates if args.stage is None or g.stage == args.stage]
        return 1 if any(g.verdict in BLOCKING for g in scope) else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
