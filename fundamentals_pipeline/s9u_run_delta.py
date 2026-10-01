# -*- coding: utf-8 -*-
"""9u층 — 지난 실행 대비 무엇이 줄었는가 (2026-09-07 신설).

★ 왜 필요한가 — 지금까지 모든 층이 **절댓값만** 보고했다. 「OK 1892 · NG 0」,
  「22/59종목」, 「검사 구간 7.0%」. 지난번에 얼마였는지는 아무도 안 들고 있었다.
  그래서 이런 것이 조용히 지나간다:
    · 검사 하나가 사라져 OK가 1892 → 1885가 돼도 NG는 여전히 0이다.
    · 커버리지가 7.0% → 5.2%로 줄어도 그 층은 「통과」로 끝난다.
  2026-09-07 하루에 찾은 운영상 사실 넷(대시보드 마감 D-day 열흘 오차 · Drive 사흘
  정체 · 저장소 세 파일 나흘 정체 · 없는 파일을 읽던 타일)이 **전부 우연히** 드러났다.
  뭔가를 만들다 옆에서 본 것이지, 어떤 검사가 알려 준 게 아니다.

★ 이 패턴은 새것이 아니다 — 9s층(문서 축소 가드)이 문서 6개에 대해 정확히 이걸 한다
  (doc_baseline.json에 바이트·줄·절 수를 두고 줄면 깨진다). **딱 문서에만** 적용돼
  있었다. 이 층은 같은 모양을 파이프라인이 내는 숫자로 넓힌다.

★ 줄어드는 것이 항상 실패는 아니다 — 그래서 「표시만 한다」.
  종목을 교체하면 유니버스가 줄고, 워크북을 정리하면 워크북 수가 준다. 정상이다.
  그래서 이 층은 **모든 변화를 보여 주되**, NG는 「줄었는데 **아무도 이유를 안 적은**
  경우」에만 낸다. 이유는 run_shrink_reasons.json에 적는다 — workbook_exclusions.json이
  「의도된 제외」를 검사가 읽는 자리에 적어 둔 것과 같은 모양이다.

★ 이유는 **한 번만** 쓰인다. 이유에 「줄어든 뒤의 값」을 함께 적어야 하고, 실제 값이
  그와 다르면 그대로 깨진다. 그래야 「이 지표는 앞으로 줄어도 됨」 같은 백지수표가
  대장에 눌러앉지 않는다.

★ 첫 실행에는 기준선이 없다. 그건 정상 상태다 — 기준선을 **먼저 쓰고** 나서 검사한다.
  (9s층을 만들 때 순서를 반대로 두어 검사가 영원히 실패한 적이 있다:
   defect_ledger의 guard-blocked-itself.)

★ 검사 수는 run.log에서 센다(stamp_checks.py와 같은 방식). 이 층은 stamp_checks 뒤에
  오므로 **자기 자신과 final_check는 그 수에 안 들어간다.** 매 회차 똑같이 빠지므로
  회차 간 비교에는 지장이 없다 — 다만 그 사실을 여기 적어 둔다.

★ 2026-09-07 — 위 문단이 원래 「이 층을 단독 실행하면 안 된다」는 **주의사항**이었다.
  run.log는 매 회차 비워지므로, 파이프라인이 끝난 뒤 단독 실행하면 9u 자신의 집계선까지
  세어 검사_OK·검사_단계가 부풀고, 그 값이 기준선이 되어 다음 정식 회차가 「줄었다」로
  깨진다. 실제로 두 번 그랬고 두 번 다 사람이 run_baseline.json을 손으로 되돌렸다.
  **사람이 안 틀리게 조심하는 것으로 고치지 않는다** — 세는 자리를 하나로 줄였다.
  이제 검사 수는 stamp_checks.py가 그 회차에 확정해 check_tally.json에 남긴 값을 읽는다.
  단독 실행하면 「지난 정식 회차의 값」이 나오고, 그건 부풀지 않는다.
  (check_tally.json이 아직 없는 아주 오래된 산출물에서만 예전처럼 run.log를 센다.)
"""
import csv, json, os, re, statistics
import datetime as dt

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
BASELINE = f'{BASE}/run_baseline.json'
REASONS = f'{BASE}/run_shrink_reasons.json'
LOG = f'{OUT}/run.log'
TODAY = dt.date.today().isoformat()

