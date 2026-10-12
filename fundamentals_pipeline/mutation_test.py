# -*- coding: utf-8 -*-
"""뮤테이션 테스트 — **검사가 실제로 오류를 잡는지** 검사한다.

━━ 왜 필요한가 ━━
지금 파이프라인은 검사를 305건 돌리고 전부 통과한다. 그런데 「전부 통과」는
두 가지 서로 다른 상황에서 똑같이 나온다.
  ① 값이 정말 옳다
  ② 값이 틀렸는데 **그걸 볼 검사가 없다**
①과 ②를 구분하는 방법은 하나뿐이다 — **일부러 틀린 값을 넣고 검사가 죽는지 본다.**

이번 세션에 이걸 수동으로 두 번 했고 둘 다 진짜 구멍을 드러냈다.
  · 가격을 한 봉 앞당겼더니(미래 종가 사용) 28개 검사가 전부 통과했다
  · 자본 조회의 공시일 관문을 지웠더니 역시 전부 통과했다
그래서 절단검사를 추가했고 그제야 잡혔다. 그 과정을 자동화한다.

━━ 결과를 읽는 법 ━━
**잡힌 변이**는 그물이 작동한다는 뜻이고, **안 잡힌 변이는 그물의 구멍**이다.
구멍이 나오면 그게 이 스크립트의 산출물이다 — 숨기지 않고 그대로 보고한다.

━━ 격리 ━━
모든 실행은 /tmp 샌드박스에서 한다. 파이프라인 파일 안의 절대경로를 샌드박스 경로로
바꿔치기하므로 **진짜 out/ 산출물은 건드리지 않는다.** 실행 전후로 실제 산출물의
해시를 대조해 그걸 확인한다.
"""
import hashlib, os, re, shutil, subprocess, sys, tempfile, json, glob
import datetime as dt

BASE = '/home/claude'
SANDBOX = '/tmp/mut_sandbox'
COPY_DIRS = ['pipeline', 'filings', 'xbrl', 'prices_long', 'prices_av', 'prices_adj']
COPY_FILES = ['panel_merged.csv', 'judgment_scores.csv', 'unscored_reasons.json',
              'universe_members.csv',   # 2026-09-26 — 0층 명단이 코드 표에서 이 파일로 옮겨 왔다
              # 2026-09-11 — 9aj층(판정 성과표) 변이용. prediction_log.csv는 입력이고 valuation_manifest는 워크북 지평 각주용.
              'prediction_log.csv', 's9aj_judgment_scorecard.py', 'valuation_models/valuation_manifest.json']
# ★ 2026-09-07 — 샌드박스에 score5_full.py만 복사하고 그게 import하는 모듈은 안 옮겼다.
#   scored_target.py를 새로 만들자 기준선이 ModuleNotFoundError로 죽었고, 변이 결과를
#   전부 못 믿게 됐다. 이름을 또 박는 대신, 복사한 스크립트가 실제로 import하는
#   **로컬 모듈을 코드에서 읽어** 따라 옮긴다 — 다음에 모듈이 늘어도 안 깨진다.
def local_imports(paths):
    """주어진 .py들이 import하는 /home/claude/*.py 모듈 이름 집합 (1단계 추적)."""
    seen, todo = set(), list(paths)
    while todo:
        p = todo.pop()
        if not os.path.exists(p):
            continue
        for m in re.findall(r'^\s*(?:from|import)\s+([A-Za-z_][A-Za-z0-9_]*)',
                            open(p, encoding='utf-8').read(), re.M):
            if m in seen:
                continue
            cand = f'{BASE}/{m}.py'
            if os.path.exists(cand):
                seen.add(m); todo.append(cand)
    return sorted(seen)

