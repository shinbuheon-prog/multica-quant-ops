# -*- coding: utf-8 -*-
"""다시 만들 수 없는 파일을 레포에 고정한다 (2026-09-18 신설).

★ 왜 생겼나 — 이번 사고에서 가장 아팠던 부분
  2026-09-18 클라우드 컨테이너가 초기화되면서 세 가지가 한꺼번에 사라졌다.
    ① 코드 48개   — 배포본·감사 번들에서 상당수 되찾았고, 못 되찾은 층은 다시 지어 레포에 넣었다.
    ② 원천 데이터  — 가격·공시·팩트. GitHub Actions로 다시 받아 왔다. 오히려 전보다 많아졌다.
    ③ **사람이 손으로 채운 파일** — 되찾을 방법이 없다. 사람이 원문을 읽고 판단해 적은 값이라
       어떤 수집기도 다시 만들어 주지 않는다. 이게 진짜 손실이었다.
  그리고 같은 날 컨테이너가 **한 번 더** 초기화됐다. 사고는 예외가 아니라 이 환경의 성질이다.

★ 이 도구의 주장 — 「사람 소유」는 손으로 적을 목록이 아니라 **계산할 수 있는 성질**이다
  `layer_graph.json`에는 94개 층이 무엇을 읽고 무엇을 쓰는지 다 적혀 있다. 거기에
  「그 층이 지금 실제로 있는가」를 겹치면 파일이 셋으로 갈린다.

    · 고아입력    어느 층도 만들지 않는다. 사람이 넣었거나 밖에서 받아 온 것이다.
    · 생산자유실  만드는 층이 있는데 **그 층이 지금 없다.** 지우면 끝이다.
    · 재생성가능  만드는 층이 살아 있다. 지워도 다시 돌리면 나온다 — 백업할 이유가 없다.

  손으로 적은 목록은 반드시 낡는다. 층이 하나 복원되면 「생산자유실」이 저절로
  「재생성가능」으로 내려가고, 층이 하나 사라지면 저절로 올라온다. 목록을 고치는 게 아니라
  **그래프가 답을 바꾼다.**

★ 이미 레포에 있는 것은 두 벌로 만들지 않는다
  run_pipeline.sh·s1_normalize.py·Code.gs처럼 코드로 이미 추적되는 파일은 「레포보유」로
  적기만 하고 복사하지 않는다. 같은 내용이 두 경로에 있으면 반드시 어긋난다.

★ 하지 않는 것
  · 원본을 건드리지 않는다. 읽어서 `ops/ledgers/` 아래로 **복사**만 한다.
  · 사람 파일의 내용을 고치지 않는다. 인코딩도 바이트 그대로 옮긴다
    (사람의 도구가 CP949로 저장했으면 CP949 그대로가 원본이다 — `human_csv.py` 참고).
  · 스스로 커밋하지 않는다. 무엇을 담을지는 사람이 보고 정한다.

★ 쓰는 법
    python3 tools/ledger_backup.py --check                 # 레포에 없는 대체불가 파일을 센다
    python3 tools/ledger_backup.py --pull --from <원본뿌리> # 복사해 온다
    python3 tools/ledger_backup.py --self-test
"""
import argparse
import csv
import datetime as dt
import hashlib
import importlib.util
import json
import os
import shutil
import sys

DEST = 'ops/ledgers'
MANIFEST = f'{DEST}/MANIFEST.csv'
COLS = ['file', 'class', 'reads', 'producers', 'producers_alive',
        'in_repo_as', 'bytes', 'sha256', 'src_mtime', 'captured_at', 'note']
# src_mtime (2026-10-12) — 백업이 담은 원본의 수정시각(Asia/Seoul). sha256과 짝으로 「무엇을 언제 담았나」를 남긴다.

# 그래프에 이름이 있지만 백업 대상이 아닌 것 — 돌 때마다 새로 생기는 기록물이다
TRANSIENT = {'run.log'}

