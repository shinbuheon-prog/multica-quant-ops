# -*- coding: utf-8 -*-
"""9ai층 — NBIM(노르웨이 국부펀드) ESG 제외목록 관찰 신호.

★ 왜 만들었나 (2026-09-08)
  사용자가 'Who Cares Wins'(2004, UNGC — ESG라는 말을 처음 쓴 보고서) PDF와 MSCI·NBIM 링크를
  올리고 "AI투자시스템에 차용"을 요청. AskUserQuestion으로 확인한 결과 "관심종목에 ESG 관찰
  열 1개 추가(권장)"를 선택 — 단, 이후 대조에서 실제로 걸리는 종목(BWXT·LHX, 둘 다 핵무기
  관련 제외)이 관심종목(16개, 가격전용)이 아니라 지표 시트 채점 대상 69개 쪽에 있다는 게
  드러나 다시 확인한 결과 "양쪽 다 추가"로 확정.

★ 새 원점수가 아니다 — 투자점수·판정·건전성등급·코어게이트 어느 것도 이 층이 바꾸지 않는다.
  NBIM의 제외 결정은 이 시스템의 투자 판단이 아니라 **제3자(노르웨이 국부펀드)가 공개적으로
  내린 배제 결정**을 그대로 옮겨 보여줄 뿐이다 — 공시신호·코어게이트와 같은 "표시만, 판단은
  안 만든다" 대우.

★ 데이터 출처 — /home/claude/nbim_exclusion_snapshot_YYYYMMDD.json (ark_holdings_*.json과
  같은 관례: 사람이 아니라 이 시스템이 nbim.no 공식 페이지를 전수 대조해 만든 날짜 스냅샷,
  갱신은 새 날짜 파일을 추가하는 방식 — 옛 스냅샷은 지우지 않는다). 자동 피드가 없으므로
  NBIM_STALE_DAYS(90일, sla.json에도 등록)가 지나면 값을 지우지 않고 ⚠만료만 붙인다 —
  "재대조가 필요하다"는 뜻이지 "제외 사실이 사라졌다"는 뜻이 아니다(과거 제외 결정은 시간이
  지나도 사실이므로 심층분석·ARK편입수와 달리 값 자체는 절대 안 지운다).

★ 스냅샷 파일이 없으면 "아직 한 번도 대조하지 않았다"는 정상 상태다 — 실패로 취급하지 않고
  조용히 건너뛴다(filing_alerts.csv 부재 처리와 동일 원칙, run_pipeline.sh의
  set -euo pipefail을 안 깨야 한다).
"""
import glob
import json
import os
import sys
import datetime as dt

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = f'{BASE}/pipeline/out'
DST = f'{OUT}/nbim_esg_latest.json'

NBIM_STALE_DAYS = 90   # sla.json 'nbim_exclusion' 항목과 반드시 같은 값
TODAY = dt.date.today()

OK = NG = 0
def chk(n, a, b):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a!r} vs {b!r})"))
    OK += g; NG += (not g)


def universe_tickers():
    """지표 시트 69종목 + 관심종목 16종목의 티커 전체 집합 — 스냅샷의 checked_tickers가
    지금 유니버스를 실제로 커버하는지 대조하기 위해서만 쓴다(제외 판정 자체엔 안 쓴다 —
    이 층은 스냅샷에 적힌 결과를 옮길 뿐, 유니버스를 기준으로 새로 판단하지 않는다)."""
    import csv
    u = set()
    p1 = f'{OUT}/universe.csv'
    if os.path.exists(p1):
        u |= {r['ticker'] for r in csv.DictReader(open(p1, encoding='utf-8-sig'))}
    p2 = f'{BASE}/watchlist_priceonly.csv'
    if os.path.exists(p2):
        u |= {r['ticker'] for r in csv.DictReader(open(p2, encoding='utf-8-sig'))}
    return u


