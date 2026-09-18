# -*- coding: utf-8 -*-
"""1b층 — vintage. 「같은 분기 값이 나중에 바뀌었는가」를 접수번호별 원시 팩트에서 찾는다.

★ 2026-09-18 복원본 — 원본은 컨테이너 초기화로 유실됐고, **원천 데이터도 같이 사라졌다**
  그래서 이 층은 두 조각으로 되살렸다.
    ① 원천 재수집 → `tools/collect_facts.py`가 SEC companyfacts에서 접수번호별 값을 다시 받는다.
    ② 판정 규칙 → 아래. 규칙은 지어낸 게 아니라 **살아남은 증거 12행에서 역산**했고,
       `--validate`로 그 12행을 다시 맞춰 본다(매 실행 검증 가능한 상태로 둔다).

★ 규칙을 어떻게 역산했나
  살아남은 화면에 박혀 있던 vintage 23행(→ `vintage_복원본_20260918.csv`)이 답지다.
  · 변경폭 = (나중 값 − 최초 값) ÷ **최초 값** × 100. 부호 있는 분모다 —
    COIN 영업현금흐름 -182,727,000 → 852,694,000이 **-566.65%**로 적혀 있는 게 그 증거다.
    분모에 절댓값을 쓰면 +566.65가 되어 부호가 뒤집힌다. 12행 전부 이 식으로 맞는다.
  · 언제나 **seq 0(최초 공시) 대비**다. LEU는 seq1·seq2가 둘 다 0.2571%인데,
    직전 값 대비였다면 seq2가 0%였어야 한다.
  · 종류
      /A로 끝나는 양식이 고쳤으면      → amendment   (AVAV 10-Q/A 4건)
      재무제표 양식(10-K·10-Q·20-F·40-F)이 값을 바꿨으면 → restatement (COIN 영업현금흐름 3건)
      비재무 양식(위임장 등)인데 변경폭이 작으면        → rounding    (LEU 0.26% · PLUG 0.02%)
      비재무 양식인데 변경폭이 크면                  → presentation(COIN 순이익 3.15%)
    앞의 둘만 is_restatement=1이다. 뒤의 둘은 「가짜 경보」로 세지 않는다.

★ 고른 것 하나 (되찾은 것이 아니다)
  rounding과 presentation을 가르는 문턱. 답지가 0.2571%와 3.1478% 사이라는 것만 말해 준다.
  1.0%로 두고 산출물에 적어 둔다 — 답지가 더 좁혀 주면 그때 바꾼다.

★ 이 층이 하지 않는 것
  · 어느 vintage가 옳은지 판정하지 않는다. 백테스트는 기준일까지 공시된 값을, 현황 화면은
    최신 값을 쓴다 — 그 규칙만 적어 두고 값을 고르지 않는다.
  · 원천이 없으면 빈 파일을 내고 그 사실을 말한다. 채우지 않는다.
"""
import argparse, csv, json, os, sys
from collections import defaultdict

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
FACTS = f'{BASE}/ops/facts/facts.csv'

FINANCIAL_FORMS = ('10-K', '10-Q', '20-F', '40-F')
ROUNDING_PCT = 1.0        # 이보다 작으면 rounding, 크면 presentation (위 「고른 것」 참고)
COLS = ['ticker', 'concept', 'start', 'period_end', 'seq', 'accn', 'filed_date',
        'form', 'value', 'kind', 'is_restatement', 'delta_pct']

OK = NG = 0
def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)


def delta_pct(new, old):
    """(나중 − 최초) ÷ 최초 × 100. **부호 있는 분모**다 — 답지 12행이 그렇게 적혀 있다."""
    if old in (None, 0):
        return None
    return (new - old) / old * 100


def classify(form, d):
    """종류. 값이 안 바뀌었으면 종류를 붙이지 않는다(빈칸).

    ★ 2026-09-18 실데이터에서 고쳤다 — **크기를 양식보다 먼저 본다.**
      처음엔 답지대로 「재무제표 양식이 값을 바꿨으면 restatement」를 먼저 봤다.
      그랬더니 SEC 원본 62,760행에서 restatement가 2,744건 나왔는데, 열어 보니
      대부분이 이런 것이었다:
          AAOI 자기자본 2022-03-31  $239,577,000 → $239,576,000  (-0.0004%)
          AAOI 자산   2017-12-31  $452,984,000 → $452,948,000  (-0.0079%)
      천 단위 반올림이 회차마다 달라진 것이지 수정이 아니다. 답지의 표본이 작아서
      (2,181행) 이 경우가 없었을 뿐이고, 원본 전체를 보니 절반 가까이가 여기 걸렸다.
      「이걸 수정으로 세면 매 분기 가짜 경보가 난다」는 게 원작자가 LEU 사례에 적어 둔
      말인데, 그 원칙을 양식이 아니라 **크기**로 지키는 게 맞다.
      답지 12행은 이 순서에서도 전부 그대로 재현된다(가장 작은 진짜 수정이 21.4%,
      가장 큰 반올림이 0.26%라 사이가 넉넉하다).
    """
    if d is None or abs(d) < 1e-9:
        return ''
    if abs(d) < ROUNDING_PCT:          # ★ 크기가 먼저다
        return 'rounding'
    f = (form or '').strip()
    if f.endswith('/A'):
        return 'amendment'
    if any(f.startswith(x) for x in FINANCIAL_FORMS):
        return 'restatement'
    return 'presentation'


