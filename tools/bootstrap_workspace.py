# -*- coding: utf-8 -*-
"""레포 하나로 작업 공간을 다시 세운다 (2026-09-18 신설).

★ 왜 생겼나
  이 파이프라인은 클라우드 컨테이너의 `/home/claude` 안에서 돈다. 그 컨테이너는
  **언제든 초기화된다** — 2026-09-18 하루에 두 번 초기화됐다. 첫 번째 때는 되살리는 데
  하루가 걸렸다. 코드가 어디 있는지, 어느 파일이 어디로 가야 하는지를 그때그때 찾아냈기 때문이다.

  이제 레포가 그 답을 갖고 있다. 이 도구는 레포 하나에서 작업 공간을 세운다.
  **되살리는 일이 조사에서 명령 한 줄로 내려오는 것** — 그게 이 파일의 목적이다.

★ 어디에 무엇이 가는가
  파이프라인은 모든 파일이 `/home/claude` 바로 아래에 평평하게 있다고 가정한다
  (`pipeline/`·`valuation_models/`만 하위 폴더다). 레포는 성격별로 나눠 두었으므로
  여기서 그 둘을 이어 준다.

    fundamentals_pipeline/**   →  HOME/**            (구조 그대로 — 코드)
    ops/{ledgers,prices,fundamentals,ark,quant}/*  →  HOME/*        (평평하게)
    ops/{facts,filings,fundamentals}/*             →  HOME/ops/…/*   (구조 그대로)

★ 마지막에 반드시 말하는 것 — **무엇이 아직 없는가**
  세우고 나서 `layer_graph.json`이 아는 입력을 하나씩 확인해, 없는 것을 그 이유와 함께
  적어 놓는다. 「다 됐다」고 말하고 끝나면 다음 사람이 층이 깨진 뒤에야 알게 된다.

★ 하지 않는 것
  · 레포를 건드리지 않는다. 읽어서 복사만 한다.
  · 이미 HOME에 있는 파일을 말없이 덮지 않는다 — `--force` 없이는 건너뛰고 세어 보여 준다.
    사람이 컨테이너에서 손으로 고친 값이 있을 수 있다.

★ 쓰는 법
    python3 tools/bootstrap_workspace.py --repo . --home /home/claude
    python3 tools/bootstrap_workspace.py --self-test
"""
import argparse
import json
import os
import shutil
import sys

CODE_ROOT = 'fundamentals_pipeline'
# 평평하게 — 파이프라인이 `/home/claude/<이름>`으로 읽는 것들
FLAT_DIRS = ['ops/ledgers', 'ops/prices', 'ops/fundamentals', 'ops/ark', 'ops/quant',
             'ops/signals']   # 9q층의 스냅샷 이력(signal_history · local_change_events) — 2026-09-26 A0 2/2:
                              #   이 둘이 없으면 매 실행이 「첫 적재」라 「최근변화」 열이 통째로 빈다. 러너가 돌고 나면
                              #   run-pipeline.yml이 append된 파일을 ops/signals/ 로 되돌려 커밋한다(이력을 레포가 쌓는다).
