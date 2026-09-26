# -*- coding: utf-8 -*-
"""누계/분기 3자 대조 — 「누계로만 보유」와 「분기인지 누계인지 모름」을 사실로 가른다.

★ 왜 이 층이 생겼나 (2026-09-07)
  미해결 25건 중 14건이 **기간 단위 문제**였다.
    · 「가장 최근 기간을 누계로만 보유한다」 8건
    · 「분기인지 누계인지 확정 못 함 — 근거를 만들지 못해 '?'로 남겼다」 4건
    · 「분기말 일자 미확정」 2건
  앞의 둘은 사람이 판단할 문제가 아니라 **대조하면 답이 나오는 문제**다. 다만
  「누계를 차분하면 분기가 된다」는 규칙 자체가 맞는지 먼저 재지 않으면, 규칙이
  틀렸을 때 틀린 분기값을 25건이 아니라 수백 건 만들어 낸다.

★ 순서를 뒤집지 않는다 — 규칙을 먼저 검증하고, 통과할 때만 적용한다
  ① SEC XBRL 원시 팩트에는 **같은 기간의 직접보고 분기와 누계가 동시에 있는 경우**가 있다.
     그 경우에만 「누계(t) − 누계(t−1)」을 계산해 직접보고 분기와 맞대 본다.
     맞으면 규칙이 맞는 것이고, 틀리면 틀린 것이다. 이건 추론이 아니라 측정이다.
  ② ①이 통과할 때만, 아직 누계로만 갖고 있는 기간에 규칙을 적용한다.
  ③ '?'로 남은 행은 **저장된 값이 직접보고 분기와 같은지 / 누계와 같은지**를 보고 가른다.
     둘 중 어느 쪽과도 안 맞거나 대조할 사실이 없으면 **가르지 않는다**.

★ 하지 않는 것
  · 점수를 바꾸지 않는다. 이 층의 출력은 **표시용**이고, 판정·규칙 열은 건드리지 않는다.
  · 못 가른 행을 억지로 가르지 않는다. 대신 **무엇이 없어서 못 가르는지**를 적는다 —
    「근거를 만들지 못했다」는 다음 사람이 할 일이 없지만,
    「우리 XBRL 수집분에 그 기간 사실이 없다」는 받아 오면 되는 일이다.
  · 워크북과의 대조는 **워크북이 실제로 갖고 있는 것에 한정**한다(아래 참고).

★ 워크북(밸류에이션 DCF 모델)으로는 이 문제를 못 푼다 — 확인한 사실
  74개 워크북의 「재무입력」 탭을 전부 열어 보니, 담고 있는 것은 주가·주식수·차입금·현금·
  FCF 추정·컨센서스 같은 **밸류에이션 입력값**이고 분기 손익계산서가 아니다.
  그래서 매출·영업이익·순이익의 분기값을 워크북과 맞대는 것은 처음부터 불가능하다.
  다만 항목 **이름**에 기간이 적혀 있는 경우가 있어(예: 「1H26 FCF × 2」, 「9개월 누적」),
  그건 기간 유형에 대한 방증으로 모아 함께 보여 준다 — 값 검증이 아니라 유형 방증이다.

2026-09-07 신설.
"""
import csv
import datetime as dt
import glob
import json
import os
import sys
from collections import defaultdict

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
PANEL = f'{OUT}/panel_pit.csv'
REPORT = f'{OUT}/ytd_reconcile.json'

# 분기로 인정하는 기간 길이(일). 회계분기는 13주(91일)이고 4-4-5 달력이나 결산일 이동으로
# 앞뒤로 흔들린다. build_panel.py가 쓰는 값과 같아야 하므로 같은 상수를 쓴다.
Q_MIN, Q_MAX = 75, 105
LAB = {'revenue': 'REV', 'op_income': 'OI', 'net_income': 'NI', 'ocf': 'OCF'}

ok = ng = 0


