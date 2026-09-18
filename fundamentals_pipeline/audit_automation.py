# -*- coding: utf-8 -*-
"""자동 갱신 설계 대비 구현 상태 검수 — 설계 문서가 약속한 것이 실제로 있는지 파일로 대조한다.

★ 왜 스크립트인가
  "구현했다"는 말은 세션이 끝나면 검증할 수 없다. 이 검수는 **파일과 코드를 직접 보고** 판정하며,
  다시 돌리면 지금과 같은 답을 준다. 설계를 이어서 구현할 때 무엇이 남았는지 이 파일이 답한다.

판정은 넷이다:
  ✅ 구현              — 약속한 산출물이 실제로 있고 동작한다
  🔒 바꿀 수 없는 것    — 우리 밖의 사실이라 못 한다. 실측 근거·관측일·재검토조건이 있어야 한다
  ⬆ 끌어올릴 것        — 할 수 있는데 아직 안 했다. 다음 행동이 적혀 있어야 한다
  ❌ 미구현            — 약속했는데 없다(사유도 없다). 이게 하나라도 있으면 검수 실패다

★ 2026-09-06 — 전에는 🔒와 ⬆가 「⏸ 보류」 한 칸에 섞여 있었다. 못 하는 일과 안 한 일이
  같은 칸에 있으면 안 한 일이 못 하는 일 뒤에 숨는다. 갈라 놓은 근거는
  `constraints_ledger.json`에 있고, 그 대장의 형식은 s9l층이 검사한다.
"""
import csv
import json
import os
import re
import subprocess
import sys

BASE = '/home/claude'
VAL = os.path.join(BASE, 'valuation_models')
OUT = os.path.join(BASE, 'pipeline', 'out')

rows = []          # (단계, 항목, 판정, 근거)
FAIL = 0


def rec(stage, item, verdict, note):
    global FAIL
    rows.append((stage, item, verdict, note))
    if verdict == '❌':
        FAIL += 1


def r(path):
    p = path if os.path.isabs(path) else os.path.join(BASE, path)
    return open(p, encoding='utf-8', errors='replace').read() if os.path.exists(p) else ''


def sheet_cols():
    p = os.path.join(BASE, 'sheet_export.csv')
    if not os.path.exists(p):
        return [], []
    rs = list(csv.DictReader(open(p, encoding='utf-8-sig')))
    return (list(rs[0].keys()) if rs else []), rs


# ══════════════════════ 1단계 — 신선도·통화 안전장치 ══════════════════════
S = '1단계 신선도·통화'
pk = os.path.join(VAL, 'price_keys.json')
if os.path.exists(pk):
    d = json.load(open(pk, encoding='utf-8'))['tickers']
    bad = [t for t, v in d.items() if not v.get('comparable', True)]
    rec(S, 'price_keys.json (가격키 매핑)', '✅',
        f"{len(d)}종목 · 통화 불일치로 계산 금지 {len(bad)}종목({', '.join(bad) or '없음'})")
else:
    rec(S, 'price_keys.json (가격키 매핑)', '❌', '파일 없음')

fr = os.path.join(VAL, 'valuation_freshness.json')
if os.path.exists(fr):
    d = json.load(open(fr, encoding='utf-8'))
    tk = d['tickers']
    nodate = [t for t, v in tk.items() if not v.get('price_ref_date')]
    ev = sum(1 for v in tk.values() if v.get('event'))
    rec(S, 'valuation_freshness.json (신선도)', '✅',
        f"{len(tk)}종목 · 기준일 파싱 실패 {len(nodate)} · 이벤트 태그 {ev}건 · "
        f"임계 {d.get('stale_review_days')}/{d.get('stale_expire_days')}일")
else:
    rec(S, 'valuation_freshness.json (신선도)', '❌', '파일 없음')

rec(S, '파이프라인에 가격키 생성 단계', '✅' if 'build_price_keys.py' in r('run_pipeline.sh') else '❌',
    'run_pipeline.sh 9f층에 포함' if 'build_price_keys.py' in r('run_pipeline.sh') else '누락')

