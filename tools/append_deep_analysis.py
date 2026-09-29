#!/usr/bin/env python3
"""사람 소유 `deep_analysis_index.csv`에 **제안 행 한 줄**을 덧붙인다 — 사람이 승인한 뒤에 쓰는 도구다.

## 왜 필요한가 (2026-09-29)

`deep_analysis_index.csv`는 append-only 사람 소유 파일이고, 세션은 고치지 않는다(protect 훅 · CLAUDE.md).
세션은 옆에 제안 파일(`deep_analysis_index_proposed_<날짜>.csv`)만 둔다. 사람이 보고서를 승인하면 그 한 줄을
원본 끝에 붙여야 하는데, 손으로 붙이면 BOM · 줄바꿈(CRLF/LF) · 끝 개행을 건드려 파일이 조용히 깨진다.
그래서 「원본 바이트는 그대로 두고 끝에만 덧붙이는」 이 도구를 둔다. `patch_routine.py`와 같은 자세다.

## 안전장치 (하나라도 걸리면 아무것도 쓰지 않는다)

1. **기본은 미리보기**다. `--write`를 줘야 쓴다.
2. 원본의 **앞부분은 한 글자도 안 바뀐다**(BOM · 줄바꿈 · 기존 행 그대로). 끝 개행이 없으면 그 파일의 줄바꿈으로 채운다.
3. 두 파일의 헤더가 `ticker,analyzed_on,skill_score,skill_verdict,file,note`와 같아야 한다.
4. 제안 파일은 **정확히 한 행**이어야 하고, 날짜(YYYY-MM-DD) · 점수(숫자) · 파일명이 있어야 한다.
5. 같은 티커·같은 날짜 행이 이미 있으면 거부한다(두 번 붙이지 않는다). 그 티커의 **더 최신 행이 이미 있으면** 거부한다 —
   파이프라인은 티커별 최신 행만 쓰므로 옛 날짜 행은 조용히 무시된다.
6. 원본의 줄바꿈이 CRLF와 LF로 섞여 있으면 거부한다(어느 쪽을 따라야 할지 모른다).
7. 쓰기 전에 백업을 **대상 폴더 밖(임시 폴더)**에 둔다 — 06 폴더의 `.bak`은 다음 백업이 레포로 끌고 간다.
8. 쓴 뒤 다시 읽어 원본 앞부분이 그대로인지 확인한다.

종료코드: 0 = 미리보기/반영, 1 = 거부.
"""

import argparse
import csv
import io
import os
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path

HEADER = ["ticker", "analyzed_on", "skill_score", "skill_verdict", "file", "note"]
BOM = b"\xef\xbb\xbf"


class Refusal(Exception):
    """이 도구가 쓰기를 거부하는 이유. 메시지는 그대로 사람에게 보인다."""


def _rows(raw: bytes, what: str) -> tuple[list[list[str]], str]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise Refusal(f"{what}: UTF-8로 읽을 수 없다({exc})") from exc
    crlf = text.count("\r\n")
    lf = text.count("\n") - crlf
    if crlf and lf:
        raise Refusal(f"{what}: 줄바꿈이 CRLF와 LF로 섞여 있다 — 어느 쪽을 따라야 할지 몰라 손대지 않았다")
    newline = "\r\n" if crlf else "\n"
    rows = [r for r in csv.reader(io.StringIO(text, newline="")) if r]
    if not rows or rows[0] != HEADER:
        raise Refusal(f"{what}: 헤더가 {','.join(HEADER)} 와 다르다: {rows[0] if rows else '(비어 있음)'}")
    bad = [i for i, r in enumerate(rows[1:], 2) if len(r) != len(HEADER)]
    if bad:
        raise Refusal(f"{what}: 열 수가 {len(HEADER)}이 아닌 행이 있다(줄 {bad[:5]})")
    return rows, newline