# 「재생성가능」이라도 반드시 담는 것 — 분류가 답하지 못하는 질문이 하나 있다
#
# 분류(cls)는 **「만드는 스크립트가 있는가」**를 묻는다. 그런데 백업이 물어야 하는 것은
# **「잃으면 되찾을 수 있는가」**다. 둘은 대개 같지만, 갈라지는 자리가 있다.
#
# ★ 2026-09-21 — 갈라진 것이 실제로 드러났다
#   main이 채점 드라이버 8벌을 복구하자 `judgment_scores.csv`의 분류가
#   `생산자유실` → `재생성가능`으로 바뀌었고, irreplaceable()이 제외해
#   MANIFEST에서 **행이 조용히 사라졌다.** 이 레포에서 가장 되살릴 수 없는 파일이고
#   (사라졌을 때 층 검사가 452→170), 그 사고가 이 원장 체계를 만든 계기였다.
#   score*_full.py가 다시 만들 수 있는 것은 **틀**이지 **사람이 매긴 점수**가 아니다.
#
# 그래서 이 표는 두 갈래를 담는다 — 복구의 근거가 되는 것, 그리고 **사람이 적은 것**.
# 사람 소유 목록은 CLAUDE.md 「절대 규칙」의 그 줄과 같아야 하고,
# tests/test_ledger_backup_guard.py가 둘이 갈라지면 깨진다.
ALWAYS = {
    # ── 복구의 근거 ──────────────────────────────────────────────
    # 복구는 레포에서 시작한다. 그런데 무엇을 복구해야 하는지 판정하는 근거가 바로 이 지도다.
    # 지도가 컨테이너에만 있으면, 컨테이너가 사라진 순간 「무엇을 잃었는지」조차 알 수 없다.
    'layer_graph.json': '복구의 근거가 되는 지도 — 이게 없으면 무엇을 잃었는지도 못 센다',
    # 다시 돌리면 「지금 값」으로 덮인다. 그러면 사고 이전과 비교할 기준선이 사라진다.
    # 만들 수 있다는 것과 되찾을 수 있다는 것은 다르다.
    'run_baseline.json': '사고 이전 기준선 — 다시 돌리면 오늘 값으로 덮여 영영 사라진다',

    # ── 사람이 적은 것 (CLAUDE.md 「사람 소유 파일은 덮어쓰지 않는다」) ──
    # 분류가 무엇이든 담는다. 기계가 다시 만들 수 있는 것은 틀이지 판단이 아니다.
    'judgment_scores.csv':
        '사람이 SEC 원문을 읽고 매긴 투자점수·판정·건전성등급 — 드라이버가 다시 만드는 것은 틀이다',
    'core_watch.csv':
        '사람이 적은 코어 편입 상태(관찰·대기·편입·보유·제외) — 게이트는 판정만 하고 이 값을 안 만든다',
    'feedback_log.csv':
        '사람이 종목별로 남긴 의견. append-only이고 파이프라인이 절대 안 지운다',
    'panel_merged.csv':
        '분기 재무 원본 패널 — 사람이 공시 원문을 읽고 넣은 값이 섞여 있어 수집으로 못 되돌린다',
    'watchlist_priceonly.csv':
        '관심종목 가격전용 원본. watch_collect.py가 통화 대조·역행 거부·빈 값 금지로 지키는 사람 자산',
    'deep_analysis_index.csv':
        '스킬 보고서 판정을 사람이 승인해 적은 색인. append-only, 그림·시트는 전부 여기서 파생된다',
    # ── 사람이 비고를 적는 이력 (2026-10-12 NG 입력 회수) ──
    'score_history.csv':
        '채점 이력(9w) — 층이 덧붙이지만 「비고」 행(2026-09-07 수기 3행)은 사람이 적었고, 새 작업 공간에서는 변화 0건이라 다시 안 생긴다',
}

