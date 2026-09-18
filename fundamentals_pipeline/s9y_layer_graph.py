# -*- coding: utf-8 -*-
"""9y층 — 층 의존 지도. 「어느 층이 무엇을 읽고 무엇을 쓰는가」를 코드에서 뽑는다.

★ 왜 만들었나 (2026-09-07 저녁)
  Dataiku Summit 제품 세션(Jean-Guillaume)이 AI 코딩 도구를 이렇게 비판했다 —
  「비즈니스 전문가가 코드를 검토하거나 수정하기 불가능한 구조」. 그 비판 대상이
  이 시스템이다: 비엔지니어가 소유한 87개 층 · 81개 산출물.

  발표자의 해법은 코드 대신 **눈에 보이는 flow**를 만드는 것이고, 이 시스템의 해법은
  검사 2,025건이다. 길이 다를 뿐 목적은 같다. 그래서 남는 질문 하나 —
  **여기서 아직 「코드를 읽어야만 알 수 있는」 것이 무엇인가.**

  하나 있었다. `run_pipeline.sh` 머리말에 「읽는 것보다 먼저 돈다」가 이 시스템의
  순서 원칙이라고 적혀 있는데, **그 관계가 어디에도 그려져 있지 않다.** 순서를 틀리면
  검사가 깨져서 알게 된다 — 같은 날 build_ops가 9m층보다 먼저 돈다는 것도
  태그 정지 타일을 고치려다 알았다.

★ 이 층이 하는 일
  각 층 소스에서 `open(...)` 경로를 뽑아 **읽기/쓰기**로 가른다. 새 사실을 만들지
  않는다 — 코드에 이미 있는 것을 옮겨 그린다. 그리고 그 그래프로 순서 원칙을
  **값으로 검사**한다: 생산자가 소비자보다 뒤에 서 있으면 깨진다.

★ 이 층이 못 하는 일 (정직하게)
  정적 분석이라 `f'{OUT}/{name}.json'`처럼 변수로 조립한 경로는 못 잡는다.
  못 잡은 것은 「미상」으로 세어 화면에 적는다 — 0으로 세지 않는다.
"""
import json, os, re, subprocess, sys

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
FRAG = f'{BASE}/quant_layergraph.html'
RUN = f'{BASE}/run_pipeline.sh'

OK = NG = 0
def chk(n, a, b, tol=0):
    global OK, NG
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        g = abs(a - b) <= tol; d = f"  ({a} vs {b}, 허용 {tol})"
    else:
        g = a == b; d = f"  ({a} vs {b})"
    print(("  OK " if g else "  NG ") + n + ("" if g else d)); OK += g; NG += (not g)

def esc(s):
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


# ═════════════════════════════ 1. 실행 순서 (run_pipeline.sh가 사실)
print("① 실행 순서")
steps = []          # (순번, 라벨, 스크립트경로)
for ln in open(RUN, encoding='utf-8'):
    m = re.match(r'\s*echo "════ (.+?) ════"\s*;?\s*(?:python3|node)\s+([A-Za-z0-9_/]+\.(?:py|js))', ln)
    if m:
        steps.append((len(steps) + 1, m.group(1), m.group(2)))
    else:                      # 같은 줄에 없고 다음 줄에 오는 형태
        m2 = re.match(r'\s*(?:python3|node)\s+([A-Za-z0-9_/]+\.(?:py|js))', ln)
        if m2 and steps:
            steps.append((len(steps) + 1, f'(연속) {os.path.basename(m2.group(1))}', m2.group(1)))
ORDER = {s[2]: s[0] for s in steps}
print(f"     스크립트를 도는 단계 {len(steps)}개")
chk("실행 순서를 하나 이상 읽었다 (0개면 이 층이 빈 그래프를 만든다)", len(steps) > 0, True)


# ═════════════════════════════ 2. 각 층이 무엇을 읽고 쓰는가
#    open(경로, 'w') → 쓰기, 그 외 open(경로) → 읽기. 문자열 리터럴만 본다.
# ★ 처음엔 정규식으로 open('리터럴')만 잡았다. 그랬더니 `open(PREV, 'w')`처럼
#   **모듈 상수로 연 경로가 통째로 안 잡혔고**, 기준선 파일 6개가 그래프에서 사라졌다.
#   「미상 4건」이라고 찍고 있었지만 실제 미상은 훨씬 많았다 — 한계를 적는다면서
#   한계를 잘못 세고 있었던 셈이다. ast로 바꿔 모듈 상수까지 따라간다.
import ast

_ROOT_ALIAS = {'BASE': 'BASE', 'B': 'BASE', 'OUT': 'OUT', 'O': 'OUT',
               'OUT_DIR': 'OUT_DIR', '_VAL_DIR': '_VAL_DIR'}