# ── 변이 카탈로그
#    file: 샌드박스 기준 상대경로 · old→new 문자열 치환 · run: 돌릴 층 · why: 왜 이게 위험한가
MUTATIONS = [
 dict(id='px_lookahead', file='pipeline/factorlib.py',
      old="        return None if i is None else self.close[t][i]",
      new="        return None if i is None else self.close[t][min(i+1, len(self.close[t])-1)]",
      run=['s2b_panel.py'],
      why='기준일 가격으로 **다음 봉 종가**를 쓴다. 백테스트가 미래를 보게 되는 전형적 결함.'),
 dict(id='equity_gate_removed', file='pipeline/factorlib.py',
      old="    v = [r for r in D.rows.get(t, []) if r['known_date'] <= asof]",
      new="    v = [r for r in D.rows.get(t, [])]",
      run=['s2b_panel.py'],
      why='자본 조회에서 공시일 관문을 제거한다. **아직 공시되지 않은 자본**으로 PBR을 만든다.'),
 dict(id='ic_sign_flip', file='pipeline/s6_ic.py',
      old="                xs.append(z); ys.append(y)",
      new="                xs.append(-z); ys.append(y)",
      run=['s6_ic.py'],
      why='IC 계산에서 팩터 부호를 뒤집는다. 좋은 팩터를 나쁘다고, 나쁜 팩터를 좋다고 보고한다.'),
 dict(id='quantile_reverse', file='pipeline/s6_ic.py',
      old="        v.sort(key=lambda x: x[0])",
      new="        v.sort(key=lambda x: -x[0])",
      run=['s6_ic.py'],
      why='분위수 정렬을 뒤집는다. 상위·하위 그룹이 통째로 바뀐다.'),
 dict(id='lag_zero', file='pipeline/s1_normalize.py',
      old="            return f[0], f[2], ''",
      new="            return pe, f[2], ''",
      run=['s1_normalize.py'],
      why='공시일을 **기간말과 같게** 만든다. 지연 0일 = 실적을 발표 전에 안 것처럼 쓴다.'),
 dict(id='scale_1e6', file='panel_merged.csv', kind='csv_scale',
      run=['s1_normalize.py'],
      why='매출 한 칸을 100만 배로 부풀린다. 예전에 실제로 58칸이 이 오류를 갖고 있었다.'),
 dict(id='dup_rows', file='panel_merged.csv', kind='csv_dup',
      run=['s1_normalize.py'],
      why='패널 행을 중복시킨다. TTM이 같은 분기를 두 번 더하게 된다.'),
 # ★ 2026-09-07 — 이 두 변이는 score5_full.py를 겨눴는데, 그 계산이 rubric.py 한 벌로
 #   옮겨 가면서 문자열을 못 찾아 **적용 실패**가 됐다(잡힘 17 → 15). 적용 실패는
 #   「검사가 놓쳤다」가 아니라 「변이가 아무 데도 안 닿았다」라서 조용하다 — 그물에
 #   구멍이 난 것을 그물이 스스로 못 알린다. 겨냥을 rubric.py로 옮긴다. 이제 한 번의
 #   변이가 채점 8개 전부의 계산을 건드리므로 오히려 더 세게 때린다.
 dict(id='ttm_nonadjacent', file='rubric.py',
      old="        if all(Q_MIN <= days(w[k - 1]['period_end'], w[k]['period_end']) <= Q_MAX\n               for k in range(1, n)):\n            return w",
      new="        if True:\n            return w",
      run=['score5_full.py'],
      why='TTM 창의 인접성 요구를 제거한다. 중간이 빈 4분기를 1년으로 취급한다.'),
 dict(id='bs_date_mix', file='score5_full.py',
      old="    ks = sorted(e for (st, e) in d if not st and e <= asof)",
      new="    ks = sorted(e for (st, e) in d if not st)",
      run=['score5_full.py'],
      why=('대차대조표 항목을 기준일 이후 값까지 쓰게 한다. **현재는 무효 변이다** — '
           '기준일을 모든 시점형 개념의 최신 end 중 최댓값으로 잡으므로 `e <= asof`가 '
           '아무것도 거르지 않는다. 방어적으로 남겨 둔 코드이고, 기준일 정의가 바뀌면 그때 살아난다.')),
 dict(id='oneoff_off', file='rubric.py',
      old="        if dev < materiality * abs(rev):      # 금액이 작으면 세지 않는다\n            continue",
      new="        if True:\n            continue",
      run=['score5_full.py'],
      why='일회성 이익 탐지를 무력화한다. PTC 매각차익이 PER에 그대로 들어간다.'),
 dict(id='conf_multiplied', file='pipeline/s3_signals.py',
      old="        c[g] = sum(vs) / len(vs) if vs else None",
      new="        c[g] = (sum(vs) / len(vs)) * 0.9 if vs else None",
      run=['s3_signals.py'],
      why='합성 팩터에 계수를 곱한다. 신뢰도를 점수에 섞는 실수의 대리(代理).'),
 dict(id='bench_universe_mix', file='pipeline/s6b_bench.py',
      old="        if y is not None and v and v > 0:",
      new="        if y is not None:",
      run=['s6b_bench.py'],
      why='벤치마크 유니버스에서 변동성 요구를 뺀다. EW와 IV가 **다른 종목 집합**을 보게 된다.'),
 dict(id='winsor_asym', file='pipeline/factorlib.py',
      old="    k = int(n * lo)                     # 양끝에서 각각 k개\n    a, b = s[k], s[n - 1 - k]",
      new="    k = int(n * lo)\n    a, b = s[k], s[min(n - 1, int(n * hi))]",
      run=['s2_factors.py', 's2b_panel.py'],
      why='윈저라이즈를 예전의 비대칭 버전으로 되돌린다. n=20의 배수에서 위쪽이 안 잘린다.'),
 dict(id='sector_gate_off', file='pipeline/s2_factors.py',
      old="    mean = {s: statistics.mean(v) for s, v in bys.items() if len(v) >= MIN_NAMES_FOR_SECTOR_Z}",
      new="    mean = {s: statistics.mean(v) for s, v in bys.items()}",
      run=['s2_factors.py', 's2b_panel.py'],
      why='섹터 크기 관문을 제거한다. 1종목 섹터의 zn이 자기 자신을 빼서 정확히 0이 된다.'),
 dict(id='bt_overlap', file='pipeline/s7_backtest.py',
      old="H = STEP                      # ★ 겹치지도 비지도 않게 — 이 등식이 이 층의 전제다",
      new="H = 21",
      run=['s7_backtest.py'],
      why=('보유기간을 격자 간격보다 길게 만든다. 구간이 네 겹으로 겹친 채 이어 붙으므로 '
           '같은 날의 수익을 네 번 세는 자산곡선이 된다.')),
 dict(id='bt_band_norm', file='pipeline/s7_backtest.py',
      old="    return {t: x / s for t, x in out.items() if x > 0} if s > 0 else dict(target)",
      new="    return {t: x for t, x in out.items() if x > 0}",
      run=['s7_backtest.py'],
      why='무거래 밴드 적용 뒤 재정규화를 뺀다. 비중 합이 1이 아닌 포트폴리오로 수익을 계산한다.'),
 dict(id='bt_survivor_off', file='pipeline/s7_backtest.py',
      old="    keep = {t: x for t, x in held.items() if y.get(t) is not None}",
      new="    keep = dict(held)",
      run=['s7_backtest.py'],
      why=('유니버스를 이탈한 종목을 계속 들고 있게 한다. 수익률이 없는 비중의 수익이 '
           '조용히 0이 되고, 상장폐지 종목이 「손익 없는 자산」으로 둔갑한다.')),
 # ★ 2026-09-07 저녁 — 오늘 만든 세 모듈(scored_target·hold_rule·rubric)은 이 시스템의
 #   **판정 규칙 자체**를 담는데, 그물이 아직 안 닿고 있었다. 새 층을 만들 때마다
 #   변이를 같이 안 만들면 그물은 옛 코드만 지킨다.
 dict(id='hold_rule_off', file='hold_rule.py',
      old="MIN_ITEMS = 3",
      new="MIN_ITEMS = 1",
      run=['score8_full.py'],
      why=('「채점 항목 3개 미만이면 점수를 내지 않는다」를 무력화한다. RVMD가 2항목(재무건전성·'
           '사업질)만으로 6.3점을 다시 받아 5항목 종목과 같은 축에 놓인다 — 2026-09-07에 '
           '실제로 있었던 상태다.')),
 dict(id='scored_target_ignores_hold', file='scored_target.py',
      old="    return n - len(held), n, held",
      new="    return n, n, held",
      run=['score5_full.py'],
      why=('채점 대상 수에서 보류 종목을 안 뺀다. 「유니버스 = 채점표」라는 틀린 전제가 되고, '
           '보류가 생길 때마다 모든 채점 스크립트의 개수 검사가 조용히 어긋난다.')),
 # ★ 2026-09-11 — 9aj층 판정 성과표. 실데이터는 아직 만기 0건이라 실제 산출물은 안 바뀐다 —
 #   그래서 이 층은 **인공 패널 자체 검사**가 변이를 잡아야 한다(그게 "실데이터 0건이어도 코드는
 #   검증한다"의 실체다). 안 잡히면 자체 검사가 장식이라는 뜻이다.
 dict(id='judg_entry_lookahead', file='s9aj_judgment_scorecard.py',
      old="        if d > scored_on:\n            return i",
      new="        if d >= scored_on:\n            return i",
      run=['s9aj_judgment_scorecard.py'],
      why='진입을 채점일 **당일** 종가로 잡는다. 채점 시점에 확정되지 않은 가격을 쓰는 룩어헤드 — 사람 판정 검증에서 가장 흔한 결함.'),
 dict(id='judg_ew_no_floor', file='s9aj_judgment_scorecard.py',
      old="    if len(rs) < min_n:\n        return None, len(rs)",
      new="    if len(rs) < 0:\n        return None, len(rs)",
      run=['s9aj_judgment_scorecard.py'],
      why='EW 벤치마크의 최소 표본 문턱을 없앤다. 종목 두어 개 평균이 "유니버스 기준선"으로 둔갑한다.'),
 dict(id='bt_cost_free', file='pipeline/s7_backtest.py',
      old="    return c / 1e4 / 2\n\ndef turnover(new, old):",
      new="    return 0.0\n\ndef turnover(new, old):",
      run=['s7_backtest.py'],
      why='거래비용을 0으로 만든다. 회전율이 높은 전략이 실제보다 유리해 보인다.'),
]

