# -*- coding: utf-8 -*-
"""투자대기 대기열 — 시트 내보내기(sheet_export)의 열을 candidate_rules.json 으로 걸러 ops/quant/candidates.csv 를 만든다 (2026-09-27 신설).

★ 왜
  「좋은 지표만 모으기」를 시트 70종목에 실제로 걸어 보니(2026-09-27) 품질 게이트 통과 23종목의 현재가여력이 전부 음수였고,
  여력이 큰 종목은 전부 투기 등급이었다. 품질과 가격은 다른 축이라 2단으로 나눈다:
    1단 품질 게이트 — 매력도·건전성등급·건전성v2등급·판정·킬상태 (정책: candidate_rules.json quality_gate)
    2단 진입 상태  — 현재가여력·50일선괴리로 「진입 가능 / 조정 중 / 가격 대기」 (정책: entry.states)
  새 점수를 만들지 않는다. 시트 열을 읽어 정책대로 분류만 한다. 시트 v5.20 「투자대기」 탭이 이 파일을 받아 색만 칠한다.

★ 쓰는 법
  python3 tools/candidates.py --sheet ops/quant/sheet_export_generated.csv --rules ops/ledgers/candidate_rules.json --out ops/quant/candidates.csv
  python3 tools/candidates.py --self-test
"""
import argparse, csv, json, os, re, sys

OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)


def pct(v):
    """'-30.3% (09-25 $101.40 대비)' · '+6.0%' → float. 없으면 None."""
    m = re.match(r'\s*([+-]?\d+(?:\.\d+)?)\s*%', str(v or ''))
    return float(m.group(1)) if m else None


def num(v):
    try: return float(str(v).strip())
    except (TypeError, ValueError): return None


def passes_gate(row, gate):
    """→ (통과여부, 막힌 이유 목록)."""
    why = []
    for col, rule in gate.items():
        v = (row.get(col) or '').strip()
        head = v.split(' —')[0].split(' ')[0] if col == '킬상태' else v
        if 'in' in rule and v not in rule['in']:
            why.append(f"{col} {v or '공란'}")
        if 'not_in' in rule and v in rule['not_in']:
            why.append(f"{col} {v or '공란'}")
        if 'not_startswith' in rule and any(v.startswith(p) for p in rule['not_startswith']):
            why.append(f"{col} {head}")
    return (not why), why


def entry_state(row, entry):
    up = pct(row.get(entry['column_upside']))
    ma = pct(row.get(entry['column_ma50']))
    thr = float(entry.get('upside_threshold', 0))
    for st in entry['states']:
        w = st['when']
        if w == 'otherwise':
            return st['label']
        if w.startswith('upside') and up is not None and up >= thr:
            return st['label']
        if w.startswith('ma50') and ma is not None and ma < 0:
            return st['label']
    return entry['states'][-1]['label']


def build(rows, rules):
    gate, entry = rules['quality_gate'], rules['entry']
    out, rejected = [], []
    for r in rows:
        ok, why = passes_gate(r, gate)
        if not ok:
            rejected.append((r.get('티커'), why)); continue
        o = {c: (r.get(c) or '') for c in rules['columns_out']}
        o['진입상태'] = entry_state(r, entry)
        o['여력%'] = '' if pct(r.get(entry['column_upside'])) is None else f"{pct(r.get(entry['column_upside'])):.1f}"
        out.append(o)
    for key in reversed(rules.get('sort', [])):
        desc = key.startswith('-'); col = key.lstrip('-')
        out.sort(key=lambda o: (num(o.get(col)) is None, -(num(o.get(col)) or 0) if desc else (num(o.get(col)) or 0)))
    return out, rejected


def write(out, path, rules):
    cols = rules['columns_out'] + ['진입상태', '여력%']
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator='\n'); w.writeheader(); w.writerows(out)