# ★ 2026-09-09 코덱스 코드감사 warning 수정 (원칙 8, 이 파일 옛 74행) — 예전 _tail()은
#   파일명만 남기고 상위 경로를 통째로 버렸다. 그러면 /home/claude/data_queue.json과
#   /home/claude/pipeline/out/data_queue.json처럼 「이름은 같지만 자리가 다른」 두 파일이
#   같은 파일로 취급돼, ③ 순서 검사에서 실제로는 다른 경로의 생산자가 앞선 것처럼
#   통과할 수 있었다(감사 지적: 9v류가 pipeline/out에 쓰고 다른 층이 BASE 바로 밑을
#   읽는 식이 생겨도 못 잡는다). 아래에서 파일명과 함께 「루트」(BASE/OUT/그 외 접두
#   변수)도 뽑아, ③에서 파일명이 같아도 루트가 서로 다르게 **확정된** 경우엔 같은
#   파일로 안 본다. 흔한 별칭(OUT/O, BASE/B)만 하나로 묶고 낯선 접두 변수는 제 이름을
#   그대로 루트로 쓴다 — 모르는 걸 안다고 우기지 않는다(둘 중 하나라도 루트를 못
#   정했으면 기존과 같이 「같을 수 있다」로 본다). reads/writes에 저장하는 값 자체는
#   여전히 파일명 문자열이다 — reproducibility_test.py의 resolve()가 그 모양을 그대로
#   기대하므로 산출물 모양(layer_graph.json)은 안 바꾼다. 루트는 ROOTS에 따로 든다.

def _root_of(path_literal):
    """리터럴 절대경로에서 표준 루트 이름을 뽑는다. 모르면 None."""
    if path_literal.startswith(f'{BASE}/pipeline/out/'):
        return 'OUT'
    if path_literal.startswith(f'{BASE}/'):
        return 'BASE'
    return None