# ★ 2026-10-12 P-3 — 변이 실행은 백테스트 「시도」가 아니다. s7이 시도 원장(backtest_trials.csv)에 적지 않게 한다.
#   변이가 살아남아 NG 0으로 끝나도 그 줄이 시도 수에 섞이면 Deflated Sharpe가 틀어진다.
SANDBOX_ENV = {**os.environ, 'MQO_TRIALS': 'off'}

def sh(cmd, cwd=None):
    return subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, env=SANDBOX_ENV)

# ★ 이 스크립트가 **자기 산출물(mutation.json)**을 해시에 넣으면 매 실행마다 값이 달라진다.
#   실제로 그랬다 — 파이프라인을 두 번 돌리니 mutation.json만 md5가 어긋났다. 자기 참조다.
SELF_OUT = {'mutation.json'}

def hash_dir(root):
    h = hashlib.sha256()
    for p in sorted(glob.glob(f'{root}/pipeline/out/*')):
        if os.path.basename(p) in SELF_OUT:
            continue
        h.update(os.path.basename(p).encode())
        with open(p, 'rb') as f:
            h.update(f.read())
    return h.hexdigest()[:16]

def hash_outputs():
    return hash_dir(BASE)

def build_sandbox():
    if os.path.exists(SANDBOX):
        shutil.rmtree(SANDBOX)
    os.makedirs(SANDBOX)
    # ★ 2026-09-26 — 2026-09-18 초기화로 xbrl/·prices_adj/·prices_av/ 가 사라졌는데, 여기서
    #   copytree가 FileNotFoundError로 죽어 회차 전체가 멈췄다. 없는 원천은 **이름을 불러
    #   내고** 건너뛴다. 조용히 넘기면 「변이를 먹였는데 아무 검사도 안 깨졌다」가 원천이
    #   없어서인지 검사가 무른 것인지 구별되지 않는다 — 그래서 반드시 화면에 적는다.
    _no_src = []
    for d in COPY_DIRS:
        if os.path.isdir(f'{BASE}/{d}'):
            shutil.copytree(f'{BASE}/{d}', f'{SANDBOX}/{d}')
        else:
            _no_src.append(d + '/')
    for f_ in COPY_FILES:
        if not os.path.exists(f'{BASE}/{f_}'):
            _no_src.append(f_)
            continue
        os.makedirs(os.path.dirname(f'{SANDBOX}/{f_}'), exist_ok=True)   # 하위 폴더 파일(valuation_models/…)도 복사되게
        shutil.copy(f'{BASE}/{f_}', f'{SANDBOX}/{f_}')
    if _no_src:
        print(f"     ⚠ 원천 {len(_no_src)}개가 없어 샌드박스에 못 넣었습니다: {' · '.join(_no_src)}")
        print("       (2026-09-18 유실) 그 원천을 건드리는 변이는 이번 회차에 시험되지 않습니다 —")
        print("       「안 깨졌다」가 검사가 튼튼해서가 아닐 수 있다는 뜻입니다.")
    _scripts = ['score5_full.py', 'score8_full.py', 'build_ops.py']
    for f_ in _scripts:
        if os.path.exists(f'{BASE}/{f_}'):
            shutil.copy(f'{BASE}/{f_}', f'{SANDBOX}/{f_}')
    for m in local_imports([f'{BASE}/{f_}' for f_ in _scripts]):
        if os.path.exists(f'{BASE}/{m}.py'):
            shutil.copy(f'{BASE}/{m}.py', f'{SANDBOX}/{m}.py')
    # ★ 2026-09-26 — score*_full.py는 2026-09-19에 **껍데기**가 되었고 산식은 tools/rubric_score.py
    #   한 곳으로 옮겨 갔다. local_imports는 평평한 /home/claude/*.py만 따라가므로 tools/ 밑의
    #   엔진을 못 옮겼고, 샌드박스 기준선이 「score5_full.py 실패」로 죽었다 — 2026-09-07에
    #   scored_target.py로 겪은 것과 **같은 사고가 폴더 한 겹 아래에서 되풀이된 것**이다.
    if os.path.isdir(f'{BASE}/tools'):
        shutil.copytree(f'{BASE}/tools', f'{SANDBOX}/tools', dirs_exist_ok=True)
    # 엔진이 데이터로 읽는 배치 목록도 같이 옮긴다 — 산식과 배치가 갈라지면 기준선이 죽는다.
    if os.path.isdir(f'{BASE}/ops/quant'):
        os.makedirs(f'{SANDBOX}/ops', exist_ok=True)
        shutil.copytree(f'{BASE}/ops/quant', f'{SANDBOX}/ops/quant', dirs_exist_ok=True)
    # ★ 절대경로를 샌드박스로 바꿔치기한다. 이게 없으면 변이가 **진짜 산출물을 덮어쓴다.**
    n = 0
    for p in glob.glob(f'{SANDBOX}/**/*.py', recursive=True):
        s = open(p, encoding='utf-8').read()
        if BASE in s:
            open(p, 'w', encoding='utf-8').write(s.replace(BASE, SANDBOX))
            n += 1
    return n