OK = NG = 0
def chk(n, a, b=True):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a} vs {b})"))
    OK += g; NG += (not g)


def _json(path):
    return json.load(open(path, encoding='utf-8')) if os.path.exists(path) else None


def _rows(path):
    if not os.path.exists(path):
        return []
    txt = [ln for ln in open(path, encoding='utf-8-sig') if not ln.startswith('#')]
    return list(csv.DictReader(txt)) if txt else []


# ── ① 이번 회차 숫자를 모은다 ──────────────────────────────────────────
# ★ 무엇을 세는가 — 「줄면 누군가 알아야 하는 것」만 센다. 각 항목에 그 이유를 적는다.
#   값은 여기 박지 않는다(전부 산출물에서 읽는다). 박히는 건 **무엇을 볼지**뿐이다.
def collect():
    m, why = {}, {}

    def put(k, v, reason):
        if v is not None:
            m[k] = v; why[k] = reason

    uni = _rows(f'{OUT}/universe.csv')
    put('유니버스_종목', len(uni) or None, '종목이 조용히 빠지면 그 종목의 모든 신호가 사라진다')

    lg = _json(f'{OUT}/ledgers.json')
    if lg:
        put('실수대장_건수', lg['defects']['total'], '실수 기록은 지워지는 게 아니라 쌓이는 것이다')
        put('실수대장_막힘', lg['defects']['guarded'], '막던 검사가 사라지면 같은 실수가 다시 난다')
        put('제약대장_FIXED', lg['constraints']['fixed'], '못 하는 일이 근거 없이 사라지면 안 한 일이 숨는다')

    cov = _json(f'{OUT}/coverage.json')
    if cov:
        put('공시일_확보율', cov.get('known_pct'), '룩어헤드 방지의 전제 — 낮아지면 백테스트가 오염된다')
        put('가격_종목', cov.get('price_tickers'), '가격이 없는 종목은 여력·모멘텀이 전부 공란이 된다')

    av = _json(f'{OUT}/adj_verify.json')
    if av:
        put('수정주가_검사일수', av.get('checked_days'), '9p 교차검증이 실제로 닿는 구간')
        put('수정주가_검사종목', len(av.get('tickers') or []) or None, '교차검증 대상 종목')

    mu = _json(f'{OUT}/mutation.json')
    if mu:
        put('뮤테이션_잡힘', mu.get('n_caught'), '그물에 구멍이 생기면 여기서 먼저 준다')

    ds = _json(f'{OUT}/drive_sync_latest.json')
    if ds:
        put('Drive_일치', ds.get('n_match'), '시트가 보는 파일과 로컬이 같은 파일 수')

    px = f'{BASE}/prices_long'
    if os.path.isdir(px):
        obs = []
        for p in os.listdir(px):
            if p.endswith('.csv'):
                obs.append(sum(1 for _ in open(f'{px}/{p}', encoding='utf-8')) - 1)
        if obs:
            put('가격이력_종목', len(obs), '수정주가를 가진 종목')
            put('가격이력_중앙값', int(statistics.median(obs)), '표본이 줄면 상관·백테스트가 약해진다')

    se = f'{BASE}/sheet_export.csv'
    if os.path.exists(se):
        r = _rows(se)
        put('시트_행', len(r) or None, '지표 시트에 나가는 종목 수')
        put('시트_열', len(r[0]) if r else None, '열이 사라지면 시트에서 그 신호가 통째로 없어진다')

    # ★ 2026-09-07 — append 전용 기록 두 개. 「줄어들면 안 되는 것」이라 이 층과 성질이 맞다.
    #   반대로 「데이터 확보 큐 대기 건수」는 **줄어드는 게 좋은 일**이라 여기 넣지 않는다 —
    #   이 층은 감소를 문제로 보므로, 좋은 감소를 매번 해명해야 하는 지표가 된다.
    for _p, _k, _why in (
        (f'{BASE}/score_history.csv', '채점이력_행',
         '재채점 진폭의 표본 — 지우면 루브릭이 얼마나 흔들리는지 영영 못 잰다'),
        (f'{BASE}/data_queue_resolved.csv', '확보큐_해제누적',
         '무엇을 구해서 무엇이 풀렸는지의 기록 — 줄면 성과가 사라진다'),
    ):
        if os.path.exists(_p):
            _n = max(0, len(open(_p, encoding='utf-8-sig').read().strip().split('\n')) - 1)
            put(_k, _n or None, _why)

    wb = f'{BASE}/valuation_models'
    if os.path.isdir(wb):
        n = sum(1 for _, _, fs in os.walk(wb) for f in fs if f.endswith('.xlsx'))
        put('워크북', n or None, '목표주가·논지·킬기준의 원천')

    # ★ 2026-09-07 — 검사 수는 이제 run.log를 **다시 세지 않고** stamp_checks.py가
    #   그 회차에 확정해 둔 check_tally.json을 읽는다. 직접 세면 언제 읽느냐에 따라
    #   값이 달라졌다(파이프라인 안 68단계 vs 나중에 단독 실행 69단계). 그 1단계가
    #   기준선에 들어가면 다음 정식 회차가 「줄었다」로 깨졌고, 두 번 다 사람이
    #   기준선을 손으로 되돌려야 했다. 세는 자리를 하나로 줄여 그 함정을 없앤다.
    _tally = f'{OUT}/check_tally.json'
    if os.path.exists(_tally):
        _t = _json(_tally) or {}
        if _t.get('stages'):
            put('검사_OK', _t.get('ok'),
                '검사가 사라져도 NG는 0이라 조용하다 — 이 수가 그걸 드러낸다')
            put('검사_단계', _t.get('stages'), '층이 통째로 빠지면 단계 수가 준다')
    elif os.path.exists(LOG):
        txt = open(LOG, encoding='utf-8').read()
        # ★ 줄 전체가 집계선인 것만 센다. 문장 **안에** 들어 있는 「… OK 1895 · NG 0」은
        #   집계 결과이지 한 단계의 결과가 아니다. 느슨하게 찾으면 그걸 한 단계로 세어
        #   합계가 정확히 두 배가 된다 — 실제로 첫 판에서 1895가 3790으로 나왔다
        #   (defect: tally-line-counted-itself).
        tal = re.findall(r'(?m)^\s*OK (\d+) · NG (\d+)\s*$', txt)
        if tal:
            put('검사_OK', sum(int(a) for a, _ in tal),
                '검사가 사라져도 NG는 0이라 조용하다 — 이 수가 그걸 드러낸다')
            put('검사_단계', len(tal), '층이 통째로 빠지면 단계 수가 준다')
    return m, why


