# -*- coding: utf-8 -*-
"""3b층 — 매매기간성향. 「이 종목을 짧게 볼 것인가 길게 볼 것인가」를 **정량으로만** 가른다.

★ 2026-09-18 복원본 — 원본은 컨테이너 초기화로 유실됐다
  이 층은 운이 좋았다. 살아남은 통합 대시보드가 종목마다 판정과 **그 판정의 사유 문장**을
  함께 박아 뒀고, 사유 문장에 임계값이 숫자로 들어 있다. 규칙을 추측할 필요가 없었다.

      [단기추세형] |모멘텀|2.10≥1.0 · 저변동-1.17≤-0.5(변동성 상위권)
      [장기보유형] 저변동+1.08≥+0.5(변동성 하위권) · 건전성A
      [중립]      모멘텀+0.14·저변동-0.90 — 두 조건 다 해당 없음
      [판단보류]   모멘텀·저변동 팩터 중 하나 이상 결측

★ 69종목 전부로 규칙을 되맞춰 봤다 (2026-09-18)
  · 장기보유형 10종목은 전부 건전성이 A 또는 B다.
  · 저변동이 +0.5를 넘는데 「중립」인 종목이 10개 있는데(JPM·MUFG·NEE·LLY·ETN·CRWD·
    MRK·ATI·LHX·PFE), **그 10개의 건전성이 전부 A·B가 아니다**(공란 2 · C 3 · D 2 · F 3).
    즉 장기 조건은 「저변동 ≥ +0.5 **그리고** 건전성 A·B」이고, 예외가 하나도 없다.
  · 단기추세형 4종목은 전부 |모멘텀| ≥ 1.0 이면서 저변동 ≤ -0.5 이다.
  두 조건은 저변동 부호가 반대라 서로 겹치지 않는다 — 판정 순서가 결과를 바꾸지 않는다.

★ 이 층이 하지 않는 것
  · 점수를 매기지 않는다. 성향은 등급이 아니다 — 장기보유형이 단기추세형보다 좋다는 뜻이
    아니고, 어느 쪽도 매수 신호가 아니다.
  · 결측을 메우지 않는다. 모멘텀이나 저변동이 없으면 「판단보류」다. 없는 것을 0으로 놓으면
    그 종목이 조용히 「중립」이 되어, 자료가 없다는 사실이 화면에서 사라진다.
"""
import csv, json, os, sys
from collections import Counter

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'

MOM_ABS = 1.0       # |모멘텀| 이 이상이면 추세가 섰다고 본다
VOL_HIGH = -0.5     # 저변동 z가 이 이하 = 변동성 상위권 (저변동은 부호 반전된 z다)
VOL_LOW = 0.5       # 저변동 z가 이 이상 = 변동성 하위권
LONG_GRADES = ('A', 'B')

OK = NG = 0
def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)


def classify(mo, lo, grade):
    """(라벨, 사유). 사유 문장은 살아남은 화면의 형식을 그대로 따른다 —
    형식을 바꾸면 옛 화면과 새 화면을 나란히 못 놓는다."""
    if mo is None or lo is None:
        return '판단보류', '모멘텀·저변동 팩터 중 하나 이상 결측'
    if abs(mo) >= MOM_ABS and lo <= VOL_HIGH:
        return '단기추세형', f'|모멘텀|{abs(mo):.2f}≥{MOM_ABS:.1f} · 저변동{lo:+.2f}≤{VOL_HIGH:.1f}(변동성 상위권)'
    if lo >= VOL_LOW and grade in LONG_GRADES:
        return '장기보유형', f'저변동{lo:+.2f}≥{VOL_LOW:+.1f}(변동성 하위권) · 건전성{grade}'
    return '중립', f'모멘텀{mo:+.2f}·저변동{lo:+.2f} — 두 조건 다 해당 없음'


# ═════════════════════════════ 1. 적재
U = [r['ticker'] for r in csv.DictReader(open(f'{OUT}/universe.csv', encoding='utf-8-sig'))]
S = json.load(open(f'{OUT}/signals.json', encoding='utf-8'))
JP = f'{BASE}/judgment_scores.csv'
J = ({r['ticker']: r for r in csv.DictReader(open(JP, encoding='utf-8-sig'))}
     if os.path.exists(JP) else {})