def restore(rel):
    src = f'{BASE}/{rel}'
    shutil.copy(src, f'{SANDBOX}/{rel}')
    p = f'{SANDBOX}/{rel}'
    if p.endswith('.py'):
        s = open(p, encoding='utf-8').read()
        open(p, 'w', encoding='utf-8').write(s.replace(BASE, SANDBOX))

def apply_mutation(m):
    """변이를 적용하고, 실제로 적용됐는지 확인한다. 적용 안 된 변이는 검사가 아니다."""
    p = f'{SANDBOX}/{m["file"]}'
    if m.get('kind') == 'csv_scale':
        lines = open(p, encoding='utf-8').read().split('\n')
        for i, ln in enumerate(lines):
            c = ln.split(',')
            if len(c) > 3 and re.match(r'^\d+\.?\d*$', c[3]) and float(c[3]) > 1e6:
                c[3] = repr(float(c[3]) * 1e6); lines[i] = ','.join(c); break
        else:
            return False
        open(p, 'w', encoding='utf-8').write('\n'.join(lines)); return True
    if m.get('kind') == 'csv_dup':
        lines = open(p, encoding='utf-8').read().rstrip('\n').split('\n')
        if len(lines) < 5: return False
        lines.append(lines[3])
        open(p, 'w', encoding='utf-8').write('\n'.join(lines) + '\n'); return True
    s = open(p, encoding='utf-8').read()
    if m['old'] not in s:
        return False
    open(p, 'w', encoding='utf-8').write(s.replace(m['old'], m['new'], 1))
    return True

