# -*- coding: utf-8 -*-
"""루브릭 상수 민감도 — 「이 숫자를 바꾸면 무엇이 얼마나 움직이는가」.

★ 왜 만들었나 (2026-09-07 저녁)
  삼성중공업 AX Journey 발표의 「Why Dataiku DSS」 다섯 기둥 중 하나가
  **Experiment Tracking(모델 실험 이력)**이었다. 이 시스템에 대응물을 찾아보니,
  9w층의 채점 이력은 **결과**의 이력이지 「루브릭을 바꿨을 때 무슨 일이 일어나는가」의
  이력이 아니다.

  그런데 이 시스템의 판정은 상수 몇 개에 통째로 걸려 있다 —
  MIN_ITEMS 3 · MATERIALITY 0.05 · NI_OI_NORM 0.65 · Q_MIN/MAX 75~105 · Y_MIN/MAX 330~400.
  **그 값을 바꾸면 몇 종목이 어떻게 움직이는지 한 번도 잰 적이 없다.**
  MIN_ITEMS=3은 2026-09-07 저녁에 정한 값이고, 4였으면 몇 종목이 빠지는지 모른 채 정했다.

★ 뮤테이션 테스트와 무엇이 다른가
  뮤테이션은 상수를 흔들어 **검사가 잡는가**를 본다(잡히면 성공). 여기서는 상수를 흔들어
  **판정이 얼마나 움직이는가**를 본다. 잡히는지가 아니라 폭이 관심사다.
  움직임이 0이면 두 가지다 — ① 시험이 상수를 못 갈아끼웠다(결함) ② 지금 데이터가 그 경계
  근처에 없다(사실). 극단값 탐침으로 ①을 먼저 배제하고 ②는 드러내되 실패로 세지 않는다.

★ 이 층이 하지 않는 일
  점수를 바꾸지 않는다. 상수도 바꾸지 않는다. 어떤 값이 옳은지 판정하지 않는다 —
  **폭만 적는다.** 어느 쪽으로 갈지는 사람이 정한다.

★ 왜 재채점을 다시 돌리지 않나
  score5~11을 15번 다시 돌리면 시세·워크북까지 다 걸려 몇 분이 든다. 필요한 것은
  **루브릭 함수의 입출력**뿐이라, 패널에서 rubric 함수를 직접 다시 부르고
  채점 항목 수는 덤프의 items에서 센다. 같은 값을 훨씬 싸게 얻는다.
"""
import csv
import glob
import json
import os
import sys
from collections import defaultdict

import rubric
import hold_rule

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


# ── 원천 ──────────────────────────────────────────────────────────────────────
P = list(csv.DictReader(open(f'{OUT}/panel_pit.csv', encoding='utf-8-sig')))
Q = defaultdict(list)
for r in P:
    if r['period_type'] == 'Q' and r['known_date']:
        Q[r['ticker']].append(r)
for t in Q:
    Q[t].sort(key=lambda r: r['period_end'])
ALL = sorted(Q)

DUMPS = {}
for p in sorted(glob.glob(f'{OUT}/score*_full.json')):
    for t, v in (json.load(open(p, encoding='utf-8')).get('scores') or {}).items():
        DUMPS[t] = v

