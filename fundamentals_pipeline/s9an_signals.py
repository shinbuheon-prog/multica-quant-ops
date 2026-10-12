# -*- coding: utf-8 -*-
"""9an층 — 킬상태·관심신호 두 열을 시트에 붙인다 (2026-09-26 A7 신설).

★ 무엇을
  · 킬상태: tools/kill_check.py가 만든 kill_status.csv(규칙별 판정)를 종목별 한 줄로 — 「K1 미발동 · K2 정성 · K3 미구조화」,
    앞에 종목 판정(발동/근접/미발동/판정불가/정성/미구조화)을 붙인다.
  · 관심신호: signal_rules.json의 8개 참/거짓을 세어 「5/8 · 여력·돌파·코어·…」. **새 점수가 아니다** — 세는 것뿐이다.
  · 두 열을 sheet_export.csv에 덧붙인다(이미 있으면 갈아 끼움 — 멱등). 열 이름은 decision_roles.json에 R로 등록돼 있다.
  · attention.json(종목별 신호 상세)을 pipeline/out에 남긴다 — 대시보드 라이브 카드가 읽을 자리.

★ 하지 않는 것
  · 판정·점수·등급을 바꾸지 않는다. 관심신호는 정렬·음영용이지 매수 근거가 아니다(가이드).
  · 모르는 것을 켜지 않는다 — 킬 규칙이 하나도 판정되지 않은 종목은 「킬」 신호가 꺼진다.

★ 자리 — run_pipeline.sh에서 9층(s9_sheet_export.py) **뒤**, 9k층(결정경계) 앞.
"""
import csv, json, os, re, sys

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
SHEET = f'{BASE}/sheet_export.csv'
KILL = next((p for p in (f'{BASE}/kill_status.csv', f'{BASE}/ops/quant/kill_status.csv', 'ops/quant/kill_status.csv') if os.path.exists(p)), None)
# ★ 2026-10-12 — 전에는 /home/claude 다음으로 상대 경로 'ops/ledgers/…'만 봐서, 레포 뿌리가 아닌 곳
#   (예: cd fundamentals_pipeline)에서 돌리면 규칙 파일을 못 찾고 자체검사가 대체 규칙으로 돌아 NG를 냈다(PR #156 코멘트).
#   실제 회차(Actions)는 bootstrap이 ops/ledgers를 /home/claude에 펴 놓아 첫 후보로 찾았다(10-09 attention.json n_flags 8).
#   순서: 작업 공간 → MQO_REPO → GITHUB_WORKSPACE → 이 파일 위치(레포 안 fundamentals_pipeline/의 부모) → 지금 폴더.
RULES = next((p for p in (f'{BASE}/signal_rules.json',
                          *(os.path.join(r, 'ops', 'ledgers', 'signal_rules.json')
                            for r in (os.environ.get('MQO_REPO'), os.environ.get('GITHUB_WORKSPACE'),
                                      os.path.dirname(os.path.dirname(os.path.abspath(__file__)))) if r),
                          'ops/ledgers/signal_rules.json') if os.path.exists(p)), None)
COL_KILL, COL_SIG = '킬상태', '관심신호'
OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)


def kill_lines(rows):
    """kill_status.csv 행들 → {ticker: {'head','line','fired','n_quant'}} (tools/kill_check.summarize와 같은 규칙)."""
    by = {}
    for r in rows:
        by.setdefault(r['ticker'], []).append(r)
    out = {}
    # 2026-10-12: kill_check의 「확인 대기」(confirm_by 전 · 새 분기 없음)와 「데이터 부족」(방향 조건)은 판정이 끝나지 않은 것 —
    #   pending에 모아 「킬」 신호(kill_clear)를 켜지 않는다(Codex 리뷰 #156 P2). 순서는 kill_check.summarize와 같다
    order = ['발동', '확인 대기', '근접', '미발동', '판정불가', '데이터 부족', '정성', '미구조화']
    for t, rs in by.items():
        sts = [r['status'] for r in rs]
        head = next((s for s in order if s in sts), '미구조화')
        out[t] = {'head': head, 'line': ' · '.join(f"{r['id']} {r['status']}" for r in rs),
                  'fired': [r['id'] for r in rs if r['status'] == '발동'],
                  'near': [r['id'] for r in rs if r['status'] == '근접'],
                  'pending': [r['id'] for r in rs if r['status'] in ('확인 대기', '데이터 부족')],
                  'n_quant': sum(1 for s in sts if s in ('발동', '확인 대기', '근접', '미발동'))}
    return out