def build(rows):
    """원시 팩트 행 → vintage 행. rows는 dict(ticker, concept, start, end, val, accn, form, filed)."""
    by = defaultdict(list)
    for r in rows:
        by[(r['ticker'], r['concept'], r['start'], r['end'])].append(r)
    out = []
    for key, rs in by.items():
        # ★ 접수일을 모르는 행은 **맨 뒤로** 보낸다. 빈 문자열을 그냥 정렬하면 맨 앞에 서고,
        #   그러면 최초 공시가 위임장이 되어 10-K가 「나중에 고친 값」으로 뒤집힌다.
        #   실제로 그렇게 뒤집혔다 — 답지의 COIN·LEU·PLUG 순이익 세 건이 restatement로
        #   잘못 분류됐고 부호까지 반대로 나왔다. 모르는 것을 「가장 이르다」로 읽지 않는다.
        rs.sort(key=lambda r: (r['filed'] or '9999-99-99', r['accn']))
        base = float(rs[0]['val'])
        for i, r in enumerate(rs):
            v = float(r['val'])
            d = delta_pct(v, base) if i else None
            kind = classify(r['form'], d) if i else ''
            out.append(dict(ticker=r['ticker'], concept=r['concept'], start=r['start'],
                            period_end=r['end'], seq=i, accn=r['accn'],
                            filed_date=r['filed'], form=r['form'], value=v, kind=kind,
                            is_restatement=1 if kind in ('amendment', 'restatement') else 0,
                            delta_pct=('' if d is None else round(d, 4))))
    # ★ **값이 한 번도 안 바뀐 (종목·항목·기간)은 통째로 버린다.**
    #   XBRL은 같은 분기 숫자를 그 뒤 모든 보고서의 비교 표시에 다시 싣는다. 그래서
    #   「두 번 이상 공시된 조합」이 전체의 70%를 넘는데(2026-09-18 실측: 1,718조합 중 1,236),
    #   그 대부분은 **같은 값을 다시 적은 것**이라 리스테이트먼트와 아무 상관이 없다.
    #   남기면 vintage.csv가 10만 행 가까이 불어나고 진짜 수정 몇 건이 그 안에 묻힌다.
    #   살아남은 증거 스냅샷도 정확히 이 모양이었다 — 값이 바뀐 조합만 들어 있었다.
    changed = {(r['ticker'], r['concept'], r['start'], r['period_end'])
               for r in out if r['kind']}
    out = [r for r in out
           if (r['ticker'], r['concept'], r['start'], r['period_end']) in changed]
    out.sort(key=lambda r: (r['ticker'], r['concept'], r['period_end'], r['start'], r['seq']))
    return out


