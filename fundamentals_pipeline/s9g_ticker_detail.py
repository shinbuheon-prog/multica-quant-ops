# -*- coding: utf-8 -*-
"""9g층 -- 종목별 상세(Investing.com 스타일 1단계: 주요통계 · 재무건전성 · 가격모멘텀).

【이 층이 하는 일】
  sheet_export.csv(59종목, SEC 정기보고 대상 -- 사람이 손으로 채점한 판정·건전성등급·핵심배수를
  포함)와 watchlist_priceonly.csv(16종목, SEC 비대상 -- 가격·애널리스트 목표가만 있음)를 그대로
  합쳐 종목별 상세 카드용 JSON을 만든다. **새 숫자를 계산하지 않는다** -- 유일한 예외는
  워치리스트의 "목표가 대비 괴리율"인데, 이것도 이미 CSV에 있는 두 숫자(ref_price·target_price)를
  나누기만 한 것이지 새로 조사한 값이 아니다.

【두 유형이 근본적으로 다르다는 것을 화면에서도 숨기지 않는다】
  scored(59) = judgment_scores.csv/score5_full.py 등에서 사람이 SEC 원문을 직접 읽고 매긴 값.
  watchlist(16) = SEC 비대상이라 애초에 이 방식이 적용 안 됨 -- 재무건전성·투자점수 칸은
  "SEC 비대상"으로 정직하게 비워 둔다(Shin Invest 보드의 "분류불가(SEC 비대상)"와 같은 원칙).

【아직 없는 것 -- 다음 단계로 남긴다, 여기서 지어내지 않는다】
  뉴스·기술분석(RSI/MACD)·워치리스트 종목의 50일선 모멘텀(그건 Google Sheets 쪽에만 있고
  이 CSV 파이프라인엔 없다). 온톨로지.md와 대시보드 안내문에 그대로 "다음 단계" 로 적어 둔다.

【Stage 2(2026-09-03 추가) -- 적정가치(valuation) 필드】
  scored(37, 이후 OII·CRCL 추가로 39, 같은 날 후속 신규8 INSM·AMZN·GOOGL·TSLA·RVMD 추가로 44,
  2026-09-04 신규9 BEAM·TEM·CRWD·RKLB·QBTS·RGTI·JPM 추가로 51, 같은 날 후속 신규10
  ANET·PLTR·PFE·ALAB·MSFT·FORM·AAOI·ORCL 추가로 59)
  각각에 valuation 필드를 붙인다. 새로 계산하지 않고 두
  기존 산출물을 그대로 참조만 한다 -- judgment_scores.csv의 detail_file 유무(수작업 DCF 15종목)와
  light_valuation_calc.py의 그레이엄 넘버(공식형, detail_file 없는 전 종목을 매번 동적으로 뽑음
  -- 고정 22종목이 아니다). watchlist(16)는 아직 대상이 아니다.
  OII·CRCL(신규7)도 light_valuation_calc.py 대상에 자동으로 들어간다(detail_file이 없으므로) --
  다만 이번 세션엔 Alpha Vantage 쿼터 소진으로 av_overview_stage2.json에 값이 없어
  method='graham_formula'·fair_value=None·"산출불가 -- Alpha Vantage 또는 sheet_export.csv에
  없음"으로 정직하게 표시된다(method가 'unavailable'이 아니다 -- 대상군에는 속하는데 이번엔
  입력값만 없는 것과, 애초에 대상군이 아닌 것은 다르다). 쿼터가 풀려 값이 채워지면 다음 실행에서
  자동으로 계산된다.
"""
import csv, json, os

OUT = '/home/claude/pipeline/out'
os.makedirs(OUT, exist_ok=True)

