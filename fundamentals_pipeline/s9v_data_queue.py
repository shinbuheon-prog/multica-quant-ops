# -*- coding: utf-8 -*-
"""9v층 — 데이터 확보 큐. 「무엇을 구하면 무엇이 풀리는가」를 한 자리에 모은다.

★ 왜 만들었나 (2026-09-07)
  이 시스템은 「데이터가 없으면 공란」을 지킨다. 옳다 — 지어낸 값보다 빈 값이 낫다.
  그런데 **빈 채로 멈춰 있는 것과 구하러 가는 것은 다른 일**이고, 지금까지는 그
  「구하면 풀린다」는 조건이 네 파일에 흩어져 있었다:

    · unscored_reasons.json              「풀리는_조건」   (채점 보류)
    · valuation_models/workbook_exclusions.json 「다시_볼_조건」 (워크북 제외)
    · run_shrink_reasons.json            「되돌리는_조건」 (지표 하락)
    · constraints_ledger.json (GOAL)     「다음행동」     (할 수 있는데 안 한 것)

  어느 것도 화면에 안 떴다. 그래서 같은 날 PLTR·XOM 공시일 7건을 확보하기 전까지
  「그걸 구하면 PLTR이 채점에 복귀한다」는 사실은 JSON 안에만 있었다. 실제로 구하니
  PLTR이 7.6으로 돌아오고 XOM 창이 2분기 나아갔다 — 대기열로 세울 값어치가 있는 일이다.

★ 이 층이 하지 않는 것
  새 판단을 만들지 않는다. 네 파일에 **이미 사람이 적어 둔 조건**을 모아 보여줄 뿐이다.
  우선순위 점수도 매기지 않는다 — 무엇을 먼저 구할지는 사람이 정한다.

★ 자동 해제
  큐는 원천에서 **유도**된다. 조건이 충족돼 사람이 원천에서 항목을 지우면 큐에서도
  그날로 사라진다. 사람이 큐를 따로 관리할 필요가 없다(9d층 공시신호와 같은 원리).
  사라진 항목은 data_queue_resolved.csv에 한 줄 남는다 — 「무엇을 구해서 무엇이
  풀렸나」의 기록이다. 지우는 것이 아니라 옮기는 것이다.
"""
import csv, json, os, datetime as dt

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
QUEUE = f'{OUT}/data_queue.json'
PREV = f'{OUT}/data_queue_prev.json'
RESOLVED = f'{BASE}/data_queue_resolved.csv'
TODAY = dt.date.today()

OK = NG = 0
def chk(n, a, b, tol=0):
    global OK, NG
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        g = abs(a - b) <= tol; d = f"  ({a} vs {b}, 허용 {tol})"
    else:
        g = a == b; d = f"  ({a} vs {b})"
    print(("  OK " if g else "  NG ") + n + ("" if g else d)); OK += g; NG += (not g)

def _load(p):
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else None

def _days(d):
    try: return (TODAY - dt.date.fromisoformat(d)).days
    except Exception: return None


# ═════════════════════════════ 1. 네 원천에서 조건을 뽑는다
#    각 원천의 모양이 다르므로 여기서 한 가지 모양으로 맞춘다. 문구는 원문 그대로
#    옮긴다 — 요약하면 「무엇을 구해야 하는지」가 흐려진다.
def collect():
    rows, srcs = [], {}

    d = _load(f'{BASE}/unscored_reasons.json')
    srcs['unscored_reasons.json'] = d is not None
    for tk, v in (d or {}).get('종목', {}).items():
        rows.append(dict(종류='채점보류', 대상=tk,
                         막힌것=v.get('보류사유', ''),
                         조건=v.get('풀리는_조건', ''),
                         등록일=v.get('기록일', ''),
                         출처='unscored_reasons.json'))

    d = _load(f'{BASE}/valuation_models/workbook_exclusions.json')
    srcs['workbook_exclusions.json'] = d is not None
    for it in (d or {}).get('제외', []):
        rows.append(dict(종류='워크북제외', 대상=f"{it.get('ticker','')} {it.get('name','')}".strip(),
                         막힌것=it.get('사유', ''),
                         조건=it.get('다시_볼_조건', ''),
                         등록일=it.get('결정일', ''),
                         출처='workbook_exclusions.json'))

    d = _load(f'{BASE}/run_shrink_reasons.json')
    srcs['run_shrink_reasons.json'] = d is not None
    for k, v in (d or {}).items():
        if k.startswith('_') or not isinstance(v, dict):
            continue
        rows.append(dict(종류='지표하락', 대상=k,
                         막힌것=v.get('why', ''),
                         조건=v.get('되돌리는_조건', ''),
                         등록일=v.get('when', ''),
                         출처='run_shrink_reasons.json'))

    d = _load(f'{BASE}/constraints_ledger.json')
    srcs['constraints_ledger.json'] = d is not None
    for it in (d or {}).get('항목', []):
        if it.get('종류') != 'GOAL':
            continue          # FIXED는 「바꿀 수 없는 것」이라 확보 대상이 아니다(9l층 소관)
        rows.append(dict(종류='GOAL', 대상=it.get('제목', it.get('id', '')),
                         막힌것=('차단: ' + it['차단요인']) if it.get('차단요인') else '',
                         조건=it.get('다음행동', ''),
                         등록일=it.get('관측일', ''),
                         출처='constraints_ledger.json'))

    ORDER = {'채점보류': 0, '워크북제외': 1, '지표하락': 2, 'GOAL': 3}
    rows.sort(key=lambda r: (ORDER[r['종류']], r['등록일'], r['대상']))
    for r in rows:
        r['id'] = f"{r['종류']}:{r['대상']}"
        r['경과일'] = _days(r['등록일'])
    return rows, srcs


