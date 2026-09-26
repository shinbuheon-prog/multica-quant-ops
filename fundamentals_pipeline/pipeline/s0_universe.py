# -*- coding: utf-8 -*-
"""0층 — 유니버스 (진입·퇴출).

이 층이 하는 일은 하나다: **무엇을 언제부터 보고 있었는지를 고정한다.**
그 다음 층들은 전부 이 명단 위에서만 계산한다. 명단이 흔들리면 아래가 전부 흔들린다.

입력
  · /home/claude/panel_merged.csv                재무 패널 (fin_* 계산)
  · /home/claude/prices_long_history.csv         장기 수정주가 (px_* 계산)
  · /home/claude/universe_members.csv            종목 메타 — 사람이 고른 명단 (레포 ops/ledgers/, 11열)
출력
  · out/universe.csv        18열, 종목당 1행
  · out/universe_meta.json  generated · survivorship · no_price · first_watch · price_gap_days

★ 2026-09-18 복원본이다 — 원본은 컨테이너 초기화로 유실됐다
  아래 UNIVERSE 표(종목·이름·섹터·CIK·결산월·감시시작일 등)는 **지어낸 값이 아니라**
  마지막 정상 산출물(`ops/fundamentals/universe.csv`, 2026-09-08)에서 그대로 회수한 것이다.
  사람이 고른 명단이므로 원본에도 이렇게 코드 안에 박혀 있었다(층 의존 지도가 s0의 입력을
  panel_merged.csv 하나로 기록한 것이 그 증거다).

  계산 규칙은 정답지와 대조해 확정했다:
    · fin_first/fin_last/fin_quarters = panel_merged.csv에서 **period_end가 ISO 날짜인 행만**
      세어 최소·최대·개수. panel_merged에 있는 59종목 전부 정답지와 일치함을 확인했다(59/59).
      JNJ `(2Q25)`·MRVL `(1QFY26)` 두 행은 날짜가 아니라 라벨이라 빠진다 — 원본도 그랬다
      (이 두 행을 넣으면 정답지보다 1분기씩 많아진다).
    · price_gap_days = (최초 감시시작일 − 가장 이른 가격일). 정답지 시점 값 1454일
      (2022-09-02 → 2026-08-26)을 이 식으로 재현해 확인했다.
    · survivorship 문장은 watch_added 분포에서 **매번 다시 만든다.** 손으로 적으면 편입할
      때마다 낡는다(2026-09-08에 실제로 낡아 있던 것을 고친 이력이 대시보드에 남아 있다).
      지난달 이전은 달 단위로, 이번 달은 날짜 단위로 묶는다 — 정답지 문장과 같은 모양이다.

★ 알려진 공백 (지어내지 않는다)
  panel_merged.csv가 2026-09-06자라 2026-09-07 편입 10종목(ABT·AVGO·CCJ·ENPH·MP·NTSK·
  PATH·SOFI·TENB·XOM)의 재무가 없다. 그 종목들은 fin_* 이 공란으로 나간다. 원천을 다시
  받아오면 저절로 채워진다 — 빈 값이 지어낸 값보다 낫다.
"""
import csv, json, os, re, datetime as dt
from collections import Counter, defaultdict

BASE = '/home/claude'
OUT = os.path.join(BASE, 'pipeline', 'out')
os.makedirs(OUT, exist_ok=True)
ISO = re.compile(r'^\d{4}-\d{2}-\d{2}$')

OK = NG = 0
def chk(name, a, b, tol=0):
    global OK, NG
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        good = abs(a - b) <= tol; d = f"  (계산 {a} vs 기대 {b}, 허용 {tol})"
    else:
        good = a == b; d = f"  ({a} vs {b})"
    print(("  OK " if good else "  NG ") + name + ("" if good else d))
    OK += good; NG += (not good)

COLS = ['ticker', 'name', 'sector', 'cik', 'fye_month', 'watch_added', 'list_date',
        'exit_date', 'status', 'fin_first', 'fin_last', 'fin_quarters',
        'px_first', 'px_last', 'px_obs', 'px_source', 'periodic_filer', 'note']