def self_test():
    print('■ 자체검사')
    rules = {'quality_gate': {'매력도': {'in': ['S', 'A', 'B']}, '건전성등급': {'in': ['A', 'B', '']}, '건전성v2등급': {'in': ['A', 'B', '']},
                              '판정': {'not_in': ['투기적', '고위험 투기', '미채점', '']}, '킬상태': {'not_startswith': ['발동', '근접']}},
             'entry': {'column_upside': '현재가여력', 'column_ma50': '50일선괴리', 'column_signal': '관심신호', 'upside_threshold': 0,
                       'states': [{'label': '진입 가능', 'when': 'upside >= 0'}, {'label': '조정 중', 'when': 'ma50 < 0'}, {'label': '가격 대기', 'when': 'otherwise'}]},
             'sort': ['-투자점수'], 'columns_out': ['티커', '투자점수', '매력도', '현재가여력', '50일선괴리']}
    rows = [{'티커': 'GOOD', '투자점수': '7.0', '매력도': 'A', '건전성등급': 'B', '건전성v2등급': 'A', '판정': '중립', '킬상태': '미발동 — K1', '현재가여력': '+12.0% (09-25 $10 대비)', '50일선괴리': '+3.0%'},
            {'티커': 'DIP',  '투자점수': '8.0', '매력도': 'S', '건전성등급': 'A', '건전성v2등급': 'A', '판정': '중립 상단', '킬상태': '미구조화 — K1', '현재가여력': '-40.0% (x)', '50일선괴리': '-5.0%'},
            {'티커': 'RICH', '투자점수': '6.5', '매력도': 'B', '건전성등급': '', '건전성v2등급': '', '판정': '중립', '킬상태': '', '현재가여력': '-20.0% (x)', '50일선괴리': '+1.0%'},
            {'티커': 'SPEC', '투자점수': '4.0', '매력도': 'D', '건전성등급': 'C', '건전성v2등급': 'F', '판정': '고위험 투기', '킬상태': '발동 — K1 발동', '현재가여력': '+90% (x)', '50일선괴리': '+30%'},
            {'티커': 'NONE', '투자점수': '', '매력도': '평가불가', '건전성등급': '', '건전성v2등급': '', '판정': '미채점', '킬상태': '', '현재가여력': '', '50일선괴리': ''}]
    out, rej = build(rows, rules)
    chk('게이트 통과 3 · 탈락 2(SPEC·NONE)', ([o['티커'] for o in out], sorted(t for t, _ in rej)), (['DIP', 'GOOD', 'RICH'], ['NONE', 'SPEC']))
    chk('탈락 이유가 열별로 남는다', rej[0][1][:2], ['매력도 D', '건전성등급 C'])
    st = {o['티커']: o['진입상태'] for o in out}
    chk('진입 상태: 여력 ≥0 → 진입 가능 · 50일선 아래 → 조정 중 · 나머지 → 가격 대기', st, {'GOOD': '진입 가능', 'DIP': '조정 중', 'RICH': '가격 대기'})
    chk('투자점수 내림차순', [o['투자점수'] for o in out], ['8.0', '7.0', '6.5'])
    chk('여력% 숫자만 뽑는다', [o['여력%'] for o in out], ['-40.0', '12.0', '-20.0'])
    chk('건전성 공란(은행 비적용)은 막지 않는다', 'RICH' in st, True)
    print(f'  OK {OK} · NG {NG}')
    return NG == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sheet', default='ops/quant/sheet_export_generated.csv')
    ap.add_argument('--rules', default='ops/ledgers/candidate_rules.json')
    ap.add_argument('--out', default='ops/quant/candidates.csv')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        sys.exit(0 if self_test() else 1)
    rules = json.load(open(a.rules, encoding='utf-8'))
    rows = list(csv.DictReader(open(a.sheet, encoding='utf-8-sig')))
    out, rej = build(rows, rules)
    write(out, a.out, rules)
    from collections import Counter
    c = Counter(o['진입상태'] for o in out)
    print(f"■ 투자대기 {len(out)}/{len(rows)}종목 → {a.out} · " + ' · '.join(f'{k} {v}' for k, v in c.items()))
    for o in out[:30]:
        print(f"   {o['티커']:6s} {o.get('투자점수',''):4s} {o.get('매력도','')} {o.get('건전성등급','') or '—'}/{o.get('건전성v2등급','') or '—'} 여력 {o['여력%']:>6s} {o['진입상태']}")


if __name__ == '__main__':
    main()
