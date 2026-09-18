# -*- coding: utf-8 -*-
"""
price_keys.json 생성 — 워크북 74종목의 「가격키」(어느 시세 피드를, 어느 통화로 읽어야 하는가)

★ 이 파일이 존재하는 이유 (2026-09-05 실사고)
  그룹A·B 요약을 만들면서 MUFG의 상승여력이 +16,847%로 나왔다. 계산은 맞았고 데이터가 어긋나 있었다 —
  워크북은 도쿄증권거래소 원주(8306, ¥3,529)를 기준으로 만들어졌는데 sheet_export.csv의 기준종가는
  뉴욕증권거래소 ADR 달러가($22.90)였다. 통화도 상장시장도 다른 두 숫자를 나눈 것이다.
  사람이 눈으로 봤으니 잡혔지, 매일 도는 오버레이가 이걸 자동으로 계산하면 매일 재생산된다.

  그래서 「현재가 대비 여력」을 계산하기 전에 **워크북 통화와 시세 피드 통화가 같은지** 먼저 본다.
  다르면 환산하지 않고 **공란**으로 둔다 — 환산은 새 판단이고, 이 프로젝트는 빈 값이 지어낸 값보다
  낫다는 원칙으로 돌아간다.

생성 규칙 (전부 기존 파일에서 읽는다 — 새 숫자를 만들지 않는다)
  · workbook_cur : valuation_manifest.json의 currency ($ ¥ 원 엔 → ISO)
  · price_source : pipeline/out/prices.csv에 있으면 "prices", 없으면 watchlist_priceonly.csv의 "watchlist"
  · price_cur    : prices.csv는 상장시장 통화(현재 전부 USD), watchlist는 그 파일의 currency 열
  · comparable   : workbook_cur == price_cur 일 때만 true

수동 예외(EXCEPTIONS)는 "자동 판정이 comparable=true라고 해도 사람이 아니라고 못 박은" 경우에만 쓴다.
지금은 MUFG 한 건 — 자동 판정으로도 이미 false지만, 왜 false인지 사유를 남기려고 명시한다.
"""
import csv
import datetime
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)

# 매니페스트 통화 표기 → ISO. 워크북마다 표기가 달라서(¥와 엔이 같은 뜻) 여기서 한 번에 맞춘다.
CUR_ISO = {"$": "USD", "¥": "JPY", "엔": "JPY", "원": "KRW", "€": "EUR", "£": "GBP"}

# prices.csv(=파이프라인 정규화 가격층)는 SEC 채점 유니버스 기준이라 전부 미국 상장분이다.
# 미국 상장분은 달러다 — 원주가 아니라 ADR인 종목(MUFG)이 섞여 있어도 통화는 달러라는 뜻이고,
# 그게 정확히 이 파일이 잡으려는 함정이다.
PRICES_CUR = "USD"

# ★ 2026-09-05 실측 — Alpha Vantage 무료 플랜의 해외 상장 커버리지 (설계 문서의 미검증 항목 해소)
#   · 도쿄증권거래소: `TIME_SERIES_DAILY(symbol="6503.T")` → invalid_request 거부.
#     SYMBOL_SEARCH("Mitsubishi Electric")는 프랑크푸르트(EUR)와 미국 OTC(USD, MIELY·MIELF)만
#     돌려준다 — **엔화 원주 시세는 무료 플랜에 없다.**
#   · 한국거래소: SYMBOL_SEARCH("Samsung Heavy Industries") → 결과 0건. **KRX 커버리지 자체가 없다.**
#   결론: 비USD 워크북 15종목(그룹A 14 + MUFG 도쿄 원주)은 일일 수집 작업으로 덮을 수 없다.
#   이들의 시세 원천은 watchlist_priceonly.csv로 남는다. 여기서 미국 OTC/프랑크푸르트 사본을
#   끌어다 쓰면 MUFG와 똑같은 통화 불일치를 새로 만드는 것이므로 하지 않는다.
BENCHMARKS = {
    "SPY": dict(note="9aj층 판정 성과표의 참고 기준선(S&P 500 ETF). av_collect.py가 prices_av/_bench_SPY.csv로 "
                     "받는다 — '_' 접두라 s1_normalize·유니버스·팩터에 절대 안 들어간다. 주 기준선은 유니버스 "
                     "동일가중(EW)이고 SPY는 '이 유니버스에 있을 가치가 있었나'만 답한다. 2026-09-11 신설 · "
                     "QQQ는 검수에서 제외(EW와 SPY 사이 값을 하나 더 얹을 뿐)."),
}
EXCEPTIONS = {
    "MUFG": dict(
        comparable=False,
        note="워크북은 도쿄증권거래소 원주(8306) 엔화 기준, 시세 피드는 뉴욕증권거래소 ADR 달러(구글심볼 MUFG). "
             "통화·상장시장이 모두 달라 현재가 여력을 계산하지 않는다(환산도 하지 않는다). "
             "MUFG의 현재가 여력이 필요하면 도쿄 원주 시세를 별도 피드로 추가해야 한다 — "
             "2026-09-05 그룹요약 작성 중 +16,847%라는 값이 나와 발견한 실사고.",
    ),
    # ★ 2026-09-07 — CCJ(Cameco)를 워크북이 생기기 **전에** 미리 막아 둔다.
    #   CCJ는 캐나다 발행인이고 재무제표를 **CAD로 보고**한다(패널에도 CAD 그대로 넣었다).
    #   시세 피드는 뉴욕증권거래소 USD다. 워크북을 만드는 사람이 이걸 모르고 USD 기준으로
    #   적정가치를 쓰면 MUFG와 똑같은 사고가 난다 — 그때는 값이 +16,847%처럼 눈에 띄었지만,
    #   CAD/USD는 환율이 1.3배 근처라 **틀린 값이 그럴듯해 보인다**는 게 더 위험하다.
    #   워크북이 아직 없어서 아래 doc["_예약된_예외"]에만 실린다(등록됐다는 사실이 남는다).
    "CCJ": dict(
        comparable=False,
        note="재무제표는 캐나다달러(CAD, IFRS 40-F/6-K), 시세 피드는 뉴욕증권거래소 USD. 통화가 달라 "
             "현재가 여력을 계산하지 않는다(환산도 하지 않는다). CCJ의 현재가 여력이 필요하면 "
             "CAD/USD 환산을 명시적으로 설계해 넣어야 한다 — MUFG와 달리 값이 그럴듯해 보여서 "
             "눈으로는 안 잡힌다.",
    ),
}