print(f"① 적재 — 유니버스 {len(U)}종목 · 시그널 {len(S['signals'])}종목 · 채점 {len(J)}종목")
chk("시그널이 유니버스를 덮는다", sorted(set(U) - set(S['signals'])), [])
chk("모멘텀·저변동 그룹이 시그널에 있다",
    [g for g in ('모멘텀', '저변동') if g not in S['groups']], [])
if not J:
    print(f"     ⚠ {JP} 가 없습니다 — 건전성등급을 못 읽어 장기보유형이 하나도 안 나옵니다.")


# ═════════════════════════════ 2. 분류
HZ = {}
for t in U:
    c = S['signals'][t]['comp']
    grade = (J.get(t, {}).get('health_grade') or '').strip()
    label, why = classify(c.get('모멘텀'), c.get('저변동'), grade)
    HZ[t] = dict(label=label, why=why,
                 momentum=c.get('모멘텀'), low_vol=c.get('저변동'), health_grade=grade)

dist = Counter(v['label'] for v in HZ.values())
print(f"\n② 분류 — {len(HZ)}종목")
for k in ('단기추세형', '장기보유형', '중립', '판단보류'):
    print(f"     {k:<6} {dist.get(k, 0):>3}종목")

chk("전 종목이 분류됐다", len(HZ), len(U))
chk("네 가지 라벨 밖의 값이 없다",
    sorted(set(dist) - {'단기추세형', '장기보유형', '중립', '판단보류'}), [])
# 규칙을 산출물에서 거꾸로 확인한다 — 라벨이 조건과 어긋나면 여기서 깨진다
chk("장기보유형은 전부 저변동≥+0.5 이고 건전성 A·B",
    sorted(t for t, v in HZ.items() if v['label'] == '장기보유형'
           and not (v['low_vol'] is not None and v['low_vol'] >= VOL_LOW
                    and v['health_grade'] in LONG_GRADES)), [])
chk("단기추세형은 전부 |모멘텀|≥1.0 이고 저변동≤-0.5",
    sorted(t for t, v in HZ.items() if v['label'] == '단기추세형'
           and not (v['momentum'] is not None and abs(v['momentum']) >= MOM_ABS
                    and v['low_vol'] is not None and v['low_vol'] <= VOL_HIGH)), [])
chk("판단보류는 전부 둘 중 하나가 결측",
    sorted(t for t, v in HZ.items() if v['label'] == '판단보류'
           and v['momentum'] is not None and v['low_vol'] is not None), [])
chk("중립은 어느 조건에도 안 걸린다",
    sorted(t for t, v in HZ.items() if v['label'] == '중립'
           and (v['momentum'] is None or v['low_vol'] is None
                or (abs(v['momentum']) >= MOM_ABS and v['low_vol'] <= VOL_HIGH)
                or (v['low_vol'] >= VOL_LOW and v['health_grade'] in LONG_GRADES))), [])
# 사유 문장이 라벨과 같은 말을 하는지 (형식이 어긋나면 화면에서 거짓말이 된다)
chk("사유 문장이 비어 있는 종목이 없다", sorted(t for t, v in HZ.items() if not v['why']), [])
chk("결측 사유는 판단보류에만 붙는다",
    sorted(t for t, v in HZ.items()
           if ('결측' in v['why']) != (v['label'] == '판단보류')), [])

_ex = next((t for t, v in HZ.items() if v['label'] == '단기추세형'), None)
if _ex:
    print(f"     예: {_ex} — {HZ[_ex]['why']}")


# ═════════════════════════════ 3. 저장
json.dump(dict(
    generated=S['generated'],
    thresholds=dict(momentum_abs=MOM_ABS, vol_high=VOL_HIGH, vol_low=VOL_LOW,
                    long_grades=list(LONG_GRADES)),
    rule=('모멘텀·저변동 합성 팩터와 건전성등급만 본다. |모멘텀|≥1.0 이고 저변동≤-0.5면 '
          '단기추세형, 저변동≥+0.5 이고 건전성 A·B면 장기보유형, 둘 다 아니면 중립, '
          '둘 중 하나라도 결측이면 판단보류. 성향은 등급이 아니고 매수 신호도 아니다.'),
    distribution=dict(dist),
    horizon=HZ,
), open(f'{OUT}/horizon.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 3b층 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
print(f"  저장: {OUT}/horizon.json")
sys.exit(1 if NG else 0)