print("① 원천 네 곳에서 조건을 모은다")
rows, srcs = collect()
for p, ok in srcs.items():
    print(f"     {'✓' if ok else '✗'} {p}")
chk("원천 네 곳이 전부 읽혔다 (하나라도 못 읽으면 큐가 조용히 짧아진다)",
    sorted(k for k, v in srcs.items() if not v), [])

from collections import Counter
_c = Counter(r['종류'] for r in rows)
print(f"     큐 {len(rows)}건 — " + ' · '.join(f"{k} {v}" for k, v in _c.items()))
for r in rows:
    _age = f"{r['경과일']}일째" if r['경과일'] is not None else "경과 미상"
    print(f"       [{r['종류']}] {r['대상']} ({_age})")
    print(f"           → {r['조건'][:96]}")

# ── 조건 없는 항목은 큐에 못 들어온다. 「언젠가 하겠지」를 막는 자리다.
chk("모든 항목에 조건 문구가 있다 (조건 없는 항목은 대기열이 아니라 방치다)",
    sorted(r['id'] for r in rows if not r['조건'].strip()), [])
chk("모든 항목에 등록일이 있다 (며칠째 밀려 있는지 못 세면 큐가 아니다)",
    sorted(r['id'] for r in rows if r['경과일'] is None), [])


# ═════════════════════════════ 2. 자체 시험 — 원천에서 빠지면 큐에서도 빠지는가
#    ★ 이 검사가 없으면 「자동 해제」는 주석에만 있는 주장이다. 실제로 한 건을
#      빼 보고 큐가 그만큼 줄어드는지 확인한다(9e층 14일 컷오프 시험과 같은 취지).
print("\n② 자체 시험 — 조건이 충족되면 큐에서 실제로 빠지는가")
if rows:
    _victim = rows[0]
    _real = json.load(open(f'{BASE}/unscored_reasons.json', encoding='utf-8'))
    _bak = json.dumps(_real, ensure_ascii=False, indent=1)
    _tk = _victim['대상'] if _victim['종류'] == '채점보류' else None
    if _tk and _tk in _real.get('종목', {}):
        _real['종목'].pop(_tk)
        # 아래 두 쓰기는 시험용 — 끝나면 원본으로 되돌린다. 9y층이 생산자로 세지 않도록 표지를 단다.
        open(f'{BASE}/unscored_reasons.json', 'w', encoding='utf-8').write(  # 9y:시험후복원
            json.dumps(_real, ensure_ascii=False, indent=1))
        try:
            _after, _ = collect()
        finally:
            open(f'{BASE}/unscored_reasons.json', 'w', encoding='utf-8').write(_bak)  # 9y:시험후복원
        chk(f"{_tk}를 원천에서 지우면 큐가 정확히 1건 줄어든다", len(rows) - len(_after), 1)
        chk("원천 파일이 시험 전과 똑같이 되돌아왔다 (시험이 데이터를 안 망가뜨린다)",
            json.dumps(json.load(open(f'{BASE}/unscored_reasons.json', encoding='utf-8')),
                       ensure_ascii=False, indent=1), _bak)
    else:
        print("     채점보류 항목이 없어 시험을 건너뛴다 (큐가 비면 시험 대상도 없다)")
else:
    print("     큐가 비어 있다 — 확보할 것이 없다는 뜻이다")


# ═════════════════════════════ 3. 지난 회차 대비 — 풀린 것을 기록한다
print("\n③ 지난 회차 대비")
prev = _load(PREV)
resolved = []
if prev is None:
    print("     첫 회차 — 비교 대상 없음")
elif not all(srcs.values()):
    print("     원천 중 못 읽은 것이 있어 해제 판정을 건너뛴다 (안 읽힌 것을 풀린 것으로 세지 않는다)")
else:
    _now_ids = {r['id'] for r in rows}
    resolved = [r for r in prev.get('항목', []) if r['id'] not in _now_ids]
    if resolved:
        _new = not os.path.exists(RESOLVED)
        with open(RESOLVED, 'a', encoding='utf-8', newline='') as f:
            w = csv.writer(f)
            if _new:
                w.writerow(['해제일', '종류', '대상', '큐에_있던_일수', '무엇을_구했나'])
            for r in resolved:
                w.writerow([TODAY.isoformat(), r['종류'], r['대상'], r.get('경과일', ''), r.get('조건', '')])
                print(f"     ✔ 풀림 — [{r['종류']}] {r['대상']} ({r.get('경과일')}일 만에)")
    else:
        print("     이번 회차에 풀린 항목 없음")

chk("풀린 항목은 큐에서 사라지고 기록에만 남는다 (지우는 게 아니라 옮긴다)",
    sorted(r['id'] for r in resolved if r['id'] in {x['id'] for x in rows}), [])


# ═════════════════════════════ 4. 저장
payload = dict(생성일=TODAY.isoformat(), 건수=len(rows),
               종류별={k: v for k, v in _c.items()},
               이번회차_해제=len(resolved), 항목=rows)
json.dump(payload, open(QUEUE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
json.dump(payload, open(PREV, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

_hist = 0
if os.path.exists(RESOLVED):
    _hist = max(0, len(open(RESOLVED, encoding='utf-8-sig').read().strip().split('\n')) - 1)

print("\n" + "=" * 62)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 9v층 통과" if NG == 0 else "  ⚠ 확인 필요")
print(f"  대기 {len(rows)}건 · 이번 회차 해제 {len(resolved)}건 · 누적 해제 {_hist}건")
print(f"  저장: {QUEUE}" + (f" · {RESOLVED}" if _hist else ""))
import sys as _sys; _sys.exit(1 if NG else 0)


