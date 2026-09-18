# -*- coding: utf-8 -*-
"""루브릭 경계 시험 — **판정**에 일부러 이상한 입력을 먹인다.

★ 왜 만들었나 (2026-09-07 저녁)
  Dataiku Summit 제품 세션에서: 사람들은 챗봇에 **일부러 틀린 것**을 넣어 한계를 본다.
  nominal 케이스만 시험하면 한계를 모르고, 그래서 ROI가 안 난다.

  이 시스템에 그 발상이 이미 있다 — 뮤테이션 테스트다. 그런데 뮤테이션은
  **검사를 시험하지 판정을 시험하지 않는다.** 19개 변이 중 데이터 변이는 2개
  (매출 ×1e6 · 행 중복)이고 둘 다 무결성이지 루브릭 경계가 아니다.

  같은 날 RVMD(2항목으로 6.3점)는 **시험이 아니라 표를 만들다 우연히** 나왔다.
  우연에 기대는 발견은 다음에 또 온다는 보장이 없다.

★ 무엇을 시험하나
  실제 종목이 아니라 **합성 입력**을 만들어 rubric.py와 채점 규칙에 먹이고,
  문서에 적힌 대로 행동하는지 본다. 각 케이스는 「무엇을 확인하려는가」와
  「왜 이게 위험한가」를 함께 적는다 — 적지 않은 케이스는 시험이 아니라 장식이다.

★ 이 시험이 지키려는 원칙
  하나뿐이다: **모르는 것은 0이 아니다.** 값이 없으면 항목이 빠져야지,
  0점으로 채워져 다른 종목과 같은 축에 놓이면 안 된다.
"""
import sys
import rubric
import hold_rule

OK = NG = 0
def chk(n, a, b):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a!r} vs {b!r})"))
    OK += g; NG += (not g)


def Q(pe, kd, rev=None, oi=None, ni=None, eps=None):
    """분기 한 줄. 안 준 값은 공란(=모름)이다."""
    return dict(period_end=pe, known_date=kd,
                revenue='' if rev is None else str(rev),
                op_income='' if oi is None else str(oi),
                net_income='' if ni is None else str(ni),
                eps_diluted='' if eps is None else str(eps))


print("① TTM 창 — 인접하지 않은 분기를 1년으로 취급하지 않는가")
# 2024-03-31 다음이 2025-06-30 — 사이가 비었다. PLTR이 실제로 이 모양이었다.
gap = {'T': [Q('2024-03-31', '2024-05-07', 100, 10, 8, 0.1),
             Q('2025-06-30', '2025-08-05', 120, 12, 9, 0.1),
             Q('2025-09-30', '2025-11-04', 130, 13, 10, 0.1),
             Q('2025-12-31', '2026-02-18', 140, 14, 11, 0.1)]}
chk("구멍 뚫린 4분기는 TTM 창이 아니다 (2024→2025 점프를 인접으로 안 본다)",
    rubric.window(gap, 'T'), None)

ok4 = {'T': [Q('2025-03-31', '2025-05-05', 100, 10, 8, 0.1),
             Q('2025-06-30', '2025-08-05', 110, 11, 9, 0.1),
             Q('2025-09-30', '2025-11-04', 120, 12, 10, 0.1),
             Q('2025-12-31', '2026-02-18', 130, 13, 11, 0.1)]}
chk("인접 4분기는 창이 된다 (①이 무조건 None을 주는 게 아님을 확인)",
    rubric.win_end({'T': rubric.window(ok4, 'T')}, 'T'), '2025-12-31')
chk("창이 있으면 TTM 매출은 네 분기의 합이다", rubric.ttm({'T': rubric.window(ok4, 'T')}, 'T', 'revenue'), 460.0)

# 한 분기라도 값이 비면 그 분기는 후보에서 빠지고 창이 끊긴다 — 0으로 채우지 않는다.
hole = {'T': [dict(r) for r in ok4['T']]}
hole['T'][2]['op_income'] = ''
chk("영업이익이 빈 분기가 섞이면 창이 안 만들어진다 (빈 값을 0으로 채우지 않는다)",
    rubric.window(hole, 'T'), None)


