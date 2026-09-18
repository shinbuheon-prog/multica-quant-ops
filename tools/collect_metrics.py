# -*- coding: utf-8 -*-
"""지표 수집 — 웹 스크래핑 대신 Actions에서 API로 받아 온다 (2026-09-18 신설).

★ 왜 커넥터가 아니라 수집 워크플로인가
  ClaudeFS 제안서(09-18 아침)는 이 일을 Cowork 커넥터로 붙이자고 했고, 호스팅 MCP를 쓸 경우
  **키가 제3자 서버로 전달되는 구조인지 확인한 뒤** 결정하라는 단서를 달았다.
  같은 일을 수집 워크플로로 하면 세 가지가 동시에 좋아진다.
    · 키는 GitHub Secrets에만 있고 제3자 서버를 거치지 않는다 (제안서 원칙 4를 더 강하게 지킨다).
    · 대조가 이 시스템이 이미 쓰는 chk() 관용구로 들어가 **검사가 된다** (원칙 3).
    · 이 패턴은 가격·공시일·팩트로 세 번 검증됐다. 특히 팩트 수집에서 「태그 함정」을
      잡아낸 것이 이 구조의 값어치였다 — 침묵하는 실패를 검사가 잡았다.

★ 첫 실행은 수집이 아니라 **탐침(probe)**이다
  제안서 검증표에 **미확인**으로 남은 줄이 둘 있다.
    · FMP 무료 티어에 Altman Z·Piotroski F가 있는가
    · 있다면 그 정의가 우리 건전성 루브릭과 같은 공식인가
  이걸 사람이 문서를 읽어 답하는 대신 **코드가 한 종목으로 찔러 보고 기록하게** 한다.
  `--probe`는 후보 엔드포인트마다 HTTP 상태·응답 열 이름·표본값을 그대로 적어 남긴다.
  답이 나온 뒤에야 `--collect`로 전 종목을 돌린다. 모르는 채로 69종목을 긁지 않는다.

★ 하루 250회 한도를 코드가 안다
  무료 키는 하루 250회다. 69종목 × 엔드포인트 수가 그 안에 들어가야 한다.
  넘어갈 계획이면 **시작 전에 멈추고** 몇 회가 필요한지 말한다. 절반 긁다 끊기면
  그 파일은 전 종목도 아니고 일부도 아닌 상태가 된다 — 가장 나쁜 결과다.

★ 하지 않는 것
  · 점수·등급을 만들지 않는다. 받아 온 값을 그대로 옮겨 적기만 한다.
  · 응답 모양이 예상과 다르면 **추측해서 맞추지 않는다.** 그 종목을 빈칸으로 두고 사유를 적는다.
  · 기존 값을 덮지 않는다. 자기 파일(ops/metrics/)에만 쓴다.

★ 쓰는 법
    python3 tools/collect_metrics.py --self-test
    python3 tools/collect_metrics.py --probe --ticker AAPL      # 무료 티어에 무엇이 있는지 기록
    python3 tools/collect_metrics.py --collect                  # 유니버스 전체
"""
import argparse
import csv
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = 'https://financialmodelingprep.com'
# ★ 2026-09-18 실측 — /api/v3·/api/v4 는 **죽었다**
#   첫 탐침에서 네 엔드포인트가 전부 HTTP 403이었다. 유료 기능이라서가 아니라,
#   FMP가 2025-08-31 이후 발급된 키에 대해 legacy 계열을 닫았기 때문이다.
#   지금 쓸 주소는 `/stable/` 하나다. 이 사실을 여기 적어 두지 않으면 다음 사람이
#   같은 403을 보고 또 「유료라서 안 된다」고 읽는다.
UNIVERSE = 'ops/fundamentals/universe.csv'
OUT_DIR = 'ops/metrics'
DAILY_CAP = 250          # 무료 키 하루 한도

# ★ 카나리아 — 어느 요금제에서나 되는 엔드포인트.
#   이게 실패하면 **판정을 하지 않는다.** 전부 403일 때 「유료 티어 밖」이라고 적는 것과
#   「키나 주소가 잘못됐다」고 적는 것은 다른 말이고, 구분하지 않으면 도구가 거짓말을 한다.
#   첫 탐침에서 실제로 그 거짓말을 했다 — legacy 주소를 찌르고 「유료라서 없다」고 결론냈다.
CANARY = ('profile', '/stable/profile?symbol={t}', ['symbol', 'companyName'])

