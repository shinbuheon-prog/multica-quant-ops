"""백업이 「나중에 쓴 쪽이 앞 변경을 덮는」 사고를 막는 판정 — 한 곳에 둔다 (2026-10-12 분리).

★ 왜 따로 뺐나
  09-13 온톨로지 421줄(09-18에 426줄로 다시 셈) · 09-21 루틴 · 09-26 결함 대장 13건이 모두 같은 모양이었다.
  레포에서 고친 사본을 기기 원본이 다음 백업에서 조용히 덮었다. 판정은 `ledger_backup.py` 안에
  순수 함수로 있었지만, 거부해도 **나머지는 복사하고 종료코드 0**이라 ps1 화면에서 묻혀 지나갔다.
  그래서 「덮을지」 판정과 「멈출지」 판정과 「사람에게 무엇을 보일지」를 여기 한 벌로 모으고,
  `ledger_backup.py`(→ `ops/backup-ledgers.ps1`)와 `sync_repo_copies.py`가 이것을 부른다.

★ 판정 — 세 지문(MANIFEST 기록 · 지금 레포 사본 · 지금 기기 원본)
    둘 다 그대로          → same   할 일 없음
    원본만 바뀜           → copy   평범한 주간 백업
    레포만 바뀜           → repo   중단 — 레포에서 직접 고친 흔적
    둘 다 바뀜            → both   중단 — 사람이 병합
    원본 = 레포(내용 같음) → same   기록이 낡았어도 통과(호출부가 지문을 다시 맞춘다)
    기록·사본이 없다       → unknown 판정하지 않는다(처음 담는 파일)

★ 멈출 때 — 하나라도 repo/both 면 **아무것도 복사하지 않고 MANIFEST도 쓰지 않는다**, 종료코드 2.
  일부만 복사하고 MANIFEST를 다시 쓰면 복사 안 한 파일의 지문이 어긋나 다음 실행이 헛판정한다.
  `--force`(ps1 `-Force`)일 때만 덮는다 — 그때도 무엇을 버렸는지 찍는다.
"""
import datetime as dt
import os

SAME = 'same'
COPY = 'copy'
REPO_EDITED = 'repo'
CONFLICT = 'both'
UNKNOWN = 'unknown'

BLOCKING = (REPO_EDITED, CONFLICT)
EXIT_HALT = 2

# Asia/Seoul — 서머타임이 없어 고정 +09:00과 같다. 기기(Windows)에 tzdata가 없어도 돌게 ZoneInfo를 쓰지 않는다.
SEOUL = dt.timezone(dt.timedelta(hours=9), 'Asia/Seoul')


def overwrite_verdict(recorded_sha, dest_sha, src_sha):
    """세 지문으로 「덮어도 되는가」를 가린다. 문자열만 받는 순수 함수."""
    if not recorded_sha or not dest_sha:
        return UNKNOWN
    if src_sha == dest_sha:
        return SAME
    repo_edited = dest_sha != recorded_sha
    desk_edited = src_sha != recorded_sha
    if repo_edited and desk_edited:
        return CONFLICT
    if repo_edited:
        return REPO_EDITED
    if desk_edited:
        return COPY
    return SAME


def must_halt(verdicts, force=False):
    """판정 목록에 막아야 할 것이 하나라도 있고 --force 가 아니면 True."""
    return not force and any(v in BLOCKING for v in verdicts)


def mtime_seoul(path):
    """파일 수정시각을 Asia/Seoul ISO 문자열로 (초 단위)."""
    return dt.datetime.fromtimestamp(os.path.getmtime(path), SEOUL).isoformat(timespec='seconds')


def halt_lines(refused):
    """중단 화면. refused: [dict(file, verdict, src, dest, recorded_mtime, src_mtime)]

    경로와 비교 명령을 **파일마다** 그대로 붙여 넣을 수 있게 찍는다 — 숫자만 찍으면 사람이 안 본다.
    """
    out = [f'멈춥니다 — 레포 사본 {len(refused)}개가 마지막 백업(MANIFEST 지문) 뒤 레포에서 고쳐졌습니다.',
           '아무것도 복사하지 않았고 MANIFEST.csv도 그대로입니다.', '']
    for r in sorted(refused, key=lambda x: x['file']):
        why = ('레포에서만 고쳤다 (기기 원본은 그대로)' if r['verdict'] == REPO_EDITED
               else '레포와 기기 원본이 둘 다 바뀌었다 — 병합이 필요하다')
        out.append(f"  · {r['file']}  — {why}")
        out.append(f"      원본  {r['src']}")
        out.append(f"      사본  {r['dest']}")
        if r.get('recorded_mtime') or r.get('src_mtime'):
            out.append(f"      원본 수정시각  기록 {r.get('recorded_mtime') or '(없음)'}  →  지금 {r.get('src_mtime') or '(없음)'}")
        out.append(f"      비교  git diff --no-index \"{r['src']}\" \"{r['dest']}\"")
    out += ['',
            '사람이 할 일 (docs: ops/ledgers/README.md 「중단 메시지를 받았을 때」):',
            '  1. 위 비교 명령으로 레포에만 있는 줄을 확인한다',
            '  2. 그 줄을 기기 원본에 먼저 옮겨 적는다 (레포 사본은 건드리지 않는다)',
            '  3. 이 스크립트를 다시 실행한다 — 원본 = 사본이면 조용히 통과한다',
            '  레포 쪽 수정을 버려도 되는 것이 확실할 때만:  -Force  (ledger_backup.py 는 --force)']
    return out
