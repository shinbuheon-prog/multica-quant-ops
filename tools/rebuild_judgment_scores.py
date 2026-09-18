# -*- coding: utf-8 -*-
"""judgment_scores.csv **복원 제안본**을 만든다 — 사람 소유 파일이라 덮어쓰지 않는다.

★ 왜 필요한가 (2026-09-18)
  컨테이너 초기화로 코드만 사라진 게 아니다. **사람이 매긴 값**을 담은 대장 일부도 같이
  사라졌다 — `judgment_scores.csv` · `feedback_log.csv` · `watchlist_priceonly.csv` ·
  `baskets.csv`. 이 중 watchlist_priceonly는 `watchlist_priceonly_export.csv`로 살아남았고,
  judgment_scores는 **시트 내보내기(sheet_export.csv)에 값이 전부 실려 나가 있었다.**
  즉 되찾을 수 있다 — 지어내는 게 아니라 사용자 자신이 내보낸 값을 되읽는 것이다.

★ 이 도구가 지키는 선
  · **judgment_scores.csv를 직접 쓰지 않는다.** 사람 소유 파일은 자동화가 건드리지 않는다는
    원칙이 이 시스템의 1번이다. 여기서는 `judgment_scores_복원본_<날짜>.csv`를 옆에 놓고,
    파일 이름을 바꿔 앉히는 일은 사람이 한다.
  · **없는 값을 만들지 않는다.** 시트에 안 실려 나간 열(채점 5항목 소계 등)은 빈칸으로 둔다.
    빈칸이 지어낸 값보다 낫다.
  · **되찾은 근거를 열마다 적는다.** 아래 SOURCES에 어느 열이 어디서 왔는지 남긴다.

★ 되찾는 열과 출처
  ticker · judgment_score · verdict · health_grade · health_points · key_multiple · scored_on
      → sheet_export.csv의 티커·투자점수·판정·건전성등급·건전성점수·핵심배수·채점일
  (analyst_upside_pct는 **되찾지 않는다** — 아래 「되찾지 못하는 열」 참고)
  score_basis
      → sheet_export.csv 「건전성공란사유」를 **거꾸로 되돌린다.** 그 열은 core_gate.py의
        health_blank_why()가 score_basis를 사람 말로 바꾼 결과이고, 대응표가 3줄뿐이라
        1:1로 역변환된다. 사유가 빈 행은 score_basis도 빈칸이다(모르는 것을 채우지 않는다).

★ analyst_upside_pct — 처음에 잘못 채웠다가 되돌렸다 (2026-09-18)
  시트의 「현재가여력」을 이 열로 옮겼었다. 그런데 복원본으로 시트를 다시 만들어 살아남은
  시트와 대조해 보니 **매력도가 45종목에서 한 등급씩 내려갔다.** 원인은 분명했다 —
  `s9_sheet_export.py`는 매력도를 낼 때 judgment_scores.csv의 `analyst_upside_pct`를 쓰고,
  시트의 「현재가여력」은 밸류에이션 워크북(9f층)이 소유하는 **다른 값**이다. 예: AAPL은
  옛 시트에서 현재가여력 -42.5%인데 매력도가 A다 — 그 값이 매력도에 들어갔다면
  「여력 ≤ -20% → 한 등급 강등」에 걸려 B였어야 한다. 즉 둘은 같은 열이 아니다.
  이름이 비슷하다고 이어 붙이면 안 된다는 걸 대조가 잡아 줬다. 지금은 **빈칸**이다.

★ 되찾지 못하는 열 (그대로 빈칸)
  analyst_upside_pct — 채점 시점의 애널리스트 컨센서스 여력. 시트로 나가지 않았다.
  채점 5항목 소계(매출성장·수익성·재무건전성·사업질·밸류에이션)는 시트로 안 나갔다.
  다만 **통합 대시보드 「채점 근거」 표에 41종목분이 남아 있다** — 이 도구는 그 표도 같이
  읽어 붙인다(--dashboard 인자). 나머지 종목은 빈칸이다.
  cluster_of · cluster_info · error 열은 어디에도 남아 있지 않다.
"""
import argparse, csv, html, os, re, sys