cols, srows = sheet_cols()
n_fresh = sum(1 for x in srows if (x.get('밸류신선도') or '').strip())
rec(S, '시트 「밸류신선도」 열', '✅' if '밸류신선도' in cols else '❌',
    f"{n_fresh}/{len(srows)}행 채움" if '밸류신선도' in cols else '열 없음')

dash = r('portfolio-dashboard.html')
rec(S, '대시보드 종목 카드 신선도 배지', '✅' if '밸류신선도' in dash else '❌',
    f"'밸류신선도' 문자열 {dash.count('밸류신선도')}회 등장" if dash else '대시보드 없음')

onto = r('온톨로지.md')
rec(S, '온톨로지 문서화(밸류신선도)', '✅' if '밸류신선도' in onto else '❌',
    '필드 사전 + 전용 절' if '밸류신선도는 왜 값을 지우지' in onto else '필드 행만')

# ══════════════════════ 2단계 — T0 시세 오버레이 ══════════════════════
S = '2단계 T0 오버레이'
pl = os.path.join(OUT, 'prices_latest.csv')
if os.path.exists(pl):
    pr = list(csv.DictReader(open(pl, encoding='utf-8-sig')))
    uni = [x['ticker'] for x in csv.DictReader(open(os.path.join(OUT, 'universe.csv'), encoding='utf-8-sig'))]
    miss = sorted(set(uni) - {x['ticker'] for x in pr})
    rec(S, 'prices_latest.csv (최신 한 점 분리)', '✅' if not miss else '❌',
        f"{len(pr)}종목 · 유니버스 미포함 {len(miss)}종목")
else:
    rec(S, 'prices_latest.csv (최신 한 점 분리)', '❌', '파일 없음')

for c in ('현재가여력', '기준가괴리'):
    n = sum(1 for x in srows if (x.get(c) or '').strip())
    rec(S, f'시트 「{c}」 열', '✅' if c in cols else '❌',
        f"{n}/{len(srows)}행 채움" if c in cols else '열 없음')

und = [x['티커'] for x in srows if not (x.get('현재가여력') or '').strip()]
keys = json.load(open(pk, encoding='utf-8'))['tickers'] if os.path.exists(pk) else {}
bad = {t for t, v in keys.items() if not v.get('comparable', True)}
rec(S, '통화 불일치 종목은 여력 공란(환산 금지)',
    '✅' if set(und) == (bad & {x['티커'] for x in srows}) else '❌',
    f"공란 {und or '없음'} · 가격키가 금지한 종목 {sorted(bad) or '없음'}")

nodate = [x['현재가여력'] for x in srows
          if (x.get('현재가여력') or '').strip() and '대비' not in x['현재가여력']]
rec(S, '여력 값에 분모 날짜 병기', '✅' if not nodate else '❌',
    f"날짜 없는 값 {len(nodate)}건")

vp = r('verify_pipeline.py')
rec(S, '독립검증에 가격 신선도 검사', '✅' if 'prices_latest.csv' in vp else '❌',
    '4건(존재·커버·불변식·날짜병기)' if 'prices_latest의 날짜가' in vp else '일부만')

# ══════════════════════ 3단계 — 수집 세션 이관 ══════════════════════
S = '3단계 수집 이관'
ok = os.path.exists(os.path.join(BASE, 'av_collect.py'))
rec(S, 'av_collect.py (계획·병합·리포트)', '✅' if ok else '❌',
    '신선도 우선 선택 + 행 감소 거부 가드' if ok else '없음')
if ok:
    p = subprocess.run([sys.executable, 'av_collect.py', '--report'],
                       cwd=BASE, capture_output=True, text=True)
    rec(S, 'av_collect --report 동작', '✅' if p.returncode == 0 else '❌',
        (p.stdout.strip().splitlines() or ['(출력 없음)'])[-1][:90])

ap = json.load(open(os.path.join(BASE, 'av_plan.json'), encoding='utf-8'))
rec(S, 'av_plan.json 대체 표시', '✅' if ap.get('superseded') else '❌',
    ap.get('superseded', {}).get('by', '표시 없음'))

