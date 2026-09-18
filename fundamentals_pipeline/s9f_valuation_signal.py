# -*- coding: utf-8 -*-
"""9f층 — 밸류에이션 반증가능출력 4개 필드 승격 (2026-09-04 신설).

'제안해준 순서로 이어서 진행' 합의의 고도화 1단계: 밸류에이션 파일럿 워크북
(최초 MUFG·VRT·MRK·SPCX·IONQ 5종목, valuation_models/*.xlsx)의 Summary 탭 "반증 가능 출력"
블록에서 목표주가·투자기간·논지·킬 기준 4개 필드를 sheet_export.csv 열로 승격한다.
★ 2026-09-05: GLW·COHR·COIN·HOOD 4종목 추가로 총 9개 워크북 — 개수는 하드코딩돼 있지 않고
  valuation_manifest.json의 tickers 딕셔너리를 그대로 순회하므로 이 파일 자체는 무변경.

이 층은 valuation_models/extract_manifest.py가 만든 valuation_manifest.json을 읽기만 한다
(워크북을 직접 열지 않음 — 무거운 openpyxl 로드를 매 파이프라인 실행마다 반복하지 않기 위해).
extract_manifest.py 자체는 자동 트리거가 없다 — 워크북이 바뀌면 사람이 다시 돌려야 한다
(온톨로지.md "밸류에이션 4개 필드는 언제 갱신되는가" 절 참고). 이 층은 그 결과물이 있으면
읽고 반영할 뿐이다.

★ 새 원점수가 아니다 — filing_alert(9d층)·주간관측 등과 같은 원칙. 이 층이 투자점수·판정·
  건전성등급을 바꾸지 않는다. 목표주가도 "이 값이 맞다"는 주장이 아니라 워크북에 이미 있는
  값을 그대로 옮기는 것 — sheet_export.csv 열은 어디까지나 읽기전용 참고다.

★ 해제 규칙 없음 — 5개 워크북은 사람이 대화 세션에서 만들고 고치는 정적 자산이라, 예측정확도
  (prediction_accuracy.csv)처럼 "검증된 과거 기록"에 가깝다. 신선도로 자동 해제할 대상이
  아니다. 워크북이 갱신되면 값 자체가 바뀔 뿐이다.

★ valuation_manifest.json이 없으면 "아직 추출을 안 돌렸다"는 정상 상태 — 실패로 취급하지
  않고 5개 필드 모두 공란으로 건너뛴다.
"""
import csv
import json
import os
import sys

OUT = '/home/claude/pipeline/out'
MANIFEST_SRC = '/home/claude/valuation_models/valuation_manifest.json'
# ★ 2026-09-05 추가: 신선도·가격키.
#   목표주가는 "그날 그 가격 기준의 판단"인데 그 '그날'이 시트 어디에도 안 보였다 — 6개월 전
#   숫자와 어제 숫자가 똑같은 모양으로 나란히 있었다는 뜻이다. 두 파일 다 없으면 정상 상태로
#   건너뛴다(공시신호·최근변화와 같은 부재 처리 원칙).
FRESH_SRC = '/home/claude/valuation_models/valuation_freshness.json'
KEYS_SRC = '/home/claude/valuation_models/price_keys.json'
# ★ 2026-09-05 2단계(T0 시세 오버레이): 워크북 파일은 한 바이트도 건드리지 않고, 최신 종가에
#   대한 여력만 따로 계산해 나란히 보여준다. 워크북 여력(빌드 기준가 대비)은 그대로 두고
#   "그때 대비"와 "지금 대비"를 둘 다 보이게 하는 것이 목적이다.
#   가격 원천은 이미 있는 두 파일뿐 — 새 수집 경로를 만들지 않는다.
# ★ 2026-09-06 교체: prices.csv → prices_latest.csv.
#   prices.csv의 소스 선택 규칙은 "긴 쪽을 쓴다"라서 길이만 보고 신선도를 안 본다 —
#   1000행짜리 8/28 계열이 100행짜리 9/5 계열을 이긴다. 수익률 시계열에는 그게 맞지만
#   (수정주가/미수정을 한 계열에 섞으면 안 되므로) "지금 주가 대비 여력"에는 9일 묵은 값이
#   그대로 나간다. 그래서 1층이 최신 한 점만 따로 뽑아 둔 파일을 쓴다 — 점 조회 전용이라
#   소스가 섞여도 문제가 없다. 없으면 예전 파일로 되돌아간다(구버전 호환).
PRICES_SRC = f'{OUT}/prices_latest.csv'
PRICES_FALLBACK = f'{OUT}/prices.csv'
WATCH_SRC = '/home/claude/watchlist_priceonly.csv'    # SEC 비대상 관심종목(15종목)
DRIFT_REVIEW = 0.20   # 기준가 대비 ±20% 이상 벌어지면 '재검토 후보(가격)' — 초기값
# ★ 2026-09-06(T1 세션판): 컨센서스 드리프트. 워크북이 만들어질 때 시장이 보던 목표주가
#   (재무입력 탭 「컨센서스 목표주가」)와 지금 값을 비교한다. 컨센서스가 맞다는 뜻이 아니라
#   '내 판단 이후 시장 시각이 얼마나 움직였나'를 표시할 뿐이다 — 워크북 값을 덮어쓰지 않는다.
CONS_SRC = '/home/claude/consensus_latest.csv'
CONS_DRIFT_REVIEW = 0.15

