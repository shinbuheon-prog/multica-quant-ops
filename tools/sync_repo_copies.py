"""06 원본 → 레포 사본(ops/ledgers/) 갱신 — push_results와 backup-ledgers가 함께 부른다 (2026-10-08 D-2).

★ 왜 생겼나 — 같은 방향 복사 목록이 둘이었다 (운영통합 설계 6-3)
  `tools/push_results.ps1`은 바탕화면 `06_데이터·대장`의 사람 소유 원본 17개를 `ops/ledgers/`로
  복사한 뒤 커밋·push 했다. `ops/backup-ledgers.ps1`(`ledger_backup.py --pull`)도 같은 폴더를
  같은 자리로 복사한다. 그런데 push_results는 사람 손이라 매주 안 돌았고, 그 주에는 06에서 고친
  값이 레포에 안 올라가 목요일 Actions가 낡은 입력으로 돌았다.
  그래서 「레포 사본 갱신」을 여기 한 곳에 두고, 주간 명령인 backup-ledgers 끝에서도 부른다.
  push_results는 같은 판정을 이 도구로 부른다 — 목록과 규칙이 한 벌이다.

★ 판정 — 먼저 **전부 대 본 뒤** 복사한다 (push_results 2026-09-29 쌍 검사를 그대로 옮김)
    06에 없다              → 건너뛴다 (레포 사본을 지우지 않는다)
    레포에 없다            → 복사
    내용이 같다            → 건너뛴다
    MANIFEST 지문이 있다   → ledger_backup.overwrite_verdict 로 가린다
                               레포만 바뀜·둘 다 바뀜 → 충돌 / 06만 바뀜 → 복사
    지문이 없다            → 수정시각: 06이 새것이면 복사, 레포가 새것이면 충돌
  충돌이 하나라도 있으면 **하나도 복사하지 않고** 종료코드 1.
  MANIFEST를 먼저 보는 까닭: 지난 백업 뒤 레포 쪽에서 고친 파일을, 06을 열고 저장만 했다는
  이유(수정시각)로 덮지 않으려는 것이다.
  ★ 부르는 순서 — `ledger_backup --pull` **앞에서** 부른다. --pull은 MANIFEST 지문을 06이 아닌
  원본(Downloads 등 같은 이름의 가장 최근 파일)으로 다시 쓸 수 있어서, 뒤에서 부르면 그 지문이
  「06만 바뀌었다」로 읽혀 레포 쪽 수정을 06 옛판으로 덮는다(2026-10-08 PR #97 리뷰 지적 · 재현함).

★ 하지 않는 것
  · 06 원본에 쓰지 않는다 — 읽어서 복사만 한다(shutil.copy2: 수정시각도 06 것을 그대로).
  · git add·commit·push 를 하지 않는다. 그건 push_results(사람이 실행)가 한다.

★ 쓰는 법
    python tools/sync_repo_copies.py --desk "<바탕화면>/AI투자시스템/06_데이터·대장"
    python tools/sync_repo_copies.py --desk <06> --dry-run      # 판정만 찍는다
"""
import argparse
import hashlib
import importlib.util
import os
import shutil
import sys

DEST = 'ops/ledgers'

# 06 원본을 정본으로 두는 사람 소유 파일 — 레포 사본은 목요일 Actions의 입력이다.
PAIR_NAMES = (
    'judgment_scores.csv', 'core_watch.csv', 'deep_analysis_index.csv', 'watchlist_priceonly.csv',
    'rebuild_queue_state.csv', 'universe_members.csv', 'unscored_reasons.json', 'panel_merged.csv',
    'health_rubric.json', 'kill_rules.json', 'signal_rules.json', 'decision_roles.json',
    'ir_sources.csv', 'quality_approved.csv', 'verdict_rules.json', 'quality_rubric.json',
    'candidate_rules.json',
)

SKIP_MISSING = 'missing'   # 06에 없다
SAME = 'same'
COPY = 'copy'
CLASH = 'clash'


def _sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for blk in iter(lambda: f.read(1 << 16), b''):
            h.update(blk)
    return h.hexdigest()