# 하위 폴더 통째로 담는 것 (2026-10-12) — 06 안의 폴더 → 레포 폴더. MANIFEST의 file 칸에는 06 기준 상대 경로를 적는다.
#   그래프는 하위 폴더의 파일을 모른다(리터럴 open()만 본다). 증명할 수 없으면 대체불가로 친다(add_ledger_dirs와 같은 규칙).
TREES = {
    'detail_inputs/researched': 'ops/detail_inputs/researched',   # 9g층이 매니페스트 detail_file로 여는 관심종목 심층분석 입력 16개
}

OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good
    NG += (not good)


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for blk in iter(lambda: f.read(1 << 16), b''):
            h.update(blk)
    return h.hexdigest()


# ═══════════════════════════════════════════════ 분류 — 그래프 + 「지금 있는가」
def classify(graph, alive, transient=TRANSIENT):
    """→ {파일: dict(class, reads, producers, producers_alive)}

    alive: 지금 존재하는 스크립트 이름의 집합(basename).
    """
    reads, writes = {}, {}
    for script, v in graph.items():
        for f in (v.get('reads') or []):
            reads.setdefault(f, []).append(script)
        for f in (v.get('writes') or []):
            writes.setdefault(f, []).append(script)

    out = {}
    for f in sorted(set(reads) | set(writes)):
        if f in transient:
            continue
        prod = sorted(writes.get(f, []))
        live = [p for p in prod if os.path.basename(p) in alive]
        if not prod:
            cls = '고아입력'
        elif not live:
            cls = '생산자유실'
        else:
            cls = '재생성가능'
        out[f] = dict(cls=cls, reads=sorted(reads.get(f, [])),
                      producers=prod, producers_alive=live)
    return out


IRREPLACEABLE = ('고아입력', '생산자유실', '그래프밖')


def irreplaceable(table):
    """되살릴 수 없는 것 + 되찾을 수 없는 것 (ALWAYS 참고)."""
    out = {f: v for f, v in table.items() if v['cls'] in IRREPLACEABLE}
    for f, why in ALWAYS.items():
        if f in table:
            out[f] = dict(table[f], cls=table[f]['cls'] + '·반드시', always=why)
    return out


def add_ledger_dirs(table, dirs):
    """사람 대장 폴더를 통째로 훑어 **그래프가 모르는 파일**을 끌어올린다.

    ★ 왜 필요한가 — 그래프는 리터럴 open()만 본다
      `layer_graph.json`은 각 층의 소스에서 문자열로 적힌 open()만 긁어 만든 것이다.
      그래서 스킬이 직접 적는 파일(`deep_analysis_index.csv`)이나 변수로 경로를 만드는
      층의 파일은 **그래프에 이름조차 없다.** 이름이 없으면 「아무도 안 만든다」로도
      안 잡히고 그냥 사라진다 — 조용한 구멍이다.

      그래서 규칙을 하나 더 둔다: **증명할 수 없으면 대체불가로 친다.**
      사람 대장 폴더에 있는데 「살아 있는 층이 만든다」고 그래프가 말해 주지 못하면
      백업 대상이다. 틀려도 손해는 사본 하나이고, 맞으면 되살릴 수 없는 파일을 구한다.
    """
    for d in dirs:
        if not os.path.isdir(d):
            continue
        for n in sorted(os.listdir(d)):
            if os.path.isdir(os.path.join(d, n)) or n.startswith('.'):
                continue
            if n in table:
                continue          # 그래프가 아는 파일 — 그래프의 판정을 따른다
            table[n] = dict(cls='그래프밖', reads=[], producers=[], producers_alive=[])
    return table


# ═══════════════════════════════════════════════ 레포·원본 훑기
def repo_index(root):
    """레포 안의 basename → 상대경로 (첫 번째 것). 코드가 이미 추적되는지 보려고 쓴다."""
    idx = {}
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in ('.git', '__pycache__', 'node_modules')]
        for n in fn:
            idx.setdefault(n, os.path.relpath(os.path.join(dp, n), root).replace('\\', '/'))
    return idx