SHEET_CSV = '/home/claude/sheet_export.csv'
WATCH_CSV = '/home/claude/watchlist_priceonly.csv'
JUDGE_CSV = '/home/claude/judgment_scores.csv'
# ★ 2026-09-21 — 입력은 detail_inputs/(보존 폴더)를 먼저 본다. pipeline/out은 산출물 폴더라
#   컨테이너가 바뀌면 사라진다 — 실제로 사라져서 s9g가 칸을 조용히 비운 채 돌았다.
#   (tools/restore_detail_inputs.py가 09-11판 화면에서 원래 모양으로 되살린 사본이 여기 있다)
INPUTS = '/home/claude/detail_inputs'
# ★ 2026-10-12 — 레포에는 이 두 입력이 ops/ledgers/에 있고(기기 detail_inputs/의 거울, #105),
#   bootstrap_workspace.py는 ops/ledgers/를 작업 공간 바로 아래(/home/claude/)로 **평평하게 편다.**
#   detail_inputs/와 pipeline/out/만 보면 레포만으로 세운 작업 공간(CI)에서 둘 다 「없다」가 되어
#   채점 70종목이 전부 valuation=unavailable로 조용히 비었다(source-path-missed-the-flattening과 같은 모양).
#   기기 보존 폴더가 먼저 이기고, 그다음 레포 거울, 마지막이 산출물 폴더다.
_FLAT = '/home/claude'
LIGHT_VAL_JSON = next((p for p in (f'{INPUTS}/light_valuation.json', f'{_FLAT}/light_valuation.json',
                                   f'{OUT}/light_valuation.json')
                       if os.path.exists(p)), f'{OUT}/light_valuation.json')
MANUAL_DCF_CSV = f'{INPUTS}/manual_dcf.csv'