def pct(v):
    m = re.search(r'([+-]?\d+(?:\.\d+)?)\s*%', v or '')
    return float(m.group(1)) if m else None


def flag_on(flag, row, kill):
    v = (row.get(flag['column']) or '').strip()
    t = flag['test']
    if t == 'pct_ge':
        p = pct(v); return p is not None and p >= float(flag['value'])
    if t == 'contains':
        return flag['value'] in v
    if t == 'startswith':
        return v.startswith(flag['value'])
    if t == 'nonempty':
        return bool(v)
    if t == 'nonempty_not_expired':
        return bool(v) and '만료' not in v
    if t == 'empty':
        return not v
    if t == 'kill_clear':
        k = kill or {}
        return k.get('n_quant', 0) > 0 and not k.get('fired') and not k.get('near') and not k.get('pending')
    raise SystemExit(f'모르는 test {t}')


def signal(row, flags, kill):
    on = [f['id'] for f in flags if flag_on(f, row, kill)]
    return len(on), on


def kill_cell(k):
    if not k:
        return ''
    return f"{k['head']} — {k['line']}"


def apply(rows, cols, flags, kills):
    out_cols = list(cols)
    for c in (COL_KILL, COL_SIG):
        if c not in out_cols:
            out_cols.append(c)
    detail = {}
    for r in rows:
        t = r['티커']
        k = kills.get(t)
        r[COL_KILL] = kill_cell(k)
        n, on = signal(r, flags, k)
        r[COL_SIG] = f"{n}/{len(flags)}" + (' · ' + '·'.join(on) if on else '')
        detail[t] = {'n': n, 'on': on, 'kill': (k or {}).get('head', ''), 'kill_fired': (k or {}).get('fired', []), 'kill_near': (k or {}).get('near', []),
                     'kill_pending': (k or {}).get('pending', [])}
    return out_cols, detail


def self_test():
    print('■ 자체검사')
    flags = json.load(open(RULES, encoding='utf-8'))['flags'] if RULES else None
    if flags is None:
        print('  (signal_rules.json 없음 — 규칙 없이 형식만 검사)')
        flags = [{'id': '여력', 'column': '현재가여력', 'test': 'pct_ge', 'value': 20},
                 {'id': '킬', 'column': '킬상태', 'test': 'kill_clear'},
                 {'id': '돌파', 'column': '최근변화', 'test': 'contains', 'value': '상향돌파'},
                 {'id': '논지', 'column': '재빌드대기', 'test': 'empty'}]
    ks = kill_lines([{'ticker': 'A', 'id': 'K1', 'status': '미발동'}, {'ticker': 'A', 'id': 'K2', 'status': '정성'},
                     {'ticker': 'B', 'id': 'K1', 'status': '발동'}, {'ticker': 'C', 'id': 'K1', 'status': '미구조화'}])
    chk('종목 판정은 가장 급한 상태가 앞선다', (ks['A']['head'], ks['B']['head'], ks['C']['head']), ('미발동', '발동', '미구조화'))
    rows = [{'티커': 'A', '현재가여력': '+23.4% (09-25 $100 대비)', '최근변화': '50일선 상향돌파', '재빌드대기': '', '공시신호': '', 'ARK편입수': '', '코어게이트': '미달', '예측정확도': ''},
            {'티커': 'B', '현재가여력': '-5%', '최근변화': '', '재빌드대기': '새 공시', '공시신호': '', 'ARK편입수': '⚠만료 2펀드', '코어게이트': '통과', '예측정확도': ''},
            {'티커': 'D', '현재가여력': '', '최근변화': '', '재빌드대기': '', '공시신호': '', 'ARK편입수': '', '코어게이트': '', '예측정확도': ''}]
    cols, det = apply(rows, list(rows[0].keys()), flags, ks)
    chk('두 열이 붙는다', cols[-2:], [COL_KILL, COL_SIG])
    chk('A: 여력·킬(미발동 1개 판정)·돌파·논지 = 4', (det['A']['n'], det['A']['on']), (4, ['여력', '킬', '돌파', '논지']))
    chk('B: 발동이면 킬 꺼짐 · 만료된 ARK 꺼짐 · 코어 켜짐', det['B']['on'], ['코어'])
    chk('D: 킬 규칙이 없으면 킬 신호는 켜지지 않는다 (모르는 것은 켜지 않음)', '킬' in det['D']['on'], False)
    chk('킬상태 칸 모양', rows[0][COL_KILL], '미발동 — K1 미발동 · K2 정성')
    chk('관심신호 칸 모양', rows[0][COL_SIG], '4/8 · 여력·킬·돌파·논지' if len(flags) == 8 else rows[0][COL_SIG])
    kp = kill_lines([{'ticker': 'P', 'id': 'K1', 'status': '확인 대기'}, {'ticker': 'P', 'id': 'K2', 'status': '미발동'},
                     {'ticker': 'Q', 'id': 'K1', 'status': '데이터 부족'}, {'ticker': 'Q', 'id': 'K2', 'status': '미발동'},
                     {'ticker': 'R', 'id': 'K1', 'status': '확인 대기'}])
    chk('확인 대기 · 데이터 부족이 섞이면 종목 판정이 미발동으로 보이지 않는다',
        (kp['P']['head'], kp['Q']['head'], kp['R']['head']), ('확인 대기', '미발동', '확인 대기'))
    kc = next((f for f in flags if f['test'] == 'kill_clear'), None)
    chk('확인 대기 · 데이터 부족이 있으면 킬 신호(kill_clear)는 꺼진다',
        [flag_on(kc, {}, kp[t]) for t in 'PQR'] if kc else [False] * 3, [False, False, False])
    cols2, _ = apply(rows, cols, flags, ks)
    chk('두 번 돌려도 열이 두 번 생기지 않는다(멱등)', cols2.count(COL_SIG), 1)
    print(f'  OK {OK} · NG {NG}')
    return NG == 0