now, why = collect()
print("① 이번 회차 숫자")
print(f"     {len(now)}개 지표를 산출물에서 읽었다")
prev_raw = _json(BASELINE)
prev = (prev_raw or {}).get('metrics', {})
prev_on = (prev_raw or {}).get('generated', '(없음)')

# ── ② 지난 회차와 대조 ────────────────────────────────────────────────
print(f"\n② 지난 회차({prev_on}) 대비")
reasons = _json(REASONS) or {}
grew, fell, same, gone, new = [], [], 0, [], []
for k, v in sorted(now.items()):
    if k not in prev:
        new.append(k); continue
    d = v - prev[k]
    if d > 0: grew.append((k, prev[k], v))
    elif d < 0: fell.append((k, prev[k], v))
    else: same += 1
gone = sorted(set(prev) - set(now))

if not prev:
    print("     기준선이 없다 — 이번 회차를 기준선으로 삼는다 (정상, 첫 실행)")
else:
    for k, a, b in grew: print(f"     ↑ {k:16s} {a} → {b}")
    for k, a, b in fell: print(f"     ↓ {k:16s} {a} → {b}   ({why.get(k, '')})")
    print(f"     그대로 {same}개" + (f" · 이번에 새로 생긴 지표 {new}" if new else ""))

# ★ 줄어든 항목마다 이유가 적혀 있는가. 이유에는 **줄어든 뒤의 값**이 있어야 하고
#   실제와 다르면 깨진다 — 「앞으로 줄어도 됨」 같은 백지수표를 막는다.
# ★ 2026-10-01 — 대장(run_shrink_reasons.json의 _설명)과 이 층의 안내문은 「도착값」이라고 적으라는데
#   여기서는 'to'만 읽어서, 시킨 대로 적은 이유가 영영 설명으로 안 쳐졌다. 「도착값」을 읽고,
#   'to'는 예전에 그렇게 적은 항목을 위한 호환으로만 남긴다(둘 다 있으면 「도착값」이 이긴다).
def _arrival(r):
    return r['도착값'] if '도착값' in r else r.get('to')