# 구조 그대로 — 코드가 `ops/…/…`라고 적어 둔 것들
#   `s0b_prices.py`는 ops/filings/filings.txt를, 수집기는 ops/facts/facts.csv를 그 경로로 읽는다.
#   여기를 평평하게 펴면 「없다」고 조용히 건너뛴다 — 오류가 아니라 침묵이라 더 위험하다.
TREE_DIRS = ['ops/facts', 'ops/filings', 'ops/fundamentals']
# 데이터 폴더 안의 설명 문서는 작업 공간으로 옮기지 않는다 — 파이프라인이 읽지 않는다
SKIP = {'README.md', 'MANIFEST.csv'}
# 파이프라인 코드가 **import** 하는 tools/ 파일 — 작업 공간 안에 같이 있어야 한다.
#   score*_full.py 8벌이 tools/rubric_score.py 를 불러 쓴다. 레포에서는 tools/ 에 있지만
#   작업 공간에는 fundamentals_pipeline/ 만 펴지므로, 안 넣으면 러너에서 ImportError로
#   죽는다 — 오류를 내니 조용하진 않지만, 층 8개가 통째로 안 도는 건 같다.
TOOLS_INTO_HOME = ['rubric_score.py']
# 밸류에이션 JSON — 9f층은 워크북(xlsx)을 열지 않고 사람이 extract_manifest.py로 뽑아 둔 이 JSON만 읽는다
#   (valuation_manifest · valuation_freshness · price_keys · workbook_exclusions). 워크북은 레포 밖(02_밸류에이션워크북)에
#   남고 JSON만 여기로 온다. 파이프라인은 `/home/claude/valuation_models/<이름>`으로 읽으므로 폴더 이름을 바꿔 놓는다.
#   (2026-09-26 A0 — 이 넷이 없어서 Actions 산출물의 목표주가·투자기간·논지·킬기준 4열이 통째로 비었다.)
#   (2026-10-12 NG 입력) 관심종목 심층분석 입력 16개도 같다 — 9g층은 `/home/claude/detail_inputs/researched/<코드>.json`으로 읽는다
#   (watchlist_researched_manifest.json의 detail_file). 기기 06의 detail_inputs/researched/가 정본이고, 레포 사본은 ops/detail_inputs/researched/.
RENAMED_DIRS = {'ops/valuation': 'valuation_models',
                'ops/detail_inputs/researched': 'detail_inputs/researched'}

OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good
    NG += (not good)


def plan(repo, home):
    """→ [(src, dst)] — 무엇을 어디로 옮길지. 실제로 옮기지는 않는다(검사 가능하게)."""
    jobs = []
    code = os.path.join(repo, CODE_ROOT)
    if os.path.isdir(code):
        for dp, dn, fn in os.walk(code):
            dn[:] = [d for d in dn if d != '__pycache__']
            for n in fn:
                src = os.path.join(dp, n)
                rel = os.path.relpath(src, code)
                jobs.append((src, os.path.join(home, rel)))
    for n in TOOLS_INTO_HOME:
        src = os.path.join(repo, 'tools', n)
        if os.path.isfile(src):
            jobs.append((src, os.path.join(home, n)))
    for d, flat in [(x, True) for x in FLAT_DIRS] + [(x, False) for x in TREE_DIRS]:
        full = os.path.join(repo, d)
        if not os.path.isdir(full):
            continue
        for n in sorted(os.listdir(full)):
            src = os.path.join(full, n)
            if os.path.isdir(src) or n in SKIP or n.startswith('.'):
                continue
            dst = os.path.join(home, n) if flat else os.path.join(home, d, n)
            if (src, dst) not in jobs:
                jobs.append((src, dst))
    for d, name in RENAMED_DIRS.items():          # 이름만 바꿔 통째로 — ops/valuation → HOME/valuation_models
        full = os.path.join(repo, d)
        if not os.path.isdir(full):
            continue
        for n in sorted(os.listdir(full)):
            src = os.path.join(full, n)
            if os.path.isdir(src) or n in SKIP or n.startswith('.'):
                continue
            jobs.append((src, os.path.join(home, name, n)))
    return jobs


def apply(jobs, force):
    made, skipped = [], []
    for src, dst in jobs:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.exists(dst) and not force:
            skipped.append(dst)
            continue
        shutil.copy2(src, dst)
        made.append(dst)
    return made, skipped


def missing_inputs(graph, home):
    """그래프가 아는 입력 중 HOME에 없는 것 → [(파일, 이유, 읽는 층 수)]"""
    reads, writes = {}, {}
    for s, v in graph.items():
        for f in (v.get('reads') or []):
            reads[f] = reads.get(f, 0) + 1
        for f in (v.get('writes') or []):
            writes.setdefault(f, []).append(s)
    out = []
    for f, n in sorted(reads.items()):
        if os.path.exists(os.path.join(home, f)) or os.path.exists(
                os.path.join(home, 'pipeline', 'out', os.path.basename(f))) or any(
                os.path.exists(os.path.join(home, sub, os.path.basename(f))) for sub in RENAMED_DIRS.values()):
            continue      # 이름을 바꿔 놓은 폴더(valuation_models/)에 있으면 있는 것이다
        prod = writes.get(f)
        why = ('돌면 생긴다: ' + ' '.join(prod)) if prod else '아무 층도 만들지 않는다 — 넣어 줘야 한다'
        out.append((f, why, n))
    return out