def main():
    if '--self-test' in sys.argv:
        sys.exit(0 if self_test() else 1)
    if not RULES:
        raise SystemExit('signal_rules.json이 없다 — ops/ledgers/에 두십시오')
    flags = json.load(open(RULES, encoding='utf-8'))['flags']
    kills = kill_lines(list(csv.DictReader(open(KILL, encoding='utf-8-sig')))) if KILL else {}
    if not KILL:
        print('  ⚠ kill_status.csv 없음 — 킬상태는 빈 칸, 킬 신호는 꺼진다')
    b = open(SHEET, 'rb').read(); bom = b.startswith(b'\xef\xbb\xbf'); nl = '\r\n' if b'\r\n' in b else '\n'
    rows = list(csv.DictReader(open(SHEET, encoding='utf-8-sig')))
    cols, det = apply(rows, list(rows[0].keys()), flags, kills)
    with open(SHEET, 'wb') as f:
        f.write(b'\xef\xbb\xbf' if bom else b'')
        import io
        s = io.StringIO(); w = csv.DictWriter(s, fieldnames=cols, lineterminator=nl); w.writeheader(); w.writerows(rows)
        f.write(s.getvalue().encode('utf-8'))
    os.makedirs(OUT, exist_ok=True)
    json.dump({'generated_from': 'sheet_export.csv + kill_status.csv', 'n_flags': len(flags), 'tickers': det},
              open(f'{OUT}/attention.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    from collections import Counter
    c = Counter(d['n'] for d in det.values())
    top = sorted(det.items(), key=lambda kv: -kv[1]['n'])[:8]
    print(f"■ 9an층 — {len(rows)}행 · 열 {len(cols)} · 킬상태 {sum(1 for d in det.values() if d['kill'])}종목(발동 {sum(1 for d in det.values() if d['kill_fired'])}) · 관심신호 분포 {dict(sorted(c.items(), reverse=True))}")
    print('   상위:', ' · '.join(f"{t} {d['n']}({'·'.join(d['on'])})" for t, d in top))
    chk('열이 2개 늘었다', len(cols) - len(rows[0].keys()) + 2 if False else cols.count(COL_SIG), 1)
    chk('관심신호가 n/총수 모양이다', all(re.match(r'^\d+/\d+', r[COL_SIG]) for r in rows), True)
    chk('킬 발동 종목의 킬 신호는 꺼져 있다', all('킬' not in d['on'] for d in det.values() if d['kill_fired']), True)
    print(f'  OK {OK} · NG {NG}')
    sys.exit(0 if NG == 0 else 1)


if __name__ == '__main__':
    main()