unexplained = []
for k, a, b in fell:
    r = reasons.get(k)
    if not r or _arrival(r) != b:
        unexplained.append(f"{k} {a}→{b}")
chk("줄어든 지표마다 이유가 적혀 있다 (줄어든 것 자체는 실패가 아니다 — "
    "이유를 안 적은 것이 실패다)", sorted(unexplained), [])

# ★ 2026-09-07 — 여기가 원래 **기준선을 먼저 쓰던 자리**였다(첫 실행이 영원히 실패하는
#   guard-blocked-itself를 피하려고). 그런데 그 순서에는 다른 구멍이 있었다:
#   설명 없는 감소가 나도 그 회차에 **줄어든 값이 그대로 기준선이 돼서**, 다음 실행에는
#   비교 대상이 이미 낮아져 있어 아무 일도 없었던 것처럼 통과한다. 경보가 한 번 울리고
#   스스로 꺼지는 것이다 — 실제로 오늘 그렇게 지나갔다(신규 편입으로 공시일 확보율과
#   Drive 일치 수가 줄었는데 다음 회차에 조용해졌다).
#   고친 방식: 기준선은 여전히 **매 회차 무조건** 쓴다(첫 실행 문제 그대로 해결).
#   다만 **설명 없이 줄어든 지표만은 이전 값을 그대로 유지**한다 — 이유를 적을 때까지
#   계속 깨진다. 이유를 적으면 그 회차에 실제 값으로 내려간다.
_pending = {k for k, a, b in fell if f"{k} {a}→{b}" in unexplained}
_to_write = dict(now)
for k in _pending:
    _to_write[k] = prev[k]          # 낮아진 값을 기준선으로 받아들이지 않는다
# ★ 2026-09-09 코덱스 코드감사 warning 수정 — 사라진 지표(gone)는 위 _pending과 똑같은
#   구멍이 있었다: _to_write가 now에서만 만들어져 gone 키가 통째로 빠지므로, 다음 회차의
#   prev(=이번에 쓴 baseline)에는 그 지표가 더는 없다. 그러면 다음 회차 gone은 다시
#   set(prev)-set(now)로 빈 집합이 되어, **똑같이 지표가 계속 없는 상황인데도** 이번
#   회차의 NG가 다음 회차에는 조용히 0으로 바뀐다 — "설명될 때까지 경보를 유지한다"는
#   설계와 반대로 원천 누락이 스스로 정상화됐다(재현됨: test_gone_metric_is_forgotten_after_failure).
#   _pending과 같은 방식으로 고친다 — gone도 이전 값을 기준선에 그대로 들고 간다.
for k in gone:
    _to_write[k] = prev[k]