OK = NG = 0


def chk(n, a, b):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a} vs {b})"))
    OK += g
    NG += (not g)


def fmt_price(cur, v):
    """★ 2026-09-05 수정: 원래 ¥가 아니면 전부 $로 찍었다. 그룹A 워크북 14종목은 통화 표기가
    '원'·'엔'(접미형)이라 1,070,443원짜리 목표주가가 '$1,070,443.81'로 나오고 있었다 —
    시트(59종목)에는 이 종목들이 없어 눈에 안 띄었지만 매니페스트 신호에는 그대로 실렸다.
    접두 기호(￦ 대신 $·¥)와 접미 한글(원·엔)을 원문 표기 그대로 살려 찍는다."""
    if v is None:
        return ''
    if cur == '¥':
        return f"¥{v:,.0f}"
    if cur in ('원', '엔'):
        return f"{v:,.0f}{cur}"
    return f"${v:,.2f}"


FRESH = json.load(open(FRESH_SRC, encoding='utf-8')).get('tickers', {}) if \
    os.path.exists(FRESH_SRC) else {}
KEYS = json.load(open(KEYS_SRC, encoding='utf-8')).get('tickers', {}) if \
    os.path.exists(KEYS_SRC) else {}


def load_latest_prices():
    """티커 → (날짜, 종가). prices.csv가 1순위, 없으면 watchlist_priceonly.csv.
    수정주가(adjclose)가 아니라 종가(close)를 쓴다 — 목표주가가 명목 주가라 같은 축이어야 한다."""
    out = {}
    import csv as _csv
    if os.path.exists(PRICES_SRC):
        for r in _csv.DictReader(open(PRICES_SRC, encoding='utf-8-sig')):
            try:
                out[r['ticker']] = (r['date'], float(r['close']))
            except (TypeError, ValueError):
                pass
    elif os.path.exists(PRICES_FALLBACK):
        best = {}
        for r in _csv.DictReader(open(PRICES_FALLBACK, encoding='utf-8-sig')):
            t, d = r['ticker'], r['date']
            if t not in best or d > best[t][0]:
                try:
                    best[t] = (d, float(r['close']))
                except (TypeError, ValueError):
                    pass
        out.update(best)
    if os.path.exists(WATCH_SRC):
        import csv as _csv
        for r in _csv.DictReader(open(WATCH_SRC, encoding='utf-8-sig')):
            t = (r.get('ticker') or '').strip()
            if not t or t in out:
                continue
            try:
                out[t] = (r.get('ref_price_date', ''), float(r['ref_price']))
            except (TypeError, ValueError, KeyError):
                pass
    return out


PX = load_latest_prices()

CONS_LATEST = {}
if os.path.exists(CONS_SRC):
    for _r in csv.DictReader(open(CONS_SRC, encoding='utf-8-sig')):
        try:
            CONS_LATEST[_r['ticker']] = (float(_r['consensus']), _r.get('collected_on', ''))
        except (TypeError, ValueError, KeyError):
            pass


def consensus_drift_of(tk):
    """(표시 문자열, 재검토 사유). 기준선이나 최신값이 없으면 공란 — 지어내지 않는다."""
    f = FRESH.get(tk) or {}
    base = f.get('consensus_base')
    cur = CONS_LATEST.get(tk)
    if not base or not cur:
        return '', ''
    d = cur[0] / base - 1
    mark = '⚠ ' if abs(d) >= CONS_DRIFT_REVIEW else ''
    md = cur[1][5:] if len(cur[1]) >= 10 else cur[1]
    return (f"{mark}{d * 100:+.1f}% ({md} 수집)",
            '컨센서스' if abs(d) >= CONS_DRIFT_REVIEW else '')