# 찔러 볼 후보. (이름, 경로 틀, 우리가 찾는 열들)
#   ★ 이 목록은 「있을 것이다」가 아니라 「있는지 확인할 것이다」의 목록이다.
CANDIDATES = [
    CANARY,
    ('ratios_ttm',   '/stable/ratios-ttm?symbol={t}',
     ['currentRatioTTM', 'debtToEquityRatioTTM', 'interestCoverageRatioTTM',
      'operatingProfitMarginTTM', 'netProfitMarginTTM', 'freeCashFlowPerShareTTM']),
    ('score',        '/stable/financial-scores?symbol={t}',
     ['altmanZScore', 'piotroskiScore']),
    # ★ 2026-09-18 탐침으로 고침 — freeCashFlowPerShareTTM은 여기가 아니라 ratios-ttm에 있고,
    #   시가총액 열 이름은 marketCapTTM이 아니라 marketCap이다. 이름을 추측하지 않고 응답에서 봤다.
    ('key_metrics',  '/stable/key-metrics-ttm?symbol={t}',
     ['marketCap', 'returnOnEquityTTM', 'freeCashFlowYieldTTM']),
    ('price_target', '/stable/price-target-consensus?symbol={t}',
     ['targetConsensus', 'targetMedian']),
]

# ★ 0이 「모른다」의 탈을 쓰고 오는 열 (2026-09-18 탐침에서 잡았다)
#   AAPL의 interestCoverageRatioTTM이 **0**으로 왔다. 애플의 이자보상배율은 수십~수백 배다.
#   0은 계산이 안 됐다는 뜻인데, 그대로 받으면 「이자를 못 갚는 회사」가 되어 건전성에 들어간다.
#   빈 값이 지어낸 값보다 낫다 — 이 열들의 0은 값이 아니라 결측으로 적는다.
ZERO_IS_MISSING = {
    'interestCoverageRatioTTM', 'currentRatioTTM', 'debtServiceCoverageRatioTTM',
    'marketCap', 'freeCashFlowPerShareTTM',
}

OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good
    NG += (not good)


# ═══════════════════════════════════════════════ 받아오기 (그물망 하나)
# HTTP 상태를 사람 말로 — 같은 실패도 원인이 다르면 다르게 적어야 한다 (2026-09-18 실측)
STATUS_MEANING = {
    401: '키가 거부됨',
    402: '**이 종목이 무료 티어 밖** (호출 수 문제가 아니다 — FMP 무료는 87종목 안팎으로 제한된다)',
    403: '주소 계열이 맞지 않거나 권한 없음 (/api/v3·/api/v4는 2025-08-31 이후 키에 닫혔다)',
    429: '호출 한도 초과 (하루 250회)',
}


