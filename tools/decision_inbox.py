#!/usr/bin/env python3
"""결정함(W2-2) — 세션 제안 파일을 검사하고, 사람이 처리한 결과를 센다 (2026-10-08 신설).

## 흐름 (설계 §12-3)

  ① 세션이 `ops/ledgers/decision_inbox_proposed_<YYYYMMDD>.csv`를 쓴다(이 도구 --check로 검사 · 커밋).
  ② 시트 v5.21 `refreshDecisionInbox_`가 GitHub의 제안 파일을 모두 읽어 「결정함」 탭에 **없는 행만** 붙인다.
  ③ 사람이 탭에서 decision(승인 · 기각 · 보류)을 고르고 필요하면 note를 적는다.
  ④ 시트 `exportDecisionInbox_`가 탭 전체를 Drive `decision_inbox.csv`로 내보낸다(decided_on 빈칸은 내보내는 날로 채움).
  ⑤ 세션이 그 파일을 기기 06_데이터·대장에 받고, backup-ledgers가 레포 사본 `ops/ledgers/decision_inbox.csv`로 가져온다.
  ⑥ `tools/roadmap_gate.py`의 결정함 관문이 사본에서 「최근 7일 안에 사람이 처리한 행」을 센다.

## 지키는 것

  · 세션은 사람 열(decision · decided_on · note · confidence · expected)을 쓰지 않는다 — 제안 파일에는 그 열이 아예 없다.
  · 근거 없는 제안은 받지 않는다 — evidence_path가 `ops/…` 또는 `repo:<경로>`이고 레포에 실제로 있어야 한다.
  · 회사 자료(고객사 이름 · 파일 제목 · 메일 주소)는 제안 문장에 쓰지 않는다 — 이 도구가 막지는 못하므로 쓰는 쪽이 지킨다.

## 쓰는 법

  python3 tools/decision_inbox.py --check                  # ops/ledgers/decision_inbox_proposed_*.csv 전부
  python3 tools/decision_inbox.py --check <파일> [...]
  python3 tools/decision_inbox.py --summary ops/ledgers/decision_inbox.csv
  python3 tools/decision_inbox.py --check-ai                # ops/ledgers/decision_journal_ai_*.csv 전부
  python3 tools/decision_inbox.py --check-premortem         # ops/ledgers/decision_premortem_*.csv 전부

## AI 저널 제안 (2026-10-09 · 사용자 요청 「확신도 · 예상도 AI 분석으로」)

  사람 열 confidence · expected는 그대로 사람 몫이다(지침 4 — 적중률은 사람 판단을 잰다).
  세션은 같은 제안의 AI 의견을 `ops/ledgers/decision_journal_ai_<YYYYMMDD>.csv`에 따로 쓴다
  (proposed_on · source · kind · proposal = 제안 행 열쇠, ai_confidence 1~5 · ai_expected 한 줄 120자 · ai_basis 근거).
  시트 v5.24가 이 파일을 「결정함」 탭 옆 열(ai_confidence · ai_expected · ai_basis)에 보여 준다 — 내보내기에는 들어가지 않는다.
  2027-01 적중률 대조 때 사람과 AI를 나란히 볼 수 있게 남겨 두는 기록이다.

## 세션이 제안 행을 쓸 때의 규칙 (2026-10-09 · #126 이어서)

  세션이 손으로 `decision_inbox_proposed_<날짜>.csv`에 행을 쓸 때는 **같은 날** `decision_journal_ai_<날짜>.csv`에 그 행의
  ai_confidence(1~5) · ai_expected(한 줄 120자) · ai_basis(근거 경로 포함)를 같이 쓴다. 사람 열 confidence · expected는 절대 쓰지 않는다.
  tools/self_diagnosis.py · tools/notify_signals.py처럼 도구가 자동으로 쓰는 제안은 이 규칙의 대상 밖이다 — AI 의견을 지어내지 않는다.
  `--check-ai`가 제안 파일에 없는 행을 가리키는 AI 의견을 막는다(반대 방향 — 제안은 있는데 의견이 없는 행 — 은 자동 제안이 있어 막지 않는다).

## 프리모템 (2026-10-09 · 마스터플랜 B-4)

  kind=편입 · 규칙 제안 행에는 「이 결정이 틀린다면 이유 3가지」를 `ops/ledgers/decision_premortem_<YYYYMMDD>.csv`에 붙인다
  (proposed_on · source · kind · proposal = 제안 행 열쇠, reason_1~3 · check_by = 확인할 날 YYYY-MM-DD).
  이유는 한 줄 · 120자 이내 · 근거 경로(ops/·tools/·docs/…)가 들어간 문장. `--check-premortem`이 머리글 · 열쇠 실재 · 빈칸 · 길이 · 경로를 보고, 거꾸로 프리모템이 없는 편입·규칙 제안 행도 막는다(기준일 없음).
  시트 반영(GAS)은 별도 — 결정함 옆 열 premortem(3줄 합쳐 보여 주기).
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LEDGERS = "ops/ledgers"

PROPOSED_RE = re.compile(r"^decision_inbox_proposed_(\d{8})\.csv$")
PROPOSED_HEADER = ["proposed_on", "source", "ticker", "kind", "proposal", "evidence_path"]
# 결정 저널(마스터플랜 R-4 · Farnam Street) — confidence · expected는 v2에서 HUMAN_COLS 뒤에 붙은 사람 열이다.
# 적중률 대조는 2027-01 이후의 일이다: 이 도구는 열을 검사하고 **개수만** 센다(측정·적중률 계산 없음).
HUMAN_COLS_V1 = ["decision", "decided_on", "note"]
JOURNAL_COLS = ["confidence", "expected"]
HUMAN_COLS = HUMAN_COLS_V1 + JOURNAL_COLS
INBOX_FILE = "decision_inbox.csv"           # 시트가 내보낸 것(06 원본 · 레포 사본)
INBOX_HEADER_V1 = PROPOSED_HEADER + HUMAN_COLS_V1     # 옛 9열 — 계속 읽는다
INBOX_HEADER = PROPOSED_HEADER + HUMAN_COLS           # v2 11열
CONFIDENCE_RANGE = (1, 5)
EXPECTED_MAX = 120

SOURCES = ("self-diagnosis", "street-check", "valuation-checker", "red-team", "session", "signal")
KINDS = ("결함", "규칙", "편입", "확인요청", "삭제제안")
DECISIONS = ("승인", "기각", "보류")
PROPOSAL_MAX = 300

AI_RE = re.compile(r"^decision_journal_ai_(\d{8})\.csv$")
AI_HEADER = ["proposed_on", "source", "kind", "proposal", "ai_confidence", "ai_expected", "ai_basis"]
AI_BASIS_MAX = 300

PREMORTEM_RE = re.compile(r"^decision_premortem_(\d{8})\.csv$")
PREMORTEM_HEADER = ["proposed_on", "source", "kind", "proposal", "reason_1", "reason_2", "reason_3", "check_by"]
PREMORTEM_KINDS = ("편입", "규칙")
PREMORTEM_REASON_MAX = 120
REASON_PATH_RE = re.compile(r"(?:ops|tools|docs|src|tests|gas|\.github)/[\w./가-힣·\-]+")


def row_key(r: dict) -> str:
    """시트가 「이미 있는 행」을 가리는 열쇠 — GAS diKey_와 같은 규칙.

    ticker는 넣지 않는다(2026-10-08 첫 회차: 탭에서 MUFG가 8306으로 바뀌어 내보내졌다 — 티커 표기가 바뀌어도
    같은 제안이면 같은 행이다). 같은 날 같은 출처의 같은 문장은 티커가 달라도 한 제안으로 본다 — 제안 문장에 티커를 넣는다.
    """
    return "|".join((r.get(c) or "").strip() for c in ("proposed_on", "source", "kind", "proposal"))


def _read(path: Path) -> tuple[list[str], list[dict]]:
    text = path.read_bytes().decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text, newline=""))
    header = [h.strip() for h in (reader.fieldnames or [])]
    rows = [{(k or "").strip(): (v or "") for k, v in r.items()} for r in reader]
    return header, rows


def journal_problem(r: dict) -> str:
    """confidence(정수 1~5 · 빈칸 허용) · expected(한 줄 120자 이내 · 빈칸 허용) 검사. 문제가 없으면 빈 문자열."""
    conf = (r.get("confidence") or "").strip()
    if conf:
        lo, hi = CONFIDENCE_RANGE
        if not (conf.isascii() and conf.isdigit() and lo <= int(conf) <= hi):
            return f"confidence는 정수 {lo}~{hi} 또는 빈칸 — {conf!r}"
    exp = r.get("expected") or ""
    if "\n" in exp or "\r" in exp:
        return "expected는 한 줄"
    if len(exp.strip()) > EXPECTED_MAX:
        return f"expected는 {EXPECTED_MAX}자 이내 — {len(exp.strip())}자"
    return ""


def evidence_ok(ev: str, root: Path) -> str:
    """근거 경로 검사. 문제가 없으면 빈 문자열."""
    ev = ev.strip()
    if not ev:
        return "evidence_path 빈칸 — 근거 없는 제안은 받지 않는다"
    if not ev.startswith(("ops/", "repo:")):
        return f"evidence_path는 ops/… 또는 repo:<경로> — {ev!r}"
    rel = ev.removeprefix("repo:")
    if not rel or ".." in Path(rel).parts or rel.startswith("/"):
        return f"evidence_path가 레포 밖을 가리킨다 — {ev!r}"
    if not (root / rel).exists():
        return f"evidence_path가 레포에 없다 — {rel}"
    return ""


def check_file(path: Path, root: Path = REPO) -> list[str]:
    """제안 파일 하나의 문제 목록(빈 목록 = 통과)."""
    m = PROPOSED_RE.match(path.name)
    if not m:
        return [f"{path.name}: 파일 이름이 decision_inbox_proposed_<YYYYMMDD>.csv가 아니다"]
    try:
        ymd = m.group(1)
        file_day = date(int(ymd[:4]), int(ymd[4:6]), int(ymd[6:]))
    except ValueError:
        return [f"{path.name}: 파일 이름의 날짜가 날짜가 아니다"]
    raw = path.read_bytes()
    probs: list[str] = []
    if not raw.startswith(b"\xef\xbb\xbf"):
        probs.append(f"{path.name}: UTF-8 BOM이 없다(시트·엑셀이 한글을 깨뜨린다)")
    if b"\r" in raw:
        probs.append(f"{path.name}: 줄끝이 CRLF다(LF로)")
    try:
        header, rows = _read(path)
    except (UnicodeDecodeError, csv.Error) as e:
        return probs + [f"{path.name}: 읽지 못함 — {e}"]
    if header != PROPOSED_HEADER:
        return probs + [f"{path.name}: 머리글이 {PROPOSED_HEADER}가 아니다 — {header}"
                        + (" (사람 열은 세션이 쓰지 않는다)" if set(HUMAN_COLS) & set(header) else "")]
    if not rows:
        probs.append(f"{path.name}: 행이 없다")
    seen: set[str] = set()
    for i, r in enumerate(rows, start=2):
        where = f"{path.name}:{i}"
        try:
            d = date.fromisoformat(r["proposed_on"].strip())
            if d != file_day:
                probs.append(f"{where}: proposed_on {d}가 파일 날짜 {file_day}와 다르다")
        except ValueError:
            probs.append(f"{where}: proposed_on이 YYYY-MM-DD가 아니다 — {r['proposed_on']!r}")
        if r["source"].strip() not in SOURCES:
            probs.append(f"{where}: source 어휘 밖 — {r['source']!r} (허용 {', '.join(SOURCES)})")
        if r["kind"].strip() not in KINDS:
            probs.append(f"{where}: kind 어휘 밖 — {r['kind']!r} (허용 {', '.join(KINDS)})")
        prop = r["proposal"].strip()
        if not prop:
            probs.append(f"{where}: proposal 빈칸")
        elif len(prop) > PROPOSAL_MAX or "\n" in prop:
            probs.append(f"{where}: proposal은 한 줄 · {PROPOSAL_MAX}자 이내")
        why = evidence_ok(r["evidence_path"], root)
        if why:
            probs.append(f"{where}: {why}")
        k = row_key(r)
        if k in seen:
            probs.append(f"{where}: 같은 제안이 두 번 — {prop[:40]}")
        seen.add(k)
    return probs


def merge_proposed(path: Path, rows: list[dict]) -> int:
    """같은 날 파일이 있으면 없는 행만 덧붙인다(없으면 BOM+LF로 새로 만든다). 덧붙인 행 수를 돌려준다.

    기존 행은 순서·바이트를 건드리지 않는다. 머리글이 다르면 덮지 않고 멈춘다.
    self_diagnosis(A-1)와 notify_signals(B-2)가 같은 규칙으로 쓴다.
    """
    existing: list[dict] = []
    if path.is_file():
        head, existing = _read(path)
        if head != PROPOSED_HEADER:
            raise SystemExit(f"{path}: 머리글이 {PROPOSED_HEADER}가 아니다 — 덮지 않고 멈춘다")
    seen = {row_key(r) for r in existing}
    new = []
    for r in rows:
        k = row_key(r)
        if k not in seen:
            seen.add(k)
            new.append(r)
    if not new:
        return 0
    buf = io.StringIO(newline="")
    w = csv.DictWriter(buf, fieldnames=PROPOSED_HEADER, lineterminator="\n")
    if not path.is_file():
        w.writeheader()
    w.writerows(new)
    if path.is_file():
        raw = path.read_bytes()
        prefix = raw if raw.endswith(b"\n") else raw + b"\n"
    else:
        prefix = b"\xef\xbb\xbf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(prefix + buf.getvalue().encode("utf-8"))
    return len(new)


def proposed_files(root: Path = REPO) -> list[Path]:
    d = root / LEDGERS
    return sorted(d.glob("decision_inbox_proposed_*.csv")) if d.is_dir() else []


def summarize(path: Path) -> dict | None:
    """시트가 내보낸 decision_inbox.csv → 처리 현황. 없거나 머리글이 다르면 None(미측정)."""
    if not path.is_file():
        return None
    try:
        header, rows = _read(path)
    except (OSError, UnicodeDecodeError, csv.Error):
        return None
    if header not in (INBOX_HEADER, INBOX_HEADER_V1):
        return None
    v2 = header == INBOX_HEADER
    out = {"행": len(rows), "대기": 0, "건너뜀": 0, **{d: 0 for d in DECISIONS}}
    if v2:      # 저널 열은 개수만 센다 — 적중률 계산은 2027-01 이후
        out.update({"확신도기록": 0, "예상기록": 0, "저널오류": 0})
    for r in rows:
        if v2:
            if journal_problem(r):
                out["저널오류"] += 1
            else:
                out["확신도기록"] += bool(r["confidence"].strip())
                out["예상기록"] += bool(r["expected"].strip())
        dec = r["decision"].strip()
        if not dec:
            out["대기"] += 1
        elif dec in DECISIONS:
            out[dec] += 1
        else:
            out["건너뜀"] += 1
    return out


def ai_files(root: Path = REPO) -> list[Path]:
    d = root / LEDGERS
    return sorted(d.glob("decision_journal_ai_*.csv")) if d.is_dir() else []


def check_ai_file(path: Path, root: Path = REPO) -> list[str]:
    """AI 저널 제안 파일 하나의 문제 목록. 모든 행은 제안 파일에 있는 행(같은 열쇠)을 가리켜야 한다."""
    if not AI_RE.match(path.name):
        return [f"{path.name}: 파일 이름이 decision_journal_ai_<YYYYMMDD>.csv가 아니다"]
    raw = path.read_bytes()
    probs: list[str] = []
    if not raw.startswith(b"\xef\xbb\xbf"):
        probs.append(f"{path.name}: UTF-8 BOM이 없다")
    if b"\r" in raw:
        probs.append(f"{path.name}: 줄끝이 CRLF다(LF로)")
    try:
        header, rows = _read(path)
    except (UnicodeDecodeError, csv.Error) as e:
        return probs + [f"{path.name}: 읽지 못함 — {e}"]
    if header != AI_HEADER:
        return probs + [f"{path.name}: 머리글이 {AI_HEADER}가 아니다 — {header}"
                        + (" (사람 열 confidence · expected는 쓰지 않는다)" if set(HUMAN_COLS) & set(header) else "")]
    if not rows:
        probs.append(f"{path.name}: 행이 없다")
    known = {row_key(r) for f in proposed_files(root) for r in _read(f)[1]}
    seen: set[str] = set()
    for i, r in enumerate(rows, start=2):
        where = f"{path.name}:{i}"
        k = row_key(r)
        if k not in known:
            probs.append(f"{where}: 제안 파일에 없는 행 — {r['proposal'][:40]}")
        if k in seen:
            probs.append(f"{where}: 같은 행이 두 번")
        seen.add(k)
        if not r["ai_confidence"].strip() or not r["ai_expected"].strip():
            probs.append(f"{where}: ai_confidence · ai_expected는 빈칸이 아니어야 한다")
        why = journal_problem({"confidence": r["ai_confidence"], "expected": r["ai_expected"]})
        if why:
            probs.append(f"{where}: ai_{why}")
        basis = r["ai_basis"]
        if not basis.strip() or "\n" in basis or len(basis.strip()) > AI_BASIS_MAX:
            probs.append(f"{where}: ai_basis는 한 줄 · {AI_BASIS_MAX}자 이내 · 빈칸 아님")
    return probs


def premortem_files(root: Path = REPO) -> list[Path]:
    d = root / LEDGERS
    return sorted(d.glob("decision_premortem_*.csv")) if d.is_dir() else []


def check_premortem_file(path: Path, root: Path = REPO) -> list[str]:
    """프리모템 파일 하나의 문제 목록. 모든 행은 제안 파일의 kind=편입·규칙 행(같은 열쇠)을 가리켜야 한다."""
    if not PREMORTEM_RE.match(path.name):
        return [f"{path.name}: 파일 이름이 decision_premortem_<YYYYMMDD>.csv가 아니다"]
    raw = path.read_bytes()
    probs: list[str] = []
    if not raw.startswith(b"\xef\xbb\xbf"):
        probs.append(f"{path.name}: UTF-8 BOM이 없다")
    if b"\r" in raw:
        probs.append(f"{path.name}: 줄끝이 CRLF다(LF로)")
    try:
        header, rows = _read(path)
    except (UnicodeDecodeError, csv.Error) as e:
        return probs + [f"{path.name}: 읽지 못함 — {e}"]
    if header != PREMORTEM_HEADER:
        return probs + [f"{path.name}: 머리글이 {PREMORTEM_HEADER}가 아니다 — {header}"]
    if not rows:
        probs.append(f"{path.name}: 행이 없다")
    known = {row_key(r): r for f in proposed_files(root) for r in _read(f)[1]}
    seen: set[str] = set()
    for i, r in enumerate(rows, start=2):
        where = f"{path.name}:{i}"
        k = row_key(r)
        if k not in known:
            probs.append(f"{where}: 제안 파일에 없는 행 — {r['proposal'][:40]}")
        if k in seen:
            probs.append(f"{where}: 같은 행이 두 번")
        seen.add(k)
        if r["kind"].strip() not in PREMORTEM_KINDS:
            probs.append(f"{where}: kind는 {'·'.join(PREMORTEM_KINDS)}만 — {r['kind']!r}")
        for c in ("reason_1", "reason_2", "reason_3"):
            t = r[c]
            if not t.strip():
                probs.append(f"{where}: {c} 빈칸 — 이유는 3가지를 모두 채운다")
            elif "\n" in t or "\r" in t:
                probs.append(f"{where}: {c}는 한 줄")
            elif len(t.strip()) > PREMORTEM_REASON_MAX:
                probs.append(f"{where}: {c}는 {PREMORTEM_REASON_MAX}자 이내 — {len(t.strip())}자")
            elif not REASON_PATH_RE.search(t):
                probs.append(f"{where}: {c}에 근거 경로(ops/… tools/… docs/…)가 없다")
        if len({r[c].strip() for c in ("reason_1", "reason_2", "reason_3")}) < 3:
            probs.append(f"{where}: 이유 3가지가 서로 달라야 한다")
        try:
            by = date.fromisoformat(r["check_by"].strip())
            if by < date.fromisoformat(r["proposed_on"].strip()):
                probs.append(f"{where}: check_by {by}가 proposed_on보다 앞선다")
        except ValueError:
            probs.append(f"{where}: check_by/proposed_on이 YYYY-MM-DD가 아니다 — {r['check_by']!r}")
    return probs


def missing_premortem(root: Path = REPO) -> list[str]:
    """제안 파일의 kind=편입·규칙 행 중 프리모템 파일에 없는 것(역방향 검사). 새 제안이 프리모템 없이 들어오지 못하게 한다.

    기준일을 두지 않는다 — 2026-10-09 첫 프리모템 이후의 모든 제안이 대상이다(그 전 행은 첫 파일이 이미 채웠다)."""
    have: set[str] = set()
    for f in premortem_files(root):
        try:
            have |= {row_key(r) for r in _read(f)[1]}
        except (UnicodeDecodeError, csv.Error):
            continue        # 읽지 못한 파일은 check_premortem_file이 이미 NG로 센다 — 여기서 죽지 않는다
    out = []
    for f in proposed_files(root):
        for r in _read(f)[1]:
            if r["kind"].strip() in PREMORTEM_KINDS and row_key(r) not in have:
                out.append(f"{f.name}: 프리모템 없음 — kind={r['kind'].strip()} · {r['proposal'].strip()[:40]}")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="결정함 제안 파일 검사 · 처리 현황")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", nargs="*", metavar="CSV", help="제안 파일 검사(인자 없으면 ops/ledgers 전부)")
    g.add_argument("--summary", metavar="CSV", help="시트가 내보낸 decision_inbox.csv 현황")
    g.add_argument("--check-ai", nargs="*", metavar="CSV", help="AI 저널 제안 파일 검사(인자 없으면 ops/ledgers 전부)")
    g.add_argument("--check-premortem", nargs="*", metavar="CSV", help="프리모템 파일 검사(인자 없으면 ops/ledgers 전부)")
    a = ap.parse_args(argv)
    if a.check_premortem is not None:
        files = [Path(p) for p in a.check_premortem] if a.check_premortem else premortem_files()
        bad = 0
        for f in files:
            probs = check_premortem_file(f, REPO) if f.is_file() else [f"{f}: 파일이 없다"]
            print(("OK " if not probs else "NG ") + f"{f.name}")
            for p in probs:
                print("   " + p)
            bad += bool(probs)
        lacking = missing_premortem(REPO)
        for p in lacking:
            print("NG " + p)
        return 1 if bad or lacking else 0
    if a.check_ai is not None:
        files = [Path(p) for p in a.check_ai] if a.check_ai else ai_files()
        bad = 0
        for f in files:
            probs = check_ai_file(f) if f.is_file() else [f"{f}: 파일이 없다"]
            print(("OK " if not probs else "NG ") + f"{f.name}")
            for p in probs:
                print("   " + p)
            bad += bool(probs)
        return 1 if bad else 0
    if a.summary:
        s = summarize(Path(a.summary))
        if s is None:
            print(f"미측정 — {a.summary} 가 없거나 머리글이 {INBOX_HEADER} (또는 옛 9열 {INBOX_HEADER_V1})가 아니다")
            return 1
        print(" · ".join(f"{k} {v}" for k, v in s.items()))
        return 0
    files = [Path(p) for p in a.check] if a.check else proposed_files()
    if not files:
        print("제안 파일 없음 — 검사할 것 없음")
        return 0
    bad = 0
    for f in files:
        probs = check_file(f) if f.is_file() else [f"{f}: 파일이 없다"]
        n = len(_read(f)[1]) if f.is_file() else 0
        print(("OK " if not probs else "NG ") + f"{f.name} · {n}행")
        for p in probs:
            print("   " + p)
        bad += bool(probs)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