print("① 원천")
print(f"     패널 분기 계열 {len(ALL)}종목 · 채점 덤프 {len(DUMPS)}종목")
# ★ 2026-09-26 — 채점 덤프(score*_full.json)는 **없어진 것이 아니라 더 이상 만들지 않는다.**
#   2026-09-19에 채점 드라이버를 껍데기로 다시 지으면서 결과가 제안 CSV로 나가고 반영은
#   사람이 하도록 바뀌었다(9x층도 같은 이유로 judgment_scores.csv를 읽게 고쳤다).
#   이 층은 「상수를 바꾸면 점수가 얼마나 움직이나」를 재는데, 그 기준이 되는 덤프가 없으면
#   민감도는 틀리는 게 아니라 **잴 수가 없다**. 없는 것을 0으로 내지 않고 여기서 멈춘다.
chk("패널을 읽었다", len(ALL) > 0, True)
if not DUMPS:
    print("     채점 덤프가 없습니다 — 2026-09-19부터 score*_full.json을 만들지 않습니다.")
    print("     민감도는 덤프를 기준선으로 쓰므로 이번 회차는 재지 않습니다(0으로 내지 않습니다).")
    json.dump({'status': '건너뜀', '사유': '채점 덤프 미생산(2026-09-19 구조 변경)',
               '패널_종목': len(ALL)},
              open(f'{OUT}/rubric_sensitivity.json', 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print("\n" + "=" * 62)
    print(f"  OK {OK} · NG {NG}")
    sys.exit(0)


def with_const(**kw):
    """rubric 상수를 잠깐 바꿔 함수를 다시 부른다. 끝나면 반드시 되돌린다."""
    old = {k: getattr(rubric, k) for k in kw}

    class _Ctx:
        def __enter__(self):
            for k, v in kw.items():
                setattr(rubric, k, v)

        def __exit__(self, *a):
            for k, v in old.items():
                setattr(rubric, k, v)
    return _Ctx()


def n_window():
    """TTM 창이 만들어지는 종목 수."""
    return sum(1 for t in ALL if rubric.window(Q, t))


def n_yoy():
    """전년 동기 증가율이 나오는 종목 수."""
    return sum(1 for t in ALL if rubric.yoy_rev(Q, t) is not None)


def n_oneoff():
    """일회성 오염으로 잡히는 (종목, 분기) 건수.

    ★ 상수를 **인자로 넘긴다.** oneoff_of의 시그니처가
      `oneoff_of(WIN, t, materiality=MATERIALITY, ni_oi_norm=NI_OI_NORM)`이라,
      기본값이 **함수를 정의할 때 한 번 묶인다.** 그래서 rubric.MATERIALITY를 나중에
      바꿔도 안 먹는다 — 처음 이 층을 돌렸을 때 두 상수가 「전혀 안 움직인다」고 나온
      원인이 이것이었다. 파이썬 기본값 바인딩이지 루브릭의 성질이 아니다.
    """
    WIN = {t: rubric.window(Q, t) for t in ALL}
    return sum(len(rubric.oneoff_of(WIN, t, materiality=rubric.MATERIALITY,
                                    ni_oi_norm=rubric.NI_OI_NORM)) for t in ALL)


rows = []


def sweep(이름, 상수, 값들, 현재, 재기, 단위):
    """상수 하나를 훑는다. 현재값 결과를 기준으로 차이를 적는다."""
    base = None
    out = []
    for v in 값들:
        with with_const(**({상수[0]: v} if len(상수) == 1 else dict(zip(상수, v)))):
            n = 재기()
        if v == 현재:
            base = n
        out.append((v, n))
    assert base is not None, f'{이름}: 현재값이 훑은 값들 안에 없다'
    print(f"\n  ▸ {이름}  (지금 {현재})")
    for v, n in out:
        d = n - base
        mark = ' ← 지금' if v == 현재 else (f'  {d:+d}' if d else '  0')
        print(f"       {str(v):>12} → {n:>3}{단위}{mark}")
    rows.append(dict(이름=이름, 상수='·'.join(상수), 현재=str(현재), 단위=단위,
                     결과=[{'값': str(v), '수': n, '차이': n - base} for v, n in out],
                     움직임=max(abs(n - base) for _, n in out)))


print("\n② 인접 분기 간격 — TTM 창이 만들어지는 종목 수")
print("     분기는 90일 안팎이라 75~105일을 연속으로 본다. 좁히면 창이 줄고 넓히면 늘어난다.")
sweep('인접 분기 간격 (Q_MIN~Q_MAX)', ('Q_MIN', 'Q_MAX'),
      [(85, 95), (80, 100), (75, 105), (70, 110), (60, 120)], (75, 105), n_window, '종목')

print("\n③ 전년 동기 간격 — 증가율이 나오는 종목 수")
print("     날짜로 찾는다(다섯 칸 앞이 아니라). 좁히면 못 찾는 종목이 늘어난다.")
sweep('전년 동기 간격 (Y_MIN~Y_MAX)', ('Y_MIN', 'Y_MAX'),
      [(355, 375), (340, 390), (330, 400), (320, 410), (300, 430)], (330, 400), n_yoy, '종목')

print("\n④ 일회성 오염 기준 — 오염으로 잡히는 (종목·분기) 건수")
print("     순이익이 영업이익에서 벗어난 금액이 TTM 매출의 이만큼을 넘으면 오염으로 본다.")
sweep('중요성 기준 (MATERIALITY)', ('MATERIALITY',),
      [0.01, 0.03, 0.05, 0.08, 0.12], 0.05, n_oneoff, '건')
sweep('순이익/영업이익 정상비 (NI_OI_NORM)', ('NI_OI_NORM',),
      [0.45, 0.55, 0.65, 0.75, 0.85], 0.65, n_oneoff, '건')


print("\n⑤ 채점 항목 문턱 — 점수를 낼 수 있는 종목 수")
print("     덤프의 items 개수로 센다. 재채점을 돌리지 않는다.")
# ★ 덤프 여덟 벌의 모양이 하나가 아니다 — score5·5b·6은 `scored_items`가 없고 `items`만
#   있다(그 셋은 배치 전용 필드를 담느라 자기 덤프 코드를 그대로 둔 것이다).
#   `scored_items`만 세면 그 셋이 통째로 「0항목」이 되어 표가 거짓이 된다.
#   **양쪽에 다 있는 `items`에서 센다.** 둘 다 있는 종목에서는 서로 같은지 대조한다.
def _count_items(v):
    return sum(1 for x in (v.get('items') or {}).values() if isinstance(x, (int, float)))


_n_items = {t: _count_items(v) for t, v in DUMPS.items()}
_mismatch = sorted(t for t, v in DUMPS.items() if v.get('scored_items') is not None
                   and len(v['scored_items']) != _n_items[t])
_base_min = hold_rule.MIN_ITEMS
_out = []
for m in (1, 2, 3, 4, 5):
    _scored = sum(1 for n in _n_items.values() if n >= m)
    _out.append((m, _scored))
_base_n = dict(_out)[_base_min]
print(f"\n  ▸ 채점 항목 문턱 (MIN_ITEMS)  (지금 {_base_min})")
for m, n in _out:
    d = n - _base_n
    mark = ' ← 지금' if m == _base_min else (f'  {d:+d}' if d else '  0')
    _who = sorted(t for t, k in _n_items.items() if k < m)
    print(f"       {m:>12} → {n:>3}종목{mark}"
          + (f"   보류: {' · '.join(_who)}" if _who and len(_who) <= 6 else
             (f"   보류 {len(_who)}종목" if _who else "")))
rows.append(dict(이름='채점 항목 문턱 (MIN_ITEMS)', 상수='MIN_ITEMS', 현재=str(_base_min),
                 단위='종목',
                 결과=[{'값': str(m), '수': n, '차이': n - _base_n} for m, n in _out],
                 움직임=max(abs(n - _base_n) for _, n in _out)))

print("\n⑥ 10점 환산 방식 — 정책 대안 비교 (지금은 「산출된 항목만으로 환산」)")
print("     빠진 항목을 0으로 세면 어떻게 되는가. 이건 상수가 아니라 **규칙**의 대안이다.")
_moved = []
for t, v in DUMPS.items():
    got = [x for x in (v.get('items') or {}).values() if isinstance(x, (int, float))]
    if not got:
        continue
    now = round(sum(got) / (len(got) * 2.0) * 10, 1)          # 지금 방식
    alt = round(sum(got) / (5 * 2.0) * 10, 1)                  # 빠진 항목을 0으로
    if abs(now - alt) >= 0.05:
        _moved.append((t, now, alt, alt - now))
_moved.sort(key=lambda x: x[3])
print(f"       점수가 움직이는 종목 {len(_moved)}/{len(DUMPS)}"
      f" · 최대 하락 {min((m[3] for m in _moved), default=0):.1f}점")
for t, now, alt, d in _moved[:6]:
    print(f"       {t:<6} {now:>4} → {alt:>4}  ({d:+.1f})")
if len(_moved) > 6:
    print(f"       … 외 {len(_moved) - 6}종목")
rows.append(dict(이름='10점 환산 방식 (규칙 대안)', 상수='—', 현재='산출된 항목만', 단위='종목',
                 결과=[{'값': '빠진 항목을 0으로', '수': len(_moved), '차이': len(_moved)}],
                 움직임=len(_moved)))


print("\n⑦ 검사")
chk("scored_items가 있는 덤프에서는 items 개수와 일치한다 (두 모양이 같은 사실을 말한다)",
    _mismatch, [])
# ★ 움직임 0은 두 가지다 — ① 시험이 상수를 못 갈아끼웠다(결함) ② 지금 데이터가 그 경계
#   근처에 없다(사실). 둘을 섞어 NG로 세면 사실을 결함으로 신고하게 된다.
#   **극단값 탐침**으로 ①을 먼저 배제한다: 말도 안 되는 값을 넣었는데도 결과가 같으면
#   갈아끼우기가 안 먹은 것이다.
with with_const(Q_MIN=0, Q_MAX=1):
    _probe_win = n_window()
with with_const(Y_MIN=0, Y_MAX=1):
    _probe_yoy = n_yoy()
with with_const(MATERIALITY=10.0, NI_OI_NORM=0.999):
    _probe_off = n_oneoff()
chk("극단값을 넣으면 결과가 실제로 무너진다 (상수 갈아끼우기가 먹고 있다)",
    (_probe_win, _probe_yoy, _probe_off > 0), (0, 0, False))
_flat = sorted(r['이름'] for r in rows if r['움직임'] == 0)
print(f"       지금 데이터에서 움직이지 않는 상수 {len(_flat)}종: {' · '.join(_flat) or '없음'}")
print("       (갈아끼우기는 먹는다 — 위 탐침으로 확인. 지금 값이 경계에서 멀다는 뜻이다.)")
# ★ 상수를 되돌려 놓았는가 — 안 되돌리면 이 층 뒤에 오는 층이 다른 루브릭으로 돈다.
chk("상수가 원래 값으로 되돌아왔다 (이 층이 뒤 층의 루브릭을 바꾸지 않는다)",
    (rubric.Q_MIN, rubric.Q_MAX, rubric.Y_MIN, rubric.Y_MAX,
     rubric.MATERIALITY, rubric.NI_OI_NORM),
    (75, 105, 330, 400, 0.05, 0.65))
# ★ 현재값으로 계산한 결과가 실제 산출물과 맞는가 — 안 맞으면 이 표가 다른 세계를 재고 있다.
_dump_win = {t for t in DUMPS if t in Q and rubric.window(Q, t)}
_declared = set()
for p in sorted(glob.glob(f'{OUT}/score*_full.json')):
    _declared |= {t for t, v in (json.load(open(p, encoding='utf-8')).get('win_end') or {}).items() if v}
chk("현재 설정으로 만든 TTM 창이 채점 덤프의 창과 같은 종목을 가리킨다 (같은 세계를 재고 있다)",
    sorted(_declared - _dump_win), [])
# ★ 채점 항목 수가 3 미만인 종목이 덤프에 남아 있으면 안 된다 — 3항목 규칙과 이 표의 전제다.
chk("덤프에 3항목 미만 종목이 없다 (있으면 ⑤의 기준선이 틀린 표가 된다)",
    sorted(t for t, n in _n_items.items() if n < hold_rule.MIN_ITEMS), [])

json.dump({'생성': __import__('datetime').date.today().isoformat(),
           '_설명': '루브릭 상수를 흔들었을 때 무엇이 얼마나 움직이는가. 점수를 바꾸지 않는다.',
           '항목': rows},
          open(f'{OUT}/rubric_sensitivity.json', 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)

print("\n" + "=" * 62)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 루브릭 민감도 통과" if NG == 0 else "  ⚠ 확인 필요")
print(f"  상수 {len(rows)}종 · 가장 크게 움직이는 것: "
      f"{max(rows, key=lambda r: r['움직임'])['이름']} (최대 {max(r['움직임'] for r in rows)})")
print(f"  저장: {OUT}/rubric_sensitivity.json")
sys.exit(1 if NG else 0)