def fetch(url, key, timeout=30):
    """→ (status, payload|None, note). 예외를 밖으로 던지지 않는다 — 한 종목 때문에 멈추지 않는다."""
    sep = '&' if '?' in url else '?'
    full = f"{url}{sep}apikey={key}"
    req = urllib.request.Request(full, headers={'User-Agent': 'multica-quant-ops/1.0'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode('utf-8', 'replace')
            return r.status, json.loads(body) if body.strip() else None, ''
    except urllib.error.HTTPError as e:
        # 402/403은 「유료 티어」라는 뜻이다. 그 사실 자체가 기록할 답이다.
        return e.code, None, e.reason or ''
    except Exception as e:                                     # noqa: BLE001
        return 0, None, f'{type(e).__name__}: {e}'


def first_row(payload):
    """FMP는 대개 객체 하나를 배열에 담아 준다. 모양이 다르면 None."""
    if isinstance(payload, list) and payload and isinstance(payload[0], dict):
        return payload[0]
    if isinstance(payload, dict):
        return payload
    return None


# ═══════════════════════════════════════════════ 탐침
def probe(key, ticker):
    """후보 엔드포인트를 하나씩 찔러 **있는 그대로** 적는다."""
    report = dict(probed_on=dt.date.today().isoformat(), ticker=ticker, endpoints=[])
    for name, tmpl, wanted in CANDIDATES:
        url = BASE + tmpl.format(t=ticker)
        status, payload, note = fetch(url, key)
        row = first_row(payload)
        e = dict(name=name, path=tmpl, http=status, note=note,
                 usable=bool(row), fields_present=[], fields_missing=[], sample={})
        if row:
            e['fields_present'] = [c for c in wanted if c in row]
            e['fields_missing'] = [c for c in wanted if c not in row]
            e['sample'] = {c: row[c] for c in e['fields_present']}
            e['all_fields'] = sorted(row)[:60]      # 무엇이 더 있는지도 남긴다
        report['endpoints'].append(e)
        time.sleep(0.3)
    return report


def probe_verdict(report):
    """제안서 검증표의 미확인 두 줄에 답한다.

    ★ 카나리아가 죽었으면 아무 판정도 하지 않는다. 전부 403인 상황에서 「유료 티어 밖」은
      가장 그럴듯하면서 가장 틀리기 쉬운 답이다 — 키가 아직 안 살았거나, 주소 계열이
      바뀌었거나, 요청이 잘못됐어도 똑같이 403이 온다.
    """
    can = next((e for e in report['endpoints'] if e['name'] == CANARY[0]), None)
    if can is not None and not can['usable']:
        why = (f"카나리아({CANARY[0]})도 HTTP {can['http']}입니다. "
               "이건 요금제 문제가 아니라 **키가 아직 안 살았거나 주소 계열이 맞지 않는** 것입니다. "
               "FMP는 2025-08-31 이후 발급된 키에 legacy(/api/v3·/api/v4)를 닫았습니다 — "
               "이 도구는 /stable/ 을 씁니다.")
        return {'판정불가': why}
    out = {}
    for e in report['endpoints']:
        if e['name'] == 'score':
            if e['http'] in (401, 402, 403):
                out['altman_piotroski'] = f"무료 티어 밖 (HTTP {e['http']})"
            elif 'altmanZScore' in e['fields_present']:
                out['altman_piotroski'] = (
                    f"무료 티어에 있음 — altmanZScore={e['sample'].get('altmanZScore')}, "
                    f"piotroskiScore={e['sample'].get('piotroskiScore')}. "
                    "★ 값이 있다는 것과 우리 루브릭과 같은 공식이라는 것은 다르다 — "
                    "정의 대조는 사람이 한 번 한다.")
            else:
                out['altman_piotroski'] = f"응답은 왔으나 해당 열이 없음 (HTTP {e['http']})"
        if e['name'] == 'price_target':
            out['price_target'] = ('무료 티어 밖' if e['http'] in (401, 402, 403)
                                   else ('있음' if e['usable'] else f"HTTP {e['http']}"))
    return out


# ═══════════════════════════════════════════════ 수집
def plan_calls(tickers, names):
    return len(tickers) * len(names)


def collect(key, tickers, names):
    use = [c for c in CANDIDATES if c[0] in names]
    cols = ['ticker', 'fetched_on']
    for _, _, wanted in use:
        cols += wanted
    cols += ['http_notes']
    rows = []
    for t in tickers:
        row = dict.fromkeys(cols, '')
        row['ticker'] = t
        row['fetched_on'] = dt.date.today().isoformat()
        notes = []
        for name, tmpl, wanted in use:
            status, payload, note = fetch(BASE + tmpl.format(t=t), key)
            r = first_row(payload)
            if not r:
                notes.append(f'{name}:{status}{("/" + note) if note else ""}')
                continue
            for c in wanted:
                if c in r and r[c] is not None:
                    if c in ZERO_IS_MISSING and r[c] == 0:
                        notes.append(f'{c}=0(결측으로 봄)')
                        continue        # ★ 0을 값으로 적지 않는다 (위 설명 참고)
                    row[c] = r[c]
                    # 모양이 다르면 추측해서 맞추지 않는다 — 그대로 둔다
            miss = [c for c in wanted if c not in r]
            if miss:
                notes.append(f'{name}:열없음({",".join(miss)})')
            time.sleep(0.25)
        row['http_notes'] = ' '.join(notes)
        rows.append(row)
    return cols, rows


# ═══════════════════════════════════════════════ 자체검사 (망 없이)
def self_test():
    print("자체검사 — 망을 타지 않고 모양과 한도만 본다\n")
    chk('후보 엔드포인트에 Altman Z·Piotroski가 들어 있다 (제안서 미확인 줄을 겨냥한다)',
        any('altmanZScore' in w for _, _, w in CANDIDATES), True)
    chk('배열에 담긴 객체 하나를 풀어낸다', first_row([{'a': 1}]), {'a': 1})
    chk('객체 하나도 그대로 받는다', first_row({'a': 1}), {'a': 1})
    chk('빈 배열은 None (없는 것을 있다고 하지 않는다)', first_row([]), None)
    chk('문자열 응답은 None', first_row('오류'), None)

    rep = dict(probed_on='2026-09-18', ticker='T', endpoints=[
        dict(name='score', http=403, note='Forbidden', usable=False,
             fields_present=[], fields_missing=['altmanZScore'], sample={}),
        dict(name='price_target', http=200, usable=True,
             fields_present=['targetConsensus'], fields_missing=[], sample={'targetConsensus': 1}),
    ])
    v = probe_verdict(rep)
    chk('403이면 「무료 티어 밖」이라고 적는다', v['altman_piotroski'].startswith('무료 티어 밖'), True)
    chk('200이면 있다고 적는다', v['price_target'], '있음')

    rep2 = dict(rep)
    rep2['endpoints'] = [dict(name='score', http=200, note='', usable=True,
                              fields_present=['altmanZScore', 'piotroskiScore'],
                              fields_missing=[], sample={'altmanZScore': 3.1, 'piotroskiScore': 7})]
    v2 = probe_verdict(rep2)
    chk('값이 있어도 「정의가 같은지는 사람이 본다」를 함께 적는다',
        '같은 공식이라는 것은 다르다' in v2['altman_piotroski'], True)

    # ★ 카나리아가 죽으면 판정하지 않는다 — 첫 탐침에서 이 도구가 한 거짓말을 막는 검사
    dead = dict(probed_on='x', ticker='T', endpoints=[
        dict(name=CANARY[0], http=403, note='Forbidden', usable=False,
             fields_present=[], fields_missing=list(CANARY[2]), sample={}),
        dict(name='score', http=403, note='Forbidden', usable=False,
             fields_present=[], fields_missing=['altmanZScore'], sample={}),
    ])
    vd = probe_verdict(dead)
    chk('전부 403이면 「유료 티어 밖」이라고 단정하지 않는다',
        'altman_piotroski' in vd, False)
    chk('대신 키·주소 문제일 수 있다고 적는다', '판정불가' in vd, True)
    chk('후보 목록이 legacy(/api/v3·/api/v4)를 쓰지 않는다',
        [n for n, p, _ in CANDIDATES if '/api/v' in p], [])
    chk('카나리아가 후보 맨 앞에 있다 (다른 것보다 먼저 답을 준다)',
        CANDIDATES[0][0], CANARY[0])

    chk('0이 결측인 열 목록에 이자보상배율이 있다 (탐침에서 AAPL이 0으로 왔다)',
        'interestCoverageRatioTTM' in ZERO_IS_MISSING, True)
    chk('마진처럼 0이 정상인 열은 그 목록에 없다',
        [c for c in ('operatingProfitMarginTTM', 'netProfitMarginTTM', 'piotroskiScore')
         if c in ZERO_IS_MISSING], [])
    chk('호출 계획을 세운다 (69종목 × 2 = 138)', plan_calls(['x'] * 69, ['ratios_ttm', 'score']), 138)
    chk('기본 3개도 한도 안에 든다 (69 × 3 = 207 ≤ 250)',
        plan_calls(['x'] * 69, ['ratios_ttm', 'score', 'price_target']) <= DAILY_CAP, True)
    chk('402와 429를 다르게 읽는다 (종목 제한 vs 호출 한도)',
        ('무료 티어 밖' in STATUS_MEANING[402], '한도 초과' in STATUS_MEANING[429]), (True, True))
    chk('402 설명이 「호출 수 문제가 아니다」라고 못박는다',
        '호출 수 문제가 아니다' in STATUS_MEANING[402], True)
    chk('한도를 넘는 계획을 알아본다',
        plan_calls(['x'] * 69, [c[0] for c in CANDIDATES]) > DAILY_CAP, True)
    print("\n" + "=" * 58)
    print(f"  OK {OK} · NG {NG}")
    return 1 if NG else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--universe', default=UNIVERSE)
    ap.add_argument('--out-dir', default=OUT_DIR)
    ap.add_argument('--ticker', default='AAPL', help='--probe 에 쓸 종목')
    # ★ 탐침 실측(2026-09-18): 69종목 × 3 = 207회 ≤ 250회. price_target까지 무료 티어에 있었다.
    ap.add_argument('--endpoints', default='ratios_ttm,score,price_target',
                    help='--collect 에 쓸 엔드포인트 (쉼표)')
    ap.add_argument('--probe', action='store_true')
    ap.add_argument('--collect', action='store_true')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    key = os.environ.get('FMP_API_KEY', '').strip()
    if not key:
        print("  ⚠ FMP_API_KEY 가 없습니다. 이 값은 GitHub Secrets에만 둡니다 —")
        print("     프롬프트·지시문·시트에 적지 않습니다.")
        return 2
    os.makedirs(a.out_dir, exist_ok=True)

    if a.probe:
        print(f"① 탐침 — {a.ticker} 한 종목으로 후보 {len(CANDIDATES)}개를 찔러 봅니다")
        rep = probe(key, a.ticker)
        for e in rep['endpoints']:
            mark = '○' if e['usable'] else '✕'
            print(f"     {mark} {e['name']:<13} HTTP {e['http']:<4} "
                  f"있는 열 {len(e['fields_present'])}/{len(e['fields_present'])+len(e['fields_missing'])}"
                  + (f"  {e['note']}" if e['note'] else ''))
            if e['sample']:
                print(f"         표본 {e['sample']}")
        rep['verdict'] = probe_verdict(rep)
        print("\n② 제안서 검증표에 대한 답")
        for k, v in rep['verdict'].items():
            print(f"     · {k}: {v}")
        p = os.path.join(a.out_dir, f"probe_{dt.date.today().strftime('%Y%m%d')}.json")
        json.dump(rep, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print(f"\n     기록: {p}")
        print("     ※ 이 파일이 「무엇이 무료 티어에 있는가」의 근거입니다. 지우지 마십시오.")
        return 0

    if a.collect:
        names = [x.strip() for x in a.endpoints.split(',') if x.strip()]
        unknown = [n for n in names if n not in {c[0] for c in CANDIDATES}]
        if unknown:
            print(f"  ⚠ 모르는 엔드포인트: {unknown}")
            return 2
        tickers = [r['ticker'] for r in csv.DictReader(open(a.universe, encoding='utf-8-sig'))]
        need = plan_calls(tickers, names)
        print(f"① 계획 — {len(tickers)}종목 × 엔드포인트 {len(names)}개 = {need}회 / 한도 {DAILY_CAP}회")
        if need > DAILY_CAP:
            print("  ⚠ 한도를 넘습니다. **시작하지 않습니다** — 절반만 긁힌 파일은")
            print("     전 종목도 아니고 일부도 아닌 상태가 되어 가장 나쁩니다.")
            print(f"     --endpoints 를 줄이거나 유니버스를 나누십시오.")
            return 2
        cols, rows = collect(key, tickers, names)
        got = sum(1 for r in rows if any((r[c] or '') != '' for c in cols[2:-1]))
        print(f"\n② 받음 — {len(rows)}종목 중 값이 하나라도 있는 종목 {got}")
        bad = [r['ticker'] for r in rows if r['http_notes']]
        if bad:
            print(f"     사유가 붙은 종목 {len(bad)}: {' '.join(bad[:10])}{' …' if len(bad) > 10 else ''}")
        # ★ 402가 나오면 「한도」가 아니라 「종목 제한」이다. 이 둘을 섞으면 다음 사람이
        #   「내일 다시 돌리면 되겠지」라고 읽는다 — 내일도 안 된다.
        _402 = [r['ticker'] for r in rows if '402' in (r['http_notes'] or '')]
        if _402:
            print(f"\n     ⚠ HTTP 402 {len(_402)}종목 — {STATUS_MEANING[402]}")
            print(f"       덮이는 종목: {len(rows) - len(_402)}/{len(rows)}"
                  f" ({(len(rows)-len(_402))/len(rows):.0%})")
            print("       이건 내일 다시 돌려도 달라지지 않습니다.")
        print("\n③ 검사")
        chk('종목이 중복되지 않는다', len({r['ticker'] for r in rows}), len(rows))
        chk('유니버스 밖 종목이 없다', sorted(set(r['ticker'] for r in rows) - set(tickers)), [])
        chk('값이 없는 종목은 전부 사유가 붙어 있다',
            [r['ticker'] for r in rows
             if not any((r[c] or '') != '' for c in cols[2:-1]) and not r['http_notes']], [])
        p = os.path.join(a.out_dir, 'metrics.csv')
        with open(p, 'w', encoding='utf-8', newline='') as fo:
            w = csv.DictWriter(fo, fieldnames=cols); w.writeheader(); w.writerows(rows)
        print(f"\n  OK {OK} · NG {NG}")
        print(f"  저장: {p}")
        print("  ※ 이 값은 아직 어떤 층도 읽지 않습니다. 기존 값과 2주 병행 대조한 뒤에 바꿉니다.")
        return 1 if NG else 0

    ap.print_help()
    return 2


if __name__ == '__main__':
    sys.exit(main())