print("\n② 전년 동기 — 날짜로 찾는가")
chk("330~400일 밖(2년 전)은 전년 동기가 아니다", rubric.yoy_rev(gap, 'T'), None)
# ★ 이 케이스를 처음엔 ok4(4분기, 275일 구간)로 썼다가 None이 나와 시험이 죽었다 —
#   **코드가 아니라 시험이 틀렸다.** 1년 전을 만들려면 5분기가 필요하다.
#   경계 시험을 만들면서 경계를 잘못 잡은 것이라 그대로 적어 둔다.
yr = {'T': [Q('2024-12-31', '2025-02-18', 100, 10, 8, 0.1)] + ok4['T']}
chk("정확히 1년 전(365일)이면 증가율이 나온다 (100 → 130)",
    round(rubric.yoy_rev(yr, 'T'), 1), 30.0)
one = {'T': [Q('2025-12-31', '2026-02-18', 130, 13, 11, 0.1)]}
chk("분기가 하나뿐이면 전년 동기가 없다 (자기 자신과 비교하지 않는다)",
    rubric.yoy_rev(one, 'T'), None)
zero = {'T': [Q('2024-12-31', '2025-02-18', 0, 0, 0, 0.1),
              Q('2025-12-31', '2026-02-18', 130, 13, 11, 0.1)]}
chk("전년 매출이 0이면 증가율을 내지 않는다 (0으로 나누지 않는다)",
    rubric.yoy_rev(zero, 'T'), None)


print("\n③ 주식수 역산 — 못 믿을 입력을 걸러내는가")
chk("EPS가 0이면 주식수를 만들지 않는다 (0으로 나누지 않는다)",
    rubric.shares_of({'T': [Q('2025-12-31', '2026-02-18', 100, 10, 5_000_000, 0)]}, 'T'), None)
chk("순이익이 100만 미만이면 역산하지 않는다 (반올림 잡음이 주식수를 지배한다)",
    rubric.shares_of({'T': [Q('2025-12-31', '2026-02-18', 100, 10, 900_000, 0.5)]}, 'T'), None)
chk("정상 입력이면 역산한다 (③이 무조건 None을 주는 게 아님을 확인)",
    rubric.shares_of({'T': [Q('2025-12-31', '2026-02-18', 100, 10, 10_000_000, 0.5)]}, 'T'), 20_000_000.0)
chk("역산이 안 되면 보정표(fallback)를 본다 — score5b가 LLY에 쓰는 경로",
    rubric.shares_of({'T': []}, 'T', fallback={'T': 123}), 123)


print("\n④ 일회성 오염 — 창이 없거나 매출이 0일 때")
chk("창이 없으면 오염 탐지도 없다 (없는 창에서 비율을 만들지 않는다)",
    rubric.oneoff_of({}, 'T'), [])
zerorev = {'T': [Q(p, k, 0, 10, 100, 0.1) for p, k in
                 (('2025-03-31', '2025-05-05'), ('2025-06-30', '2025-08-05'),
                  ('2025-09-30', '2025-11-04'), ('2025-12-31', '2026-02-18'))]}
chk("TTM 매출이 0이면 오염 비율을 안 만든다 (0으로 나누지 않는다)",
    rubric.oneoff_of({'T': zerorev['T']}, 'T'), [])
dirty = {'T': [Q(p, k, 1000, 100, 900, 0.1) for p, k in
               (('2025-03-31', '2025-05-05'), ('2025-06-30', '2025-08-05'),
                ('2025-09-30', '2025-11-04'), ('2025-12-31', '2026-02-18'))]}
_d = rubric.oneoff_of({'T': dirty['T']}, 'T')
chk("순이익이 영업이익보다 크게 크면 오염으로 잡는다 (④가 늘 빈 목록이 아님을 확인)",
    len(_d) > 0, True)


print("\n⑤ 「3개 미만이면 점수를 내지 않는다」 — RVMD가 걸렸던 그 규칙")
import json, os, shutil, tempfile
_bak = None
if os.path.exists(hold_rule.PATH):
    _bak = open(hold_rule.PATH, encoding='utf-8').read()