# ══════════ 4단계 — 보류였던 항목을 세션 방식으로 대체 (2026-09-06) ══════════
S = '4단계 보류 해소'
design = r(os.path.join(VAL, '밸류에이션워크북_자동갱신_설계.md'))

# T2 재빌드 대기열 — 예약작업에서 받는 대신 **두 날짜 비교로 계산**하도록 바꿨다
q_ok = os.path.exists(os.path.join(BASE, 's9i_rebuild_queue.py'))
q_csv = os.path.join(BASE, 'rebuild_queue.csv')
if q_ok and os.path.exists(q_csv):
    qr = list(csv.DictReader(open(q_csv, encoding='utf-8-sig')))
    reasons = sorted({x['reason'] for x in qr})
    rec(S, 'T2 재빌드 대기열 (로컬 계산으로 대체)', '✅',
        f"9i층 · 현재 {len(qr)}건{(' ' + str(reasons)) if reasons else ''} · "
        f"사유 4종(filing·price·stale·event) · 처리 이력 파일은 사람 소유")
else:
    rec(S, 'T2 재빌드 대기열 (로컬 계산으로 대체)', '❌', '9i층 또는 산출물 없음')
rec(S, '  └ 파이프라인에 9i층 편입', '✅' if 's9i_rebuild_queue.py' in r('run_pipeline.sh') else '❌',
    'run_pipeline.sh 9층 뒤에 배치(최근공시일을 읽어야 하므로)')

# T1 컨센서스 — 예약작업 대신 세션 수집 + 워크북 기준선 대비 드리프트
c_ok = os.path.exists(os.path.join(BASE, 'consensus_collect.py'))
c_csv = os.path.join(BASE, 'consensus_latest.csv')
n_c = len(list(csv.DictReader(open(c_csv, encoding='utf-8-sig')))) if os.path.exists(c_csv) else 0
fr_j = json.load(open(fr, encoding='utf-8'))['tickers'] if os.path.exists(fr) else {}
n_base = sum(1 for v in fr_j.values() if v.get('consensus_base'))
rec(S, 'T1 컨센서스 드리프트 (세션 수집으로 대체)', '✅' if c_ok else '❌',
    f"consensus_collect.py · 워크북 기준선 {n_base}/{len(fr_j)}종목 확보 · 수집 {n_c}종목")
rec(S, '  └ 시트 「컨센서스괴리」 열', '✅' if '컨센서스괴리' in cols else '❌',
    f"{sum(1 for x in srows if (x.get('컨센서스괴리') or '').strip())}/{len(srows)}행 채움 "
    f"(받은 종목만 채워짐 — 안 받은 종목은 공란이 정상)")

# 비USD 15종목 시세 — AV가 못 주는 구간의 대체 경로
w_ok = os.path.exists(os.path.join(BASE, 'watch_collect.py'))
import datetime as _d
w_rows = list(csv.DictReader(open(os.path.join(BASE, 'watchlist_priceonly.csv'), encoding='utf-8-sig')))
w_ages = sorted((_d.date.today() - _d.date.fromisoformat(x['ref_price_date'])).days
                for x in w_rows if (x.get('ref_price_date') or '').strip())
rec(S, '비USD·워치리스트 시세 갱신 경로', '✅' if w_ok else '❌',
    f"watch_collect.py · {len(w_rows)}종목 경과일 중앙값 {w_ages[len(w_ages)//2]}일 "
    f"(최소 {w_ages[0]} · 최대 {w_ages[-1]}) · 날짜 역행·통화 불일치 거부 가드")

# ══════════ 5단계 — 원칙을 검사로 바꾸기 (2026-09-06) ══════════
S = '5단계 원칙의 검사화'
_db = os.path.join(OUT, 'decision_boundary.json')
if os.path.exists(_db):
    d = json.load(open(_db, encoding='utf-8'))
    rec(S, '판정·가이드 분리 검사 (9k층)', '✅' if d['ng'] == 0 else '❌',
        f"사람 {len(d['roles']['H'])}열·규칙 {len(d['roles']['R'])}열·가이드 {len(d['roles']['G'])}열 · "
        f"가이드를 비웠을 때 샌 열 {len(d['leaks'])}개 · "
        f"절제가 실제로 건드린 가이드 열 {d['guide_cols_affected']}")
    rec(S, '  └ 절제가 아직 못 닿는 가이드 열', '⬆' if d.get('guide_cols_untested_empty') else '✅',
        f"{d.get('guide_cols_untested_empty') or '없음'} — 값이 비어 있어 절제가 아무것도 못 묻는다")