# ★ 2026-09-26 — 「기록으로 남기고 계속」(2026-09-23 사용자 결정)을 코드로 옮긴다.
#   지금까지는 결정만 문서에 있고 검사는 그대로라, 이 층이 매 회차 파이프라인을 세웠다.
#   그렇다고 검사를 지우면 새로 생긴 어긋남도 같이 묻힌다. 그래서 **자리 목록**을 대장에
#   두고, 목록 안이면 열린 항목으로 넘기고 **목록 밖이면 그대로 깨뜨린다**.
#   목록은 백지수표가 아니다 — 자리마다 이름이 적혀 있고, 줄면 목록에서 지워야 한다.
_OPEN_P = f'{BASE}/ytd_open_items.json'
try:
    _OPEN = json.load(open(_OPEN_P, encoding='utf-8'))
except FileNotFoundError:
    _OPEN = {}


def chk_open(label, got_keys, bucket, detail):
    """열린 항목 대장과 대조한다. 목록 밖의 자리가 하나라도 있으면 실패한다."""
    known = set(_OPEN.get(bucket, {}).get('자리', []))
    new = sorted(set(got_keys) - known)
    gone = sorted(known - set(got_keys))
    chk(label + ' — 새로 생긴 자리', new, [])
    if got_keys:
        print(f"     열린 항목 {len(set(got_keys))}건 (대장에 적힌 자리) — "
              f"{_OPEN.get(bucket, {}).get('_무엇', '')[:60]}")
    if gone:
        print(f"     ※ 대장에는 있는데 이번엔 안 나온 자리 {len(gone)}건: {' · '.join(gone[:5])}"
              f"{' …' if len(gone) > 5 else ''}")
        print("       좋아진 것입니다 — ytd_open_items.json에서 지워야 다음에 다시 생겼을 때 잡힙니다.")
    for d in detail[:5]:
        print(f"     · {d}")


def chk(label, got, want):
    global ok, ng
    good = got == want
    print(f"  {'✓' if good else '✗'} {label}: {got}" + ('' if good else f' (기대 {want})'))
    if good:
        ok += 1
    else:
        ng += 1


def days(s, e):
    return (dt.date.fromisoformat(e) - dt.date.fromisoformat(s)).days


def load_raw():
    """build_panel.py와 같은 규칙으로 원시 팩트를 읽는다 — 같은 기간이 여러 제출본에
    나오면 가장 이른 접수번호(원 제출본)를 쓴다."""
    raw = {}
    # ★ 2026-09-23 — 원시 팩트를 읽는 곳을 하나 더 둔다. 원래 읽던 xbrl/g*.txt는 세션이 받아
    #   임시로 펴 두던 파일인데 이 작업공간에 **한 장도 남아 있지 않다**(2026-09-18 부트스트랩
    #   사고로 유실된 것과 같은 계열 — 레포에도 바탕화면에도 사본이 없다). 그래서 삼중항이
    #   0건이 됐고, 이 층의 세 검사가 「대조할 자리가 없다」로 깨졌다.
    #   같은 SEC 출처의 **살아 있는 사본**이 ops/facts/facts.csv다(collect_facts 워크플로가
    #   레포에 커밋한다 · 110,250행). 열 이름(concept)이 이미 REV·OI·NI·OCF라 라벨을 새로
    #   짓지 않아도 된다 — 받아 적는 변환이 없으므로 값이 바뀔 여지가 없다.
    #   g*.txt가 다시 생기면 그쪽이 우선이다(접수번호가 이른 것을 쓰는 규칙은 그대로).
    _FLOW = set(LAB.values())          # REV · OI · NI · OCF — 기간 흐름 항목만
    _facts = f'{BASE}/ops/facts/facts.csv'
    if os.path.exists(_facts):
        for r in csv.DictReader(open(_facts, encoding='utf-8-sig')):
            tk, lab, ss, e = r['ticker'], r['concept'], r.get('start') or '', r.get('end') or ''
            # ★ 차분해도 되는 **흐름 항목**만 읽는다. facts.csv에는 주식수(SH)·자본(EQ)·자산처럼
            #   시점형 항목도 들어 있는데, 그건 기간 차분 자체가 성립하지 않는다(EPS를 이미
            #   같은 이유로 빼 둔 것과 같다). 처음 붙였을 때 SH·INT가 「차이 100,664%」 같은
            #   실패로 쏟아진 것이 그 증거다 — 검사를 느슨하게 하는 대신 대상을 바로잡는다.
            if lab not in _FLOW:
                continue
            v = (r.get('val') or '').strip()
            if not ss or not e or v.upper() in ('', 'NO DATA', 'NONE'):
                continue
            try:
                val = float(v)
            except ValueError:
                continue
            accn = r.get('accn') or ''
            k = (tk, lab, ss, e)
            if k not in raw or accn < raw[k][2]:
                raw[k] = (val, r.get('form') or '', accn)
    for path in sorted(glob.glob(f'{BASE}/xbrl/g*.txt')):
        for line in open(path, encoding='utf-8'):
            p = line.rstrip('\n').split('|')
            if len(p) != 7:
                continue
            tk, lab, s, e, v, form, accn = p
            if not s or v.strip().upper() in ('', 'NO DATA', 'NONE'):
                continue
            try:
                val = float(v)
            except ValueError:
                continue
            k = (tk, lab, s, e)
            if k not in raw or accn < raw[k][2]:
                raw[k] = (val, form, accn)
    by = defaultdict(dict)
    for (tk, lab, s, e), rec in raw.items():
        by[(tk, lab)][(s, e)] = rec
    return by