# 변이 대상 층을 돌리기 전에 그 앞 층이 먼저 돌아야 하는 경우가 있다
PRE = {'s2b_panel.py': ['s0_universe.py', 's1_normalize.py', 's2_factors.py'],
       's2_factors.py': ['s0_universe.py', 's1_normalize.py'],
       's6_ic.py': ['s0_universe.py', 's1_normalize.py', 's2_factors.py', 's2b_panel.py'],
       's6b_bench.py': ['s0_universe.py', 's1_normalize.py', 's2_factors.py',
                        's2b_panel.py', 's5_costs.py'],
       's7_backtest.py': ['s0_universe.py', 's1_normalize.py', 's2_factors.py',
                          's2b_panel.py', 's5_costs.py'],
       's3_signals.py': ['s0_universe.py', 's1_normalize.py', 's2_factors.py'],
       'score5_full.py': ['s0_universe.py', 's1_normalize.py', 's2_factors.py'],
       's1_normalize.py': ['s0_universe.py']}

def run_layers(layers):
    """앞 층부터 순서대로 돌린다. **처음 죽는 층**을 보고한다."""
    seq = []
    for L in layers:
        for pre in PRE.get(L, []):
            if pre not in seq: seq.append(pre)
        if L not in seq: seq.append(L)
    for L in seq:
        path = f'{SANDBOX}/pipeline/{L}' if os.path.exists(f'{SANDBOX}/pipeline/{L}') \
               else f'{SANDBOX}/{L}'
        r = sh(f'python3 {path}', cwd=SANDBOX)
        if r.returncode != 0:
            ng = [l.strip() for l in (r.stdout + r.stderr).split('\n') if l.strip().startswith('NG')]
            return L, (ng[0][:96] if ng else (r.stderr.strip().split('\n')[-1][:96] or '종료코드 ≠ 0'))
    return None, None

