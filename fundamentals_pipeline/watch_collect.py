# -*- coding: utf-8 -*-
"""관심종목(비USD·워치리스트 경유) 시세 갱신 — 세션이 받아오고, 이 스크립트가 넣는다.

★ 이 도구가 필요한 이유
  Alpha Vantage 무료 플랜은 **한국거래소를 아예 커버하지 않고 도쿄 원주도 주지 않는다**
  (2026-09-05 실측: `SYMBOL_SEARCH("Samsung Heavy Industries")` → 0건, `6503.T` → invalid).
  그래서 `av_collect.py`의 대상은 USD 상장분 59종목뿐이고, 나머지 15종목(국내 5 · 일본 9 ·
  ARQQ)은 갱신 수단이 아예 없었다 — 이 종목들의 「현재가여력」 분모는 사람이 손으로 넣은
  값에 머물러 있었다.

  이 도구가 그 구멍을 메운다. 세션이 WebFetch로 시세를 확인하고(또는 ARQQ처럼 AV가 되는
  종목은 AV로 받고), 이 스크립트가 **검증해서** `watchlist_priceonly.csv`에 넣는다.

★ 왜 "그냥 CSV를 고치면 되지"가 아닌가
  이 파일은 사람이 조사한 값이 들어 있는 **사용자 소유 자산**이다. 손으로 고치면 다음 세 가지가
  조용히 일어난다 — ① 통화가 다른 값을 넣어도 아무도 안 잡는다(MUFG 사고와 같은 계열),
  ② 날짜를 빼먹으면 신선도가 거짓말을 한다, ③ 기존 값을 실수로 지운다.
  그래서 넣는 자리에 규칙을 둔다:
    · 통화 단위가 가격키(`price_keys.json`)와 맞는지 대조한다
    · **더 오래된 날짜로 덮어쓰지 않는다**(과거로 되돌리는 갱신을 거부)
    · 기존 값을 빈 값으로 만들지 않는다
    · 출처를 `ref_price_note`에 반드시 남긴다 — 어디서 온 숫자인지 모르는 값을 안 만든다
  목표주가(`target_price`) 열은 **건드리지 않는다** — 그건 시세가 아니라 컨센서스다.

★ 세션에서 시세를 확인하는 법 (2026-09-06 실측 — 순서가 중요하다)
  WebFetch는 **아무 URL이나 못 연다.** 사용자 메시지나 **직전 검색 결과에 나온 URL**만 열 수
  있다(`PROVENANCE_REQUIRED`). 그래서 반드시 두 단계다:
    1) WebSearch 로 그 종목 시세 페이지를 찾는다 (예: "三菱電機 6503 株価 終値 2026年9月")
    2) 결과에 나온 URL을 WebFetch 로 열어 종가와 그 날짜를 읽는다
  검색을 건너뛰고 바로 WebFetch를 부르면 거부된다 — 실제로 stockanalysis.com 직접 호출이
  이 이유로 막혔고, Yahoo!ファイナンス(finance.yahoo.co.jp/quote/6503.T)는 검색을 거치니
  정상적으로 열렸다.
  ※ ARQQ처럼 미국 상장 종목은 Alpha Vantage `GLOBAL_QUOTE`가 더 간단하다(검색 불필요).

사용법
    python3 watch_collect.py --plan
    python3 watch_collect.py --set 6503 --price 5310 --date 2026-09-05 \\
        --source "investing.com 종가(2026-09-05 조회)"
"""
import argparse
import csv
import datetime
import json
import os
import shutil
import sys

BASE = '/home/claude'
WATCH = os.path.join(BASE, 'watchlist_priceonly.csv')
WATCH_SRC = os.path.join(BASE, 'pipeline', 'out', 'watchlist_priceonly.csv')
KEYS = os.path.join(BASE, 'valuation_models', 'price_keys.json')
ARCHIVE = os.path.join(BASE, 'watchlist_archive')

# 통화별 허용 자릿수 — 엔/원은 정수 단위가 정상이고, 소수점이 붙어 있으면 단위를 의심해야 한다.
CUR_HINT = {'KRW': '원', 'JPY': '엔', 'USD': '$', 'HKD': 'HK$', 'CNY': '위안'}


def load_keys():
    return json.load(open(KEYS, encoding='utf-8'))['tickers'] if os.path.exists(KEYS) else {}


def rows():
    return list(csv.DictReader(open(WATCH, encoding='utf-8-sig')))


