# -*- coding: utf-8 -*-
"""4층 — 화면 주입. 아래 층들이 만든 값을 **한 종목 한 줄**로 모아 화면이 읽을 모양으로 낸다.

★ 2026-09-18 복원본 — **절반만 복원했다. 나머지 절반은 입력이 없다.**
  이 층은 원래 두 가지를 했다.
    ① 데이터 — 종목별 한 줄(view_data.json). **복원됨.**
    ② 주입 — 그 줄들을 `portfolio-dashboard_v1_backup.html`에 넣어 화면을 만든다.
       그 템플릿이 컨테이너 초기화로 사라졌다. **코드가 아니라 파일이 없는 것**이라
       역산할 방법이 없다. 템플릿이 없으면 이 층은 ①만 하고 그 사실을 말한다.
  화면을 다시 세우려면 템플릿 말고도 섹션 조각 11개가 더 필요하다(빌더 7 · 고정 파일 4~5).
  그건 별도 작업이고, 이 파일은 거기에 기대지 않고 쓸 수 있는 ①을 닫아 둔다.

★ 한 줄에 무엇이 들어가는가 (살아남은 화면의 배열이 그대로 알려 줬다)
      {t n s sc g gp mo up fs fv fq fg fm fl mc ke kd lag qs v m r f age pb hz hw at}
  AAPL 한 줄로 검산했다 — ke 2026-06-27 · kd 2026-07-31 · lag 34. 실제로 34일이다.

★ 되찾지 못한 네 칸 (빈칸으로 둔다)
  up   애널리스트 여력 — judgment_scores.csv에만 있던 열이고 시트로 안 나갔다.
       ★ 시트의 「현재가여력」을 여기 넣으면 안 된다. 그건 밸류에이션 워크북(9f층)이
         소유하는 다른 값이고, 한 번 잘못 이어 붙였다가 매력도가 45종목 어긋났다.
  r    리스크 문장 · f 연결 파일 · age · pb(예비 채점 표시) — 같은 이유로 없다.

★ 매력도를 여기서 다시 계산하는 것에 대하여
  등급 규칙이 `s9_sheet_export.py`에도 있다. 임계값을 두 곳에 적으면 반드시 어긋난다는 게
  이 프로젝트의 지론이라, 여기서는 **같은 규칙을 따로 구현하고 sheet_export.csv가 있으면
  전 종목을 맞대 본다.** 어긋나면 NG로 뜬다 — 베끼는 대신 검사로 묶어 둔다.
"""
import argparse, csv, json, os, sys
import datetime as dt

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
TEMPLATE = f'{BASE}/portfolio-dashboard_v1_backup.html'

OK = NG = 0
def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good; NG += (not good)

def num(v):
    try:
        return float(v) if str(v).strip() else None
    except ValueError:
        return None


# ═════════════════════════════ 매력도 — s9층과 같은 규칙, 따로 구현해 맞대 본다
_TIERS = ['D', 'C', 'B', 'A', 'S']
def _step(tier, d):
    return _TIERS[max(0, min(len(_TIERS) - 1, _TIERS.index(tier) + d))]