def main():
    manifest = json.load(open(os.path.join(HERE, "valuation_manifest.json"), encoding="utf-8"))
    tickers = manifest["tickers"]

    have_prices = set()
    ppath = os.path.join(BASE, "pipeline", "out", "prices.csv")
    if os.path.exists(ppath):
        for r in csv.DictReader(open(ppath, encoding="utf-8-sig")):
            have_prices.add(r["ticker"])

    watch = {}
    wpath = os.path.join(BASE, "watchlist_priceonly.csv")
    if os.path.exists(wpath):
        for r in csv.DictReader(open(wpath, encoding="utf-8-sig")):
            watch[r["ticker"]] = r

    out = {}
    unresolved = []
    for tk, d in tickers.items():
        wb_cur = CUR_ISO.get(d.get("currency", "$"), "")
        if tk in have_prices:
            src, sym, px_cur = "prices", tk, PRICES_CUR
        elif tk in watch:
            src, sym = "watchlist", tk
            px_cur = (watch[tk].get("currency") or "").strip().upper()
        else:
            src, sym, px_cur = "", "", ""
            unresolved.append(tk)

        comparable = bool(wb_cur and px_cur and wb_cur == px_cur)
        note = ""
        if tk in EXCEPTIONS:
            comparable = EXCEPTIONS[tk]["comparable"]
            note = EXCEPTIONS[tk]["note"]
        elif not src:
            note = "시세 피드를 찾지 못함 — prices.csv에도 watchlist_priceonly.csv에도 없다. 현재가 여력 공란."
        elif not comparable:
            note = f"워크북 통화({wb_cur})와 시세 통화({px_cur})가 달라 현재가 여력을 계산하지 않는다."

        out[tk] = dict(workbook_cur=wb_cur, price_source=src, price_symbol=sym,
                       price_cur=px_cur, comparable=comparable, note=note)

    doc = {
        "_note": "워크북 통화와 시세 피드 통화가 같을 때만 현재가 여력을 계산한다. 다르면 공란 — 환산하지 않는다. "
                 "종목이 늘거나 상장시장·ADR 비율이 바뀌면 build_price_keys.py를 다시 돌린다(EXCEPTIONS는 손으로 유지).",
        "generated": datetime.date.today().isoformat(),
        "sources": ["valuation_manifest.json", "pipeline/out/prices.csv", "watchlist_priceonly.csv"],
        "tickers": out,
        # ★ 워크북이 아직 없는 종목에 대한 예외는 여기 남긴다. 워크북이 생기면 자동으로
        #   tickers 쪽으로 옮겨간다 — "등록해 뒀는데 조용히 사라졌다"를 막는 자리다.
        "_예약된_예외": {tk: dict(EXCEPTIONS[tk], 사유="아직 밸류에이션 워크북이 없어 tickers에 안 들어감")
                         for tk in EXCEPTIONS if tk not in out},
        # ★ 2026-09-11 — 9aj층 판정 성과표의 벤치마크. tickers(채점 유니버스)와 **다른 키**에 두는 게
        #   요점이다: av_collect.py가 prices_av/_bench_<티커>.csv로 받고, '_' 접두라 s1_normalize·
        #   유니버스·팩터에 절대 섞이지 않는다. 다시 돌려도 사라지지 않게 여기서 생성한다.
        "_벤치마크": BENCHMARKS,
    }
    dst = os.path.join(HERE, "price_keys.json")
    json.dump(doc, open(dst, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    n_cmp = sum(1 for v in out.values() if v["comparable"])
    print(f"saved {dst} — {len(out)}종목 (비교가능 {n_cmp} · 불가 {len(out) - n_cmp})")
    for tk, v in out.items():
        if not v["comparable"]:
            print(f"  ✗ {tk}: 워크북 {v['workbook_cur'] or '?'} vs 시세 {v['price_cur'] or '없음'} — {v['note'][:60]}")
    if unresolved:
        print(f"  ※ 시세 피드 없음: {unresolved}")


if __name__ == "__main__":
    main()