def overlay_of(tk, target_price, cur):
    """(현재가여력 문자열, 기준가괴리 문자열, 재검토사유). 계산 조건이 하나라도 안 맞으면 공란이다.
    ★ 통화가 다르면 환산하지 않고 계산 자체를 하지 않는다 — 환산은 새 판단이다(MUFG 선례)."""
    blank = ('', '', '')
    if target_price is None:
        return blank
    # ★ 2026-09-09 코덱스 코드감사 warning 수정 — price_keys.json에 그 티커 항목이 아예 없으면
    #   (build_price_keys.py가 새 워크북을 아직 못 따라잡았거나 등록이 빠졌을 때) k가 빈
    #   딕셔너리가 되고, 옛 코드는 `if k and ...`로 그 경우를 건너뛰어 "비교 가능함이 확인된
    #   것"처럼 계산을 강행했다. MUFG 사고(엔화 목표가·달러 시세를 그대로 나눠 +16,847%를
    #   만든 사건)와 같은 종류의 사고가 "항목이 아예 없는" 새 워크북에서 재발할 수 있다
    #   (재현됨: test_unknown_currency_comparability_is_allowed). 항목이 없으면 "비교 가능함이
    #   확인되지 않았다"이므로 계산하지 않는다 — comparable=True로 명시된 경우에만 계산한다.
    k = KEYS.get(tk)
    if not k or not k.get('comparable', False):
        return ('', '', '')          # 통화·피드 불일치(또는 미확인)는 「밸류신선도」 열이 꼬리표로 알린다
    p = PX.get(tk)
    if not p or not p[1]:
        return blank
    pdate, close = p
    up = target_price / close - 1
    f = FRESH.get(tk) or {}
    base = f.get('price_ref')
    drift_s, why = '', ''
    if base:
        drift = close / base - 1
        mark = '⚠ ' if abs(drift) >= DRIFT_REVIEW else ''
        drift_s = f"{mark}{drift * 100:+.1f}%"
        if abs(drift) >= DRIFT_REVIEW:
            why = '가격'
    unit = '¥' if cur == '¥' else ('$' if cur == '$' else '')
    px_s = f"{unit}{close:,.2f}" if unit == '$' else f"{unit}{close:,.0f}{'' if unit else cur}"
    md = pdate[5:] if len(pdate) >= 10 else pdate
    return (f"{up * 100:+.1f}% ({md} {px_s} 대비)", drift_s, why)


def fmt_freshness(tk):
    """「밸류신선도」 열 문자열. 값 판단이 아니라 날짜 표시다 —
    '2026-09-04 기준 · 1일' 처럼 언제 기준의 판단인지만 적는다.
    단계가 신선이 아니면 앞에 붙이고, 통화 불일치·이벤트 태그가 있으면 뒤에 붙인다."""
    f = FRESH.get(tk) or {}
    d, age, stage = f.get('price_ref_date'), f.get('age_days'), f.get('stage') or ''
    if not d:
        return ''
    s = f"{d} 기준"
    if age is not None:
        s += f" · {age}일"
    if stage and stage != '신선':
        s = f"⚠ {stage} · " + s
    # ★ 2026-09-09 — overlay_of()와 같은 이유로 기준을 통일한다: 항목이 없으면(k가 빈 값)
    #   "확인된 적 없음"이므로 확정된 불일치와 구분해 표시한다.
    k = KEYS.get(tk)
    if not k:
        s += " · 통화확인안됨"
    elif not k.get('comparable', False):
        s += " · 통화불일치"
    return s


print("① 밸류에이션 매니페스트 — valuation_manifest.json")
signal = {}
if not os.path.exists(MANIFEST_SRC):
    print("     valuation_manifest.json 없음 — extract_manifest.py를 아직 안 돌렸다는 뜻.")
    print("     정상 상태다 (실패 아님) — 5개 필드 전부 공란으로 건너뛴다.")