def source_index(roots):
    """원본 뿌리들을 **한 번만** 훑어 basename → 경로. 같은 이름이 여럿이면 가장 최근 것."""
    idx = {}
    for root in roots:
        for dp, dn, fn in os.walk(root):
            dn[:] = [d for d in dn if d not in ('.git', '__pycache__', 'node_modules')]
            for n in fn:
                p = os.path.join(dp, n)
                try:
                    m = os.path.getmtime(p)
                except OSError:
                    continue
                if n not in idx or m > idx[n][0]:
                    idx[n] = (m, p)
    return {n: p for n, (m, p) in idx.items()}


def alive_scripts(repo):
    """레포 안에 실제로 있는 스크립트 이름들 — 층이 살아 있는지 판정하는 근거."""
    names = set()
    for sub in ('fundamentals_pipeline', 'tools', 'src', 'gas'):
        d = os.path.join(repo, sub)
        if not os.path.isdir(d):
            continue
        for dp, dn, fn in os.walk(d):
            dn[:] = [x for x in dn if x != '__pycache__']
            names.update(fn)
    return names


# ═══════════════════════════════════════════════ 덮어쓰기 판정
#
# ★ 왜 이게 생겼나 (2026-09-21)
#   이 도구는 기기 원본을 ops/ledgers/ 위에 **조건 없이** 복사해 왔다. 그런데 그 폴더의
#   파일 중에는 레포 쪽에서 고쳐 온 것이 섞여 있다. 그래서 2026-09-13 bad4b04 에서
#   온톨로지.md 421줄(절 7개)이 지워진 채 커밋됐고, 커밋 메시지는 그 사실을 말하지 않았다.
#   「사람이 원문을 읽고 판단해 적은 것은 되찾을 방법이 없다」는 이유로 만든 도구가
#   바로 그것을 지우고 있었다.
#
# ★ 어떻게 가려내나 — 새 데이터가 필요 없다
#   MANIFEST.csv 의 sha256 은 **마지막 백업이 넣은 바이트의 지문**이다. 그러니
#   「그때 지문 · 지금 레포 사본 · 지금 기기 원본」 셋을 맞대면 네 경우가 갈린다.
#
#     레포 그대로 · 기기 바뀜  → 평범한 주간 백업. 지금까지처럼 조용히 복사한다
#     레포 바뀜   · 기기 그대로 → 거부. 레포 쪽 수정을 덮을 뻔했다
#     둘 다 바뀜              → 거부. 충돌이라 사람이 병합해야 한다
#     둘 다 그대로            → 할 일이 없다
#     기기 = 레포 (내용이 같다) → 기록이 낡았어도 통과 — 기록만 지금 지문으로 다시 맞춘다 (2026-09-29)
#
#   거부한 파일은 MANIFEST의 지문을 **바꾸지 않는다** — 바꾸면 다음 실행이 오래된 기기 파일로
#   레포 수정을 덮는다(2026-09-29 발견). 사람이 병합해 두 쪽이 같아지면 위 「내용이 같다」 줄이 풀어 준다.
#
#   지문을 모르면(과거 「레포보유」·「원본없음」 행) **판정하지 않는다.** 모르는 것을
#   아는 척하면 평범한 백업까지 막힌다.