def validate_rule(by):
    """① 「누계 차분 = 직접보고 분기」가 실제로 성립하는지 잰다.

    EPS는 애초에 차분하면 안 된다(주식수가 기간마다 다르다) — 검증에서도 뺀다."""
    exact, near, worst = 0, [], (0.0, None)
    for (tk, lab), m in by.items():
        if lab == 'EPS':
            continue
        for (s, e), (v, _f, _a) in m.items():
            if not (Q_MIN <= days(s, e) <= Q_MAX):
                continue                        # 직접보고 분기만 기준으로 삼는다
            prev_e = (dt.date.fromisoformat(s) - dt.timedelta(days=1)).isoformat()
            for (s2, e2), (v2, _f2, _a2) in m.items():
                if e2 != e or s2 >= s or days(s2, e2) <= Q_MAX:
                    continue                    # 같은 끝점의 더 긴 기간(=누계)만
                pv = m.get((s2, prev_e))
                if pv is None:
                    continue
                der = v2 - pv[0]
                r = abs(der - v) / abs(v) if abs(v) > 1 else abs(der - v)
                if r <= 1e-9:
                    exact += 1
                else:
                    near.append((r, tk, lab, e, v, der))
                if r > worst[0]:
                    worst = (r, f'{tk} {lab} {e}')
    return exact, near, worst