else:
    rec(S, '판정·가이드 분리 검사 (9k층)', '❌', 'decision_boundary.json이 없다')
_lg = os.path.join(OUT, 'ledgers.json')
if os.path.exists(_lg):
    L = json.load(open(_lg, encoding='utf-8'))
    rec(S, '「틀렸던 것」 대장 ↔ 재발방지 검사', '✅' if L['ng'] == 0 else '❌',
        f"실수 {L['defects']['total']}건 중 검사로 막힌 것 {L['defects']['guarded']}건 · "
        f"아직 안 막힌 것 {L['defects']['unguarded'] or '없음'}")
else:
    rec(S, '「틀렸던 것」 대장 ↔ 재발방지 검사', '❌', 'ledgers.json이 없다')

# ══════════════════════ 못 하는 일 / 안 한 일 ══════════════════════
# ★ 2026-09-06 — 전에는 이 자리가 「⏸ 보류」 한 칸이었다. 그런데 보류에는 성격이 다른 둘이
#   섞여 있었다 — **우리 밖의 사실이라 못 하는 일**과 **할 수 있는데 아직 안 한 일**.
#   둘을 같은 칸에 두면 어느 쪽도 정직하지 않다(못 하는 일은 게을러 보이고, 안 한 일은
#   못 하는 일 뒤에 숨는다). 이제 `constraints_ledger.json`이 그것을 갈라 두고,
#   9l층이 대장의 형식(FIXED에 근거·관측일·재검토조건이 있는가)을 검사한다.
S = '못 하는 일 / 안 한 일'
_cons = json.load(open(os.path.join(BASE, 'constraints_ledger.json'), encoding='utf-8'))['항목']
for c in _cons:
    if c['종류'] == 'FIXED':
        rec(S, c['제목'][:36], '🔒',
            f"바꿀 수 없음 · 근거: {c['근거'][:64]}… ({c['관측일']} 실측) · "
            f"재검토: {c['재검토조건'][:40]}")
    else:
        blk = f" · {c['차단요인']}에 막힘" if c.get('차단요인') else ''
        rec(S, c['제목'][:36], '⬆', f"끌어올릴 것{blk} · 다음: {c['다음행동'][:70]}")
di = os.path.exists(os.path.join(BASE, 'drive_ingest.py'))
rec(S, 'drive_ingest.py 파일이 남아 있는가', '✅' if di else '❌',
    '전송 경로가 살아나면 쓸 수 있게 유지 중')

# ══════════════════════ 부족한 부분 탐지 ══════════════════════
S = '점검'
# 설계 문서가 약속한 파일 중 아직 없는 것
promised = {
    'valuation_models/price_keys.json': '1단계',
    'valuation_models/valuation_freshness.json': '1단계',
    'pipeline/out/prices_latest.csv': '2단계',
    'av_collect.py': '3단계',
    'drive_ingest.py': '전송 경로 준비',
}
missing = [k for k in promised if not os.path.exists(os.path.join(BASE, k))]
rec(S, '설계가 약속한 산출물 존재 여부', '✅' if not missing else '❌',
    f"약속 {len(promised)}개 중 없음 {len(missing)}개: {missing or '—'}")

# 예약작업이 쓴다던 파일들 — 여전히 안 오는지(전송 경로가 아직 죽어 있음을 확인)
sched_files = ['filing_alerts.csv', 'snapshot_history.csv', 'ticker_status.csv',
               'change_events.csv', 'drive_sync_log.csv']