_tmp = tempfile.mkdtemp()
hold_rule.PATH = f'{_tmp}/unscored.json'          # 실제 대장을 건드리지 않는다
res = {
    'TWO':  ({'매출성장': None, '수익성': None, '재무건전성': 1.3, '사업질': 1.2,
              '밸류에이션': None}, ['재무건전성', '사업질'], 6.3),
    'THREE': ({'매출성장': 1.0, '수익성': None, '재무건전성': 1.3, '사업질': 1.2,
               '밸류에이션': None}, ['매출성장', '재무건전성', '사업질'], 6.0),
    'FIVE': ({'매출성장': 1.0, '수익성': 1.0, '재무건전성': 1.3, '사업질': 1.2,
              '밸류에이션': 1.1}, ['매출성장', '수익성', '재무건전성', '사업질', '밸류에이션'], 5.6),
}
hold, scored = hold_rule.apply(['TWO', 'THREE', 'FIVE'], res, '2026-09-07')
chk("2항목은 보류된다 (RVMD가 6.3점을 달고 있던 바로 그 경우)", hold, ['TWO'])
chk("3항목은 채점된다 (경계 바로 위)", 'THREE' in scored, True)
chk("5항목은 채점된다", 'FIVE' in scored, True)
_w = json.load(open(hold_rule.PATH, encoding='utf-8'))['종목']
chk("보류 종목에는 사유가 자동으로 적힌다 (사유 없는 보류를 안 만든다)",
    bool((_w.get('TWO') or {}).get('보류사유')), True)
chk("보류 사유에 무엇이 없는지가 적힌다",
    sorted((_w['TWO'].get('무엇이_없나') or [])),
    sorted(['매출성장 결측', '수익성 결측', '밸류에이션 결측']))
shutil.rmtree(_tmp, ignore_errors=True)
chk("시험이 실제 대장을 건드리지 않았다",
    (open('/home/claude/unscored_reasons.json', encoding='utf-8').read() if _bak else None), _bak)

# ★ 위 검사는 이 시험이 PATH를 갈아끼웠기 때문에 통과한다 — **피한 것이지 막은 것이 아니다.**
#   뮤테이션 테스트는 코드를 /tmp/mut_sandbox로 복사해 돌리는데 갈아끼우지 않는다.
#   그래서 경로가 「이 파일 옆」으로 정해지는지를 따로 확인한다: 정해지면 모래상자에서
#   돌린 시험은 모래상자 안의 대장만 고친다.
import importlib
_hr2 = importlib.reload(hold_rule)          # 갈아끼우기 전 원래 값으로 되돌린다
_d = os.path.dirname(os.path.abspath(_hr2.__file__))
chk("보류 대장 경로가 hold_rule.py 옆으로 정해진다 (모래상자가 진짜 대장을 못 건드린다)",
    _hr2.PATH, os.path.join(_d, 'unscored_reasons.json'))
chk("채점표 경로도 같은 자리 기준이다", _hr2.JUDG, os.path.join(_d, 'judgment_scores.csv'))


print("\n⑥ 10점 환산 — 못 낸 항목을 0으로 세지 않는가")
def norm(items):
    got = [v for v in items.values() if isinstance(v, (int, float))]
    return None if not got else round(sum(got) / (len(got) * 2.0) * 10, 1)
chk("3항목 만점(2.0×3)은 10.0이다 (빠진 2항목을 0으로 세면 6.0이 된다)",
    norm({'a': 2.0, 'b': 2.0, 'c': 2.0, 'd': None, 'e': None}), 10.0)
chk("5항목 만점도 10.0이다 (항목 수가 달라도 같은 축)",
    norm({'a': 2.0, 'b': 2.0, 'c': 2.0, 'd': 2.0, 'e': 2.0}), 10.0)
chk("전부 결측이면 점수 자체가 없다", norm({'a': None, 'b': None}), None)


print("\n" + "=" * 62)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 루브릭 경계 시험 통과" if NG == 0 else "  ⚠ 확인 필요")
print(f"  합성 케이스 {OK + NG}건 — 실제 종목이 아니라 일부러 만든 이상 입력이다")
sys.exit(1 if NG else 0)