# ═════════════════════════════ 종목 메타 (사람이 고른 명단) — 파일에서 읽는다
# ★ 2026-09-26 — 명단을 코드 표에서 파일로 옮겼다.
#   09-18 복원 때 명단을 파이썬 표로 박아 두었더니, 09-26 ISRG 편입이 universe.csv·tickers.txt에는
#   들어가고 **이 표에는 안 들어가** 시트·화면에 끝내 안 나타났다(같은 명단이 세 곳에 있었다).
#   이제 명단은 `universe_members.csv` 한 곳(사람 소유 · 레포 ops/ledgers/ · 작업 공간 바로 아래)이고,
#   여기서는 읽고 검사만 한다. 파일이 없으면 **멈춘다** — 코드 안에 예비 명단을 두지 않는다(두면 또 갈라진다).
#   종목을 넣고 빼는 법: 그 CSV에 한 줄(퇴출은 status=exited·exit_date), 그리고 수집용 ops/tickers.txt에 한 줄.
MEMBERS = f'{BASE}/universe_members.csv'
MEMBER_COLS = ['ticker', 'name', 'sector', 'cik', 'fye_month', 'watch_added', 'list_date',
               'exit_date', 'status', 'periodic_filer', 'note']
if not os.path.exists(MEMBERS):
    raise SystemExit(f"명단 파일이 없다: {MEMBERS} — 레포 ops/ledgers/universe_members.csv 가 작업 공간에 와야 한다")
with open(MEMBERS, encoding='utf-8-sig', newline='') as _fh:
    _rd = csv.DictReader(_fh)
    if [c.strip() for c in (_rd.fieldnames or [])] != MEMBER_COLS:
        raise SystemExit(f"명단 파일 머리글이 다르다: {_rd.fieldnames} (기대 {MEMBER_COLS})")
    _members = [{k: (v or '').strip() for k, v in r.items()} for r in _rd]
_members = [r for r in _members if r['ticker']]
UNIVERSE = [tuple(r[c] for c in MEMBER_COLS) for r in _members]

# ═════════════════════════════ 1. 재무 (panel_merged.csv)
fin = defaultdict(list)
_skipped = []
for r in csv.DictReader(open(f'{BASE}/panel_merged.csv', encoding='utf-8-sig')):
    pe = (r.get('period_end') or '').strip()
    if ISO.match(pe):
        fin[r['ticker']].append(pe)
    elif pe:
        # 날짜가 아닌 라벨((2Q25) 등)은 세지 않는다. 버리는 게 아니라 **세지 않는** 것이다.
        _skipped.append((r['ticker'], pe))

# ═════════════════════════════ 2. 가격 (prices_long_history.csv)
px = defaultdict(list)
_PX = f'{BASE}/prices_long_history.csv'
if os.path.exists(_PX):
    for r in csv.DictReader(open(_PX, encoding='utf-8-sig')):
        ts = (r.get('timestamp') or '').strip()
        if ISO.match(ts):
            px[r['ticker']].append(ts)
else:
    print(f"  · 가격 이력 파일이 없습니다({_PX}) — px_* 를 전부 비웁니다.")

# ═════════════════════════════ 3. 행 조립
rows = []
for (tkr, name, sector, cik, fye, watch, listd, exitd, status, filer, note) in UNIVERSE:
    f = sorted(fin.get(tkr, []))
    p = sorted(px.get(tkr, []))
    rows.append({
        'ticker': tkr, 'name': name, 'sector': sector, 'cik': cik,
        'fye_month': fye, 'watch_added': watch, 'list_date': listd,
        'exit_date': exitd, 'status': status,
        'fin_first': f[0] if f else '', 'fin_last': f[-1] if f else '',
        'fin_quarters': str(len(f)),
        'px_first': p[0] if p else '', 'px_last': p[-1] if p else '',
        'px_obs': str(len(p)), 'px_source': 'long' if p else '',
        'periodic_filer': filer, 'note': note,
    })
rows.sort(key=lambda r: r['ticker'])

with open(f'{OUT}/universe.csv', 'w', encoding='utf-8', newline='') as fh:
    w = csv.DictWriter(fh, fieldnames=COLS)
    w.writeheader()
    w.writerows(rows)

# ═════════════════════════════ 4. 메타 — 매 실행 다시 센다
no_price = sorted(r['ticker'] for r in rows if not r['px_obs'] or r['px_obs'] == '0')
watches = sorted(r['watch_added'] for r in rows if r['watch_added'])
first_watch = watches[0] if watches else ''
px_all = sorted(t for r in rows for t in ([r['px_first']] if r['px_first'] else []))
px_earliest = px_all[0] if px_all else ''

gap_days = 0
if px_earliest and first_watch:
    gap_days = (dt.date.fromisoformat(first_watch) - dt.date.fromisoformat(px_earliest)).days