def _tail(node):
    """문자열 노드에서 (파일명, 루트) 쌍을 얻는다. 변수가 섞이면 둘 다 None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value.rsplit('/', 1)[-1], _root_of(node.value)
    if isinstance(node, ast.JoinedStr):
        last = node.values[-1] if node.values else None
        if isinstance(last, ast.Constant) and isinstance(last.value, str):
            t = last.value.rsplit('/', 1)[-1] or None
            root = None
            first = node.values[0] if node.values else None
            if isinstance(first, ast.FormattedValue) and isinstance(first.value, ast.Name):
                root = _ROOT_ALIAS.get(first.value.id, first.value.id)
            return t, root
    return None, None

def scan(path):
    p = f'{BASE}/{path}'
    if not os.path.exists(p):
        return set(), set(), 0, {}
    try:
        tree = ast.parse(open(p, encoding='utf-8', errors='ignore').read())
    except SyntaxError:
        return set(), set(), 1, {}
    const = {}
    for n in tree.body:                       # 모듈 최상위 대입만 (지역 변수는 안 따라간다)
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            t, rt = _tail(n.value)
            if t and '.' in t:
                const[n.targets[0].id] = (t, rt)
    reads, writes, unknown = set(), set(), 0
    roots = {}                                 # 파일명 -> {이번 스크립트에서 정해진 루트들}
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Call) and getattr(n.func, 'id', '') == 'open' and n.args):
            continue
        a = n.args[0]
        name, root = _tail(a) if not isinstance(a, ast.Name) else const.get(a.id, (None, None))
        mode = 'r'
        if len(n.args) > 1 and isinstance(n.args[1], ast.Constant):
            mode = str(n.args[1].value)[:1]
        for kw in n.keywords:
            if kw.arg == 'mode' and isinstance(kw.value, ast.Constant):
                mode = str(kw.value.value)[:1]
        if not name or '.' not in name:
            unknown += 1
            continue
        (writes if mode in 'wa' else reads).add(name)
        roots.setdefault(name, set()).add(root)
    return reads, writes, unknown, roots

G, ROOTS, UNKNOWN = {}, {}, 0
for i, label, script in steps:
    r, w, u, rt = scan(script)
    G[script] = dict(order=i, label=label, reads=sorted(r), writes=sorted(w))
    ROOTS[script] = rt
    UNKNOWN += u
print("\n② 읽기·쓰기")
_tot_r = sum(len(v['reads']) for v in G.values())
_tot_w = sum(len(v['writes']) for v in G.values())
print(f"     읽기 {_tot_r}건 · 쓰기 {_tot_w}건 · 변수로 조립돼 못 읽은 경로 {UNKNOWN}건")
print("     ★ 못 읽은 경로는 0으로 안 센다 — 정적 분석의 한계를 숫자로 남긴다.")
chk("읽기·쓰기를 하나 이상 뽑았다 (정규식이 깨지면 그래프가 조용히 빈다)",
    _tot_r > 0 and _tot_w > 0, True)


# ═════════════════════════════ 3. 「읽는 것보다 먼저 돈다」를 값으로 검사
#    ★ 이게 이 층의 본체다. 원칙이 run_pipeline.sh 머리말에 문장으로만 있었다.
print("\n③ 순서 원칙 — 생산자가 소비자보다 앞에 서 있는가")
producer = {}
for sc, v in G.items():
    for f in v['writes']:
        producer.setdefault(f, []).append(sc)

def _roots_of(script, name):
    return (ROOTS.get(script) or {}).get(name) or set()

def _root_conflict(name, s1, s2):
    """같은 파일명이라도 두 스크립트에서 루트가 서로 다르게 **확정**됐으면 다른
    파일로 본다. 어느 한쪽이라도 루트를 못 정했으면(None만 있음) 예전처럼 「같을
    수 있다」로 본다 — 모르면 확신하지 않는다."""
    r1 = _roots_of(s1, name) - {None}
    r2 = _roots_of(s2, name) - {None}
    return bool(r1) and bool(r2) and not (r1 & r2)

_root_excluded = 0
viol = []
for sc, v in G.items():
    for f in v['reads']:
        ps_all = producer.get(f)
        if not ps_all:
            continue                      # 파이프라인 밖에서 온 원천(사람이 넣은 파일)
        # ★ 위 _root_conflict — 이름은 같지만 자리(BASE/OUT/그 외)가 다르게 확정된
        #   생산자는 후보에서 뺀다. 안 그러면 서로 다른 두 파일을 같은 파일로 여겨
        #   순서가 실제로 안 맞아도 통과시킬 수 있다.
        ps = [p for p in ps_all if not _root_conflict(f, sc, p)]
        if len(ps) < len(ps_all):
            _root_excluded += len(ps_all) - len(ps)
        if not ps:
            continue                      # 남은 후보가 없다 — 전부 자리가 다른 동명 파일
        if any(G[p]['order'] < v['order'] for p in ps):
            continue                      # 앞에 생산자가 하나라도 있으면 통과
        if sc in ps:
            continue
            # ★ 자기가 쓰는 파일을 자기가 읽는 것은 순서 문제가 아니라
            #   **읽고-고쳐-쓰기**다. score5~11이 judgment_scores.csv에서 남의 행을
            #   보존한 채 자기 몫만 다시 쓰는 것이 그 예다. 이걸 어긋남으로 세면
            #   검사가 정상 동작을 매번 지적하게 되고, 그러면 사람이 검사를 무시한다.
        viol.append((sc, f, ps))

for sc, f, ps in viol:
    _who = ' · '.join(os.path.basename(p) + '#' + str(G[p]['order']) for p in ps)
    print(f"     ⚠ {os.path.basename(sc)}(#{G[sc]['order']})가 {f}를 읽는데 생산자는 {_who}")
if not viol:
    print("     어긋난 곳 없음 — 읽는 층마다 생산자가 앞에 있다")

# ★ 알려진 예외: 기준선 파일은 **지난 회차 것**을 읽는 것이 설계다.
BASELINE_OK = {'run_baseline.json', 'judgment_prev.csv', 'data_queue_prev.json',
               'doc_baseline.json', 'rebuild_queue_state.csv', 'drive_sync_state.json'}
_real = [(s, f, p) for s, f, p in viol if f not in BASELINE_OK]
chk("생산자가 소비자보다 뒤에 선 층이 없다 (기준선 파일은 지난 회차를 읽는 게 설계라 제외)",
    sorted(f"{os.path.basename(s)}←{f}" for s, f, _ in _real), [])
# ★ 예외 목록이 「쓰였는가」를 그대로 검사하면, 어긋남이 0인 회차엔 0>=0으로 늘 통과한다 —
#   장식이 된다. 대신 **예외에 적힌 이름이 실재하는 파일인지**를 본다. 오타나 낡은 이름이
#   섞이면 그 예외는 영영 아무것도 안 막으면서 있는 척한다.
_allfiles = {f for v in G.values() for f in (v['reads'] + v['writes'])}
chk("기준선 예외에 적힌 파일이 전부 실제로 읽히거나 쓰인다 (낡은 이름이 예외에 남지 않는다)",
    sorted(f for f in BASELINE_OK if f not in _allfiles), [])
print(f"     이번 회차에 예외로 넘긴 것 {len(viol) - len(_real)}건 "
      f"· 예외 목록 {len(BASELINE_OK)}개")
print(f"     이름은 같지만 자리(BASE/OUT/그 외)가 달라 후보에서 뺀 생산자 {_root_excluded}건")

# ★ _root_of/_root_conflict 자기시험 — 2026-09-09 코덱스 코드감사 warning 수정분.
#   합성 경로로 「BASE 바로 밑」과 「pipeline/out 밑」이 실제로 다른 루트로 갈리는지,
#   그리고 그 둘을 같은 파일명으로 서로 다른 스크립트가 확정했을 때 충돌로 잡히는지
#   확인한다. 실제 스캔 결과가 아니라 함수 자체를 겨눈 시험이라 회차 데이터와 무관하다.
chk("루트 판정이 BASE 바로 밑과 pipeline/out 밑을 구분한다",
    (_root_of(f'{BASE}/x.json'), _root_of(f'{BASE}/pipeline/out/x.json')), ('BASE', 'OUT'))
_ROOTS_SAVE = dict(ROOTS)
ROOTS['_selftest_w'] = {'x.json': {'OUT'}}
ROOTS['_selftest_r_diff'] = {'x.json': {'BASE'}}
ROOTS['_selftest_r_unknown'] = {'x.json': {None}}
chk("루트가 서로 다르게 확정되면 같은 파일로 안 본다",
    _root_conflict('x.json', '_selftest_r_diff', '_selftest_w'), True)
chk("루트를 한쪽이라도 못 정했으면 여전히 같을 수 있다고 본다 (모르면 확신 안 함)",
    _root_conflict('x.json', '_selftest_r_unknown', '_selftest_w'), False)
ROOTS.clear(); ROOTS.update(_ROOTS_SAVE)


# ═════════════════════════════ 4. 화면 조각
rows = []
for sc, v in sorted(G.items(), key=lambda kv: kv[1]['order']):
    if not (v['reads'] or v['writes']):
        continue
    rows.append(
        f'<tr><td class="num">{v["order"]}</td>'
        f'<td style="text-align:left"><b>{esc(os.path.basename(sc))}</b><br>'
        f'<span style="color:var(--text-muted);font-size:11px">{esc(v["label"])}</span></td>'
        f'<td style="text-align:left" class="why">{esc(" · ".join(v["reads"]) or "—")}</td>'
        f'<td style="text-align:left" class="why">{esc(" · ".join(v["writes"]) or "—")}</td></tr>')

html = f'''
<h2>층 의존 지도 — 어느 층이 무엇을 읽고 쓰는가 ({len(rows)}개 층)</h2>
<div class="card scroll">
  <table>
    <thead><tr><th>순서</th><th style="text-align:left">층</th>
      <th style="text-align:left">읽는 것</th><th style="text-align:left">쓰는 것</th></tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
  <div class="cap">
    이 표는 <b>손으로 적은 것이 아니라 각 층의 코드에서 뽑은 것</b>입니다 —
    <code>open()</code> 경로를 읽기/쓰기로 갈랐습니다. 층을 추가하면 다음 실행에 저절로 들어옵니다.<br>
    <b>「읽는 것보다 먼저 돈다」</b>가 이 파이프라인의 순서 원칙인데, 2026-09-07까지는
    <code>run_pipeline.sh</code> 머리말에 <b>문장으로만</b> 있었습니다. 지금은 이 그래프로
    값으로 검사합니다 — 생산자가 소비자보다 뒤에 서 있으면 그 자리에서 깨집니다.
    (기준선 파일은 <b>지난 회차 것</b>을 읽는 게 설계라 예외입니다.)<br>
    <b style="color:var(--s2)">한계도 적어 둡니다</b> — 정적 분석이라
    <code>f'{{OUT}}/{{name}}.json'</code>처럼 변수로 조립한 경로는 못 잡습니다.
    이번 회차에 못 읽은 경로가 <b>{UNKNOWN}건</b>입니다. 0으로 세지 않습니다.
  </div>
</div>'''
open(FRAG, 'w', encoding='utf-8').write(html)
json.dump(dict(단계=len(steps), 읽기=_tot_r, 쓰기=_tot_w, 미상경로=UNKNOWN,
               어긋남=[dict(층=os.path.basename(s), 파일=f) for s, f, _ in _real],
               그래프={os.path.basename(k): v for k, v in G.items()}),
          open(f'{OUT}/layer_graph.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

print("\n" + "=" * 62)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 9y층 통과" if NG == 0 else "  ⚠ 확인 필요")
print(f"  층 {len(steps)} · 읽기 {_tot_r} · 쓰기 {_tot_w} · 미상 {UNKNOWN} · 순서 어긋남 {len(_real)}")
print(f"  저장: {FRAG} · {OUT}/layer_graph.json")
sys.exit(1 if NG else 0)