# ── Stage 2(2026-09-03) -- 적정가치 두 갈래를 종목마다 명확히 구분해 붙인다 ──
#   detail_file이 있는 종목 = 종목당 수백 줄짜리 수작업 DCF 대시보드가 이미 있다(정밀도 우선).
#   나머지(22종목) = light_valuation_calc.py의 그레이엄 넘버(공식형, 성장률·할인율 가정 없음).
#   둘을 같은 숫자처럼 섞지 않는다 -- method 필드로 항상 구분해서 내보낸다.
_JUDGE_DETAIL = {}
if os.path.exists(JUDGE_CSV):
    with open(JUDGE_CSV, encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            _JUDGE_DETAIL[(r.get('ticker') or '').strip()] = (r.get('detail_file') or '').strip()
# judgment_scores.csv 09-18 복원본에는 detail_file 열이 없다(사람 소유라 여기서 고치지 않는다).
# 그 열이 비어 있는 종목만 detail_inputs/manual_dcf.csv로 채운다 — 사람 파일이 있으면 그쪽이 이긴다.
if os.path.exists(MANUAL_DCF_CSV):
    with open(MANUAL_DCF_CSV, encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            _t = (r.get('ticker') or '').strip()
            if _t and not _JUDGE_DETAIL.get(_t):
                _JUDGE_DETAIL[_t] = (r.get('detail_file') or '').strip()

_LIGHT_VAL = {}
if os.path.exists(LIGHT_VAL_JSON):
    _LIGHT_VAL = json.load(open(LIGHT_VAL_JSON, encoding='utf-8')).get('tickers', {})

# ★ 2026-09-05: 밸류에이션 워크북의 목표주가와 그 '기준일'을 종목 카드에 함께 싣는다.
#   지금까지 이 탭은 그레이엄 넘버(공식형)만 보여줬는데, 정작 사람이 손으로 만든 74개 워크북의
#   목표주가는 시트에만 있고 대시보드엔 없었다. 새로 계산하지 않고 매니페스트·신선도 파일을
#   그대로 옮긴다. 두 파일이 없으면 필드를 안 붙인다(부재는 정상 상태).
_VAL_DIR = '/home/claude/valuation_models'
# ★ 2026-09-05 2단계: 9f층이 이미 계산해 둔 시세 오버레이(현재가여력·기준가괴리)를 그대로 옮긴다.
#   여기서 다시 계산하지 않는다 — 같은 숫자를 두 곳에서 만들면 언젠가 어긋난다.
_VAL_SIGNAL = {}
if os.path.exists(f'{OUT}/valuation_signal_latest.json'):
    _VAL_SIGNAL = json.load(open(f'{OUT}/valuation_signal_latest.json', encoding='utf-8'))
_WB_MANIFEST = {}
_WB_FRESH = {}
_WB_KEYS = {}
if os.path.exists(f'{_VAL_DIR}/valuation_manifest.json'):
    _WB_MANIFEST = json.load(open(f'{_VAL_DIR}/valuation_manifest.json', encoding='utf-8')).get('tickers', {})
if os.path.exists(f'{_VAL_DIR}/valuation_freshness.json'):
    _WB_FRESH = json.load(open(f'{_VAL_DIR}/valuation_freshness.json', encoding='utf-8')).get('tickers', {})
if os.path.exists(f'{_VAL_DIR}/price_keys.json'):
    _WB_KEYS = json.load(open(f'{_VAL_DIR}/price_keys.json', encoding='utf-8')).get('tickers', {})


def workbook_valuation_of_(ticker):
    """워크북 목표주가 + 신선도. 값은 그대로 옮기고, 여력은 계산하지 않는다 —
    현재가 대비 여력은 통화·시점이 맞아야 성립하므로 2단계(시세 오버레이)에서 다룬다."""
    d = _WB_MANIFEST.get(ticker)
    if not d:
        return None
    f = _WB_FRESH.get(ticker) or {}
    k = _WB_KEYS.get(ticker)
    return {
        'target_price': d.get('target_price'),
        'currency': d.get('currency', '$'),
        'horizon_m': d.get('horizon_m'),
        'workbook': d.get('workbook') or d.get('source', ''),   # 9f 추출기는 'source'로 쓴다
        'price_ref_date': f.get('price_ref_date'),
        'price_ref': f.get('price_ref'),
        'age_days': f.get('age_days'),
        'stage': f.get('stage') or '신선',   # 9f는 신선을 빈 값으로 쓴다(extract_manifest 집계와 같은 규칙)
        'event': f.get('event', ''),
        # ★ 2026-09-09 코덱스 코드감사 warning 수정 — price_keys.json에 항목이 없으면(k가 None)
        #   "비교 가능함이 확인된 적 없음"이므로 True로 가정하지 않는다(s9f_valuation_signal.py의
        #   같은 수정과 동일 원칙 — MUFG 사고 재발 방지).
        'price_comparable': k.get('comparable', False) if k else False,
        'upside_now': (_VAL_SIGNAL.get(ticker) or {}).get('upside_now', ''),
        'price_drift': (_VAL_SIGNAL.get(ticker) or {}).get('price_drift', ''),
    }


def valuation_of_(ticker):
    if _JUDGE_DETAIL.get(ticker):
        return {'method': 'manual_dcf', 'note': '수작업 DCF(종목별 상세 밸류에이션 대시보드) 보유'}
    lv = _LIGHT_VAL.get(ticker)
    if lv is None:
        return {'method': 'unavailable', 'note': '적정가치 산출 대상 아직 아님'}
    if lv.get('fair_value') is None:
        return {'method': 'graham_formula', 'fair_value': None, 'upside_pct': None,
                'note': f'산출불가 -- {lv.get("reason", "")}'}
    return {'method': 'graham_formula', 'fair_value': lv['fair_value'], 'upside_pct': lv.get('upside_pct'),
            'note': '그레이엄 넘버(√22.5×EPS×BVPS) -- 보수적 공식값, 수작업 DCF와 다른 산식'}


def num_(s):
    s = (s or '').strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


tickers = {}

# ── 1) 채점종목(37, SEC 대상) -- sheet_export.csv가 최신 원천(9e층 필드까지 포함) ──
n_scored = 0
if os.path.exists(SHEET_CSV):
    with open(SHEET_CSV, encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            t = (r.get('티커') or '').strip()
            if not t:
                continue
            tickers[t] = {
                'type': 'scored',
                'name': r.get('종목명', ''),
                'sector': r.get('섹터', ''),
                'basket': r.get('바구니', ''),
                'price': num_(r.get('기준종가')),
                'price_date': r.get('가격일', ''),
                'verdict': r.get('판정', ''),
                'score': num_(r.get('투자점수')),
                'attractiveness': r.get('매력도', ''),
                'horizon': r.get('매매기간성향', ''),
                'health_grade': r.get('건전성등급', '') or None,
                'health_points': num_(r.get('건전성점수')),
                'key_multiple': r.get('핵심배수', ''),
                'skill_score': r.get('스킬점수', ''),          # 2026-09-08 — 스킬 심층분석(색인에서 옮긴 값)
                'deep_analysis': r.get('심층분석', ''),
                'filing_alert': r.get('공시신호', ''),
                'weekly_watch': r.get('주간관측', ''),
                'recent_change': r.get('최근변화', ''),
                'prediction_check': r.get('예측정확도', ''),
                'recent_opinion': r.get('최근의견', ''),
                'confidence': num_(r.get('신뢰도')),
                'price_obs': num_(r.get('가격관측치')),
                'last_filing_date': r.get('최근공시일', ''),
                'trade_cost_bp': num_(r.get('거래비용bp')),
                'scored_on': r.get('채점일', ''),
                'gf_symbol': r.get('구글심볼', ''),
                'valuation': valuation_of_(t),
                'workbook_valuation': workbook_valuation_of_(t),
            }
            n_scored += 1

# ── 2) 관심종목(14, SEC 비대상) -- watchlist_priceonly.csv, 재무건전성·투자점수 없음 ──
n_watch = 0
if os.path.exists(WATCH_CSV):
    with open(WATCH_CSV, encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            t = (r.get('ticker') or '').strip()
            if not t:
                continue
            ref_p = num_(r.get('ref_price'))
            tgt_p = num_(r.get('target_price'))
            # ★ 유일한 파생값 -- 이미 CSV에 있는 두 숫자를 나눈 것뿐, 새로 조사하지 않았다.
            upside = None
            if ref_p and tgt_p and ref_p > 0:
                upside = round((tgt_p / ref_p - 1) * 100, 1)
            tickers[t] = {
                'type': 'watchlist',
                'name': r.get('name', ''),
                'name_ko': r.get('name_ko', ''),
                'sector': None,   # SEC 비대상 -- 섹터 분류 체계가 지표와 다르므로 지어내지 않는다
                'basket': r.get('basket_name', ''),
                'exchange': r.get('exchange', ''),
                'price': ref_p,
                'price_date': r.get('ref_price_date', ''),
                'price_note': r.get('ref_price_note', ''),
                'target_price': tgt_p,
                'target_price_date': r.get('target_price_date', ''),
                'target_price_note': r.get('target_price_note', ''),
                'target_upside_pct': upside,
                'health_grade': None,   # SEC 비대상 -- 재무건전성 등급 산출 불가(구조적)
                'score': None,          # SEC 비대상 -- 투자점수 없음(구조적)
                'note': r.get('note', ''),
                'workbook_valuation': workbook_valuation_of_(t),
            }
            n_watch += 1

# ── 2b) 관심종목 중 개별 심층분석이 끝난 종목 덮어쓰기 (2026-09-03 추가) ──
#   SEC 비대상이라 구조적으로 None이던 health_grade/score를, 실제로 DART/언론/증권사
#   자료를 교차확인해 산출한 종목만 골라 실제 값으로 바꾼다. 나머지는 그대로 None(SEC 비대상)이다.
MANIFEST_PATH = next((p for p in (f'{INPUTS}/watchlist_researched_manifest.json',
                                  f'{_FLAT}/watchlist_researched_manifest.json',   # 레포 거울(위 LIGHT_VAL_JSON 주석)
                                  f'{OUT}/watchlist_researched_manifest.json')
                      if os.path.exists(p)), f'{OUT}/watchlist_researched_manifest.json')
n_researched = 0
if os.path.exists(MANIFEST_PATH):
    manifest = json.load(open(MANIFEST_PATH, encoding='utf-8')).get('researched', {})
    for t, m in manifest.items():
        if t not in tickers or tickers[t]['type'] != 'watchlist':
            continue
        detail_path = f"/home/claude/{m['detail_file']}"
        if not os.path.exists(detail_path):
            continue
        det = json.load(open(detail_path, encoding='utf-8'))
        v = tickers[t]
        v['researched'] = True
        v['researched_on'] = m.get('researched_on', '')
        v['research_method'] = m.get('method', '')
        v['health_grade'] = det.get('health_grade')
        v['health_points'] = det.get('health_points_100')
        v['health_items_scored'] = f"{det.get('n_items_scored')}/5"
        # ★ 통화 무관 처리 -- 009540~022100은 원화(KRW)뿐이었지만 4004(일본)부터 엔화(JPY) 등
        #   다른 통화가 섞인다. fcf/fair_value 키 이름이 통화별로 달라(fcf_trillion_krw vs
        #   fcf_trillion_jpy, fair_value_krw vs fair_value_jpy 등) 여러 후보 키를 순서대로 찾는다
        #   -- 하나의 키만 가정하면 통화가 다른 종목의 값이 조용히 None으로 빠지는 버그가 난다.
        _cur = det.get('currency', 'KRW')
        _fcf = det.get('fcf_trillion_krw')
        if _fcf is None:
            for _k in ('fcf_trillion_jpy', 'fcf_trillion_usd', 'fcf_trillion_chf', 'fcf_trillion_gbp'):
                if det.get(_k) is not None:
                    _fcf = det.get(_k); break
        v['fundamentals'] = {
            'fiscal_year': det.get('fiscal_year'), 'as_of': det.get('as_of'), 'currency': _cur,
            'current_ratio': det.get('current_ratio'), 'debt_to_equity': det.get('debt_to_equity'),
            'altman_z': det.get('altman_z'), 'interest_coverage': det.get('interest_coverage'),
            'fcf': _fcf,
        }
        gv = det.get('valuation_graham', {})
        _fv = gv.get('fair_value_krw')
        if _fv is None:
            for _k in ('fair_value_jpy', 'fair_value_usd', 'fair_value_chf', 'fair_value_gbp'):
                if gv.get(_k) is not None:
                    _fv = gv.get(_k); break
        v['researched_valuation'] = {
            'method': gv.get('method'), 'fair_value': _fv, 'currency': _cur,
            'upside_pct': gv.get('upside_pct'), 'note': gv.get('note'),
        }
        n_researched += 1

payload = {
    'generated_note': 'sheet_export.csv(scored) + watchlist_priceonly.csv(watchlist) 병합, 새 숫자 계산 없음 (워치리스트 target_upside_pct 제외)',
    'n_scored': n_scored,
    'n_watchlist': n_watch,
    'n_watchlist_researched': n_researched,
    'n_total': n_scored + n_watch,
    'tickers': tickers,
}
with open(f'{OUT}/ticker_detail.json', 'w', encoding='utf-8') as f:
    json.dump(payload, f, ensure_ascii=False, indent=1)

print(f'  종목별 상세 -- 채점 {n_scored}종목 · 관심종목 {n_watch}종목(심층분석 완료 {n_researched}) · 합계 {n_scored + n_watch}종목')
print(f'  저장: {OUT}/ticker_detail.json')

# ── 3) 자체 검증 ──
OK = NG = 0
def chk(name, cond, detail=''):
    global OK, NG
    if cond:
        OK += 1; print(f'  OK {name}')
    else:
        NG += 1; print(f'  NG {name}   {detail}')

# ★ 2026-09-04: 신규10 8종목(scored) + 삼성중공업 010140(watchlist) 추가로 51/13/64 → 59/14/73.
# ★ 2026-09-05: 아지노모토(2802)·하모닉드라이브시스템즈(6324) watchlist 추가로 14/73 → 16/75.
# ★ 2026-09-26 — 종목 수를 상수(69)로 박지 않는다. 명단은 universe_members.csv 한 곳이고, 여기서는
#   「0층이 그 명단을 하나도 흘리지 않았다」를 검사한다(명단이 늘면 검사도 같이 는다).
_N_MEMBERS = sum(1 for r in csv.DictReader(open('/home/claude/universe_members.csv', encoding='utf-8-sig')) if (r.get('ticker') or '').strip())
_N_WATCH = sum(1 for r in csv.DictReader(open(WATCH_CSV, encoding='utf-8-sig')) if (r.get('ticker') or '').strip()) if os.path.exists(WATCH_CSV) else 0
chk('scored = 명단 파일 종목 수 · watchlist = watchlist_priceonly.csv 행 수 (둘 다 흘리지 않았다)',
    n_scored == _N_MEMBERS and n_watch == _N_WATCH, f'실제 scored={n_scored}/{_N_MEMBERS} watch={n_watch}/{_N_WATCH}')
chk('scored 종목엔 health_grade/score 필드가 존재(빈 값이라도 키는 있음)',
    all('health_grade' in v and 'score' in v for v in tickers.values() if v['type'] == 'scored'))
chk('미분석 관심종목은 health_grade/score가 구조적으로 None(지어내지 않음) -- 심층분석 완료 종목은 예외',
    all(v['health_grade'] is None and v['score'] is None for v in tickers.values()
        if v['type'] == 'watchlist' and not v.get('researched')))
sample_up = next((v['target_upside_pct'] for v in tickers.values()
                   if v['type'] == 'watchlist' and v.get('target_price') and v.get('price')), None)
chk('워치리스트 목표가 괴리율이 최소 1건 계산됨(입력 2개 다 있는 경우)', sample_up is not None,
    f'실제 {sample_up}')

# Stage 2 -- valuation 필드 검증
_scored_v = {t: v for t, v in tickers.items() if v['type'] == 'scored'}
chk('scored 종목 전부 valuation 필드를 갖는다', all('valuation' in v for v in _scored_v.values()))
_n_manual = sum(1 for v in _scored_v.values() if v['valuation']['method'] == 'manual_dcf')
_n_formula = sum(1 for v in _scored_v.values() if v['valuation']['method'] == 'graham_formula')
_n_unavail = sum(1 for v in _scored_v.values() if v['valuation']['method'] == 'unavailable')
# ★ 2026-09-07 — 「unavailable 0」을 더는 강요하지 않는다. 채점 보류 종목(judgment_scores.csv에
#   행이 없는 종목)은 그레이엄 넘버의 대상군 자체가 아니라 valuation.method가 unavailable이 된다.
#   0을 강요하면 없는 채점을 만들어 넣게 된다 — 대신 **unavailable이 정확히 채점 보류 종목과
#   같은지**를 본다. 보류 사유가 없는 종목이 unavailable로 새면 그때 깨진다.
import json as _json2, os as _os2
_UR2 = '/home/claude/unscored_reasons.json'
_HOLD2 = set(_json2.load(open(_UR2, encoding='utf-8'))['종목']) if _os2.path.exists(_UR2) else set()
_unavail_set = sorted(t for t, v in _scored_v.items() if v['valuation']['method'] == 'unavailable')
chk('valuation 방법이 manual_dcf + graham_formula로 채점 종목 전체를 덮는다',
    _n_manual + _n_formula == n_scored - len(_unavail_set),
    f'실제 manual={_n_manual} formula={_n_formula} unavailable={_n_unavail}')
chk('valuation이 unavailable인 종목은 정확히 채점 보류 종목이다 (사유 없이 새지 않는다)',
    _unavail_set == sorted(_HOLD2), f'실제 {_unavail_set} vs 보류 {sorted(_HOLD2)}')
# ★ 2026-10-12 — 이 검사는 늘 통과하고 있었다. chk(name, cond, detail)인데 (실제, 기대) 두 튜플을 넘겨
#   cond 자리에 비어 있지 않은 튜플이 들어갔다 — 참이다. 실제로 OII·CRCL이 unavailable이던 회차도 OK였다.
_oii_crcl = (tickers.get('OII', {}).get('valuation', {}).get('method'),
             tickers.get('OII', {}).get('valuation', {}).get('fair_value'),
             tickers.get('CRCL', {}).get('valuation', {}).get('method'),
             tickers.get('CRCL', {}).get('valuation', {}).get('fair_value'))
chk('OII·CRCL은 valuation.method가 graham_formula이되 fair_value는 None이다 (대상군엔 속하지만 '
    'Alpha Vantage 쿼터 소진으로 이번 세션엔 입력값이 없어 정직하게 산출불가)',
    _oii_crcl == ('graham_formula', None, 'graham_formula', None), f'실제 {_oii_crcl}')
chk('manual_dcf와 graham_formula가 서로 겹치지 않는다(한 종목에 한 방법)',
    all(v['valuation']['method'] in ('manual_dcf', 'graham_formula', 'unavailable') for v in _scored_v.values()))

# 관심종목 심층분석 덮어쓰기 검증
chk('009540(HD한국조선해양)이 심층분석 완료로 표시됨', tickers.get('009540', {}).get('researched'), True)
chk('009540 health_grade가 더 이상 None이 아니다(SEC 비대상에서 실제 등급으로 전환)',
    tickers.get('009540', {}).get('health_grade') is not None)
_n_unresearched_watchlist = sum(1 for v in tickers.values() if v['type'] == 'watchlist' and not v.get('researched'))
_n_unresearched_none = sum(1 for t, v in tickers.items() if v['type'] == 'watchlist' and not v.get('researched')
                            and v.get('health_grade') is None)
chk('미분석 관심종목(있다면)은 전부 health_grade가 None이다(지어내지 않았다) -- 16개 전부 심층분석 완료 시 0건이어도 정상',
    _n_unresearched_none == _n_unresearched_watchlist, f'실제 None건={_n_unresearched_none} 미분석건={_n_unresearched_watchlist}')
# ★ 2026-09-04: 삼성중공업(010140) 추가로 13→14. (ABBN·IPSEY·OXIG는 이미 관심종목에서 제거돼
#   watchlist_researched_manifest.json에 남은 그 3종목 항목은 tickers에 없어 자동으로 무시된다.)
# ★ 2026-09-05: 아지노모토(2802)·하모닉드라이브시스템즈(6324) 추가로 14→16.
chk('관심종목 16개 전부(009540~010140, 5801·6268·6674·2802·6324 포함)가 심층분석 완료(researched=True)로 표시된다',
    sum(1 for v in tickers.values() if v['type'] == 'watchlist' and v.get('researched')) == 16)

print(f'\n  OK {OK} · NG {NG}')
if NG:
    raise SystemExit(1)