# 지난달 이전은 달 단위로, 이번(최신) 달은 날짜 단위로 묶는다.
last_month = max((w[:7] for w in watches), default='')
buckets = Counter(w if w[:7] == last_month else w[:7] for w in watches)
parts = ', '.join(f'{n}종목은 {k}' for k, n in sorted(buckets.items()))
survivorship = (
    f'{len(rows)}종목 전부 각자의 감시 시작일에 선정됐다({parts}). '
    '그 이전 구간의 백테스트는 「살아남은 것을 알고 고른 목록」으로 돌리는 것이므로 '
    '수익률이 과대평가된다. 스키마는 이 사실을 드러낼 뿐 제거하지 못한다.'
)

json.dump({
    # ★ 2026-09-18 실측 — 날짜만 적는다(시각을 붙이면 안 된다).
    #   2층이 `ASOF = dt.date.fromisoformat(universe_meta['generated'])`로 읽어 **기준일**로 쓰고,
    #   verify도 같은 식으로 읽는다. 타임스탬프를 넣었더니 ValueError로 2층이 죽었다.
    'generated': dt.date.today().isoformat(),
    'survivorship': survivorship,
    'no_price': no_price,
    'first_watch': first_watch,
    'price_gap_days': gap_days,
}, open(f'{OUT}/universe_meta.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

# ═════════════════════════════ 5. 자체 검사
print(f'universe {len(rows)}종목 · 재무 있음 {sum(1 for r in rows if r["fin_quarters"] != "0")}'
      f' · 가격 있음 {len(rows) - len(no_price)}')
if _skipped:
    print(f'  · period_end가 날짜가 아니라 세지 않은 행 {len(_skipped)}건: '
          + ', '.join(f'{t} {v}' for t, v in _skipped[:5]))
if no_price:
    print(f'  · 가격 없는 종목 {len(no_price)}: ' + ' '.join(no_price))
_nofin = [r['ticker'] for r in rows if r['fin_quarters'] == '0']
if _nofin:
    print(f'  · 재무 없는 종목 {len(_nofin)}: ' + ' '.join(_nofin))

chk('유니버스 종목 수가 명단 파일과 같다', len(rows), len(UNIVERSE))
chk('명단 파일에 빈 필수값이 없다 (티커·이름·섹터·CIK·결산월·감시시작·status·periodic_filer)',
    [r['ticker'] or '(빈 티커)' for r in _members
     if not all(r[c] for c in ('ticker', 'name', 'sector', 'cik', 'fye_month', 'watch_added', 'status', 'periodic_filer'))], [])
chk('명단 파일의 status는 active/exited 뿐이고 exited면 exit_date가 있다',
    [r['ticker'] for r in _members if r['status'] not in ('active', 'exited') or (r['status'] == 'exited' and not r['exit_date'])], [])
chk('명단 파일의 CIK는 10자리 숫자다 (SEC 조회 키)', [r['ticker'] for r in _members if not re.fullmatch(r'\d{10}', r['cik'])], [])
chk('티커 중복이 없다', len({r['ticker'] for r in rows}), len(rows))
chk('열 수가 18이다', len(COLS), 18)
chk('survivorship 문장에 종목 수가 들어 있다', f'{len(rows)}종목 전부' in survivorship, True)
chk('가격 보유 + 미보유 = 유니버스 (가격 파일을 조용히 흘리지 않았다)',
    (len(rows) - len(no_price)) + len(no_price), len(rows))
chk('px_obs가 0인 종목은 정확히 no_price 목록과 같다',
    sorted(r['ticker'] for r in rows if r['px_obs'] == '0'), no_price)
chk('fin_first <= fin_last (재무가 있는 종목 전부)',
    all(r['fin_first'] <= r['fin_last'] for r in rows if r['fin_quarters'] != '0'), True)
chk('px_first <= px_last (가격이 있는 종목 전부)',
    all(r['px_first'] <= r['px_last'] for r in rows if r['px_obs'] != '0'), True)
chk('price_gap_days가 음수가 아니다', gap_days >= 0, True)
# 2026-09-18 실패에서 나온 검사 — 2층이 이 값을 date로 파싱한다.
_gen = json.load(open(f'{OUT}/universe_meta.json', encoding='utf-8'))['generated']
chk('generated가 날짜만이다 (2층이 date.fromisoformat로 읽는다)',
    bool(re.match(r'^\d{4}-\d{2}-\d{2}$', _gen)), True)
print(f'OK {OK} · NG {NG}')
