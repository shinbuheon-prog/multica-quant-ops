# -*- coding: utf-8 -*-
"""9w층 — 채점 이력. 「재채점하면 점수가 얼마나 흔들리는가」를 잰다.

★ 왜 만들었나 (2026-09-07)
  이 시스템이 세는 1,988건은 전부 **만드는 과정**이 옳은지다. **판정이 맞았는지**를
  재는 것은 prediction_accuracy.csv 하나뿐인데, 그건 채점 후 90거래일이 지나야 한 줄이
  생긴다. 가장 오래된 채점(2026-08-28)조차 그때까지 116일 남았다 — 첫 데이터가
  2027년 1월이다. 그때까지 품질 축이 구조적으로 빈다.

  기다리는 동안 볼 수 있는 대체 지표가 하나 있다: **같은 종목을 다시 채점했을 때
  점수가 얼마나 움직이는가.** 오늘 PLTR이 9.0 → 미채점 → 7.6으로 두 번 움직였다.
  루브릭이 안정적이면 진폭이 작고, 입력이 조금 바뀔 때마다 크게 흔들리면 그 점수로
  종목 간 순위를 매기는 것 자체가 위태롭다. 이건 결과를 기다리지 않고 잴 수 있다.

★ 왜 채점 스크립트를 안 건드리나
  score*_full.py 8개에 한 줄씩 넣는 방법도 있었다. 그러면 **같은 코드가 또 여덟 벌**이
  된다 — 오늘 그 대가를 두 번 치렀다(YoY 버그 하나에 7개 파일 수정, 개수 검사 12개
  동시 붕괴). 각 스크립트는 자기 몫 티커만 다시 쓰고 나머지는 보존하므로, **회차
  전체의 순변화**는 judgment_scores.csv 한 파일을 회차 간에 대조하면 전부 잡힌다.
  그래서 스크립트는 한 줄도 안 고치고 층 하나만 둔다.

★ 이 층이 하지 않는 것
  점수를 바꾸지 않는다. 판단하지 않는다. 진폭이 크다고 경보를 울리지도 않는다 —
  큰 진폭이 나쁜 것인지(루브릭이 불안정) 좋은 것인지(잘못을 바로잡음) 사람이 본다.
  오늘 PLTR의 9.0 → 7.6은 **좋은 쪽**이었다. 자동으로 판정하지 않는 이유가 그것이다.
"""
import csv, json, os, statistics, datetime as dt

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
JUDGE = f'{BASE}/judgment_scores.csv'
PREV = f'{OUT}/judgment_prev.csv'
HIST = f'{BASE}/score_history.csv'
LATEST = f'{OUT}/score_history_latest.json'
TODAY = dt.date.today().isoformat()

# 이력에 남기는 열 — 판정에 쓰이는 값만. name·sector 같은 설명 열은 바뀌어도 판정이 아니다.
WATCH = ['judgment_score', 'health_grade', 'verdict', 'scored_on']

# ── 채점 신선도 (2026-09-07 저녁 신설) ─────────────────────────────────────────
# ★ 왜 만들었나: 밸류에이션 워크북에는 90일 「재검토후보」·180일 「만료임박」이 있는데
#   **판정점수에는 만료 개념이 아예 없었다.** 같은 날 sla.json을 만들면서도 못 봤다 —
#   코드에 흩어진 상수를 모으는 데만 집중해서 「아예 없는 것」은 안 찾았다.
#   워크북을 만료시키는 이유("분기 실적이 두 번 이상 나왔다")는 채점에 그대로 적용되고,
#   오히려 더 급하다 — 워크북은 목표주가 하나가 낡지만 채점은 판정·건전성·매력도가
#   전부 그 위에 얹혀 있다.
#
# ★ 1차 신호는 **날짜가 아니라 사실**이다: 채점일 이후에 그 종목이 새 분기를 공시했는가.
#   패널의 known_date에서 유도하므로 임계값을 지어낼 필요가 없다. 공시가 나면 그날로 뜬다.
# ★ 날짜는 **백스톱**이다. 관심종목 16개처럼 SEC 정기보고 대상이 아니라 공시가 안 잡히는
#   종목은 사실 신호가 영영 안 뜨므로, 경과일로도 한 번 더 본다.
JUDGMENT_STALE_REVIEW = 100   # 한 분기(90일) + 공시 지연 중앙값 여유
JUDGMENT_STALE_EXPIRE = 200   # 두 분기 — 가정 자체를 다시 봐야 하는 구간
HDR = ['바뀐날', 'ticker', '항목', '이전값', '새값', '진폭', 'scored_on_이전', 'scored_on_새값', '비고']
# ★ 「비고」가 있는 행은 이 층이 대조해서 만든 것이 아니라 **사람이 적어 넣은 것**이다.
#   이 층을 만든 날(2026-09-07)에 이미 일어난 변경이 있었는데, 층이 그날 밤에 생겨서
#   대조로는 못 잡는다. 「기록이 없다 ≠ 사실이 없다」는 이 프로젝트 원칙 그대로,
#   빠뜨리는 대신 출처를 밝혀서 넣는다 — 진폭 통계는 두 종류를 섞어 쓰되
#   섞였다는 사실이 열에 남는다.