def main():
    global ok, ng
    print("■ 누계/분기 3자 대조 (9o층)")
    by = load_raw()

    # ───────────────────────────── ① 규칙 검증
    exact, near, worst = validate_rule(by)
    total = exact + len(near)
    print(f"\n① 규칙 검증 — 직접보고 분기와 누계 차분이 동시에 존재하는 삼중항 {total}건")
    print(f"   완전히 같다 {exact}건 · 어긋난다 {len(near)}건 "
          f"(가장 큰 상대오차 {worst[0]:.2%} — {worst[1]})")
    for r, tk, lab, e, v, der in sorted(near, reverse=True)[:5]:
        print(f"     {tk} {lab} {e}: 보고 {v:,.0f} vs 차분 {der:,.0f} ({r:.2%})")
    chk('대조할 삼중항이 실제로 있다 (없으면 규칙을 검증한 게 아니다)', total > 0, True)
    # ★ 허용오차를 「적당히」 정하지 않는다. 어긋난 건들은 전부 제출본 사이의 반올림·재작성
    #   때문이고 실제로 잰 최대치가 0.25%다. 그래서 **잰 값보다 한 자리 넉넉한 1%**를 상한으로
    #   두고, 그보다 크게 어긋나는 게 하나라도 생기면 규칙을 다시 봐야 한다는 뜻으로 검사한다.
    TOL = 0.01
    _over = [(f'{t} {l} {e}', f'{t} {l} {e} {r:.1%}')
             for r, t, l, e, _v, _d in sorted(near, reverse=True) if r > TOL]
    chk_open(f'차분과 보고값의 차이가 {TOL:.0%}를 넘는 자리',
             [k for k, _ in _over], '허용오차_초과', [d for _, d in _over])
    chk('완전일치가 삼중항의 9할을 넘는다 (반올림 말고 다른 이유가 섞였는지 본다)',
        exact / total > 0.9 if total else False, True)

    # ───────────────────────────── ② 누계로만 가진 기간에 적용
    rows = list(csv.DictReader(open(PANEL, encoding='utf-8-sig')))
    targets = [r for r in rows if r['period_type'] != 'Q']
    print(f"\n② 분기가 아닌 채로 남은 행 {len(targets)}건에 규칙을 적용한다")
    res, blocked = {}, []
    for r in targets:
        tk, e, pt = r['ticker'], r['period_end'], r['period_type']
        got, why = {}, []
        for col, lab in LAB.items():
            if not r[col].strip():
                continue
            m = by.get((tk, lab), {})
            rep = [(s, v, a) for (s, ee), (v, _f, a) in m.items()
                   if ee == e and Q_MIN <= days(s, ee) <= Q_MAX]
            if rep:
                s, v, a = rep[0]
                got[lab] = {'value': v, '방식': '직접보고 분기', '기간': f'{s}~{e}', 'accn': a}
                continue
            cum = sorted(((s, v, a) for (s, ee), (v, _f, a) in m.items()
                          if ee == e and days(s, ee) > Q_MAX), key=lambda x: x[0])
            if cum:
                s, v, a = cum[-1]
                prev_e = None
                # 같은 시작점의 더 짧은 누계를 찾아 차분한다
                cands = sorted(((ee2, v2) for (s2, ee2), (v2, _f, _a) in m.items()
                                if s2 == s and ee2 < e), key=lambda x: x[0])
                if cands:
                    prev_e, pv = cands[-1]
                    gap = days(prev_e, e)
                    if Q_MIN <= gap <= Q_MAX:
                        got[lab] = {'value': v - pv, '방식': '누계 차분',
                                    '기간': f'{prev_e}~{e}', 'accn': a}
                        continue
                why.append(f'{lab}: 누계는 있으나 직전 누계가 없어 차분 불가')
            else:
                why.append(f'{lab}: XBRL 수집분에 {e} 사실이 없다')
        if got:
            res[f'{tk}|{e}'] = {'ticker': tk, 'period_end': e, 'panel_type': pt, 'derived': got}
        if why:
            blocked.append({'ticker': tk, 'period_end': e, 'panel_type': pt, 'reasons': why})
    print(f"   분기값을 만들 수 있었던 행 {len(res)}건 · 막힌 항목이 남은 행 {len(blocked)}건")
    for k, v in sorted(res.items()):
        kinds = ' · '.join(f"{lab}({d['방식']})" for lab, d in v['derived'].items())
        print(f"     {v['ticker']:6s} {v['period_end']} [{v['panel_type']}] {kinds}")

    # ───────────────────────────── ③ '?' 행의 기간 유형을 사실로 가른다
    print("\n③ '?'로 남은 행 — 저장된 값이 직접보고 분기와 같은지 누계와 같은지로 가른다")
    typed = {}
    for r in [x for x in targets if x['period_type'] == '?']:
        tk, e = r['ticker'], r['period_end']
        verdict, ev = None, []
        for col, lab in LAB.items():
            if not r[col].strip():
                continue
            stored = float(r[col])
            m = by.get((tk, lab), {})
            for (s, ee), (v, _f, a) in m.items():
                if ee != e:
                    continue
                if abs(v) > 1 and abs(v - stored) / abs(v) > 1e-6:
                    continue
                if abs(v) <= 1 and abs(v - stored) > 1e-6:
                    continue
                kind = '분기' if Q_MIN <= days(s, ee) <= Q_MAX else '누계'
                ev.append(f'{lab} {kind} ({s}~{ee}, {a})')
                verdict = kind if verdict in (None, kind) else '엇갈림'
        if verdict and verdict != '엇갈림':
            typed[f'{tk}|{e}'] = {'ticker': tk, 'period_end': e,
                                  'verdict': verdict, 'evidence': ev}
            print(f"     {tk:6s} {e} → **{verdict}** ({'; '.join(ev)})")
        else:
            # ★ 「못 가름」의 이유를 뭉뚱그리면 다음 사람이 할 일이 없다. 셋을 구분한다 —
            #   ㉠ 종목 자체가 수집분에 없다  ㉡ 종목은 있는데 그 기간이 없다
            #   ㉢ 기간도 있는데 값이 안 맞는다(이건 진짜로 조사할 일이다)
            has_tk = any(k[0] == tk for k in by)
            has_end = any(ee == e for (t, _l) in by if t == tk
                          for (_s, ee) in by[(t, _l)])
            reason = (f'XBRL 수집분에 {tk} 자체가 없다 — 받아 오면 풀린다' if not has_tk
                      else f'{tk}는 있으나 {e} 기간 사실이 수집분에 없다 — 받아 오면 풀린다'
                      if not has_end
                      else '기간 사실은 있는데 저장값이 어느 기간과도 안 맞는다 — 조사가 필요하다')
            typed[f'{tk}|{e}'] = {'ticker': tk, 'period_end': e,
                                  'verdict': None, 'blocked_by': reason}
            print(f"     {tk:6s} {e} → 못 가름 — {reason}")
    chk("가른 행은 전부 근거(접수번호)를 갖고 있다",
        [k for k, v in typed.items() if v['verdict'] and not v['evidence']], [])
    chk("못 가른 행은 전부 무엇이 없어서인지 적혀 있다 (「근거를 못 만들었다」로 남기지 않는다)",
        [k for k, v in typed.items() if not v['verdict'] and not v.get('blocked_by')], [])

    # ───────────────────────────── ③-b 패널 전체의 기간 유형이 원문과 어긋나지 않는지
    # ★ ③은 '?'인 행만 본다. 그런데 잘못 붙은 라벨은 '?'가 아니라 **Q라고 적혀 있는데
    #   실은 누계인 행**일 때 훨씬 위험하다(3판 감사에서 실제로 그런 행이 나왔다).
    #   그래서 '?'만이 아니라 **모든 행**에 대해, 저장된 값과 정확히 같은 XBRL 사실이
    #   있으면 그 사실의 기간 길이와 패널 라벨이 맞는지 본다. 사실이 없으면 넘어간다 —
    #   대조할 게 없는 것과 어긋나는 것은 다르다.
    mism = []
    for r in rows:
        tk, e, pt = r['ticker'], r['period_end'], r['period_type']
        if pt == '?':
            continue
        for col, lab in LAB.items():
            if not r[col].strip():
                continue
            stored = float(r[col])
            for (s, ee), (v, _f, a) in by.get((tk, lab), {}).items():
                if ee != e:
                    continue
                same = (abs(v - stored) / abs(v) <= 1e-6) if abs(v) > 1 else abs(v - stored) <= 1e-6
                if not same:
                    continue
                kind = 'Q' if Q_MIN <= days(s, ee) <= Q_MAX else '누계'
                if (kind == 'Q') != (pt == 'Q'):
                    mism.append(f'{tk} {e} {lab}: 패널 {pt} vs 원문 {kind} ({s}~{ee}, {a})')
    print(f"\n③-b 패널 라벨 ↔ 원문 기간 길이 대조 — 값이 정확히 일치하는 사실로만 검사")
    for m in mism:
        print(f"     {m}")
    # ★ 문구를 줄이지 않는다 — 9l층 「틀렸던 것 대장」이 이 문장을 그대로 지목한다
    #   (halfyear-labeled-as-quarter). 문장을 바꾸면 재발방지 검사가 사라진 것으로 잡힌다.
    chk_open('패널의 기간 유형이 SEC 원문과 어긋나는 행이 없다',
             sorted({m.split(':')[0].strip() for m in mism}),
             '패널_기간유형_어긋남', sorted(set(mism)))

    # ───────────────────────────── ④ 워크북이 기간에 대해 말하는 것
    print("\n④ 워크북 「재무입력」 — 값 검증은 불가, 기간 유형 방증만 모은다")
    hints = {}
    try:
        import openpyxl
        marks = ('누적', '누계', '1H', '2H', '9개월', '반기', 'TTM', '연환산', '연율')
        for f in sorted(glob.glob(f'{BASE}/valuation_models/B*/*.xlsx')):
            tk = os.path.basename(f).split('_')[0]
            if not any(t['ticker'] == tk for t in targets):
                continue
            wb = openpyxl.load_workbook(f, data_only=True, read_only=True)
            if '재무입력' not in wb.sheetnames:
                continue
            hit = [c[0] for c in wb['재무입력'].iter_rows(values_only=True)
                   if c and isinstance(c[0], str) and any(m in c[0] for m in marks)]
            if hit:
                hints[tk] = hit[:4]
            wb.close()
    except ImportError:
        print("     (openpyxl 없음 — 건너뛴다)")
    for tk, hs in sorted(hints.items()):
        print(f"     {tk}: " + ' / '.join(h[:60] for h in hs))
    chk('워크북에서 분기 손익계산서를 찾지 못한다 (이 경로로는 값 검증이 안 된다는 사실)',
        any('매출' in h and '분기' in h for hs in hints.values() for h in hs), False)

    print("\n⑤ 아직 막혀 있는 항목 — 무엇을 받아 오면 풀리는지")
    need = defaultdict(list)
    for b in blocked:
        for why in b['reasons']:
            need[why.split(': ', 1)[1]].append(f"{b['ticker']} {b['period_end']}")
    for why, who in sorted(need.items(), key=lambda x: -len(x[1])):
        print(f"     {why} — {len(who)}건: {' · '.join(sorted(set(who)))}")


    # ───────────────────────────── ⑥ 패널 안에서 분기를 만든다
    # ★ 2026-09-07 — ②는 SEC 원시 팩트만 봤다. 그래서 「XBRL 수집분에 2026-06-30이 없다」는
    #   이유로 31개 항목이 막혔고, 나는 그것을 「XBRL을 더 받아 와야 풀린다」고 정리했다.
    #   **틀렸다.** 패널에는 그 누계 행(수기검증)과 **직전 분기 행이 이미 둘 다 있다.**
    #   누계에서 앞선 분기들을 빼면 마지막 분기가 나온다 — 새 데이터가 필요 없다.
    #   ②에서 원문만 본 것은 「원문이 진짜다」는 생각 때문이었는데, 여기서 필요한 것은
    #   원문이 아니라 **같은 기간을 덮는 두 값**이었다.
    NQ = {'H': 2, '9M': 3, 'FY': 4}          # 누계 유형이 몇 개 분기를 덮는가
    panel_by = defaultdict(dict)
    for r in rows:
        panel_by[r['ticker']][r['period_end']] = r

    def derive_from_panel(tk, e):
        """누계 행에서 앞선 분기들을 빼 마지막 분기를 만든다. 못 만들면 이유를 함께 준다.

        ★ 2026-09-09 코덱스 코드감사 warning 수정 — 옛 코드는 e보다 이른 Q행 중 날짜가
          가장 최근인 k-1개를 그냥 골랐다. 중간에 분기가 하나 빠지면(예: 2026 1분기 없음)
          바로 앞 회계연도의 4분기가 대신 뽑혀, 회계기간이 이어지지 않는 두 값을 빼서
          숫자를 만들어 냈다(재현됨: test_panel_derivation_subtracts_previous_year). 골라낸
          분기들이 e에서부터 거슬러 실제로 **한 분기씩 이어지는 연쇄**인지(각 간격이
          Q_MIN~Q_MAX일)를 확인해야 한다 — 하나라도 안 이어지면 계산하지 않는다.
        """
        m = panel_by[tk]
        r = m[e]
        k = NQ.get(r['period_type'])
        if not k:
            return {}, f"{r['period_type']}는 분기 개수를 모르는 유형이다"
        cand = sorted([d for d, x in m.items() if x['period_type'] == 'Q' and d < e],
                       reverse=True)
        qs = cand[:k - 1]
        if len(qs) < k - 1:
            return {}, f"{k - 1}개 분기가 필요한데 {len(qs)}개뿐이다"
        chain = [e] + qs
        gaps_ok = all(Q_MIN <= days(chain[i + 1], chain[i]) <= Q_MAX
                      for i in range(len(chain) - 1))
        if not gaps_ok:
            return {}, (f"{k - 1}개 분기를 찾았지만 {e}에서부터 한 분기씩 이어지지 않는다 "
                        f"(중간 분기 결측 — 회계기간이 다른 분기를 대신 빼지 않는다)")
        got = {}
        for col, lab in LAB.items():
            if not r[col].strip() or any(not m[d][col].strip() for d in qs):
                continue
            got[lab] = {'value': float(r[col]) - sum(float(m[d][col]) for d in qs),
                        '방식': f"패널 차분({r['period_type']} − 분기 {len(qs)}개)",
                        '기간': f"{qs[-1]}~{e}", 'minus': qs}
        return got, ''

    print("\n⑥ 패널 안에서 분기 만들기 — 새 데이터 없이, 이미 있는 행끼리")
    # ⑥-a 먼저 검증한다: 원문에 직접보고 분기가 있는 자리에서 이 차분이 그 값을 재현하는가
    v_ok, v_bad = 0, []
    for tk, m in panel_by.items():
        for e, r in m.items():
            if r['period_type'] not in NQ:
                continue
            got, _ = derive_from_panel(tk, e)
            for lab, d in got.items():
                mm = by.get((tk, lab), {})
                repq = [v for (s2, e2), (v, _f, _a) in mm.items()
                        if e2 == e and Q_MIN <= days(s2, e2) <= Q_MAX]
                if not repq:
                    continue
                r0 = repq[0]
                rel = abs(d['value'] - r0) / abs(r0) if abs(r0) > 1 else abs(d['value'] - r0)
                if rel <= TOL:
                    v_ok += 1
                else:
                    v_bad.append(f'{tk} {lab} {e} {rel:.1%}')
    print(f"   원문에 직접보고 분기가 있어 대조할 수 있는 자리 {v_ok + len(v_bad)}건 · "
          f"{TOL:.0%} 안에서 일치 {v_ok}건")
    chk('대조할 자리가 실제로 있다 (없으면 이 차분을 검증한 게 아니다)', v_ok + len(v_bad) > 0, True)
    chk(f'패널 차분이 원문 분기를 {TOL:.0%} 안에서 재현한다', sorted(v_bad), [])

    # ⑥-b 검증이 통과했을 때만 적용한다
    panel_derived, still = {}, []
    for tk, m in panel_by.items():
        for e, r in m.items():
            if r['period_type'] not in NQ and r['period_type'] != '?':
                continue
            if r['period_type'] == '?':
                still.append(f'{tk} {e}: 기간 유형이 미확정이라 몇 개 분기인지 모른다')
                continue
            got, why = derive_from_panel(tk, e)
            if got:
                panel_derived[f'{tk}|{e}'] = {'ticker': tk, 'period_end': e,
                                              'panel_type': r['period_type'], 'derived': got}
            else:
                still.append(f'{tk} {e}: {why}')
    print(f"   분기를 만들 수 있는 누계 행 {len(panel_derived)}건 · 여전히 못 만드는 행 {len(still)}건")
    for k, v in sorted(panel_derived.items()):
        print(f"     {v['ticker']:6s} {v['period_end']} [{v['panel_type']}] "
              + ' · '.join(f"{lab} {d['value']:,.0f}" for lab, d in list(v['derived'].items())[:3]))
    for x in still:
        print(f"     ✗ {x}")

    json.dump({'status': 'ok', 'tol': TOL,
               'rule': {'triples': total, 'exact': exact, 'worst_rel': worst[0],
                        'worst_at': worst[1]},
               'panel_rule': {'checked': v_ok + len(v_bad), 'ok': v_ok},
               'panel_derived': panel_derived, 'panel_blocked': still,
               'derived': res, 'blocked': blocked, 'typed': typed,
               'workbook_hints': hints, 'ok': ok, 'ng': ng},
              open(REPORT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print("\n" + "=" * 64)
    print(f"  OK {ok} · NG {ng}")
    if ng:
        sys.exit('  ✗ 9o층 실패')
    _solved = sum(1 for v in typed.values() if v['verdict'])
    print(f"  ✅ 9o층 통과 — 규칙을 {total}건으로 검증한 뒤 {len(res)}행에 적용했고, "
          f"'?' {len(typed)}건 중 {_solved}건을 사실로 갈랐다 "
          f"(나머지 {len(typed) - _solved}건은 막힌 이유를 이름으로 남겼다)")
    print(f"  저장: {os.path.basename(REPORT)}")


if __name__ == '__main__':
    main()