# ═════════════════════════════════════════════════════════════
print("① 샌드박스")
before = hash_outputs()
npath = build_sandbox()
print(f"     경로 치환 {npath}개 파일 · 샌드박스 {SANDBOX}")

# 변이 없이 한 번 돌려 기준선 확인 — 여기서 죽으면 샌드박스 자체가 잘못된 것이다
base_layer, base_msg = run_layers(['s6b_bench.py', 's6_ic.py', 's3_signals.py', 'score5_full.py'])
print(f"     변이 없는 기준선: {'통과' if base_layer is None else f'실패 {base_layer} — {base_msg}'}")
assert base_layer is None, '샌드박스 기준선이 통과하지 않는다 — 변이 결과를 믿을 수 없다'
SANDBOX_BASE_HASH = hash_dir(SANDBOX)
# ★ 변이 하나가 산출물을 바꾸면 그 상태가 **다음 변이까지 남는다.**
#   chk()는 실패해도 중단하지 않고 끝까지 써 내려간 뒤 종료코드만 1로 준다.
#   그래서 매 변이 전에 산출물을 기준선으로 되돌려야 「무효 변이」 판별이 성립한다.
OUT_BASE = '/tmp/mut_out_base'
if os.path.exists(OUT_BASE): shutil.rmtree(OUT_BASE)
shutil.copytree(f'{SANDBOX}/pipeline/out', OUT_BASE)
shutil.copy(f'{SANDBOX}/judgment_scores.csv', '/tmp/mut_judg_base.csv')
print(f"     기준선 산출물 해시 {SANDBOX_BASE_HASH} (무효 변이 판별에 쓴다)")

def reset_outputs():
    shutil.rmtree(f'{SANDBOX}/pipeline/out')
    shutil.copytree(OUT_BASE, f'{SANDBOX}/pipeline/out')
    shutil.copy('/tmp/mut_judg_base.csv', f'{SANDBOX}/judgment_scores.csv')