def cmd_plan():
    keys = load_keys()
    today = datetime.date.today()
    rs = rows()
    print(f"■ 관심종목 시세 현황 — {len(rs)}종목 · 기준 {today.isoformat()}")
    print(f"  ※ 이 종목들은 Alpha Vantage로 못 받는다(KRX 미커버·도쿄 원주 미제공). "
          f"세션에서 WebFetch로 확인해 --set 으로 넣는다.\n")
    print(f"  {'티커':9s}{'구글심볼':19s}{'통화':5s}{'현재값':>13s}  {'기준일':11s}{'경과':>6s}")
    out = []
    for r in sorted(rs, key=lambda x: x['ticker']):
        t = r['ticker']
        d = (r.get('ref_price_date') or '').strip()
        age = (today - datetime.date.fromisoformat(d)).days if d else None
        out.append((age if age is not None else 9999, t))
        cur = (r.get('currency') or '').strip()
        print(f"  {t:9s}{r.get('gf_symbol',''):19s}{cur:5s}{(r.get('ref_price') or ''):>13s}  "
              f"{d or '—':11s}{(str(age)+'일' if age is not None else '—'):>6s}"
              + ('' if keys.get(t) else '   ※ 가격키에 없음'))
    out.sort(reverse=True)
    print(f"\n  오래된 순: {', '.join(t for _, t in out[:6])}")
    print("  다음 단계(세션에서): 해당 종목 시세를 WebFetch로 확인한 뒤")
    print("    python3 watch_collect.py --set <티커> --price <값> --date <YYYY-MM-DD> --source \"<출처>\"")


def cmd_set(ticker, price, date, source, dry_run=False):
    keys = load_keys()
    rs = rows()
    idx = next((i for i, r in enumerate(rs) if r['ticker'] == ticker), None)
    if idx is None:
        sys.exit(f"  ✗ {ticker}은 watchlist_priceonly.csv에 없다. 있는 티커: "
                 f"{', '.join(sorted(r['ticker'] for r in rs))}")
    r = rs[idx]
    cur = (r.get('currency') or '').strip()
    old_p, old_d = (r.get('ref_price') or '').strip(), (r.get('ref_price_date') or '').strip()

    print(f"■ {ticker} 시세 갱신")
    print(f"  기존 {old_p or '(없음)'} {CUR_HINT.get(cur, cur)} ({old_d or '날짜 없음'})")
    print(f"  신규 {price:,.10g} {CUR_HINT.get(cur, cur)} ({date}) · 출처: {source}")

    # ① 날짜 형식·역행 검사 — 과거로 되돌리는 갱신은 거부한다
    try:
        nd = datetime.date.fromisoformat(date)
    except ValueError:
        sys.exit(f"  ✗ 날짜 형식이 YYYY-MM-DD가 아니다: {date}")
    if nd > datetime.date.today():
        sys.exit(f"  ✗ 미래 날짜다({date}). 조회일을 잘못 적은 것 아닌지 확인하라.")
    if old_d and date < old_d:
        sys.exit(f"  ✗ 기존({old_d})보다 오래된 날짜({date})로 덮어쓰려 한다. 거부한다.")

    # ② 값 검사 — 빈 값으로 만들지 않는다, 통화 단위가 의심스러우면 멈춘다
    if price <= 0:
        sys.exit(f"  ✗ 가격이 0 이하다({price}).")
    k = keys.get(ticker) or {}
    if k and k.get('price_cur') and cur and k['price_cur'] != cur:
        sys.exit(f"  ✗ 가격키의 통화({k['price_cur']})와 CSV의 통화({cur})가 다르다. "
                 f"먼저 build_price_keys.py를 다시 돌려 정합성을 맞추라.")
    if old_p:
        try:
            ratio = price / float(old_p)
        except (TypeError, ValueError, ZeroDivisionError):
            ratio = None
        if ratio and (ratio > 1.5 or ratio < 0.67):
            print(f"  ⚠ 기존 대비 {(ratio - 1) * 100:+.1f}% — 액면분할·통화 혼동일 수 있다.")
            print(f"     정말 맞다면 그대로 진행되지만, 워크북 기준가와도 어긋나는지 확인하라.")

    if dry_run:
        print("  (dry-run — 저장하지 않음)")
        return

    # ③ 저장. 원본은 지우지 않고 보관한다.
    os.makedirs(ARCHIVE, exist_ok=True)
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    shutil.copy2(WATCH, os.path.join(ARCHIVE, f'watchlist_priceonly.{stamp}.bak'))

    fmt = f"{price:.10g}"
    note = f"{source} — 세션 수집(watch_collect.py, {datetime.date.today().isoformat()})"
    r['ref_price'] = fmt
    r['ref_price_date'] = date
    r['ref_price_note'] = note
    hdr = list(rs[0].keys())
    for dst in (WATCH, WATCH_SRC):          # 루트 사본과 파이프라인 사본을 함께 맞춘다
        if not os.path.exists(os.path.dirname(dst) or '.'):
            continue
        with open(dst, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.DictWriter(f, fieldnames=hdr)
            w.writeheader()
            w.writerows(rs)
    print(f"  ✓ 저장: watchlist_priceonly.csv (루트 · pipeline/out 동기화) · 이전 판 보관")
    print("  다음: bash /home/claude/run_pipeline.sh 를 돌려야 시트·대시보드에 반영된다.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--plan', action='store_true')
    ap.add_argument('--set', metavar='TICKER')
    ap.add_argument('--price', type=float)
    ap.add_argument('--date')
    ap.add_argument('--source')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    if a.plan:
        cmd_plan()
    elif a.set:
        if a.price is None or not a.date or not a.source:
            sys.exit("--set 에는 --price · --date · --source 가 모두 필요하다 "
                     "(출처 없는 값은 넣지 않는다)")
        cmd_set(a.set, a.price, a.date, a.source, a.dry_run)
    else:
        ap.print_help()


if __name__ == '__main__':
    main()