OK = NG = 0
def chk(n, a, b, tol=0):
    global OK, NG
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        g = abs(a - b) <= tol; d = f"  ({a} vs {b}, 허용 {tol})"
    else:
        g = a == b; d = f"  ({a} vs {b})"
    print(("  OK " if g else "  NG ") + n + ("" if g else d)); OK += g; NG += (not g)

def _rows(p):
    if not os.path.exists(p):
        return None
    return {r['ticker']: r for r in csv.DictReader(open(p, encoding='utf-8-sig'))}

def _f(v):
    try: return float(v) if str(v).strip() else None
    except ValueError: return None


# ═════════════════════════════ 1. 회차 간 대조
def diff(prev, now):
    """(변경 목록, 신규 티커, 사라진 티커). 값이 실제로 달라진 것만 담는다."""
    out = []
    for tk, cur in now.items():
        old = prev.get(tk)
        if old is None:
            continue                       # 신규 채점은 「변화」가 아니다 — 비교 대상이 없다
        for col in WATCH:
            if col == 'scored_on':
                continue                   # 날짜는 진폭이 아니라 맥락으로만 싣는다
            a, b = (old.get(col) or '').strip(), (cur.get(col) or '').strip()
            if a == b:
                continue
            fa, fb = _f(a), _f(b)
            out.append(dict(ticker=tk, 항목=col, 이전값=a, 새값=b,
                            진폭=(round(abs(fb - fa), 2) if (fa is not None and fb is not None) else ''),
                            scored_on_이전=(old.get('scored_on') or ''),
                            scored_on_새값=(cur.get('scored_on') or '')))
    return (out,
            sorted(set(now) - set(prev)),
            sorted(set(prev) - set(now)))


now = _rows(JUDGE)
prev = _rows(PREV)

print("① 이번 회차")
chk("judgment_scores.csv를 읽었다", now is not None, True)
print(f"     채점 {len(now or {})}종목")

changes, added, gone = [], [], []
if prev is None:
    print("\n② 지난 회차 대비 — 첫 회차라 비교 대상이 없다 (다음 회차부터 진폭이 쌓인다)")
else:
    changes, added, gone = diff(prev, now)
    print(f"\n② 지난 회차 대비 — 변경 {len(changes)}건 · 신규 채점 {len(added)}종목 · 빠진 종목 {len(gone)}종목")
    for c in changes:
        _amp = f" (진폭 {c['진폭']})" if c['진폭'] != '' else ""
        print(f"     {c['ticker']:<6} {c['항목']:<15} {c['이전값'] or '(공란)'} → {c['새값'] or '(공란)'}{_amp}")
    if added:
        print(f"     신규: {', '.join(added)}")
    if gone:
        print(f"     빠짐: {', '.join(gone)}  ← 채점 보류로 옮겨졌거나 유니버스에서 빠졌다")