# core_gate.py HEALTH_BLANK_KIND의 역방향. 표가 3줄뿐이라 1:1이다.
BLANK_WHY_TO_BASIS = {
    '은행 — 산업기업 건전성 루브릭 비적용': 'rubric_1of5_bank_not_applicable',
    '준비금 구조 — 건전성 루브릭 비적용': 'rubric_1of5_reserve_structure_not_applicable',
    '대차대조표 원문 미도달 — 자료 대기': 'no_health_snapshot_source_unreachable',
}
RUBRIC = ['매출성장', '수익성', '재무건전성', '사업질', '밸류에이션']
COLS = (['ticker', 'judgment_score', 'verdict', 'health_grade', 'health_points',
         'key_multiple', 'scored_on', 'score_basis', 'analyst_upside_pct']
        + [f'rubric_{k}' for k in RUBRIC] + ['rubric_n', 'recovered_from'])

OK = NG = 0
def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)


def parse_dashboard(path):
    """통합 대시보드의 「채점 근거」 표에서 티커별 5항목 소계를 읽는다.

    표 구조: 티커 | 판정점수 | 매출성장 | 수익성 | 재무건전성 | 사업질 | 밸류에이션 |
             항목수 | 건전성 | 핵심 배수.  값이 없는 칸은 「—」로 찍혀 있다.
    """
    if not (path and os.path.exists(path)):
        return {}
    h = open(path, encoding='utf-8').read()
    i = h.find('채점 근거')
    if i < 0:
        return {}
    seg = h[i:i + 40000]
    cells = [html.unescape(re.sub(r'<[^>]+>', '', c)).strip()
             for c in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', seg, re.S)]
    out, j = {}, 0
    while j + 9 < len(cells):
        t = cells[j]
        if re.fullmatch(r'[A-Z]{1,5}', t) and re.fullmatch(r'\d+(\.\d+)?', cells[j + 1] or ''):
            vals = cells[j + 2:j + 7]
            n = cells[j + 7]
            if re.fullmatch(r'\d+', n or ''):
                out[t] = dict(zip(RUBRIC, ['' if v in ('—', '-', '') else v for v in vals]))
                out[t]['n'] = n
                j += 10
                continue
        j += 1
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sheet', required=True, help='살아남은 sheet_export.csv')
    ap.add_argument('--dashboard', default='', help='살아남은 portfolio-dashboard.html (선택)')
    ap.add_argument('--out', required=True, help='복원 제안본 경로 (judgment_scores.csv 아님)')
    a = ap.parse_args()

    assert os.path.basename(a.out) != 'judgment_scores.csv', \
        '사람 소유 파일을 직접 쓰지 않는다 — 다른 이름으로 내보내고 사람이 앉힌다.'

    rows = list(csv.DictReader(open(a.sheet, encoding='utf-8-sig')))
    print(f"① 시트 내보내기 {len(rows)}행")
    ev = parse_dashboard(a.dashboard)
    print(f"② 대시보드 채점 근거 {len(ev)}종목")

    out, blank, lost_basis = [], [], []
    for r in rows:
        t = r['티커']
        why = (r.get('건전성공란사유') or '').strip()
        basis = BLANK_WHY_TO_BASIS.get(why, '')
        if why and not basis:
            blank.append((t, why))
            lost_basis.append(t)
        e = ev.get(t, {})
        src = ['sheet_export.csv'] + (['dashboard'] if e else [])
        out.append({
            'ticker': t,
            'judgment_score': r['투자점수'].strip(),
            'verdict': r['판정'].strip(),
            'health_grade': r['건전성등급'].strip(),
            'health_points': r['건전성점수'].strip(),
            'key_multiple': r['핵심배수'].strip(),
            'scored_on': r['채점일'].strip(),
            'score_basis': basis,
            # ★ 시트의 「현재가여력」을 여기 넣지 않는다 — 위 머리말 참고. 빈칸이 맞다.
            'analyst_upside_pct': '',
            **{f'rubric_{k}': e.get(k, '') for k in RUBRIC},
            'rubric_n': e.get('n', ''),
            'recovered_from': '+'.join(src),
        })

    with open(a.out, 'w', encoding='utf-8', newline='') as fo:
        w = csv.DictWriter(fo, fieldnames=COLS); w.writeheader(); w.writerows(out)

    print(f"\n③ 검사")
    chk('행 수가 시트와 같다', len(out), len(rows))
    chk('티커가 중복되지 않는다', len({r['ticker'] for r in out}), len(out))
    chk('알 수 없는 건전성공란사유가 없다 (역변환표가 실제로 1:1이다)', blank, [])
    chk('공란사유가 있는 행은 전부 score_basis를 얻었다', sorted(lost_basis), [])
    chk('점수가 없는 행에는 채점일도 없다 (한쪽만 채우지 않았다)',
        sorted(r['ticker'] for r in out if bool(r['judgment_score']) != bool(r['scored_on'])), [])
    _n_sc = sum(1 for r in out if r['judgment_score'])
    _n_ev = sum(1 for r in out if r['rubric_n'])
    print(f"     채점 있음 {_n_sc}/{len(out)} · 5항목 소계 있음 {_n_ev}/{len(out)}")
    chk('5항목 소계를 하나 이상 되찾았다 (대시보드 파싱이 빈손이 아니다)', _n_ev > 0, True)
    _bad = [r['ticker'] for r in out if r['rubric_n']
            and sum(1 for k in RUBRIC if r[f'rubric_{k}']) != int(r['rubric_n'])]
    chk('항목수와 실제로 채워진 소계 개수가 같다', _bad, [])
    # ★ 위 사연 그대로 — 시트의 「현재가여력」이 이 열로 새어 들어오지 않았는지 매번 본다.
    chk('analyst_upside_pct는 비어 있다 (현재가여력을 옮겨 붙이지 않았다)',
        sorted({r['analyst_upside_pct'] for r in out}), [''])

    # ★ 되찾은 값이 서로 맞물리는지 — 채점 루브릭을 역산해 시트 점수를 다시 만든다.
    #   항목은 2점 만점이고 총점은 **있는 항목의 평균 × 5**(10점 만점)다. 대시보드 표
    #   41종목 전부에서 이 식이 시트의 투자점수와 소수 첫째 자리까지 맞는다 —
    #   즉 두 출처(시트·화면)가 같은 원장에서 나왔다는 증거이고, 이 복원본이
    #   두 쪽을 잘못 이어 붙이지 않았다는 증거이기도 하다.
    _mis = []
    for r in out:
        if not (r['rubric_n'] and r['judgment_score']):
            continue
        vs = [float(r[f'rubric_{k}']) for k in RUBRIC if r[f'rubric_{k}']]
        if abs(round(sum(vs) / len(vs) * 5, 1) - float(r['judgment_score'])) > 0.051:
            _mis.append((r['ticker'], round(sum(vs) / len(vs) * 5, 2), r['judgment_score']))
    chk('5항목 평균×5 = 시트 투자점수 (41종목 역산 일치)', _mis, [])

    print("\n" + "=" * 60)
    print(f"  OK {OK} · NG {NG}")
    print(f"  저장: {a.out}")
    print("  ⚠ 이 파일은 **제안본**입니다. judgment_scores.csv로 앉히는 일은 사람이 합니다.")
    print("     되찾지 못한 열: cluster_of · cluster_info · error (어디에도 안 남았습니다)")
    return 1 if NG else 0


if __name__ == '__main__':
    sys.exit(main())