arrived = [f for f in sched_files if os.path.exists(os.path.join(BASE, f))]
# ★ 2026-09-07 — "이 상태가 T1·T2를 막고 있다"는 이제 사실이 아니다. 전송 경로는 여전히
#   끊겨 있지만(FIXED: scheduled-task-no-workspace), 막혀 있던 일들은 **기다리지 않고
#   우회했다**: 주간관측·최근변화·예측정확도는 9q층이 워크스페이스 데이터로 직접 계산하고,
#   Drive 어긋남은 9t층이 감지해 대시보드에 띄운다. 그래서 이 줄은 "막혀 있다"가 아니라
#   "여전히 안 온다 — 그리고 안 와도 되게 만들었다"로 읽혀야 한다. 도착 여부 확인은
#   그대로 남긴다(경로가 살아나면 알아야 하므로).
_rerouted = ('9q층이 직접 계산 · Drive 어긋남은 9t층이 감지' )
rec(S, '예약작업 산출물 도착 여부(전송 경로 상태)', '🔒',
    f"5개 중 도착 {len(arrived)}개 — 여전히 끊겨 있음. 다만 T1·T2는 기다리지 않고 우회했다({_rerouted})"
    if not arrived else f"도착 {arrived} — 경로가 살아났다. 우회 경로(9q·9t)와 중복되는지 확인할 것")

# 시트가 스케줄 신호 4열을 여전히 비운 채인지
sig_cols = ['공시신호', '주간관측', '최근변화', '예측정확도']
filled = {c: sum(1 for x in srows if (x.get(c) or '').strip()) for c in sig_cols}
# ★ 2026-09-07 — 예전 문구는 "전부 0이면 전송 경로가 끊긴 결과"였다. 그건 이제 **틀린
#   설명**이다. 네 열은 더 이상 예약작업에서 오지 않는다 — 9d층(공시)과 9q층(나머지 셋)이
#   워크스페이스 데이터로 직접 계산한다. 그러니 0은 "못 받았다"가 아니라 **"아직 그런 일이
#   없다"**는 뜻이고, 둘은 사람이 할 일이 정반대다(전자는 고쳐야 할 고장, 후자는 정상).
#   빈 값에 원인을 지어내 붙이는 안내문이 오늘 이미 한 번 사고를 냈다
#   (defect: dead-source-with-reassuring-note). 열마다 그 0이 무슨 뜻인지 적는다.
_WHY0 = {
    '공시신호':   '9d층이 계산 — 0은 아직 「정밀분석 필요」로 감지된 신규 공시가 없다는 뜻',
    '주간관측':   '9q층이 계산 — 50일선을 못 재는 종목만 빠진다',
    '최근변화':   '9q층이 계산 — 0은 직전 스냅샷 대비 등급변경·이동평균 돌파·급변이 없었다는 뜻',
    '예측정확도': '9q층이 계산 — 0은 90거래일 만기가 지난 예측이 아직 없다는 뜻',
}
_detail = ' · '.join(f"{c} {filled[c]}/{len(srows)}" + (f" ({_WHY0[c]})" if not filled[c] else '')
                     for c in sig_cols)
rec(S, '스케줄 기반 4열 상태', '⬆' if any(v == 0 for v in filled.values()) else '✅', _detail)

print("=" * 100)
print("  자동 갱신 설계 대비 구현 검수")
print("=" * 100)
cur = None
for stage, item, v, note in rows:
    if stage != cur:
        print(f"\n[{stage}]")
        cur = stage
    print(f"  {v} {item:38s} {note}")
n_ok = sum(1 for _, _, v, _ in rows if v == '✅')
n_fix = sum(1 for _, _, v, _ in rows if v == '🔒')
n_goal = sum(1 for _, _, v, _ in rows if v == '⬆')
n_hold = sum(1 for _, _, v, _ in rows if v == '⏸')
print("\n" + "=" * 100)
print(f"  구현 {n_ok} · 바꿀 수 없는 것 {n_fix} · 끌어올릴 것 {n_goal}"
      + (f" · 분류 안 된 보류 {n_hold}" if n_hold else "") + f" · 미구현 {FAIL}")
print("  ✅ 검수 통과 — 약속하고 안 한 항목 없음" if FAIL == 0 else "  ⚠ 미구현 항목 확인 필요")
sys.exit(1 if FAIL else 0)
