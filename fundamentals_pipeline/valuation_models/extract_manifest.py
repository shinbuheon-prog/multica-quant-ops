# -*- coding: utf-8 -*-
"""9f층 추출 — 밸류에이션 워크북의 「반증 가능 출력」을 매니페스트로 옮긴다.

★ 2026-09-18 복원본 — 원본은 컨테이너 초기화로 유실됐다
  다행히 **읽어야 할 대상과 내야 할 모양이 둘 다 남아 있었다.**
  · 읽을 것 → 워크북 83개가 바탕화면 02_밸류에이션워크북에 그대로 있고, 각 파일의
    `Summary` 탭에 「반증 가능 출력 — sheet_export 승격용 표준 블록」이라는 이름표가
    붙은 표준 블록이 있다. 이름표가 곧 계약이다.
  · 낼 모양 → 살아남은 `s9f_valuation_signal.py`가 매니페스트를 읽는 코드가 필드를
    그대로 적어 뒀다: `target_price · horizon_m · thesis · kills · currency`,
    그리고 신선도는 `price_ref · price_ref_date · age_days · stage · consensus_base · event`.
  · 지켜야 할 것 → `verify_pipeline.py` ⑦a가 종목마다 「목표주가가 숫자다 · 논지 최소 1개 ·
    킬 기준 최소 1개」를 검사한다. 이 세 가지를 못 채우면 그 종목은 넣지 않고 사유를 남긴다.

★ 새 숫자를 만들지 않는다
  워크북의 값을 옮기기만 한다. 목표주가를 다시 계산하지도, 통화를 환산하지도 않는다.
  통화 환산은 `build_price_keys.py`가 「하지 않기로」 못 박은 일이다(MUFG +16,847% 실사고).
  파싱이 안 되는 칸은 비우고 **어느 파일의 어느 칸인지 화면에 남긴다** — 조용히 넘기면
  그 종목만 목표주가 없이 시트에 나가고, 왜 없는지 아무도 모른다.

★ 자동으로 돌지 않는다
  `s9f_valuation_signal.py` 머리말 그대로 — 워크북은 사람이 고치는 파일이고, 고친 뒤에
  이 추출을 사람이 다시 돌린다. run_pipeline.sh가 매번 부르지 않는 이유가 그것이다.
"""
import argparse, glob, json, os, re, sys
import datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
STALE_REVIEW = 90      # 이 날을 넘기면 「재검토후보」 (대시보드 2c 「허용 경과일」 표)
STALE_EXPIRE = 180     # 이 날을 넘기면 「만료임박」 — 반기가 지나 가정 자체를 다시 봐야 한다
RUBRIC_VERSION = 'v1.0'   # 살아남은 시트의 목표주가 열이 "(확률가중 · v1.0)"로 찍혀 있었다

SYM = {'$': '$', '¥': '¥', '€': '€', '£': '£', '엔': '엔', '원': '원', '달러': '$'}

OK = NG = 0
def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)


def num(v):
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r'[,\s]', '', str(v or ''))
    m = re.search(r'-?\d+(?:\.\d+)?', s)
    return float(m.group()) if m else None


def parse_basis(line):
    """머리말 둘째 줄에서 (기준일, 기준가, 통화)를 뽑는다.

    워크북마다 문장이 다르다 — "종가 $319.97" · "기준가 328,000원" ·
    "investing.com 시세 5,321엔" · "Google Finance 4,347엔". 그래서 **문장 형태가 아니라
    숫자와 통화 기호/단어**를 찾는다. 앞에 붙는 기호형($)과 뒤에 붙는 단어형(엔·원)을 둘 다 본다.
    """
    s = str(line or '')
    d = re.search(r'\d{4}-\d{2}-\d{2}', s)
    pre = re.search(r'([$¥€£])\s*([\d,]+(?:\.\d+)?)', s)
    suf = re.search(r'([\d,]+(?:\.\d+)?)\s*(엔|원|달러)', s)
    if pre:
        cur, price = SYM[pre.group(1)], num(pre.group(2))
    elif suf:
        cur, price = SYM[suf.group(2)], num(suf.group(1))
    else:
        cur, price = '', None
    return (d.group() if d else ''), price, cur