else:
    manifest = json.load(open(MANIFEST_SRC, encoding='utf-8'))
    rubric_v = manifest.get('rubric_version', '')
    tickers = manifest.get('tickers', {})
    print(f"     루브릭 버전 {rubric_v} · 종목 {len(tickers)}개")
    need_keys = {'target_price', 'horizon_m', 'thesis', 'kills'}
    for tk, d in tickers.items():
        head_ok = need_keys <= set(d.keys())
        chk(f"{tk} 필드가 4개 다 있다 (target_price·horizon_m·thesis·kills)", head_ok, True)
        cur = d.get('currency', '$')
        tp = d.get('target_price')
        tp_disp = ''
        if tp is not None:
            tp_disp = f"{fmt_price(cur, tp)} (확률가중 · {rubric_v})"
        hz = d.get('horizon_m')
        hz_disp = f"{hz}개월" if hz is not None else ''
        thesis_disp = ' | '.join(d.get('thesis') or [])
        kills_disp = ' | '.join(d.get('kills') or [])
        up_disp, drift_disp, why = overlay_of(tk, tp, cur)
        signal[tk] = dict(target_price=tp_disp, horizon=hz_disp,
                           thesis=thesis_disp, kills=kills_disp,
                           rubric_version=rubric_v,
                           freshness=fmt_freshness(tk),
                           event=(FRESH.get(tk) or {}).get('event', ''),
                           upside_now=up_disp, price_drift=drift_disp, review_reason=why,
                           consensus_drift=consensus_drift_of(tk)[0])
    print(f"     신호 생성 {len(signal)}개 종목: {', '.join(sorted(signal)) or '(없음)'}")

    # ② 신선도·가격키 정합성 — 매니페스트와 같은 종목 집합을 보고 있는가.
    #    (워크북을 늘린 뒤 build_price_keys.py를 안 돌리면 여기서 걸린다)
    print("\n② 신선도·가격키 — valuation_freshness.json · price_keys.json")
    if not FRESH:
        print("     valuation_freshness.json 없음 — extract_manifest.py 구버전. 신선도 열은 공란.")
    else:
        chk("신선도 종목 집합이 매니페스트와 같다", set(FRESH) == set(tickers), True)
        n_stale = sum(1 for v in FRESH.values() if (v.get('stage') or '') not in ('', '신선'))
        n_nodate = sum(1 for v in FRESH.values() if not v.get('price_ref_date'))
        print(f"     재검토 후보 이상 {n_stale}종목 · 기준일 파싱 실패 {n_nodate}종목")
    if not KEYS:
        print("     price_keys.json 없음 — build_price_keys.py를 아직 안 돌렸다는 뜻. 통화 검사 건너뜀.")
    else:
        chk("가격키 종목 집합이 매니페스트와 같다", set(KEYS) == set(tickers), True)
        bad = [tk for tk, v in KEYS.items() if not v.get('comparable', True)]
        print(f"     현재가 여력 계산 불가(통화·피드 불일치) {len(bad)}종목: {', '.join(bad) or '(없음)'}")

    # ③ 시세 오버레이 — 워크북을 안 건드리고 최신 종가 대비 여력만 따로 계산했는가.
    print("\n③ 시세 오버레이 — prices.csv · watchlist_priceonly.csv")
    n_up = sum(1 for v in signal.values() if v.get('upside_now'))
    n_dr = sum(1 for v in signal.values() if v.get('review_reason') == '가격')
    print(f"     현재가 여력 산출 {n_up}/{len(signal)}종목 · 기준가 대비 ±{DRIFT_REVIEW * 100:.0f}% 이상 벌어진 종목 {n_dr}개")
    if signal:
        chk("현재가 여력이 통화 불일치 종목에는 비어 있다 (환산해서 메우지 않았다)",
            all(not signal.get(tk, {}).get('upside_now')
                for tk, v in KEYS.items() if not v.get('comparable', True)), True)
    # 가격 신선도 — 오버레이의 분모가 며칠 된 값인지. 값이 아니라 사실이므로 실패로 치지 않고 표시만 한다.
    if PX:
        import datetime as _dt
        today = _dt.date.today()
        ages = []
        for tk in signal:
            p = PX.get(tk)
            if p and p[0]:
                try:
                    ages.append((today - _dt.date.fromisoformat(p[0])).days)
                except ValueError:
                    pass
        if ages:
            ages.sort()
            med = ages[len(ages) // 2]
            print(f"     오버레이 분모(최신 종가)의 경과일 — 중앙값 {med}일 · 최소 {ages[0]}일 · 최대 {ages[-1]}일")
            if med >= 3:
                print(f"     ※ 시세가 {med}일 묵었다. 여력 숫자는 그 날짜 기준이며 오늘 가격이 아니다 "
                      f"(각 셀에 기준일을 함께 적어 둔다).")

json.dump(signal, open(f'{OUT}/valuation_signal_latest.json', 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)

print("\n" + "=" * 64)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 9f층 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
print(f"  저장: valuation_signal_latest.json({len(signal)})")

sys.exit(1 if NG else 0)