#   판정 함수는 2026-10-12에 `tools/ledger_guard.py`로 옮겼다(멈춤 판정·중단 화면과 한 벌).
#   아래 이름들은 sync_repo_copies.py·시험이 부르던 그대로 남겨 둔 별칭이다.
def _load_guard():
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location('ledger_guard', os.path.join(here, 'ledger_guard.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


guard = _load_guard()
KEEP_SAME = guard.SAME
KEEP_COPY = guard.COPY
KEEP_REPO_EDITED = guard.REPO_EDITED
KEEP_CONFLICT = guard.CONFLICT
KEEP_UNKNOWN = guard.UNKNOWN
overwrite_verdict = guard.overwrite_verdict


def load_recorded_shas(repo):
    """직전 MANIFEST가 적어 둔 file → sha256. 없으면 빈 표 — 판정을 안 할 뿐이다."""
    path = os.path.join(repo, MANIFEST)
    if not os.path.isfile(path):
        return {}
    out = {}
    with open(path, encoding='utf-8', newline='') as fi:
        for row in csv.DictReader(fi):
            s = (row.get('sha256') or '').strip()
            if s:
                out[row['file']] = s
    return out


def load_recorded_mtimes(repo):
    """직전 MANIFEST의 file → src_mtime. 2026-10-12 전에 쓴 MANIFEST에는 열이 없어 빈 표다."""
    path = os.path.join(repo, MANIFEST)
    if not os.path.isfile(path):
        return {}
    with open(path, encoding='utf-8', newline='') as fi:
        return {r['file']: (r.get('src_mtime') or '').strip() for r in csv.DictReader(fi)}


# ═══════════════════════════════════════════════ 본 작업
def run(repo, roots, pull, ledger_dirs=(), force=False):
    srcidx = source_index(roots)
    recorded = load_recorded_shas(repo)
    recorded_mtime = load_recorded_mtimes(repo)
    gpath = srcidx.get('layer_graph.json') or repo_index(repo).get('layer_graph.json')
    if gpath and not os.path.isabs(gpath):
        gpath = os.path.join(repo, gpath)
    if not gpath:
        print("  ⚠ layer_graph.json을 찾지 못했습니다 — 분류의 근거가 없어 멈춥니다.")
        print("     --from 에 06_데이터·대장 폴더가 들어 있는 뿌리를 주십시오.")
        return 2
    graph = json.load(open(gpath, encoding='utf-8'))['그래프']
    alive = alive_scripts(repo)
    table = add_ledger_dirs(classify(graph, alive), ledger_dirs)
    need = irreplaceable(table)
    idx = repo_index(repo)

    cnt = {}
    for v in table.values():
        cnt[v['cls']] = cnt.get(v['cls'], 0) + 1
    print(f"① 그래프 {len(graph)}층 · 파일 {len(table)}개 · 레포 안 스크립트 {len(alive)}개")
    print(f"     {' · '.join(f'{k} {v}' for k, v in sorted(cnt.items()))}")
    print(f"     되살릴 수 없는 파일 {len(need)}개 — 이것만 백업 대상입니다.")

    dest = os.path.join(repo, DEST)
    if pull:
        os.makedirs(dest, exist_ok=True)
    now = dt.datetime.now(guard.SEOUL).date().isoformat()   # Asia/Seoul 날짜

    rows, missing, copied, already, to_copy = [], [], [], [], []
    refused = []          # 덮으면 레포 쪽 수정을 잃는 것들
    for f, v in sorted(need.items()):
        base = os.path.basename(f)
        in_repo = idx.get(base, '')
        # ops/ledgers 안에 있는 건 「레포가 이미 코드로 갖고 있다」가 아니다 — 이 도구가 넣은 사본이다
        if in_repo.startswith(DEST + '/'):
            in_repo = ''
        row = dict.fromkeys(COLS, '')
        row.update(file=f, **{'class': v['cls']},
                   reads=str(len(v['reads'])),
                   producers=' '.join(os.path.basename(p) for p in v['producers']),
                   producers_alive=' '.join(os.path.basename(p) for p in v['producers_alive']),
                   in_repo_as=in_repo, captured_at=now)
        if in_repo:
            row['note'] = '레포가 코드로 이미 갖고 있다 — 두 벌로 만들지 않는다'
            already.append(f)
            rows.append(row)
            continue
        src = srcidx.get(base)
        if not src:
            row['note'] = '원본을 찾지 못했다 — 이미 잃었거나 아직 만들어진 적이 없다'
            missing.append(f)
            rows.append(row)
            continue
        src_sha = sha(src)
        row['bytes'] = str(os.path.getsize(src))
        row['sha256'] = src_sha
        row['note'] = v.get('always') or '사람·외부 소유. 지우면 되살릴 방법이 없다'
        row['src_mtime'] = guard.mtime_seoul(src)

        target = os.path.join(dest, base)
        dest_sha = sha(target) if os.path.isfile(target) else ''
        verdict = overwrite_verdict(recorded.get(f, ''), dest_sha, src_sha)

        if verdict in guard.BLOCKING:
            # --force 로 덮을 때도 **적어 둔다.** 조용히 버리는 것이 바로 이 가드가 막는 실패다.
            refused.append({'file': f, 'verdict': verdict, 'src': src,
                            'dest': os.path.join(DEST, base).replace('\\', '/'),
                            'recorded_mtime': recorded_mtime.get(f, ''), 'src_mtime': row['src_mtime']})
        # 복사는 **전부 판정한 뒤** 한다 (2026-10-12). 한 파일이라도 막히면 아무것도 담지 않는다 —
        #   일부만 담고 MANIFEST를 다시 쓰면, 안 담은 파일의 지문이 어긋나 다음 실행이 헛판정한다.
        to_copy.append((f, src, target))
        rows.append(row)

    # 폴더 단위 항목 — 같은 판정(overwrite_verdict)과 같은 명세를 쓴다. 대상 폴더가 다를 뿐이다.
    for ldir in ledger_dirs:
        for rel, repo_rel in TREES.items():
            tdir = os.path.join(ldir, *rel.split('/'))
            if not os.path.isdir(tdir):
                continue
            for n in sorted(os.listdir(tdir)):
                src = os.path.join(tdir, n)
                if not os.path.isfile(src) or n.startswith('.'):
                    continue
                f = f'{rel}/{n}'
                if any(r['file'] == f for r in rows):
                    continue
                src_sha = sha(src)
                row = dict.fromkeys(COLS, '')
                row.update(file=f, **{'class': '그래프밖'}, reads='0', captured_at=now,
                           bytes=str(os.path.getsize(src)), sha256=src_sha,
                           src_mtime=guard.mtime_seoul(src),
                           note='사람·외부 소유(폴더 단위). 레포 사본: ' + repo_rel + '/')
                target = os.path.join(repo, *repo_rel.split('/'), n)
                dest_sha = sha(target) if os.path.isfile(target) else ''
                verdict = overwrite_verdict(recorded.get(f, ''), dest_sha, src_sha)
                if verdict in guard.BLOCKING:
                    refused.append({'file': f, 'verdict': verdict, 'src': src,
                                    'dest': f'{repo_rel}/{n}',
                                    'recorded_mtime': recorded_mtime.get(f, ''), 'src_mtime': row['src_mtime']})
                to_copy.append((f, src, target))
                rows.append(row)

    if guard.must_halt([r['verdict'] for r in refused], force):
        # 레포에서 직접 고친 흔적 — 덮지 않고 멈춘다. MANIFEST도 쓰지 않는다: 직전 지문이 그대로 남아야
        # 다음 실행도 같은 판정으로 멈춘다(2026-09-29 발견 — 지문을 바꾸면 다음 실행이 조용히 덮었다).
        print()
        for line in guard.halt_lines(refused):
            print(line)
        return guard.EXIT_HALT

    print(f"\n② 대체불가 {len(need)} = 레포보유 {len(already)} · 원본확보 "
          f"{len(need) - len(already) - len(missing)} · 원본없음 {len(missing)}")
    for f in missing:
        v = need[f]
        # ★ 2026-09-21 — 접미를 안 떼면 분류 판정이 조용히 빗나간다
        #   irreplaceable()이 ALWAYS 항목에 '·반드시'를 붙이는데, 그때까지 이 비교는
        #   붙기 전 값만 만났다(둘 다 재생성가능이라). 사람 소유 6개를 올리자
        #   '고아입력·반드시'가 어느 가지에도 안 걸려 「만들던 층이 사라졌다: 」로
        #   **생산자가 빈 채** 찍혔다 — 틀린 설명이 조용히 나가는 자리다.
        base = v['cls'].split('·')[0]
        why = ('만드는 층이 없다' if base == '고아입력'
               else '그래프에 이름이 없다' if base == '그래프밖'
               else '만들던 층이 사라졌다: ' + ' '.join(os.path.basename(p) for p in v['producers']))
        if v.get('always'):
            why = '반드시 · ' + why
        print(f"     · {f:<40} {why}")
    if pull:
        for f, src, target in to_copy:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(src, target)
            copied.append(f)
        print(f"\n③ 복사 {len(copied)}개 → {DEST}/")
        with open(os.path.join(repo, MANIFEST), 'w', encoding='utf-8', newline='') as fo:
            w = csv.DictWriter(fo, fieldnames=COLS)
            w.writeheader()
            w.writerows(rows)
        print(f"     명세 {MANIFEST}")
        report_refusals(refused, force)
    else:
        have = os.path.isdir(dest)
        # 점검에서는 레포 어디에 있든 「있다」로 본다 — 코드로 있든 ops/ledgers 사본으로 있든
        # 컨테이너가 다시 초기화됐을 때 되찾을 수 있으면 목적은 달성된 것이다.
        gone = [f for f in need if not idx.get(os.path.basename(f))]
        print(f"\n③ 점검 — 레포에 아직 없는 대체불가 파일 {len(gone)}개")
        for f in sorted(gone):
            print(f"     · {f}")
        if not have:
            print(f"     {DEST}/ 가 아직 없습니다 — --pull 로 처음 한 번 채우십시오.")
        # 쓰기 전에 보이는 것이 제일 낫다 — --check 에서도 같은 판정을 내놓는다.
        report_refusals(refused, force)
        return 1 if gone else 0
    return 0


def report_refusals(refused, force):
    """--force 로 덮은 것을 이름으로 찍는다. 막힌 경우는 run()이 guard.halt_lines로 먼저 멈춘다.

    숫자만 찍으면 사람이 안 본다. 2026-09-13에 421줄이 사라진 커밋도 화면에는
    아무 표시가 없었다. 덮을 때도 무엇을 버렸는지는 남긴다.
    """
    if not refused or not force:
        return
    print(f"\n  ⚠ --force 라서 레포 쪽 수정 {len(refused)}개를 덮었습니다.")
    for r in sorted(refused, key=lambda x: x['file']):
        print(f"     · {r['file']}")


# ═══════════════════════════════════════════════ 자체검사
def self_test():
    print("자체검사 — 분류가 그래프에서 나오는가\n")
    graph = {
        's1.py': {'reads': ['raw.csv'], 'writes': ['mid.csv']},
        's2.py': {'reads': ['mid.csv', 'hand.csv'], 'writes': ['out.csv']},
        'gone.py': {'reads': ['out.csv'], 'writes': ['lost.csv']},
        's3.py': {'reads': ['lost.csv', 'run.log'], 'writes': []},
    }
    alive = {'s1.py', 's2.py', 's3.py'}          # gone.py 는 없다
    t = classify(graph, alive)

    chk('아무도 만들지 않는 입력은 고아입력', t['raw.csv']['cls'], '고아입력')
    chk('사람이 넣는 파일도 고아입력', t['hand.csv']['cls'], '고아입력')
    chk('만드는 층이 살아 있으면 재생성가능', t['mid.csv']['cls'], '재생성가능')
    chk('만드는 층이 사라졌으면 생산자유실', t['lost.csv']['cls'], '생산자유실')
    chk('사라진 층 이름이 남는다', t['lost.csv']['producers'], ['gone.py'])
    chk('run.log 같은 기록물은 대상이 아니다', 'run.log' in t, False)
    chk('백업 대상은 고아입력·생산자유실뿐',
        sorted(irreplaceable(t)), ['hand.csv', 'lost.csv', 'raw.csv'])

    # ★ 층이 돌아오면 목록이 저절로 줄어든다 — 손으로 고치는 목록이었다면 안 줄어든다
    t2 = classify(graph, alive | {'gone.py'})
    chk('사라진 층을 되찾으면 그 파일은 백업 대상에서 빠진다',
        sorted(irreplaceable(t2)), ['hand.csv', 'raw.csv'])
    chk('그때 분류는 재생성가능으로 내려간다', t2['lost.csv']['cls'], '재생성가능')

    # 중간 산출물은 아무리 많이 읽히든 대상이 아니다 — 다시 돌리면 나온다
    chk('살아 있는 층이 만드는 것은 전부 재생성가능',
        sorted(f for f, v in t.items() if v['cls'] == '재생성가능'), ['mid.csv', 'out.csv'])

    # ★ 그래프가 모르는 파일 — 사람 대장 폴더를 훑어 끌어올리는가
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        for n in ('hand.csv', 'mid.csv', 'skill_index.csv'):
            open(os.path.join(d, n), 'w').write('x')
        os.mkdir(os.path.join(d, 'sub'))
        t3 = add_ledger_dirs(classify(graph, alive), [d])
        chk('그래프에 없는 대장 파일이 끌려 올라온다', t3['skill_index.csv']['cls'], '그래프밖')
        chk('그래프가 아는 파일은 그래프 판정을 그대로 쓴다', t3['mid.csv']['cls'], '재생성가능')
        chk('그래서 재생성가능한 것은 여전히 대상이 아니다', 'mid.csv' in irreplaceable(t3), False)
        chk('그래프밖은 대체불가로 센다', 'skill_index.csv' in irreplaceable(t3), True)

    g2 = dict(graph, **{'s9y.py': {'reads': [], 'writes': ['layer_graph.json']}})
    t4 = classify(g2, alive | {'s9y.py'})
    chk('지도는 다시 만들 수 있어도 반드시 담는다', 'layer_graph.json' in irreplaceable(t4), True)
    chk('그때 분류에 이유가 남는다',
        irreplaceable(t4)['layer_graph.json']['cls'], '재생성가능·반드시')

    # ── 덮어쓰기 판정 (2026-09-21 신설) ──────────────────────────
    #   네 경우를 전부 못박는다. 「평범한 백업이 안 막힌다」가 특히 중요하다 —
    #   그게 막히면 이 가드는 도구를 못 쓰게 만드는 것이지 지키는 게 아니다.
    A, B, C = 'aaa', 'bbb', 'ccc'
    chk('바뀐 게 없으면 할 일이 없다', overwrite_verdict(A, A, A), KEEP_SAME)
    chk('기기만 바뀌면 담는다 (평범한 주간 백업)', overwrite_verdict(A, A, B), KEEP_COPY)
    chk('레포만 바뀌면 거부한다', overwrite_verdict(A, B, A), KEEP_REPO_EDITED)
    chk('둘 다 바뀌면 충돌이다', overwrite_verdict(A, B, C), KEEP_CONFLICT)
    chk('기록이 없으면 판정하지 않는다', overwrite_verdict('', B, C), KEEP_UNKNOWN)
    chk('레포에 아직 없으면 판정하지 않는다', overwrite_verdict(A, '', C), KEEP_UNKNOWN)

    print("\n" + "=" * 58)
    print(f"  OK {OK} · NG {NG}")
    return 1 if NG else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', default='.')
    ap.add_argument('--from', dest='roots', action='append', default=[],
                    help='원본을 찾을 뿌리 (여러 번 줄 수 있다)')
    ap.add_argument('--ledger-dir', dest='ledger_dirs', action='append', default=[],
                    help='사람 대장 폴더 — 그래프가 모르는 파일까지 끌어올린다')
    ap.add_argument('--pull', action='store_true', help='복사하고 명세를 쓴다')
    ap.add_argument('--check', action='store_true', help='세기만 한다 (기본)')
    ap.add_argument('--force', action='store_true',
                    help='레포 쪽에서 고친 파일도 기기 것으로 덮는다 — 그 수정은 버려진다')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    roots = [os.path.expanduser(r) for r in a.roots]
    rc = run(os.path.abspath(a.repo), roots, a.pull,
             [os.path.expanduser(d) for d in a.ledger_dirs], force=a.force)
    print("\n" + "=" * 58)
    print("  ※ 커밋은 사람이 합니다 — 무엇을 레포에 담을지는 보고 정하는 일입니다.")
    return rc


if __name__ == '__main__':
    sys.exit(main())