def plan(index_raw: bytes, proposal_raw: bytes) -> tuple[bytes, list[str], str]:
    """(새 바이트, 붙일 행, 줄바꿈). 거부할 이유가 있으면 Refusal."""
    index_rows, newline = _rows(index_raw, "인덱스")
    proposal_rows, _ = _rows(proposal_raw, "제안 파일")
    if len(proposal_rows) != 2:
        raise Refusal(f"제안 파일은 헤더 + 정확히 한 행이어야 한다(지금 데이터 행 {len(proposal_rows) - 1}개)")
    row = proposal_rows[1]
    ticker, day, score, _verdict, fname, _note = row
    if not ticker.strip() or not fname.strip():
        raise Refusal("제안 행의 ticker와 file이 비어 있다")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise Refusal(f"analyzed_on이 YYYY-MM-DD가 아니다: {day!r}")
    try:
        float(score)
    except ValueError as exc:
        raise Refusal(f"skill_score가 숫자가 아니다: {score!r}") from exc

    same = [r for r in index_rows[1:] if r[0] == ticker]
    if any(r[1] == day for r in same):
        raise Refusal(f"{ticker} {day} 행이 이미 있다 — 두 번 붙이지 않았다")
    newer = [r[1] for r in same if r[1] > day]
    if newer:
        raise Refusal(f"{ticker}의 더 최신 행({max(newer)})이 이미 있다 — 파이프라인은 티커별 최신 행만 쓰므로 {day} 행은 무시된다")

    text = index_raw.decode("utf-8-sig")
    buf = io.StringIO()
    csv.writer(buf, lineterminator=newline).writerow(row)
    addition = ("" if text.endswith("\n") or not text else newline) + buf.getvalue()
    new_raw = index_raw + addition.encode("utf-8")
    # 다시 읽어 「기존 행 + 이 한 행」인지 확인한다
    check_rows, _ = _rows(new_raw, "결과")
    if check_rows != index_rows + [row]:
        raise Refusal("붙인 결과를 다시 읽었더니 기대와 다르다 — 쓰지 않았다")
    return new_raw, row, newline


def run(index: Path, proposal: Path, write: bool, backup_dir: Path | None = None) -> int:
    try:
        index_raw = index.read_bytes()
        proposal_raw = proposal.read_bytes()
        new_raw, row, newline = plan(index_raw, proposal_raw)
    except (Refusal, OSError) as why:
        print(f"거부 — {why}")
        return 1

    print(f"붙는 행: {row[0]} · {row[1]} · 스킬 점수 {row[2]} · {row[3]} · {row[4]}")
    print(f"원본: BOM {'있음' if index_raw.startswith(BOM) else '없음'} · 줄바꿈 {'CRLF' if newline == chr(13) + chr(10) else 'LF'} · "
          f"{len(index_raw)}바이트 → {len(new_raw)}바이트(끝에 {len(new_raw) - len(index_raw)}바이트만 더한다)")
    if not write:
        print("\n미리보기다. 아무것도 쓰지 않았다. 반영하려면 --write를 붙인다.")
        return 0

    try:
        bdir = (backup_dir or Path(tempfile.gettempdir())).resolve()
        if bdir == index.resolve().parent:
            raise Refusal("백업 폴더가 대상 폴더와 같다 — 다음 백업이 .bak을 끌고 가지 않게 다른 곳에 둔다")
        bdir.mkdir(parents=True, exist_ok=True)
        backup = bdir / f"{index.name}.bak_{datetime.now():%Y%m%d_%H%M%S}"
        backup.write_bytes(index_raw)
        tmp = index.with_name(f".{index.name}.tmp")
        tmp.write_bytes(new_raw)
        os.replace(tmp, index)
    except (Refusal, OSError) as why:
        print(f"거부 — {why}")
        return 1

    if not index.read_bytes().startswith(index_raw):
        print("경고 — 쓴 뒤 다시 읽었더니 원본 앞부분이 다르다. 백업으로 되돌리자: " + str(backup))
        return 1
    print(f"\n반영했다. 백업: {backup}")
    print("확인: 같은 명령을 다시 돌리면 「이미 있다」로 거부된다.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--index", required=True, type=Path, help="덧붙일 deep_analysis_index.csv (기기 06 원본)")
    ap.add_argument("--row", required=True, type=Path, help="제안 행 파일(deep_analysis_index_proposed_<날짜>.csv)")
    ap.add_argument("--write", action="store_true", help="실제로 쓴다(기본은 미리보기)")
    ap.add_argument("--backup-dir", type=Path, help="백업을 둘 폴더(기본: 임시 폴더)")
    args = ap.parse_args(argv)
    return run(args.index, args.row, args.write, args.backup_dir)


if __name__ == "__main__":
    sys.exit(main())