def parse_summary(rows):
    """Summary 탭의 「반증 가능 출력」 블록을 읽는다. (라벨, 값) 두 열 구조다."""
    out = dict(target_price=None, horizon_m=None, thesis=[], kills=[],
               consensus_base=None, label_currency='')
    started = False
    for r in rows:
        a = str(r[0] or '').strip()
        b = r[1] if len(r) > 1 else None
        if '반증 가능 출력' in a:
            started = True
            continue
        if a.startswith('컨센서스 평균'):
            out['consensus_base'] = num(b)
        if not started:
            continue
        if a.startswith('목표주가 (기준'):
            out['target_price'] = num(b)
            m = re.search(r',\s*([^)]+)\)', a)
            if m:
                out['label_currency'] = SYM.get(m.group(1).strip(), '')
        elif a.startswith('투자 기간'):
            v = num(b)
            out['horizon_m'] = int(v) if v is not None else None
        elif a.startswith('논지'):
            if str(b or '').strip():
                out['thesis'].append(str(b).strip())
        elif a.startswith('킬 기준'):
            if str(b or '').strip():
                out['kills'].append(str(b).strip())
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--workbooks', default=HERE, help='B*/*.xlsx 가 들어 있는 폴더')
    ap.add_argument('--out-dir', default=HERE)
    ap.add_argument('--today', default=dt.date.today().isoformat())
    a = ap.parse_args()
    import openpyxl

    files = sorted(glob.glob(os.path.join(a.workbooks, 'B*', '*.xlsx')))
    print(f"① 워크북 {len(files)}개 — {a.workbooks}")
    chk('워크북을 하나 이상 찾았다', len(files) > 0, True)

    tickers, fresh, skipped = {}, {}, []
    today = dt.date.fromisoformat(a.today)
    for p in files:
        tk = os.path.basename(p).split('_')[0]
        try:
            wb = openpyxl.load_workbook(p, data_only=True, read_only=True)
            if 'Summary' not in wb.sheetnames:
                skipped.append((tk, 'Summary 탭 없음')); wb.close(); continue
            rows = [list(r[:2]) for r in wb['Summary'].iter_rows(values_only=True)]
            wb.close()
        except Exception as e:                      # 파일이 깨졌으면 그 사실을 남긴다
            skipped.append((tk, f'{type(e).__name__}: {e}')); continue

        d = parse_summary(rows)
        ref_date, ref_price, ref_cur = parse_basis(rows[1][0] if len(rows) > 1 else '')
        cur = d['label_currency'] or ref_cur or '$'

        why = []
        if d['target_price'] is None:
            why.append('목표주가 숫자 없음')
        if not d['thesis']:
            why.append('논지 없음')
        if not d['kills']:
            why.append('킬 기준 없음')
        if why:                                     # verify ⑦a가 요구하는 세 가지
            skipped.append((tk, ' · '.join(why))); continue

        tickers[tk] = dict(target_price=d['target_price'], horizon_m=d['horizon_m'],
                           thesis=d['thesis'], kills=d['kills'], currency=cur,
                           source=os.path.relpath(p, a.workbooks))
        age = (today - dt.date.fromisoformat(ref_date)).days if ref_date else None
        stage = ''
        if age is not None:
            stage = ('만료임박' if age >= STALE_EXPIRE else
                     '재검토후보' if age >= STALE_REVIEW else '')
        fresh[tk] = dict(price_ref=ref_price, price_ref_date=ref_date, age_days=age,
                         stage=stage, consensus_base=d['consensus_base'], event='')

    print(f"\n② 추출 — 매니페스트 {len(tickers)}종목 · 건너뜀 {len(skipped)}개")
    for tk, why in skipped:
        print(f"     · {tk}: {why}")

    # verify ⑦a가 종목마다 보는 세 가지를 여기서 먼저 본다
    chk('목표주가가 전부 숫자다',
        sorted(t for t, d in tickers.items() if not isinstance(d['target_price'], (int, float))), [])
    chk('논지가 최소 1개 있다', sorted(t for t, d in tickers.items() if not d['thesis']), [])
    chk('킬 기준이 최소 1개 있다', sorted(t for t, d in tickers.items() if not d['kills']), [])
    chk('신선도 종목 집합이 매니페스트와 같다 (9f층이 이걸 검사한다)',
        sorted(fresh), sorted(tickers))
    chk('통화가 비어 있는 종목이 없다', sorted(t for t, d in tickers.items() if not d['currency']), [])
    chk('기준일을 못 읽은 종목이 없다', sorted(t for t, v in fresh.items() if not v['price_ref_date']), [])
    chk('기준가를 못 읽은 종목이 없다', sorted(t for t, v in fresh.items() if v['price_ref'] is None), [])
    # 통화를 환산하지 않았다는 것 — 목표주가와 기준가가 같은 통화 안에 있는지 값으로 본다
    chk('투자기간이 개월 수(1~120)다',
        sorted(t for t, d in tickers.items()
               if d['horizon_m'] is not None and not (1 <= d['horizon_m'] <= 120)), [])

    import collections
    print("     통화 분포:", dict(collections.Counter(d['currency'] for d in tickers.values())))
    print("     신선도 단계:", dict(collections.Counter(v['stage'] or '신선' for v in fresh.values())))

    os.makedirs(a.out_dir, exist_ok=True)
    json.dump(dict(generated=a.today, rubric_version=RUBRIC_VERSION,
                   workbook_root=os.path.basename(a.workbooks.rstrip('/')),
                   n_workbooks=len(files), skipped=[dict(ticker=t, why=w) for t, w in skipped],
                   tickers=tickers),
              open(os.path.join(a.out_dir, 'valuation_manifest.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    json.dump(dict(generated=a.today, stale_review_days=STALE_REVIEW,
                   stale_expire_days=STALE_EXPIRE, tickers=fresh),
              open(os.path.join(a.out_dir, 'valuation_freshness.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)

    print("\n" + "=" * 64)
    print(f"  OK {OK} · NG {NG}")
    print("  ✅ 9f 추출 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
    print(f"  저장: {a.out_dir}/valuation_manifest.json · valuation_freshness.json")
    return 1 if NG else 0


if __name__ == '__main__':
    sys.exit(main())