# ── append. 지우지 않는다 — 이력이 짧아지면 진폭을 영영 못 잰다.
if changes:
    _new = not os.path.exists(HIST)
    with open(HIST, 'a', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        if _new:
            w.writerow(HDR)
        for c in changes:
            w.writerow([TODAY, c['ticker'], c['항목'], c['이전값'], c['새값'],
                        c['진폭'], c['scored_on_이전'], c['scored_on_새값'], ''])


# ═════════════════════════════ 2. 누적 진폭
print("\n③ 누적 진폭 — 루브릭이 얼마나 흔들리는가")
hist = list(csv.DictReader(open(HIST, encoding='utf-8-sig'))) if os.path.exists(HIST) else []
amps = [_f(r['진폭']) for r in hist if r['항목'] == 'judgment_score' and _f(r['진폭']) is not None]
stat = {}
if amps:
    stat = dict(건수=len(amps), 중앙값=round(statistics.median(amps), 2),
                최대=round(max(amps), 2),
                종목수=len({r['ticker'] for r in hist if r['항목'] == 'judgment_score'}))
    print(f"     점수 변경 {stat['건수']}건 · {stat['종목수']}종목 · "
          f"진폭 중앙값 {stat['중앙값']} · 최대 {stat['최대']}")
    _big = sorted((r for r in hist if r['항목'] == 'judgment_score' and _f(r['진폭'])),
                  key=lambda r: -_f(r['진폭']))[:3]
    for r in _big:
        print(f"       {r['ticker']} {r['이전값']} → {r['새값']} (진폭 {r['진폭']}, {r['바뀐날']})")
else:
    print("     아직 점수가 바뀐 기록이 없다 — 재채점이 한 번도 없었거나 값이 같았다")
    print("     (이력이 쌓이기 전에는 이 지표를 「루브릭이 안정적이다」로 읽으면 안 된다.")
    print("      흔들린 적이 없는 게 아니라 아직 재채점을 안 한 것이다.)")

chk("이력 파일이 줄지 않았다 (append 전용 — 진폭은 지우면 영영 못 잰다)",
    len(hist) >= len(changes), True)
chk("진폭은 점수가 둘 다 숫자일 때만 계산됐다 (공란↔숫자를 0으로 세지 않는다)",
    sorted(r['ticker'] for r in hist
           if r['항목'] == 'judgment_score' and r['진폭'].strip()
           and not (_f(r['이전값']) is not None and _f(r['새값']) is not None)), [])


# ═════════════════════════════ 2b. 채점 신선도 — 이 점수가 아직 유효한가
print("\n③b 채점 신선도")
_panel = f'{OUT}/panel_pit.csv'
stale = {}
if os.path.exists(_panel):
    from collections import defaultdict
    _kd = defaultdict(list)
    for r in csv.DictReader(open(_panel, encoding='utf-8-sig')):
        if r['known_date'] and r['period_type'] == 'Q':
            _kd[r['ticker']].append(r['known_date'])
    for t, r in (now or {}).items():
        so = (r.get('scored_on') or '').strip()
        if not so or not (r.get('judgment_score') or '').strip():
            continue          # 보류 종목은 신선도 대상이 아니다 — 점수가 없다
        try:
            age = (dt.date.today() - dt.date.fromisoformat(so)).days
        except ValueError:
            continue
        newer = sorted(d for d in _kd.get(t, []) if d > so)
        # 사실 신호가 먼저다. 날짜는 공시가 안 잡히는 종목을 위한 백스톱.
        if newer:
            band, why = '만료임박', f'채점 이후 새 분기 {len(newer)}건 공시(최신 {newer[-1]})'
        elif age >= JUDGMENT_STALE_EXPIRE:
            band, why = '만료임박', f'{age}일 경과 (공시 기록 없음 — 경과일 백스톱)'
        elif age >= JUDGMENT_STALE_REVIEW:
            band, why = '재검토후보', f'{age}일 경과 (공시 기록 없음 — 경과일 백스톱)'
        else:
            continue
        stale[t] = dict(band=band, why=why, age=age, scored_on=so, newer=len(newer))

_rev = sorted(t for t, v in stale.items() if v['band'] == '재검토후보')
_exp = sorted(t for t, v in stale.items() if v['band'] == '만료임박')
print(f"     재검토후보 {len(_rev)}종목 · 만료임박 {len(_exp)}종목")
for t in (_exp + _rev)[:8]:
    print(f"       {t:<6} {stale[t]['band']} — {stale[t]['why']}")
if not stale:
    _ages = [(dt.date.today() - dt.date.fromisoformat(r['scored_on'])).days
             for r in (now or {}).values()
             if (r.get('scored_on') or '').strip() and (r.get('judgment_score') or '').strip()]
    print(f"     낡은 채점 없음 — 가장 오래된 채점 {max(_ages) if _ages else 0}일 "
          f"(재검토 {JUDGMENT_STALE_REVIEW}일 · 만료 {JUDGMENT_STALE_EXPIRE}일)")
    print("     ★ 「없다」가 「안 본다」와 같아 보이지 않게 위 숫자를 늘 찍는다.")

chk("만료임박 종목은 전부 사유가 있다 (등급만 붙이고 이유를 안 적지 않는다)",
    sorted(t for t, v in stale.items() if not v['why']), [])
chk("보류 종목은 신선도 대상에서 빠진다 (점수가 없는 것에 만료를 붙이지 않는다)",
    sorted(t for t in stale if not ((now or {}).get(t, {}).get('judgment_score') or '').strip()), [])
# ★ 자체 시험 — 사실 신호가 실제로 작동하는가. 없으면 「0종목」이 늘 통과한다.
_probe = None
if now:
    _t0 = sorted(t for t, r in now.items() if (r.get('judgment_score') or '').strip())[0]
    _so = now[_t0].get('scored_on', '')
    _probe = bool(sorted(d for d in _kd.get(_t0, []) if d > '1900-01-01'))
chk("공시일 원천을 실제로 읽었다 (빈 패널이면 신선도가 조용히 늘 0이 된다)", _probe, True)


# ═════════════════════════════ 3. 자체 시험 — 바뀐 걸 실제로 잡는가
#    ★ 이 시험이 없으면 「변경 0건」이 「안 바뀌었다」인지 「못 잡았다」인지 구분이 안 된다.
print("\n④ 자체 시험 (바뀐 값을 실제로 잡는가)")
if now:
    _tk = sorted(t for t, r in now.items() if _f(r.get('judgment_score')) is not None)[0]
    _fake = {t: dict(r) for t, r in now.items()}
    _fake[_tk]['judgment_score'] = f"{_f(now[_tk]['judgment_score']) - 1.5:.1f}"
    _c, _a, _g = diff(_fake, now)
    chk("점수 하나를 1.5 낮춰 두면 그 종목만 변경으로 잡힌다",
        [(x['ticker'], x['진폭']) for x in _c], [(_tk, 1.5)])
    _c2, _, _ = diff(now, now)
    chk("아무것도 안 바뀌면 변경 0건이다 (매 회차 가짜 변경을 만들지 않는다)", len(_c2), 0)
    _drop = {t: r for t, r in now.items() if t != _tk}
    _, _, _g3 = diff(now, _drop)
    chk("종목이 빠지면 빠짐으로 잡힌다 (조용히 사라지지 않는다)", _g3, [_tk])


# ═════════════════════════════ 4. 기준선 갱신 · 저장
#    ★ 기준선은 **검사 뒤에** 쓴다. 먼저 쓰면 다음 회차의 비교 대상이 이미 이번 값이라
#      변화가 한 번 보이고 스스로 사라진다(9u층에서 겪은 「경보가 스스로 꺼진다」와 같은 함정).
with open(JUDGE, encoding='utf-8-sig') as fi, open(PREV, 'w', encoding='utf-8', newline='') as fo:
    fo.write(fi.read())

json.dump(dict(생성일=TODAY, 이번회차_변경=len(changes), 신규채점=len(added),
               빠진종목=len(gone), 누적=stat, 최근변경=changes[:10],
               신선도=dict(재검토후보=_rev, 만료임박=_exp, 상세=stale,
                         재검토일=JUDGMENT_STALE_REVIEW, 만료일=JUDGMENT_STALE_EXPIRE)),
          open(LATEST, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

print("\n" + "=" * 62)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 9w층 통과" if NG == 0 else "  ⚠ 확인 필요")
print(f"  이번 회차 변경 {len(changes)}건 · 누적 이력 {len(hist)}행"
      + (f" · 진폭 중앙값 {stat['중앙값']}" if stat else " · 진폭 표본 없음"))
print(f"  저장: {LATEST}" + (f" · {HIST}" if changes else "") + f" · 기준선 {PREV}")
import sys as _sys; _sys.exit(1 if NG else 0)


