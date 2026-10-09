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

## AI 저널 제안 (2026-10-09 · 사용자 요청 「확신도 · 예상도 AI 분석으로」)

  사람 열 confidence · expected는 그대로 사람 몫이다(지침 4 — 적중률은 사람 판단을 잰다).
  세션은 같은 제안의 AI 의견을 `ops/ledgers/decision_journal_ai_<YYYYMMDD>.csv`에 따로 쓴다
  (proposed_on · source · kind · proposal = 제안 행 열쇠, ai_confidence 1~5 · ai_expected 한 줄 120자 · ai_basis 근거).
  시트 v5.24가 이 파일을 「결정함」 탭 옆 열(ai_confidence · ai_expected · ai_basis)에 보여 준다 — 내보내기에는 들어가지 않는다.
  2027-01 적중률 대조 때 사람과 AI를 나란히 볼 수 있게 남겨 두는 기록이다.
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="결정함 제안 파일 검사 · 처리 현황")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", nargs="*", metavar="CSV", help="제안 파일 검사(인자 없으면 ops/ledgers 전부)")
    g.add_argument("--summary", metavar="CSV", help="시트가 내보낸 decision_inbox.csv 현황")
    g.add_argument("--check-ai", nargs="*", metavar="CSV", help="AI 저널 제안 파일 검사(인자 없으면 ops/ledgers 전부)")
    a = ap.parse_args(argv)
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