def _ledger_backup():
    """ledger_backup.py 의 지문 판정을 그대로 빌린다 — 규칙을 두 벌로 만들지 않는다."""
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location('ledger_backup', os.path.join(here, 'ledger_backup.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def judge(desk, repo, names=PAIR_NAMES):
    """→ [(이름, 판정, 사유)]. 파일을 바꾸지 않는다."""
    lb = _ledger_backup()
    recorded = lb.load_recorded_shas(repo)
    out = []
    for n in names:
        src = os.path.join(desk, n)
        dst = os.path.join(repo, DEST, n)
        if not os.path.isfile(src):
            out.append((n, SKIP_MISSING, '06에 없다 — 레포 사본을 그대로 둔다'))
            continue
        if not os.path.isfile(dst):
            out.append((n, COPY, '레포에 사본이 없다'))
            continue
        hs, hd = _sha(src), _sha(dst)
        if hs == hd:
            out.append((n, SAME, '내용이 같다'))
            continue
        rec = recorded.get(n, '')
        if rec:
            v = lb.overwrite_verdict(rec, hd, hs)
            if v == lb.KEEP_REPO_EDITED:
                out.append((n, CLASH, '레포 사본이 마지막 백업 뒤 고쳐졌다(06은 그대로) — MANIFEST 지문'))
            elif v == lb.KEEP_CONFLICT:
                out.append((n, CLASH, '06과 레포가 둘 다 마지막 백업 뒤 바뀌었다 — MANIFEST 지문'))
            else:
                out.append((n, COPY, '06만 마지막 백업 뒤 바뀌었다 — MANIFEST 지문'))
            continue
        if os.path.getmtime(dst) > os.path.getmtime(src):
            out.append((n, CLASH, '레포 사본이 06 원본보다 나중에 고쳐졌다 — 수정시각'))
        else:
            out.append((n, COPY, '06 원본이 더 새것이다 — 수정시각'))
    return out


def sync(desk, repo, dry_run=False, names=PAIR_NAMES):
    """판정 → 충돌 없을 때만 복사. → (종료코드, 판정 목록, 복사한 이름들)"""
    verdicts = judge(desk, repo, names)
    clashes = [v for v in verdicts if v[1] == CLASH]
    if clashes:
        return 1, verdicts, []
    copied = []
    for n, v, _ in verdicts:
        if v != COPY:
            continue
        if not dry_run:
            os.makedirs(os.path.join(repo, DEST), exist_ok=True)
            shutil.copy2(os.path.join(desk, n), os.path.join(repo, DEST, n))
        copied.append(n)
    return 0, verdicts, copied


def report(desk, repo, rc, verdicts, copied, dry_run):
    if rc:
        print()
        print('멈춥니다 — 레포 사본이 06 원본과 다르게 고쳐졌습니다. 06으로 덮으면 레포 쪽 수정이 사라집니다.')
        for n, v, why in verdicts:
            if v != CLASH:
                continue
            src = os.path.join(desk, n)
            dst = os.path.join(DEST, n)
            print(f'  {n}  — {why}')
            print(f'    06   {src}  {_sha(src)[:8]}')
            print(f'    레포 {dst}  {_sha(os.path.join(repo, dst))[:8]}')
        print()
        print('어느 쪽이 정본인지 사람이 고른 뒤 다시 실행하십시오. 아무것도 복사하지 않았습니다.')
        print('  · 레포 쪽이 맞으면:  Copy-Item <레포 경로> <06 경로>        (06을 레포 판으로 맞춘다)')
        print('  · 06 쪽이 맞으면:    Copy-Item <06 경로> <레포 경로>        (레포 사본을 06 판으로 맞춘다)')
        print('    diff 보기:          git diff --no-index <06 경로> <레포 경로>')
        return
    same = sum(1 for _, v, _ in verdicts if v == SAME)
    miss = sum(1 for _, v, _ in verdicts if v == SKIP_MISSING)
    verb = '복사할 것' if dry_run else '복사'
    print(f'레포 사본 갱신 — {verb} {len(copied)} · 같음 {same} · 06에 없음 {miss} (대상 {len(verdicts)}개)')
    for n in copied:
        print(f'  → {DEST}/{n}')


def main(argv=None):
    ap = argparse.ArgumentParser(description='06 원본 → ops/ledgers 사본 갱신 (06은 읽기만)')
    ap.add_argument('--desk', required=True, help='06_데이터·대장 폴더')
    ap.add_argument('--repo', default='.')
    ap.add_argument('--dry-run', action='store_true', help='판정만 찍고 복사하지 않는다')
    a = ap.parse_args(argv)
    desk = os.path.expanduser(a.desk)
    repo = os.path.abspath(a.repo)
    if not os.path.isdir(desk):
        print(f'06 폴더가 없습니다: {desk} — 레포 사본을 그대로 둡니다.')
        return 0
    rc, verdicts, copied = sync(desk, repo, a.dry_run)
    report(desk, repo, rc, verdicts, copied, a.dry_run)
    return rc


if __name__ == '__main__':
    sys.exit(main())
