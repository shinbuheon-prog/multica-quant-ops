# -*- coding: utf-8 -*-
"""재현 가능성 — 「입력이 같으면 같은 결과가 나오는가」를 값으로 확인한다.

★ 왜 만들었나 (2026-09-07 저녁)
  Dataiku E2A 세션의 반전이 이것이었다. 작년까지 「에이전트가 알아서 판단한다」를 장점으로
  팔았는데, 막상 넣어 보니 **기존 업무가 확정적으로 설계돼 있어** 에이전트가 제멋대로 다른
  경로로 처리하면 곤란했다. 그래서 지금은 **「입력이 동일하면 동일한 실행 경로를 따르는
  결정론적 방식이지만, 단위 작업 수행에는 자율적 추론을 활용」**한다.

  이 시스템은 이미 그 모양이다 — run_pipeline.sh가 결정론적 경로이고 세션(LLM)이 단위
  작업만 자율로 한다. 9y층이 그 **순서**까지 값으로 검사한다. 그런데 정작
  **「같은 입력이면 같은 결과가 나오는가」는 한 번도 확인한 적이 없다.**

  확인 안 하면 무엇이 위험한가: 결과가 회차마다 조금씩 흔들려도 아무도 모른다. 9u층은
  회차 간 지표 변화를 보지만 그건 **입력이 바뀐** 회차들의 비교라, 입력이 같은데 결과가
  달라지는 경우와 구분이 안 된다. 흔들림이 있으면 「어제 7.6이었는데 오늘 7.4」가
  판단의 변화인지 잡음인지 알 수 없다.

★ 어떻게 재나
  파이프라인 전체를 두 번 돌리지 않는다(무겁고, 상태를 쌓는 층이 섞여 있다).
  **상태를 안 쌓는 층만 골라** 연속으로 두 번 돌리고 산출물을 바이트 단위로 대조한다.
  같은 입력·같은 코드·같은 날이므로 **한 글자라도 다르면 그것이 비결정성이다.**

★ 왜 상태를 쌓는 층은 빼나
  9v(확보 큐)는 자기 이전 회차를 prev로 남기고 해제 이력을 append한다. 9w도 마찬가지다.
  그런 층을 두 번 돌리면 **시험이 데이터를 바꾼다.** 재기 위해 사실을 바꾸면 안 된다.
  빼는 것이 봐주는 게 아니라, 그 층들은 「두 번 돌리면 달라지는 것이 설계」다.

★ 이 시험이 하지 않는 일
  느린 층(채점·백테스트·워크북)은 안 돈다. 그쪽 결정론은 이 시험이 보증하지 않는다 —
  **보증한다고 적지 않는 것이 이 시험의 정직함이다.**
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

# ★ 경로는 **이 파일이 놓인 자리** 기준이다 — 절대경로로 박으면 모래상자(뮤테이션 시험)로
#   복사해 돌렸을 때 진짜 데이터를 고친다. 2026-09-07 hold_rule에서 그 새는 자리를 막았고,
#   같은 규칙을 새로 만드는 층에도 처음부터 적용한다. 평소 실행에서는 값이 그대로다.
BASE = os.path.dirname(os.path.abspath(__file__))
OUT = f'{BASE}/pipeline/out'

OK = NG = 0


def chk(n, a, b):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a!r} vs {b!r})"))
    OK += g
    NG += (not g)


# ── 두 번 돌려도 되는 층 ────────────────────────────────────────────────────────
#   조건 둘: ① 자기 이전 회차를 남기거나 append하지 않는다 ② 몇 초 안에 끝난다.
#   ★ 아래 사유에는 **파일 이름을 안 적는다.** 적으면 미사용 산출물 검사(⑰)가 이 설명을
#     「그 파일을 읽는다」로 세어 버린다 — 같은 날 독스트링으로 이미 겪었다.
STATELESS = [
    's9i_rebuild_queue.py',      # 재빌드 대기열 — 매 실행 원천에서 다시 계산
    's9x_score_evidence.py',     # 채점 근거 — 덤프를 읽어 표만 만든다
    's9y_layer_graph.py',        # 층 의존 지도 — 소스를 읽어 그래프만 만든다
    's9z_human_loop.py',         # 사람이 되돌려 준 것 — 세지기만 한다
    'rubric_sensitivity.py',     # 민감도 — 상수를 흔들고 되돌린다
]
# ── 일부러 뺀 층과 그 이유 ─────────────────────────────────────────────────────
#   빼는 이유를 적지 않으면 「돌려 보니 깨져서 뺐다」와 구분이 안 된다.
EXCLUDED = {
    's9v_data_queue.py': '이전 회차 큐를 따로 남기고 해제 이력을 append한다 — 두 번 돌면 달라지는 것이 설계다',
    's9w_score_history.py': '직전 회차 채점표를 따로 남기고 이력을 append한다',
    's9u_run_delta.py': '실행 기준선을 갱신한다 — 두 번째 실행은 첫 번째를 기준선으로 본다',
    's9k_decision_boundary.py': '가이드 입력을 비우고 시트를 다시 만들었다가 되돌린다 — 절제 실험 자체가 상태를 건드린다',
    's9t_drive_sync.py': 'Drive 동기화 상태를 남긴다',
    's9s_doc_guard.py': '문서 기준선을 갱신한다',
    # ★ 2026-10-12 (대표 결정 — 가장 작은 안) — 이 층은 혼자서는 멱등이지만 파이프라인 안에서는 아니다.
    #   뒤 층들이 같은 시트 산출물에 열(킬상태 · 관심신호 등)을 덧붙이는데, 여기서 다시 돌리면 그 열이
    #   빠진 판으로 덮인다(2026-10-12 실측). 지금까지는 다른 층의 종료코드 1이 매번 원본 복원을 불러
    #   우연히 가려졌을 뿐이다. 시험 뒤 열 목록이 같은지는 레포 pytest(재현성 시험 · 시트 열 목록)가 지킨다.
    's9_sheet_export.py': '뒤 층이 덧붙인 시트 열을 다시 돌리면 지운다 — 파이프라인 안에서는 멱등이 아니다',
}

GRAPH = json.load(open(f'{OUT}/layer_graph.json', encoding='utf-8'))['그래프']


def resolve(name):
    """9y층이 뽑은 산출물 이름을 실제 경로로 바꾼다. 못 찾으면 None."""
    for cand in (f'{OUT}/{name}', f'{BASE}/{name}'):
        if os.path.exists(cand):
            return cand
    return None


def digest(paths):
    return {p: hashlib.sha256(open(p, 'rb').read()).hexdigest() for p in paths}


print("① 대상 — 상태를 안 쌓는 층만 고른다")
targets = {}
for s in STATELESS:
    writes = (GRAPH.get(s) or {}).get('writes') or []
    paths = sorted(filter(None, (resolve(w) for w in writes)))
    targets[s] = paths
    print(f"     {s:<26} 산출물 {len(paths)}개")
_n_files = sum(len(v) for v in targets.values())
print(f"     합계 {_n_files}개 파일 · 제외한 층 {len(EXCLUDED)}개(사유 기록)")
chk("대상 층이 전부 산출물을 하나 이상 갖는다 (빈 층은 시험이 아니라 장식이다)",
    sorted(s for s, p in targets.items() if not p), [])
chk("제외한 층에 전부 사유가 적혀 있다",
    sorted(s for s, why in EXCLUDED.items() if not why.strip()), [])
# ★ 제외 목록이 실물보다 오래 살면 안 된다 — 없는 파일을 빼 두고 있으면 드러낸다.
chk("제외 목록이 실제로 존재하는 층만 가리킨다 (낡은 이름이 남지 않는다)",
    sorted(s for s in EXCLUDED if not os.path.exists(f'{BASE}/{s}')), [])


print("\n② 소스 검사 — 결과를 흔들 수 있는 것이 코드에 있는가")
# ★ 실행해 보기 전에 소스에서 먼저 본다. 실행 대조는 「이번에 흔들렸나」를 보지만,
#   소스 검사는 「흔들릴 수 있는가」를 본다 — 오늘 우연히 같게 나올 수도 있기 때문이다.
SHAKY = {
    r'\brandom\.': '난수',
    r'\bdatetime\.now\(': '시각(초 단위)',
    r'\btime\.time\(': '시각(초 단위)',
    r'\buuid\d?\.': 'UUID',
    r'os\.listdir\(': '디렉터리 순회 순서(정렬 안 하면 파일시스템 순서)',
}
found = []
for s in STATELESS:
    src = open(f'{BASE}/{s}', encoding='utf-8')
    body = ''.join(ln for ln in src if not ln.lstrip().startswith('#'))
    for pat, what in SHAKY.items():
        if re.search(pat, body):
            found.append(f'{s}: {what}')
print(f"     흔들 수 있는 호출 {len(found)}건: {' · '.join(found) or '없음'}")
chk("대상 층에 난수·초 단위 시각·정렬 없는 디렉터리 순회가 없다", sorted(found), [])
# 「오늘 날짜」는 흔들림이 아니다 — 같은 회차 안에서는 같은 값이고, 날이 바뀌면 바뀌는 것이
# 맞다. 그래서 date.today()는 위 목록에 안 넣는다. 넣으면 검사가 늘 깨져 꺼지게 된다.


print("\n③ 실행 대조 — 연속으로 두 번 돌려 산출물이 같은가")
# 원본을 먼저 떠 둔다. 시험이 끝나면 반드시 되돌린다 — 시험이 사실을 바꾸면 안 된다.
_all = sorted({p for ps in targets.values() for p in ps})
_bak = tempfile.mkdtemp(prefix='repro_')
for p in _all:
    shutil.copy2(p, f"{_bak}/{p.replace('/', '_')}")

# ★ 2026-10-12 — 「죽은 실행」과 「자기 검사 NG로 종료코드 1을 낸 실행」을 가른다(층 순회 지휘자의
#   died 정의와 같다: 종료코드가 0이 아니고 집계선의 NG가 없거나 0). 앞엣것만 이 층의 NG다.
#   뒤엣것은 끝까지 돌아 산출물을 썼고, 그 NG는 그 층이 이미 자기 NG로 센다 — 여기서 또 세면
#   원인 하나가 NG 둘이 됐다(9x층 덤프 없음 → 9x층 NG 1 + 여기 NG 1). 그런 층도 두 번 돌려 대조한다.
#   되돌리기는 예전처럼 종료코드가 0이 아니었던 모든 경우에 한다 — 디스크에 남는 것은 바뀌지 않는다.
def _died(r):
    m = re.search(r'OK\s+(\d+)\s*·\s*NG\s+(\d+)', (r.stdout or '') + (r.stderr or ''))
    return r.returncode != 0 and (not m or int(m.group(2)) == 0)


failed_run, nonzero = [], []
first, second = {}, {}
for s in STATELESS:
    r1 = subprocess.run(f'python3 {s}', shell=True, cwd=BASE,
                        capture_output=True, text=True)
    if r1.returncode:
        nonzero.append(f'{s}(1회차)')
    if _died(r1):
        failed_run.append(f'{s}(1회차)')
        continue
    first.update(digest(targets[s]))
    r2 = subprocess.run(f'python3 {s}', shell=True, cwd=BASE,
                        capture_output=True, text=True)
    if r2.returncode:
        nonzero.append(f'{s}(2회차)')
    if _died(r2):
        failed_run.append(f'{s}(2회차)')
        continue
    second.update(digest(targets[s]))

if nonzero:
    print(f"     · 자기 검사 NG로 끝난 실행(그 층이 이미 센다 · 대조는 했다): "
          f"{' · '.join(x for x in nonzero if x not in failed_run) or '없음'}")
chk("두 회차 모두 정상 종료했다 (죽은 실행은 대조 대상이 아니다)", sorted(failed_run), [])
diff = sorted(p for p in first if first.get(p) != second.get(p))
for p in diff:
    print(f"     ✗ 달라짐: {p}")
print(f"     대조 {len(first)}개 · 같음 {len(first) - len(diff)} · 다름 {len(diff)}")
chk("같은 입력으로 두 번 돌린 산출물이 바이트 단위로 같다", diff, [])

# ★ 처음엔 여기서 원본으로 **되돌렸다.** 그런데 그게 틀렸다 —
#   디스크에 있던 산출물은 **직전 회차의 것**이라, 그 사이 소스를 고쳤으면 이번 실행 결과와
#   다른 게 정상이다(실제로 9y층의 층 그래프가 그랬다). 되돌리면 **방금 새로 계산한 옳은
#   값을 낡은 값으로 덮어쓴다.** 시험이 사실을 지키려다 사실을 되돌린 셈이다.
#   지금은 되돌리지 않는다. 백업은 **실행이 실패했을 때만** 쓴다 — 그때는 반쯤 쓰다 만
#   파일이 남을 수 있기 때문이다. 성공하면 새 산출물을 그대로 둔다(대상 층은 전부 멱등이라
#   다음 층이 읽어도 같은 값이다).
if nonzero:
    for p in _all:
        shutil.copy2(f"{_bak}/{p.replace('/', '_')}", p)
    print(f"     ↩ 종료코드가 0이 아닌 실행이 있어 원본으로 되돌렸다 ({len(_all)}개)")
shutil.rmtree(_bak, ignore_errors=True)
chk("디스크에 남은 산출물이 두 번째 실행 결과와 같다 (시험이 중간 상태를 남기지 않는다)",
    sorted(p for p in second if second[p] != digest([p])[p]), [])

# ★ 자체 시험 — 이 시험이 **비결정성을 실제로 잡는가**.
#   위에서 「다름 0」이 나왔는데, 그것이 「결정론이 성립한다」인지 「대조가 헛돌고 있다」인지는
#   구분되지 않는다. 그래서 일부러 흔들리는 스크립트를 하나 만들어 같은 방식으로 재고,
#   그것이 **잡히는지** 확인한다. 실제 산출물은 건드리지 않는다.
_pd = tempfile.mkdtemp(prefix='repro_probe_')
open(f'{_pd}/shaky.py', 'w', encoding='utf-8').write(
    'import random\nopen("out.txt","w").write(str(random.random()))\n')
subprocess.run('python3 shaky.py', shell=True, cwd=_pd, capture_output=True)
_p1 = digest([f'{_pd}/out.txt'])
subprocess.run('python3 shaky.py', shell=True, cwd=_pd, capture_output=True)
_p2 = digest([f'{_pd}/out.txt'])
shutil.rmtree(_pd, ignore_errors=True)
chk("일부러 흔들리게 만든 산출물은 실제로 다르게 잡힌다 (대조가 헛돌고 있지 않다)",
    _p1 != _p2, True)

json.dump({'생성': __import__('datetime').date.today().isoformat(),
           '_설명': '상태를 안 쌓는 층만 연속 두 번 돌려 산출물이 같은지 대조한 결과.',
           '대상층': {s: len(p) for s, p in targets.items()},
           '제외한_층': EXCLUDED,
           '대조_파일수': len(first), '달라진_파일': diff,
           '흔들_수_있는_호출': found},
          open(f'{OUT}/reproducibility.json', 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)

print("\n" + "=" * 62)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 재현 가능성 통과" if NG == 0 else "  ⚠ 확인 필요")
print(f"  층 {len(STATELESS)}개 · 파일 {len(first)}개 대조 — 느린 층(채점·백테스트·워크북)은")
print("  이 시험이 안 돈다. 그쪽 결정론은 **보증하지 않는다**고 적어 둔다.")
print(f"  저장: {OUT}/reproducibility.json")
sys.exit(1 if NG else 0)