json.dump({'generated': TODAY, 'metrics': _to_write, 'why': why,
           '설명_대기': sorted(_pending), '사라진_지표': gone,
           '_설명_대기란': ('이유가 안 적힌 채 줄어든 지표. 기준선에는 **줄기 전 값**이 남아 있어 '
                            'run_shrink_reasons.json에 이유와 도착값을 적을 때까지 계속 깨진다.'),
           '_사라진_지표란': ('이번 회차에 아예 안 보인 지표. 기준선에 이전 값을 그대로 남겨 '
                             '다음 회차에도 계속 「사라짐」으로 잡히게 한다 — 지표가 실제로 '
                             '다시 나타나야만(now에 값이 생겨야만) 사라진다.')},
          open(BASELINE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

chk("설명 없이 줄어든 지표는 기준선에 이전 값이 남는다 (경보가 스스로 꺼지지 않는다)",
    sorted(k for k in _pending if _to_write[k] != prev[k]), [])
chk("지난 회차에 있던 지표가 이번에 통째로 사라지지 않았다 "
    "(지표가 없어지면 그 지표의 감소를 영영 못 본다)", gone, [])
chk("사라진 지표는 기준선에 이전 값이 남아 다음 회차에도 계속 잡힌다 (경보가 스스로 안 꺼진다)",
    sorted(k for k in gone if _to_write.get(k) != prev.get(k)), [])

# ── ③ 자체 시험 ───────────────────────────────────────────────────────
print("\n③ 자체 시험 (줄어든 것을 실제로 잡는가)")
_p, _n = {'a': 10, 'b': 5}, {'a': 9, 'b': 5}
_fell = sorted(k for k in _n if k in _p and _n[k] < _p[k])
chk("한 지표만 줄면 그것만 골라낸다", _fell, ['a'])
chk("이유의 도착값이 실제와 다르면 설명으로 안 쳐 준다",
    (_arrival({'도착값': 8}) != 9, _arrival({'to': 8}) != 9, _arrival({'도착값': 9}) != 9), (True, True, False))
chk("이번 회차에서 지표를 하나 이상 실제로 읽었다 (빈 목록을 통과시키지 않는다)",
    len(now) > 5, True)
# ★ 2026-09-09 코덱스 코드감사 재발방지 시험 — 사라진 지표가 재실행에도 계속 잡히는지
#   인공 입력으로 확인한다(원칙 7 — 이 경로는 실데이터로는 몇 회차 지나야 발화한다).
_gone_prev, _gone_now = {'a': 10, 'b': 5}, {'b': 5}          # 'a'가 이번에 사라짐
_gone_this_round = sorted(set(_gone_prev) - set(_gone_now))
_gone_baseline_1 = dict(_gone_now)
for _k in _gone_this_round:
    _gone_baseline_1[_k] = _gone_prev[_k]
# 다음 회차도 여전히 'a'가 없다면, 위에서 만든 baseline_1을 prev로 놓았을 때 또 gone이어야 한다.
_gone_this_round_2 = sorted(set(_gone_baseline_1) - set(_gone_now))
chk("사라진 지표를 재현했더니 그 회차에 실제로 잡힌다", _gone_this_round, ['a'])
chk("같은 지표가 계속 없는 채로 재실행해도 다음 회차에 또 잡힌다 (경보가 스스로 안 꺼진다)",
    _gone_this_round_2, ['a'])

# ── ④ 대시보드에 끼워 넣는다 ─────────────────────────────────────────
# ★ 왜 여기서 끼워 넣나 — 이 층은 build_ops_dash.py보다 **뒤에** 돈다(로그를 다 읽어야
#   하므로). 그래서 조립 때 값을 못 넣는다. stamp_checks.py가 검사 집계를 넣는 것과
#   같은 방식으로, 완성된 HTML의 표식 자리를 바꾼다. 표식이 없으면 조용히 넘어가지
#   않고 알린다 — 화면에 「집계 대기」가 그대로 남는 사고를 막는다.
DASH = f'{BASE}/portfolio-dashboard.html'
if os.path.exists(DASH):
    _H = open(DASH, encoding='utf-8').read()
    _mark = '<span id="deltaVal">집계 대기</span>'
    if not prev:
        _val, _color = '기준선 생성', 'var(--text-muted)'
        _note = f"{len(now)}개 지표의 첫 기준선을 남겼다 — 다음 실행부터 늘고 준 것이 여기 뜬다"
    elif unexplained:
        _val, _color = f"설명 없는 감소 {len(unexplained)}", 'var(--critical)'
        _note = ' · '.join(unexplained) + " — run_shrink_reasons.json에 이유와 도착값을 적으면 통과한다"
    elif fell:
        _val, _color = f"↓{len(fell)} (설명됨)", 'var(--warning)'
        _note = ' · '.join(f"{k} {a}→{b}" for k, a, b in fell) + " — 이유가 적혀 있다"
    else:
        _val = f"↑{len(grew)} · 유지 {same}" if grew else "변화 없음"
        _color = 'var(--good)'
        _note = (f"{prev_on} 대비 줄어든 지표 없음 · 지표 {len(now)}개"
                 + (f" · 늘어난 것: {', '.join(k for k, _, _ in grew)}" if grew else ""))
    if _mark in _H:
        _H = _H.replace(_mark, f'<span style="color:{_color}">{_val}</span>', 1)
        _H = _H.replace('<div class="note" id="kDeltaN">9u층이 실행 뒤에 채웁니다</div>',
                        f'<div class="note" id="kDeltaN">{_note}</div>', 1)
        open(DASH, 'w', encoding='utf-8').write(_H)
        print(f"     대시보드 타일 주입: {_val}")
    else:
        print("     ⚠ 대시보드에서 deltaVal 표식을 못 찾았다 — build_ops_dash.py의 자리를 확인")

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 9u층 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
print(f"  지표 {len(now)}개 · 늘어난 것 {len(grew)} · 줄어든 것 {len(fell)} · 그대로 {same}")
print(f"  기준선 갱신: {BASELINE}")

import sys as _sys; _sys.exit(1 if NG else 0)