def self_test():
    import tempfile
    print("자체검사 — 무엇이 어디로 가는가\n")
    with tempfile.TemporaryDirectory() as t:
        repo, home = os.path.join(t, 'repo'), os.path.join(t, 'home')
        os.makedirs(os.path.join(repo, CODE_ROOT, 'pipeline'))
        os.makedirs(os.path.join(repo, 'ops', 'ledgers'))
        os.makedirs(os.path.join(repo, 'ops', 'prices'))
        os.makedirs(os.path.join(repo, 'ops', 'filings'))
        open(os.path.join(repo, 'ops', 'filings', 'filings.txt'), 'w').write('f\n')
        open(os.path.join(repo, CODE_ROOT, 'run_pipeline.sh'), 'w').write('#')
        open(os.path.join(repo, CODE_ROOT, 'pipeline', 's0_universe.py'), 'w').write('#')
        open(os.path.join(repo, 'ops', 'ledgers', 'panel_merged.csv'), 'w').write('t\n')
        open(os.path.join(repo, 'ops', 'ledgers', 'README.md'), 'w').write('설명')
        open(os.path.join(repo, 'ops', 'prices', 'daily_prices.csv'), 'w').write('p\n')
        # 파이프라인 코드가 import 하는 tools/ 파일 (score*_full.py 8벌이 쓴다)
        os.makedirs(os.path.join(repo, 'tools'))
        open(os.path.join(repo, 'tools', 'rubric_score.py'), 'w').write('# 엔진\n')
        open(os.path.join(repo, 'tools', 'sheet_gap.py'), 'w').write('# 안 옮긴다\n')
        os.makedirs(os.path.join(repo, 'ops', 'valuation'))
        open(os.path.join(repo, 'ops', 'valuation', 'valuation_manifest.json'), 'w').write('{}')
        os.makedirs(os.path.join(repo, 'ops', 'signals'))
        open(os.path.join(repo, 'ops', 'signals', 'signal_history.csv'), 'w').write('run_date,ticker\n')
        os.makedirs(os.path.join(repo, 'ops', 'detail_inputs', 'researched'))
        open(os.path.join(repo, 'ops', 'detail_inputs', 'researched', '009540.json'), 'w').write('{}')

        jobs = plan(repo, home)
        dsts = sorted(os.path.relpath(d, home).replace('\\', '/') for _, d in jobs)
        chk('코드는 구조를 지키고 데이터는 평평하게 온다', dsts,
            ['daily_prices.csv', 'detail_inputs/researched/009540.json', 'ops/filings/filings.txt', 'panel_merged.csv',
             'pipeline/s0_universe.py', 'rubric_score.py', 'run_pipeline.sh',
             'signal_history.csv', 'valuation_models/valuation_manifest.json'])
        chk('심층분석 입력은 detail_inputs/researched/ 로 이름을 바꿔 온다 (9g층이 그 경로로 읽는다)',
            'detail_inputs/researched/009540.json' in dsts, True)
        chk('9q층 스냅샷 이력은 HOME 바로 아래로 온다 (없으면 「최근변화」가 매번 첫 적재로 빈다)',
            'signal_history.csv' in dsts, True)
        chk('밸류에이션 JSON은 valuation_models/ 로 이름을 바꿔 온다 (9f층이 그 경로로 읽는다)',
            'valuation_models/valuation_manifest.json' in dsts, True)
        chk('rubric_score.py 가 작업 공간에 같이 온다 (없으면 채점 층 8개가 통째로 안 돈다)',
            os.path.exists(os.path.join(home, 'rubric_score.py')) or
            any(d.endswith('rubric_score.py') for _, d in jobs), True)
        chk('tools/ 의 나머지는 옮기지 않는다 (작업 공간은 파이프라인이 읽는 것만 담는다)',
            any(d.endswith('sheet_gap.py') for _, d in jobs), False)
        chk('ops 경로로 읽는 파일은 펴지 않는다 (펴면 조용히 건너뛴다)',
            os.path.join(home, 'filings.txt') in [d for _, d in jobs], False)
        chk('데이터 폴더의 설명 문서는 옮기지 않는다',
            any('README.md' in d for _, d in jobs), False)

        made, skipped = apply(jobs, force=False)
        chk('처음에는 전부 놓인다', (len(made), len(skipped)), (9, 0))
        chk('사람 파일이 HOME 바로 아래에 온다',
            os.path.exists(os.path.join(home, 'panel_merged.csv')), True)

        # 두 번째 — 이미 있는 것을 말없이 덮지 않는다
        open(os.path.join(home, 'panel_merged.csv'), 'w').write('사람이 고친 값\n')
        made2, skipped2 = apply(plan(repo, home), force=False)
        chk('두 번째에는 아무것도 덮지 않는다', (len(made2), len(skipped2)), (0, 9))
        chk('사람이 고친 값이 그대로다',
            open(os.path.join(home, 'panel_merged.csv')).read(), '사람이 고친 값\n')
        apply(plan(repo, home), force=True)
        chk('--force면 레포 값으로 돌아간다',
            open(os.path.join(home, 'panel_merged.csv')).read(), 't\n')

        graph = {'a.py': {'reads': ['panel_merged.csv', 'universe.csv', 'gone.csv'],
                          'writes': ['universe.csv']}}
        miss = missing_inputs(graph, home)
        chk('있는 입력은 없는 것으로 세지 않는다',
            [f for f, _, _ in miss], ['gone.csv', 'universe.csv'])
        chk('만드는 층이 있으면 그렇게 말한다',
            [w for f, w, _ in miss if f == 'universe.csv'][0].startswith('돌면 생긴다'), True)
        chk('아무도 안 만들면 넣어 달라고 말한다',
            [w for f, w, _ in miss if f == 'gone.csv'][0].endswith('넣어 줘야 한다'), True)

    print("\n" + "=" * 58)
    print(f"  OK {OK} · NG {NG}")
    return 1 if NG else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', default='.')
    ap.add_argument('--home', default='/home/claude')
    ap.add_argument('--force', action='store_true', help='이미 있는 파일도 레포 값으로 덮는다')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    repo, home = os.path.abspath(a.repo), os.path.abspath(a.home)
    jobs = plan(repo, home)
    print(f"① 레포 {repo}\n   작업 공간 {home}\n   옮길 파일 {len(jobs)}개")
    if a.dry_run:
        for s, d in jobs[:20]:
            print(f"     {os.path.relpath(d, home)}")
        print(f"     … 총 {len(jobs)}개 (dry-run이라 아무것도 쓰지 않았습니다)")
        return 0

    made, skipped = apply(jobs, a.force)
    os.makedirs(os.path.join(home, 'pipeline', 'out'), exist_ok=True)
    print(f"\n② 놓음 {len(made)} · 이미 있어 건너뜀 {len(skipped)}"
          + ("  (--force로 덮을 수 있습니다)" if skipped else ""))

    gpath = os.path.join(home, 'layer_graph.json')
    if not os.path.exists(gpath):
        print("\n③ layer_graph.json이 없어 부족한 입력을 셀 수 없습니다.")
        return 1
    graph = json.load(open(gpath, encoding='utf-8'))['그래프']
    miss = missing_inputs(graph, home)
    hard = [m for m in miss if '아무 층도' in m[1]]
    print(f"\n③ 그래프 {len(graph)}층이 아는 입력 중 아직 없는 것 {len(miss)}개"
          f" (그중 {len(hard)}개는 돌려도 안 생깁니다)")
    for f, why, n in hard:
        print(f"     · {f:<42} {n}개 층이 읽는다 — {why}")

    print("\n" + "=" * 58)
    print("  ※ 이제 `bash run_pipeline.sh` 또는 `python3 tools/run_restored.py`를 돌리십시오.")
    return 0


if __name__ == '__main__':
    sys.exit(main())