def validate(path):
    """살아남은 증거 스냅샷으로 규칙을 되맞춰 본다 — 답지가 있는 동안은 매번 확인할 수 있다."""
    snap = list(csv.DictReader(open(path, encoding='utf-8-sig')))
    rows = [dict(ticker=r['ticker'], concept=r['concept'], start=r['start'], end=r['period_end'],
                 val=r['value'], accn=r['accn'], form=r['form'], filed=r['filed_date'])
            for r in snap]
    got = {(r['ticker'], r['concept'], r['start'], r['period_end'], r['seq']): r for r in build(rows)}
    bad_kind, bad_delta, bad_flag = [], [], []
    for r in snap:
        k = (r['ticker'], r['concept'], r['start'], r['period_end'], int(r['seq']))
        g = got.get(k)
        if not g:
            bad_kind.append((k, '행이 안 만들어짐')); continue
        if (g['kind'] or '') != (r['kind'] or ''):
            bad_kind.append((r['ticker'], r['concept'], r['kind'], g['kind']))
        if str(g['is_restatement']) != (r['is_restatement'] or '0'):
            bad_flag.append((r['ticker'], r['concept'], r['is_restatement'], g['is_restatement']))
        want = r['delta_pct'].strip()
        if want and abs(float(want) - float(g['delta_pct'])) > 0.0002:
            bad_delta.append((r['ticker'], r['concept'], want, g['delta_pct']))
    print(f"② 규칙 되맞춤 — 증거 {len(snap)}행 (종류가 붙은 행 {sum(1 for r in snap if r['kind'])})")
    chk('종류가 답지와 같다', bad_kind, [])
    chk('변경폭이 답지와 같다', bad_delta, [])
    chk('리스테이트먼트 표시가 답지와 같다', bad_flag, [])
    chk('종류가 네 가지 전부 나온다 (답지를 한 종류로만 맞추지 않았다)',
        sorted({r['kind'] for r in snap if r['kind']}),
        ['amendment', 'presentation', 'restatement', 'rounding'])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--facts', default=FACTS)
    ap.add_argument('--out-dir', default=OUT)
    ap.add_argument('--validate', default='', help='살아남은 vintage 증거 스냅샷 CSV')
    a = ap.parse_args()

    # 규칙 자체 검사 — 데이터 없이도 도는 것
    print("① 규칙 검사")
    chk('부호 있는 분모 (음수 → 양수는 마이너스 변경폭)',
        round(delta_pct(852694000, -182727000), 4), -566.6492)
    chk('절댓값 분모가 아니다', delta_pct(-6.73, -4.94) > 0, True)
    chk('/A는 수정신고', classify('10-Q/A', -1.64), 'amendment')
    chk('10-K가 값을 바꾸면 진짜 수정', classify('10-K', 21.4), 'restatement')
    chk('위임장 + 작은 차이는 반올림', classify('DEF 14A', 0.0249), 'rounding')
    chk('재무제표 양식이어도 반올림 크기면 반올림이다 (가짜 경보를 막는다)',
        classify('10-Q', -0.0004), 'rounding')
    chk('위임장 + 큰 차이는 표시차이', classify('DEF 14A', 3.1478), 'presentation')
    chk('값이 안 바뀌면 종류 없음', classify('10-K', 0.0), '')
    chk('최초 공시가 0이면 변경폭을 내지 않는다 (0으로 나누지 않는다)', delta_pct(5, 0), None)
    _o = build([dict(ticker='T', concept='NI', start='', end='2025-12-31', val='100',
                     accn='B', form='DEF 14A', filed=''),
                dict(ticker='T', concept='NI', start='', end='2025-12-31', val='90',
                     accn='A', form='10-K', filed='2026-02-11')])
    chk('접수일을 모르는 행이 최초 공시를 밀어내지 않는다', [r['form'] for r in _o], ['10-K', 'DEF 14A'])

    if a.validate:
        validate(a.validate)

    if not os.path.exists(a.facts):
        print(f"\n③ 원시 팩트 없음 — {a.facts}")
        print("     tools/collect_facts.py를 아직 안 돌렸다는 뜻이다. **정상 상태이고 실패가 아니다.**")
        print("     빈 vintage.csv를 내고, 왜 비었는지 메타에 적는다 — 지어내지 않는다.")
        rows = []
        why = ('원시 팩트 저장소가 없다 — tools/collect_facts.py(SEC companyfacts)를 '
               '아직 안 돌렸다. 2026-09-18 컨테이너 초기화로 옛 저장소(약 2,181행)가 사라졌고, '
               '화면에 남아 있던 증거 23행은 vintage_복원본_20260918.csv에 동결해 두었다.')
    else:
        src = list(csv.DictReader(open(a.facts, encoding='utf-8-sig')))
        rows = build(src)
        why = ''
        print(f"\n③ 원시 팩트 {len(src)}행 → vintage {len(rows)}행")

    flagged = [r for r in rows if r['kind']]
    import collections
    kinds = collections.Counter(r['kind'] for r in flagged)
    keys = {(r['ticker'], r['concept'], r['period_end'], r['start']) for r in rows}
    if rows:
        print(f"     (종목·항목·기간) {len(keys)}조합 · 값이 바뀐 행 {len(flagged)}")
        print("     종류:", dict(kinds))
        chk('seq 0에는 종류·변경폭이 없다',
            [r['ticker'] for r in rows if r['seq'] == 0 and (r['kind'] or r['delta_pct'] != '')], [])
        chk('is_restatement는 amendment·restatement에만 붙는다',
            sorted({r['kind'] for r in rows if r['is_restatement'] and
                    r['kind'] not in ('amendment', 'restatement')}), [])
        chk('모든 조합에 seq 0이 있다',
            sorted(k for k in keys if not any(
                r for r in rows if (r['ticker'], r['concept'], r['period_end'], r['start']) == k
                and r['seq'] == 0)), [])

    os.makedirs(a.out_dir, exist_ok=True)
    with open(os.path.join(a.out_dir, 'vintage.csv'), 'w', encoding='utf-8', newline='') as fo:
        w = csv.DictWriter(fo, fieldnames=COLS); w.writeheader(); w.writerows(rows)
    json.dump(dict(n_rows=len(rows), n_keys=len(keys), n_changed=len(flagged),
                   kinds=dict(kinds), rounding_pct=ROUNDING_PCT,
                   n_restatement=sum(1 for r in flagged if r['is_restatement']),
                   n_soft=sum(1 for r in flagged if not r['is_restatement']),
                   rule=('변경폭 = (나중−최초)÷최초×100, 언제나 최초 공시(seq 0) 대비. '
                         '/A는 amendment · 재무제표 양식은 restatement · 비재무 양식은 '
                         f'변경폭 {ROUNDING_PCT}% 미만이면 rounding, 이상이면 presentation. '
                         '앞의 둘만 리스테이트먼트로 센다.'),
                   source_missing=why),
              open(os.path.join(a.out_dir, 'vintage_meta.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)

    print("\n" + "=" * 64)
    print(f"  OK {OK} · NG {NG}")
    print("  ✅ 1b층 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
    print(f"  저장: {a.out_dir}/vintage.csv · vintage_meta.json")
    return 1 if NG else 0


if __name__ == '__main__':
    sys.exit(main())