def attractiveness_of(score, verdict, grade, confidence, upside):
    if score is None or score == '':
        return '평가불가'
    sc = float(score)
    tier = 'S' if sc >= 8.5 else 'A' if sc >= 7.0 else 'B' if sc >= 6.0 else 'C' if sc >= 5.0 else 'D'
    if verdict == '고위험 투기' and _TIERS.index(tier) > _TIERS.index('C'):
        tier = 'C'
    conf = float(confidence) if confidence not in (None, '') else None
    if conf is not None and conf < 0.5:
        tier = _step(tier, -1)
    if grade in ('D', 'F'):
        tier = _step(tier, -1)
    up = float(upside) if upside not in (None, '') else None
    if up is not None:
        if up <= -20:
            tier = _step(tier, -1)
        elif up >= 30 and (conf is None or conf >= 0.5) and verdict != '고위험 투기':
            tier = _step(tier, +1)
    return tier


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--template', default=TEMPLATE)
    ap.add_argument('--out-dir', default=OUT)
    a = ap.parse_args()

    U = {r['ticker']: r for r in csv.DictReader(open(f'{OUT}/universe.csv', encoding='utf-8-sig'))}
    UM = json.load(open(f'{OUT}/universe_meta.json', encoding='utf-8'))
    S = json.load(open(f'{OUT}/signals.json', encoding='utf-8'))
    HZ = json.load(open(f'{OUT}/horizon.json', encoding='utf-8'))['horizon']
    FAC = {r['ticker']: r for r in csv.DictReader(open(f'{OUT}/factors.csv', encoding='utf-8-sig'))}
    JP = f'{BASE}/judgment_scores.csv'
    J = ({r['ticker']: r for r in csv.DictReader(open(JP, encoding='utf-8-sig'))}
         if os.path.exists(JP) else {})
    DEV = {q['t']: q['dev'] for q in S['queue']}

    print(f"① 적재 — 유니버스 {len(U)} · 시그널 {len(S['signals'])} · 성향 {len(HZ)} · 채점 {len(J)}")
    chk('시그널·성향이 유니버스를 덮는다',
        sorted(set(U) - set(S['signals']) - set()) + sorted(set(U) - set(HZ)), [])
    if not J:
        print(f"     ⚠ {JP} 없음 — 점수·판정·건전성이 전부 빈칸이 된다.")

    G = {'밸류': 'fv', '퀄리티': 'fq', '성장': 'fg', '모멘텀': 'fm', '저변동': 'fl'}
    rows = []
    for t in sorted(U):
        sg, u, j = S['signals'][t], U[t], J.get(t, {})
        # ★ ke·kd·lag는 **같은 행에서** 가져온다. 최신 재무 행과 「가장 늦은 공시일」이
        #   다른 행일 수 있어서, 둘을 섞어 빼면 뜻 없는 수가 나온다(AAPL 34일 → 125일).
        ke = sg['status'].get('last_period_end') or ''
        kd = sg['status'].get('last_period_known') or ''
        lag = sg['status'].get('last_lag_days')
        conf = sg['conf'].get('overall')          # 지금은 공란이다 (3층 참고)
        r = dict(t=t, n=u['name'], s=u['sector'],
                 sc=num(j.get('judgment_score')), g=(j.get('health_grade') or ''),
                 gp=num(j.get('health_points')),
                 mo=(round(DEV[t], 1) if t in DEV else None),
                 up=num(j.get('analyst_upside_pct')),      # 미복원 → null
                 fs=(round(sg['comp_overall'], 3) if sg['comp_overall'] is not None else None),
                 mc=num(FAC.get(t, {}).get('mcap')),
                 ke=ke, kd=kd, lag=lag, qs=num(u.get('fin_quarters')),
                 v=(j.get('verdict') or ''), m=(j.get('key_multiple') or ''),
                 r='', f='', age=None, pb=0,               # 미복원 → 빈칸
                 hz=HZ[t]['label'], hw=HZ[t]['why'],
                 at=attractiveness_of(j.get('judgment_score'), j.get('verdict'),
                                      j.get('health_grade'), conf,
                                      j.get('analyst_upside_pct')))
        for ko, short in G.items():
            v = sg['comp'].get(ko)
            r[short] = (round(v, 3) if v is not None else None)
        rows.append(r)

    print(f"\n② 한 줄씩 — {len(rows)}종목")
    chk('전 종목에 성향 라벨이 있다', sorted(r['t'] for r in rows if not r['hz']), [])
    chk('종합이 그룹 합성의 평균과 어긋나지 않는다',
        sorted(r['t'] for r in rows
               if r['fs'] is not None and abs(
                   r['fs'] - round(sum(v for v in (r['fv'], r['fq'], r['fg'], r['fm'], r['fl'])
                                       if v is not None)
                                   / max(1, sum(1 for v in (r['fv'], r['fq'], r['fg'], r['fm'],
                                                            r['fl']) if v is not None)), 3)) > 0.002),
        [])
    _lag = [r for r in rows if r['lag'] is not None]
    chk('공시 지연이 음수인 종목이 없다 (공시일이 결산일보다 앞설 수 없다)',
        sorted(r['t'] for r in _lag if r['lag'] < 0), [])
    print(f"     공시 지연 중앙값 {sorted(r['lag'] for r in _lag)[len(_lag)//2]}일 · 산출 {len(_lag)}종목")
    chk('되찾지 못한 네 칸이 비어 있다 (지어내지 않았다)',
        sorted({(r['up'], r['r'], r['f'], r['pb']) for r in rows}), [(None, '', '', 0)])

    # ③ 매력도 교차검증 — 같은 규칙을 두 곳에서 따로 계산한 결과가 같은가
    SP = f'{BASE}/sheet_export.csv'
    if os.path.exists(SP):
        sheet = {x['티커']: x['매력도'] for x in csv.DictReader(open(SP, encoding='utf-8-sig'))}
        bad = [(r['t'], r['at'], sheet[r['t']]) for r in rows
               if r['t'] in sheet and r['at'] != sheet[r['t']]]
        print(f"\n③ 매력도 교차검증 — 9층 시트와 {len(sheet)}종목 대조")
        chk('두 구현의 매력도가 같다 (규칙을 두 곳에 적어 두고 어긋나지 않았다)', bad, [])
    else:
        print("\n③ 매력도 교차검증 — sheet_export.csv가 아직 없어 건너뜀 (9층이 뒤에 돈다)")

    json.dump(dict(generated=UM['generated'], n=len(rows),
                   missing_fields=dict(
                       up='애널리스트 여력 — judgment_scores.csv에만 있던 열, 시트로 안 나갔다',
                       r='리스크 문장', f='연결 파일', age='경과', pb='예비 채점 표시'),
                   rows=rows),
              open(os.path.join(a.out_dir, 'view_data.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)

    print(f"\n④ 화면 주입")
    if not os.path.exists(a.template):
        print(f"     템플릿 없음 — {a.template}")
        print("     2026-09-18 컨테이너 초기화로 유실됐다. **코드가 아니라 파일이 없는 것**이라")
        print("     되살릴 방법이 없다. 화면은 만들지 않고 데이터만 낸다 — 이건 실패가 아니라")
        print("     「할 수 없는 일을 안 한 것」이고, 그 사실이 여기 적혀 있는 게 이 층의 정직한 상태다.")
    else:
        html = open(a.template, encoding='utf-8').read()
        print(f"     템플릿 {len(html):,}자 — 주입은 아직 복원되지 않았다(배열 자리 표식을 모른다).")
        print("     view_data.json을 화면에 넣는 방법이 정해지면 이 자리에 붙인다.")

    print("\n" + "=" * 64)
    print(f"  OK {OK} · NG {NG}")
    print("  ✅ 4층 데이터 절반 통과" if NG == 0 else "  ⚠ 실패 항목 확인 필요")
    print(f"  저장: {a.out_dir}/view_data.json")
    return 1 if NG else 0


if __name__ == '__main__':
    sys.exit(main())
