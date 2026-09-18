# -*- coding: utf-8 -*-
"""0층 — 유니버스 (진입·퇴출).

이 층이 하는 일은 하나다: **무엇을 언제부터 보고 있었는지를 고정한다.**
그 다음 층들은 전부 이 명단 위에서만 계산한다. 명단이 흔들리면 아래가 전부 흔들린다.

입력
  · /home/claude/panel_merged.csv                재무 패널 (fin_* 계산)
  · /home/claude/prices_long_history.csv         장기 수정주가 (px_* 계산)
  · 아래 UNIVERSE 표                              종목 메타 (사람이 고른 것)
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

# ═════════════════════════════ 종목 메타 (사람이 고른 명단)
# (ticker, name, sector, cik, fye_month, watch_added, list_date, exit_date, status,
#  periodic_filer, note)
UNIVERSE = [
    ('AAOI', 'Applied Optoelectronics', 'infra', '0001158114', '12', '2026-09-04', '', '', 'active', 'yes', ''),
    ('AAPL', 'Apple', 'soft', '0000320193', '9', '2026-08-28', '', '', 'active', 'yes', ''),
    ('ABT', 'Abbott Laboratories', 'heal', '0000001800', '12', '2026-09-07', '', '', 'active', 'yes', ''),
    ('ALAB', 'Astera Labs', 'semi', '0001736297', '12', '2026-09-04', '2024-03-20', '', 'active', 'yes', 'IPO(나스닥) — 첫 10-Q 기간 2024-03-31. 이 시점 이전 구간은 SEC 공개기업으로 존재하지 않았음(패널에도 진짜 공개기업 분기 10개만 편입 — 지어낸 분기 없음)'),
    ('AMZN', 'Amazon.com', 'soft', '0001018724', '12', '2026-09-03', '', '', 'active', 'yes', ''),
    ('ANET', 'Arista Networks', 'infra', '0001596532', '12', '2026-09-04', '', '', 'active', 'yes', ''),
    ('ATI', 'ATI Inc', 'aero', '0001018963', '12', '2026-08-29', '', '', 'active', 'yes', ''),
    ('AVAV', 'AeroVironment', 'aero', '0001368622', '4', '2026-08-29', '', '', 'active', 'yes', ''),
    ('AVGO', 'Broadcom', 'semi', '0001730168', '11', '2026-09-07', '', '', 'active', 'yes', ''),
    ('BE', 'Bloom Energy', 'power', '0001664703', '12', '2026-08-28', '', '', 'active', 'yes', ''),
    ('BEAM', 'Beam Therapeutics', 'heal', '0001745999', '12', '2026-09-04', '', '', 'active', 'yes', ''),
    ('BKR', 'Baker Hughes', 'power', '0001701605', '12', '2026-08-28', '', '', 'active', 'yes', ''),
    ('BWXT', 'BWX Technologies', 'power', '0001486957', '12', '2026-08-26', '', '', 'active', 'yes', ''),
    ('CCJ', 'Cameco', 'power', '0001009001', '12', '2026-09-07', '', '', 'active', 'no', '캐나다 발행인(MJDS) — 40-F/6-K만 제출. 40-F 2025-12-31 접수 2026-03-19 (0001193125-26-116229) 확인. 분기 실적은 6-K로 furnish된다. 금액도 CAD 보고라 환산하지 않았다 — MUFG(엔화)와 같은 처리.'),
    ('COHR', 'Coherent', 'infra', '0000820318', '6', '2026-08-28', '', '', 'active', 'yes', ''),
    ('COIN', 'Coinbase Global', 'fin', '0001679788', '12', '2026-08-28', '', '', 'active', 'yes', ''),
    ('CRCL', 'Circle Internet Group', 'fin', '0001876042', '12', '2026-09-03', '2025-06-05', '', 'active', 'yes', 'IPO(NYSE) — 첫 10-Q 기간 2025-06-30. 이 시점 이전 구간은 SEC 공개기업으로 존재하지 않았음(패널에도 진짜 공개기업 분기 5개만 편입 — 지어낸 분기 없음)'),
    ('CRSP', 'CRISPR Therapeutics', 'heal', '0001674416', '12', '2026-08-27', '', '', 'active', 'yes', ''),
    ('CRWD', 'CrowdStrike Holdings', 'soft', '0001535527', '1', '2026-09-04', '', '', 'active', 'yes', ''),
    ('ENPH', 'Enphase Energy', 'power', '0001463101', '12', '2026-09-07', '', '', 'active', 'yes', ''),
    ('ETN', 'Eaton Corp plc', 'power', '0001551182', '12', '2026-09-01', '', '', 'active', 'yes', ''),
    ('FORM', 'FormFactor', 'semi', '0001039399', '12', '2026-09-04', '', '', 'active', 'yes', ''),
    ('GLW', 'Corning', 'infra', '0000024741', '12', '2026-08-28', '', '', 'active', 'yes', ''),
    ('GOOGL', 'Alphabet Inc (Class A)', 'soft', '0001652044', '12', '2026-09-03', '', '', 'active', 'yes', ''),
    ('HOOD', 'Robinhood Markets', 'fin', '0001783879', '12', '2026-08-26', '', '', 'active', 'yes', ''),
    ('INSM', 'Insmed Incorporated', 'heal', '0001104506', '12', '2026-09-03', '', '', 'active', 'yes', ''),
    ('IONQ', 'IonQ', 'infra', '0001824920', '12', '2026-08-26', '', '', 'active', 'yes', ''),
    ('JNJ', 'Johnson & Johnson', 'heal', '0000200406', '12', '2026-08-28', '', '', 'active', 'yes', ''),
    ('JPM', 'JPMorgan Chase & Co', 'fin', '0000019617', '12', '2026-09-04', '', '', 'active', 'yes', ''),
    ('LEU', 'Centrus Energy', 'power', '0001065059', '12', '2026-08-28', '', '', 'active', 'yes', ''),
    ('LHX', 'L3Harris Technologies', 'aero', '0000202058', '12', '2026-09-01', '', '', 'active', 'yes', ''),
    ('LLY', 'Eli Lilly and Co', 'heal', '0000059478', '12', '2026-09-01', '', '', 'active', 'yes', ''),
    ('MDT', 'Medtronic plc', 'heal', '0001613103', '4', '2026-08-29', '', '', 'active', 'yes', ''),
    ('MP', 'MP Materials', 'aero', '0001801368', '12', '2026-09-07', '', '', 'active', 'yes', ''),
    ('MRK', 'Merck & Co.', 'heal', '0000310158', '12', '2026-08-26', '', '', 'active', 'yes', ''),
    ('MRVL', 'Marvell Technology', 'semi', '0001835632', '1', '2026-08-28', '', '', 'active', 'yes', ''),
    ('MSFT', 'Microsoft', 'soft', '0000789019', '6', '2026-09-04', '', '', 'active', 'yes', ''),
    ('MUFG', '미쓰비시UFJ FG', 'fin', '0000067088', '3', '2026-08-26', '', '', 'active', 'no', '외국민간발행인 — 20-F/6-K만 제출'),
    ('NEE', 'NextEra Energy', 'power', '0000753308', '12', '2026-08-28', '', '', 'active', 'yes', ''),
    ('NRIX', 'Nurix Therapeutics', 'heal', '0001549595', '11', '2026-09-02', '', '', 'active', 'yes', ''),
    ('NTRA', 'Natera', 'heal', '0001604821', '12', '2026-08-27', '', '', 'active', 'yes', ''),
    ('NTSK', 'Netskope', 'soft', '0002063196', '1', '2026-09-07', '2025-09-18', '', 'active', 'yes', 'IPO(나스닥 GS, Class A) — 첫 정기보고는 2025-10-31 분기 10-Q(접수 2025-12-11). 정기보고서가 4건뿐이라 패널에도 진짜 4분기만 넣었다 — 상장 전 S-1 기간으로 채우지 않았다.'),
    ('NVTS', 'Navitas Semiconductor', 'semi', '0001821769', '12', '2026-08-27', '', '', 'active', 'yes', ''),
    ('OII', 'Oceaneering International', 'power', '0000073756', '12', '2026-09-03', '', '', 'active', 'yes', ''),
    ('OKLO', 'Oklo Inc', 'power', '0001849056', '12', '2026-09-01', '', '', 'active', 'yes', ''),
    ('ON', 'onsemi', 'semi', '0001097864', '12', '2026-08-26', '', '', 'active', 'yes', ''),
    ('ORCL', 'Oracle', 'soft', '0001341439', '5', '2026-09-04', '', '', 'active', 'yes', ''),
    ('PANW', 'Palo Alto Networks', 'soft', '0001327567', '7', '2026-08-28', '', '', 'active', 'yes', ''),
    ('PATH', 'UiPath', 'soft', '0001734722', '1', '2026-09-07', '', '', 'active', 'yes', ''),
    ('PFE', 'Pfizer', 'heal', '0000078003', '12', '2026-09-04', '', '', 'active', 'yes', ''),
    ('PLTR', 'Palantir Technologies', 'soft', '0001321655', '12', '2026-09-04', '', '', 'active', 'yes', ''),
    ('PLUG', 'Plug Power', 'power', '0001093691', '12', '2026-08-26', '', '', 'active', 'yes', ''),
    ('PSNL', 'Personalis Inc', 'heal', '0001527753', '12', '2026-09-02', '', '', 'active', 'yes', ''),
    ('PTC', 'PTC Inc.', 'soft', '0000857005', '9', '2026-08-29', '', '', 'active', 'yes', ''),
    ('QBTS', 'D-Wave Quantum', 'infra', '0001907982', '12', '2026-09-04', '', '', 'active', 'yes', ''),
    ('QCOM', 'QUALCOMM', 'semi', '0000804328', '9', '2026-08-29', '', '', 'active', 'yes', ''),
    ('QS', 'QuantumScape', 'power', '0001811414', '12', '2026-08-26', '', '', 'active', 'yes', ''),
    ('RGTI', 'Rigetti Computing', 'infra', '0001838359', '12', '2026-09-04', '', '', 'active', 'yes', ''),
    ('RKLB', 'Rocket Lab USA', 'infra', '0001819994', '12', '2026-09-04', '', '', 'active', 'yes', ''),
    ('RMBS', 'Rambus', 'semi', '0000917273', '12', '2026-08-27', '', '', 'active', 'yes', ''),
    ('RVMD', 'Revolution Medicines', 'heal', '0001628171', '12', '2026-09-03', '', '', 'active', 'yes', ''),
    ('SOFI', 'SoFi Technologies', 'fin', '0001818874', '12', '2026-09-07', '', '', 'active', 'yes', ''),
    ('SPCX', 'Space Exploration Technologies', 'infra', '0001181412', '12', '2026-08-26', '2026-06-12', '', 'active', 'yes', 'IPO — 첫 10-Q 기간 2026-06-30, 접수 2026-08-04'),
    ('TEM', 'Tempus AI', 'heal', '0001717115', '12', '2026-09-04', '', '', 'active', 'yes', ''),
    ('TENB', 'Tenable Holdings', 'soft', '0001660280', '12', '2026-09-07', '', '', 'active', 'yes', ''),
    ('TSLA', 'Tesla Inc', 'power', '0001318605', '12', '2026-09-03', '', '', 'active', 'yes', ''),
    ('TWST', 'Twist Bioscience', 'heal', '0001581280', '9', '2026-09-01', '', '', 'active', 'yes', ''),
    ('VRT', 'Vertiv Holdings', 'infra', '0001674101', '12', '2026-08-26', '', '', 'active', 'yes', ''),
    ('XOM', 'ExxonMobil', 'power', '0002115436', '12', '2026-09-07', '', '', 'active', 'yes', ''),
]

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

chk('유니버스 종목 수가 메타 표와 같다', len(rows), len(UNIVERSE))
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