print(f"\n② 변이 {len(MUTATIONS)}건 주입")
rows, caught, notapplied = [], 0, []
for m in MUTATIONS:
    restore(m['file'])
    reset_outputs()                      # 앞 변이가 남긴 산출물을 지운다
    ok = apply_mutation(m)
    if not ok:
        notapplied.append(m['id'])
        rows.append(dict(id=m['id'], applied=False, caught=None, layer=None, msg='변이 적용 실패',
                         why=m['why'])); continue
    layer, msg = run_layers(m['run'])
    hit = layer is not None
    # ★ 안 잡힌 변이라고 전부 「구멍」은 아니다. **결과를 하나도 바꾸지 않는 변이**가 있다
    #   (뮤테이션 테스트에서 equivalent mutant라고 부른다). 그건 검사의 실패가 아니라
    #   그 코드가 현재 조건에서 아무 일도 안 한다는 뜻이다. 산출물 해시로 구분한다.
    equiv = False
    if not hit:
        equiv = (hash_dir(SANDBOX) == SANDBOX_BASE_HASH)
    caught += hit
    kind = '✔ 잡힘' if hit else ('= 무효' if equiv else '✘ 놓침')
    rows.append(dict(id=m['id'], applied=True, caught=hit, equivalent=equiv,
                     layer=layer, msg=msg, why=m['why']))
    print(f"     {kind}  {m['id']:<22}"
          + (f"{layer} → {msg}" if hit else
             ("산출물이 하나도 안 바뀐다 — 이 코드가 현재 조건에서 무효라는 뜻"
              if equiv else "**어떤 검사도 죽지 않았다**")))
    restore(m['file'])

applied = [r for r in rows if r['applied']]
missed = [r for r in applied if not r['caught'] and not r.get('equivalent')]
equiv = [r for r in applied if r.get('equivalent')]

print(f"\n③ 결과")
print(f"     적용 {len(applied)}/{len(MUTATIONS)}건 · 잡힘 {caught} · 무효 {len(equiv)} · **놓침 {len(missed)}**")
if equiv:
    print(f"     = 무효 변이 {len(equiv)}건: {' · '.join(r['id'] for r in equiv)}")
    print(f"       산출물이 전혀 안 바뀐다 = 그 코드가 지금 조건에서 아무 일도 안 한다는 뜻이다.")
    print(f"       검사의 실패가 아니지만 **왜 무효인지는 알고 있어야 한다.**")
if notapplied:
    print(f"     ⚠ 적용 실패 {len(notapplied)}건: {' · '.join(notapplied)}")
    print(f"       (대상 코드가 바뀌었다는 뜻이다 — 변이 정의를 갱신해야 한다)")
if missed:
    print(f"\n     ★ 그물의 구멍 — 이게 이 스크립트의 산출물이다")
    for r in missed:
        print(f"       · {r['id']}: {r['why']}")
else:
    print(f"     구멍 없음 — 카탈로그의 모든 변이가 검사에 걸렸다")

# 실제 산출물이 오염되지 않았는지 — 이게 없으면 이 스크립트 자체가 위험하다
after = hash_outputs()
print(f"\n④ 격리 확인")
print(f"     실제 out/ 해시 {'변화 없음 ' + before if before == after else f'★변경됨★ {before} → {after}'}")
assert before == after, '실제 산출물이 변경됐다 — 샌드박스 격리가 깨졌다'

json.dump(dict(generated=dt.date(2026, 8, 29).isoformat(),
               n_mutations=len(MUTATIONS), n_applied=len(applied),
               n_caught=caught, n_missed=len(missed), n_equivalent=len(equiv),
               equivalent=[r['id'] for r in equiv],
               catch_rate=(round(caught / (len(applied) - len(equiv)), 3)
                           if len(applied) > len(equiv) else None),
               not_applied=notapplied, results=rows,
               isolation_hash=before,
               note=('「검사 전부 통과」는 값이 옳을 때와 그걸 볼 검사가 없을 때 똑같이 나온다. '
                     '이 스크립트는 일부러 틀린 값을 넣어 그 둘을 구분한다. '
                     '놓친 변이는 숨기지 않고 그대로 산출물에 남긴다 — 그게 그물의 구멍이다.')),
          open(f'{BASE}/pipeline/out/mutation.json', 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)

print(f"\n{'=' * 64}")
_eff = len(applied) - len(equiv)
print(f"  유효 변이 {_eff}건 중 잡힘 {caught} ({caught/max(_eff,1)*100:.0f}%) · "
      f"놓침 {len(missed)} · 무효 {len(equiv)}")
print("  ✅ 그물에 구멍 없음" if not missed and not notapplied else "  ⚠ 위 목록 확인")
print(f"  저장: pipeline/out/mutation.json")
sys.exit(1 if (missed or notapplied) else 0)


