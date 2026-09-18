# -*- coding: utf-8 -*-
"""9ac층 — 코어(집중모니터링) 기계 스크린: 게이트 통과 현황과 사람이 고른 코어의 대조.

★ 왜 만들었나 (2026-09-07 저녁, 투트랙 통합)
  다른 트랙(Cowork 「주식투자」)이 집중모니터링 설계안을 만들고 게이트 B 통과 18종목을 CSV로
  손에 들고 있었다(`집중모니터링_기계스크린_20260907.csv`). 그 표는 **그날 시트를 보고 손으로
  만든 스냅샷**이라 다음 회차엔 낡는다. 이 층은 같은 표를 매 실행 다시 계산한다 — 그래서 목요일에
  시세가 들어와 신뢰도가 바뀌면 후보군이 어떻게 바뀌는지가 **표로 보인다.**

★ 이 층이 하는 일 / 하지 않는 일
  · 게이트 결과(시트 「코어게이트」 열 — 9층이 core_gate.py로 판정)를 **세고 줄 세운다**.
  · 사람이 core_watch.csv에 적은 코어와 **대조**한다 — 사람이 고른 종목이 지금 게이트를 통과하는가.
  · 코어를 **고르지 않는다.** 순위표는 정책(core_gate.json 「순위」·「바구니_상한」)을 그대로 적용한
    참고 목록이고, 무엇을 넣을지는 사람이 적는다. 사람이 게이트 밖 종목을 넣어도 막지 않는다 —
    표시만 한다.

★ 원천이 시트(sheet_export.csv)인 이유
  게이트 판정에 필요한 매력도·신뢰도·50일선은 9층이 한 행에 모아 놓는다. 여기서 다시 계산하면
  계산이 둘이 된다. 9i가 시트를 읽다 순환이 됐던 것과 다른 점: 이 층은 시트에 **아무것도
  돌려주지 않는다**(시트가 이 층을 읽지 않는다).
"""
import csv
import json
import os
import sys
from collections import Counter, defaultdict

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = f'{BASE}/pipeline/out'

import core_gate as cg

OK = NG = 0


def chk(n, a, b):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a!r} vs {b!r})"))
    OK += g
    NG += (not g)


P = cg.load_policy()
ROWS = list(csv.DictReader(open(f'{BASE}/sheet_export.csv', encoding='utf-8-sig')))
import human_csv as _hc          # 사람 파일은 utf-8-sig → cp949 순으로 읽는다 (2026-09-08)
CW, _CW_ENC = _hc.read_by_ticker(f'{BASE}/core_watch.csv')
# ★ 2026-09-09 발견 (코덱스 감사 14건에는 없던 별도 버그, 파이프라인 재실행 중 실제로
#   터졌다) — 아래 ④ 건전성 공란 뒤집기 시험이 `_j.get(_r['티커'], {}).get('score_basis')`를
#   썼는데 `_j`가 이 파일 어디에도 정의돼 있지 않았다(NameError). 건전성등급이 빈 종목이
#   하나도 없는 회차엔 그 줄이 실행되지 않아 안 걸렸을 뿐이다 — 「한 번도 안 돌아간 코드는
#   검증된 코드가 아니다」와 같은 종류. s9_sheet_export.py가 쓰는 티커별 score_basis
#   조회(그 파일의 지역변수 `_j`, judgment_scores.csv에서 옴)를 이 파일에도 그대로
#   둔다 — 원칙 4(한 층의 실패가 다른 단계에 영향을 주면 안 된다): set -euo pipefail
#   아래에서 이 NameError 하나가 9ac 이후 전 층을 멈췄었다.
_JUDGE_BASIS = {}
if os.path.exists(f'{BASE}/judgment_scores.csv'):
    for _jr in csv.DictReader(open(f'{BASE}/judgment_scores.csv', encoding='utf-8-sig')):
        _JUDGE_BASIS[_jr.get('ticker')] = _jr.get('score_basis')

print("① 게이트 현황 (시트 「코어게이트」 열을 센다)")
res = {r['티커']: r['코어게이트'].split(' — ')[0] for r in ROWS}
cnt = Counter(res.values())
_GATE_STATES = ('통과', '대기(50일선 아래)', '시세 대기', '자료 대기', '미달', '관찰(투기)', '미채점')
for k in _GATE_STATES:
    print(f"     {k:<14} {cnt.get(k, 0):>3}")