print("① NBIM 제외목록 스냅샷 수신 확인")
files = sorted(glob.glob(f'{BASE}/nbim_exclusion_snapshot_*.json'))
if not files:
    print("     nbim_exclusion_snapshot_*.json 없음 — 아직 NBIM 제외목록을 대조한 적이 없다는 뜻이다.")
    print("     정상 상태다 (실패 아님) — 건너뛴다.")
    json.dump({}, open(DST, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print("\n" + "=" * 64)
    print(f"  OK {OK} · NG {NG}")
    print("  ✅ 9ai층 통과 (스냅샷 없음)")
    raise SystemExit(0)

snap_path = files[-1]
snap = json.load(open(snap_path, encoding='utf-8'))
as_of = snap.get('as_of', '')
excluded = snap.get('excluded') or {}
print(f"     최신 스냅샷: {os.path.basename(snap_path)} (조회일 {as_of}) · 제외 {len(excluded)}건")

try:
    age = (TODAY - dt.date.fromisoformat(as_of)).days if as_of else None
except ValueError:
    age = None
is_stale = age is not None and age > NBIM_STALE_DAYS
print(f"     경과 {age if age is not None else '알수없음'}일"
      f"{' — ⚠재대조 필요(NBIM_STALE_DAYS=' + str(NBIM_STALE_DAYS) + '일 초과)' if is_stale else ''}")

print("\n② 유니버스 커버리지 — 스냅샷이 지금 종목 구성을 실제로 대조했는지")
uni = universe_tickers()
checked_raw = snap.get('checked_tickers') or {}
checked = set()
for v in checked_raw.values():
    checked |= {t.strip() for t in str(v).split(',') if t.strip()}
missing = sorted(uni - checked)
if missing:
    print(f"     ⚠ 스냅샷 대조 이후 유니버스에 새로 들어온 종목 (아직 미대조): {', '.join(missing)}")
else:
    print("     현재 유니버스 전체가 최신 스냅샷의 대조 대상에 포함돼 있다.")
# 유니버스가 스냅샷 이후 늘었을 수는 있어도(정상 — 신규 편입), 제외 판정 자체가 유니버스
# 밖 티커를 가리키면 그건 스냅샷 오타 등 실수다.
chk("제외 판정에 나온 티커는 전부 대조 대상 목록 안에 있다 (스냅샷이 안 다루는 티커를 판정하지 않는다)",
    sorted(set(excluded) - checked), [])

print("\n③ 표시용 셀 생성 — 새 판단 없이 스냅샷 값을 그대로 옮긴다")
active = {}
for t, e in excluded.items():
    stale = '⚠만료 ' if is_stale else ''
    reason = (e.get('short_reason') or e.get('criterion') or '').strip()
    edate = (e.get('excluded_date') or '').strip()
    cell = f"{stale}{reason} · {edate} 제외(NBIM)".strip(' ·')
    active[t] = dict(cell=cell, name=e.get('name', ''), criterion=e.get('criterion', ''),
                      excluded_date=edate, sources=e.get('sources', []),
                      snapshot_as_of=as_of, stale=is_stale)

for t, e in sorted(active.items()):
    print(f"     {t}: {e['cell']}")

chk("제외 종목마다 표시 셀이 만들어졌다 (스냅샷 excluded 수와 일치)", len(active), len(excluded))
import re as _re
chk("표시 셀이 정해진 모양이다 (사유 · YYYY-MM-DD 제외(NBIM) — 그 밖의 숫자·점수를 안 만든다)",
    sorted(t for t, e in active.items()
           if not _re.match(r'^(⚠만료 )?[^·]+ · \d{4}-\d{2}-\d{2} 제외\(NBIM\)$', e['cell'])), [])

json.dump(active, open(DST, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 9ai층 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
print(f"  저장: {DST} ({len(active)}종목 활성 신호, 스냅샷 {as_of}{' ⚠만료' if is_stale else ''})")

sys.exit(1 if NG else 0)