passed = [r for r in ROWS if res[r['티커']] == '통과']
waiting = [r for r in ROWS if res[r['티커']] == '대기(50일선 아래)']
gate_ok = passed + waiting          # 게이트는 통과, 타이밍만 갈린 것까지
chk("게이트 결과가 한 종목당 하나다", len(res), len(ROWS))
# ★ 2026-09-09 코덱스 재감사 critical 수정 (원칙 3·4·7, 옛 70행) — 예전엔 "판정한 종목이
#   있다"를 len(ROWS)-미채점 > 0으로 검사해서, **전부 미채점인 정상 상태**(아직 아무 종목도
#   채점 안 된 초기 실행)까지 실패로 만들었다. set -euo pipefail 아래서 이 NG 하나가 9ac
#   이후 전 층을 멈춘다 — 원래 10건 수정분과 완전히 같은 종류의 버그를 재감사가 또 찾은
#   것. 진짜 잡아야 할 건 "9층 코어게이트 열 자체가 깨져 알 수 없는 값이 들어온 경우"이므로
#   값이 정의된 7종 카테고리 안에만 있는지로 바꾼다 — 전부 미채점이어도 그 자체는 통과다.
chk("게이트 판정값이 정의된 카테고리 7종 안에 있다 (알 수 없는 값이면 9층 열이 깨진 것)",
    sorted(set(res.values()) - set(_GATE_STATES)), [])
if ROWS and cnt.get('미채점', 0) == len(ROWS):
    print("     ⚠ 전부 미채점 — 아직 아무 종목도 채점되지 않은 상태일 수 있다 (실패 아님, 표시만)")

print(f"\n② 순위 (참고 — 정책 「순위」 {' → '.join(P['순위'])} · 바구니당 ≤ {P['바구니_상한']})")
_ATT = {g: i for i, g in enumerate(reversed(P['매력도_등급']))}   # S가 가장 큼
_HG = {'A': 4, 'B': 3, 'C': 2, 'D': 1, 'F': 0, '': 2}            # 공란(모델 비적용)은 중간
def _num(v):
    try:
        return float(str(v).replace('%', '').replace('+', '').strip())
    except ValueError:
        return float('-inf')
key = {
    '투자점수': lambda r: _num(r['투자점수']),
    '매력도': lambda r: _ATT.get(r['매력도'], -1),
    '건전성등급': lambda r: _HG.get(r['건전성등급'], 0),
    '현재가여력': lambda r: _num(r['현재가여력']),
}
ranked = sorted(passed, key=lambda r: tuple(-key[k](r) for k in P['순위']))
per_basket = defaultdict(int)
table = []
for r in ranked:
    b = r['바구니']
    per_basket[b] += 1
    capped = per_basket[b] > P['바구니_상한']
    table.append(dict(ticker=r['티커'], basket=b, score=r['투자점수'], att=r['매력도'],
                      health=r['건전성등급'] or '공란(비적용)', conf=r['신뢰도'],
                      ma_gap=r['50일선괴리'], capped=capped,
                      human=(CW.get(r['티커'], {}).get('status') or '')))
for i, x in enumerate(table, 1):
    print(f"     {i:>2} {x['ticker']:<6} {x['basket'][:10]:<10} 점수 {x['score']:>4} 매력도 {x['att']} "
          f"건전성 {x['health']:<8} 50일선 {x['ma_gap']:>6}{'  ⤷ 바구니 상한 초과' if x['capped'] else ''}"
          f"{'  ← 사람: ' + x['human'] if x['human'] else ''}")
_n_ok = sum(1 for x in table if not x['capped'])
print(f"     통과 {len(passed)} · 바구니 상한 안 {_n_ok} · 목표 {P['코어_종목수']['목표']} (허용 {P['코어_종목수']['허용']})")

print("\n③ 사람이 고른 코어 vs 기계 스크린")
if not CW:
    print("     core_watch.csv가 비어 있다 — 아직 사람이 코어를 적지 않았다 (정상, 9z층이 이 사실을 센다)")
else:
    for t, r in CW.items():
        print(f"     {t:<6} 사람: {r.get('status') or '?':<6} 기계: {res.get(t, '유니버스 밖')}")
_out_of_gate = sorted(t for t in CW if res.get(t) not in ('통과', '대기(50일선 아래)'))
print(f"     사람이 넣었지만 게이트 밖인 종목 {len(_out_of_gate)}: {' · '.join(_out_of_gate) or '없음'} (막지 않는다 — 표시만)")
#   ★ (2026-09-07 밤) 파일의 행 수 ≠ 코어 수. 사람은 관찰·대기 종목도 같은 파일에 적는다 — 코어는
#     status가 「편입」·「보유」인 것만이다. 처음엔 len(CW)를 코어로 세어 22가 떴다(실제 편입 12).
CORE_STATUS = {'편입', '보유'}
_core = sorted(t for t, r in CW.items() if (r.get('status') or '').strip() in CORE_STATUS)
_lo, _hi = P['코어_종목수']['허용']
_core_bask = Counter(next((r['바구니'] for r in ROWS if r['티커'] == t), '?') for t in _core)
_over_bask = sorted(b for b, n in _core_bask.items() if n > P['바구니_상한'])
print(f"     사람이 적은 코어(편입·보유) {len(_core)} — 목표 {P['코어_종목수']['목표']} 허용 {_lo}~{_hi}"
      + ('' if _lo <= len(_core) <= _hi or not _core else '  ⚠ 허용 범위 밖 (막지 않는다 — 표시만)'))
if _over_bask:
    print(f"     ⚠ 바구니 상한({P['바구니_상한']}) 초과: {' · '.join(f'{b} {_core_bask[b]}' for b in _over_bask)} (막지 않는다 — 표시만)")
chk("core_watch.csv의 종목이 전부 시트에 있다 (갈 곳 없는 사람 입력이 없다)",
    sorted(t for t in CW if t not in res), [])
chk("core_watch.csv의 상태값이 정의된 다섯 가지 안에 있다",
    sorted({(r.get('status') or '').strip() for r in CW.values()} - {'관찰', '대기', '편입', '보유', '제외', ''}), [])

print("\n④ 자체 시험 — 정책값이 실제로 결과를 움직이는가")
# ★ 2026-09-09 코덱스 코드감사 critical #2 수정 — 옛 코드는 next(r for r in ROWS if res[..]
#   == '통과')로 실데이터에서 「통과」 행을 하나 꺼내 썼다. 모든 종목이 미달·대기인(비정상이
#   아니라 정상적으로 있을 수 있는) 상태에서는 그런 행이 하나도 없어 StopIteration이 나고,
#   원칙 4(실패해도 다른 단계에 영향 없어야 한다)·7(자체 시험은 인공 입력으로)을 둘 다
#   위반해 파이프라인 전체가 멈췄다(재현됨: test_core_screen_zero_pass_raises). 실데이터에
#   기대는 대신, 기본 정책 B를 확실히 통과하도록 만든 고정 인공 행을 쓴다.
_tight = json.loads(json.dumps(P)); _tight['게이트']['B']['투자점수_이상'] = 9.9
_synthetic_pass = {'투자점수': '8.0', '매력도': 'A', '건전성등급': 'A', 'score_basis': None,
                    '신뢰도': '1.0', '판정': '매수', '기준종가': '100', '50일선괴리': '5.0'}
chk("고정 인공 행이 기본 정책 B에서 실제로 「통과」다 (시험 자체가 맞는 전제 위에 있다)",
    cg.evaluate(_synthetic_pass, P)[0], '통과')
_probe = cg.evaluate(_synthetic_pass, _tight)
chk("임계값을 9.9로 올리면 같은 행이 미달이 된다 (게이트가 정책을 실제로 읽는다, 인공 입력)", _probe[0], '미달')
# 건전성 공란 규칙을 뒤집으면 JPM·MUFG가 빠진다 — 공란 처리가 정책의 결정임을 보인다.
_strict = json.loads(json.dumps(P)); _strict['건전성_공란']['모델_비적용'] = '미달'
_blank_pass = [r for r in passed if not r['건전성등급']]
if _blank_pass:
    _r = _blank_pass[0]
    _p2 = cg.evaluate({'투자점수': _r['투자점수'], '매력도': _r['매력도'], '건전성등급': '',
                       'score_basis': _JUDGE_BASIS.get(_r['티커']), '신뢰도': _r['신뢰도'],
                       '판정': _r['판정'], '기준종가': _r['기준종가'], '50일선괴리': _r['50일선괴리']}, _strict)
    chk(f"건전성 공란 규칙을 「미달」로 바꾸면 {_r['티커']}가 빠진다 (공란 처리는 정책의 결정이다)", _p2[0], '미달')

json.dump({'생성': __import__('datetime').date.today().isoformat(),
           '_설명': '코어 게이트 현황과 사람이 고른 코어의 대조. 코어를 고르지 않는다 — 표시만 한다.',
           '정책': P['기본_게이트'], '집계': dict(cnt),
           '순위표': table, '사람이_적은_코어': CW,
           '게이트_밖_사람선택': _out_of_gate,
           '코어_편입보유': _core, '코어_바구니': dict(_core_bask)},
          open(f'{OUT}/core_screen.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
with open(f'{BASE}/core_screen.csv', 'w', encoding='utf-8-sig', newline='') as fo:
    w = csv.writer(fo)
    w.writerow(['순위', '티커', '바구니', '투자점수', '매력도', '건전성', '신뢰도', '50일선괴리', '바구니상한초과', '사람상태'])
    for i, x in enumerate(table, 1):
        w.writerow([i, x['ticker'], x['basket'], x['score'], x['att'], x['health'], x['conf'], x['ma_gap'],
                    'Y' if x['capped'] else '', x['human']])

print("\n" + "=" * 62)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 9ac층 통과" if NG == 0 else "  ⚠ 확인 필요")
print(f"  게이트 {P['기본_게이트']} 통과 {len(passed)} · 50일선 대기 {len(waiting)} · 시세 대기 {cnt.get('시세 대기', 0)} · 사람이 적은 코어(편입·보유) {len(_core)} / 파일 {len(CW)}행")
print(f"  저장: {OUT}/core_screen.json · {BASE}/core_screen.csv")
sys.exit(1 if NG else 0)


