# -*- coding: utf-8 -*-
"""판정·가이드 분리 검사 — 가이드가 판정에 새는지 값으로 확인한다.

★ 왜 이 층이 생겼나 (2026-09-06)
  Dataiku Summit 포스코 세션에서 현업 담당자가 이런 이야기를 했다. AI 예측값(실수율)을
  확정 생산 판정에 그대로 썼더니 불량이 났고, "매일 아침 출근할 때 오늘은 제발 불량 난
  제품 중에 AI 실수율 쓰인 게 없기를" 바라며 지내다가 2년간 AI를 안 썼다고. 그가 다시
  돌아와 세운 원칙이 **"판정은 알고리즘이 100% 기준화해서 하고, AI는 가이드만 준다"**였다.

  이 프로젝트에도 같은 말이 원칙으로 적혀 있다 — "표시만 한다, 새 판단은 안 만든다".
  그런데 **그것이 지켜지는지 확인하는 검사가 없었다.** 원칙은 지켜지는 동안에만 원칙이고,
  지켜지는지 아무도 안 보면 그냥 문장이다.

★ 무엇을 검사하나 — 주장이 아니라 인과로
  대장(`decision_roles.json`)이 각 열을 셋으로 나눈다.
    H 사람 판단 · R 규칙(관측 사실과 결정적 계산) · G 가이드(외부 의견·자동 감지)
  검사는 **가이드 입력을 전부 비우고 시트를 다시 만들어** H·R 열이 한 글자도 안 바뀌는지
  본다. 바뀌면 가이드가 판정에 샌 것이다.

  여기에 하나를 더 붙인다 — **G 열은 실제로 달라져야 한다.** 가이드를 비웠는데 아무것도
  안 바뀌면 그 절제(ablation)가 아무 데도 닿지 않았다는 뜻이고, 그러면 위의 "안 바뀌었다"는
  결과도 아무것도 증명하지 못한다. 검사가 장식이 되는 것을 이 조건이 막는다.

★ 위반하면 멈춘다
  NG면 파이프라인이 선다(`set -euo pipefail`). 조용히 틀린 값이 시트로 나가는 것보다
  멈추는 게 낫다는 판단이며, 그것이 위 사례가 남긴 교훈이다.

★ 원본을 건드리는 검사라서
  가이드 소스 파일을 잠시 비우고 되돌린다. 되돌린 뒤 **시트가 검사 전과 바이트 단위로
  같은지**까지 확인하고, 그게 아니면 NG로 끝낸다 — 검사가 데이터를 망가뜨리는 일은 없어야 한다.
"""
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
SHEET = f'{BASE}/sheet_export.csv'
ROLES = f'{BASE}/decision_roles.json'
JUDG = f'{BASE}/judgment_scores.csv'
REPORT = f'{OUT}/decision_boundary.json'

# 가이드 입력 — 비우는 대상. 빈 모양은 파일 형식에 맞춘다(지우지 않고 비운다).
GUIDE_SOURCES = [
    (f'{OUT}/filing_alert_latest.json', '{}'),
    (f'{OUT}/ticker_status_latest.json', '{}'),
    (f'{OUT}/change_event_latest.json', '{}'),
    (f'{OUT}/prediction_check_latest.json', '{}'),
    (f'{OUT}/feedback_latest.json', '{}'),
    (f'{BASE}/consensus_latest.csv', 'ticker,consensus,n_analysts,collected_on,source\n'),
# 2026-09-07 저녁 — ARK 보유(역할 G, 시트 「ARK편입수」)도 가이드다. 비워도 H·R 30열이 그대로여야 한다.
] + [(_p, '{}') for _p in sorted(__import__('glob').glob(f'{BASE}/ark_holdings_*.json'))]
# 시트를 다시 만드는 데 필요한 층 — 9f가 컨센서스를, 9가 나머지를 읽는다.
# 2026-09-26 A7 — 9an층(킬상태·관심신호)도 시트를 만드는 층이다. 빼면 재생성 뒤 두 열이 사라져 대조가 깨진다.
REBUILD = [f'{BASE}/s9f_valuation_signal.py', f'{BASE}/s9_sheet_export.py', f'{BASE}/s9an_signals.py']

ok = ng = 0


def chk(label, got, want):
    global ok, ng
    good = got == want
    print(f"  {'✓' if good else '✗'} {label}: {got}" + ('' if good else f' (기대 {want})'))
    if good:
        ok += 1
    else:
        ng += 1


def read_sheet(path=SHEET):
    with open(path, encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f))
    return {r['티커']: r for r in rows}, list(rows[0].keys()) if rows else []


def sha(path):
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()[:16]


def rebuild():
    for s in REBUILD:
        r = subprocess.run([sys.executable, s], capture_output=True, text=True, cwd=BASE)
        if r.returncode != 0:
            raise RuntimeError(f'{os.path.basename(s)} 실패:\n{r.stdout[-800:]}\n{r.stderr[-800:]}')


def main():
    global ok, ng
    roles = json.load(open(ROLES, encoding='utf-8'))['열']
    base_rows, cols = read_sheet()
    base_hash = sha(SHEET)

    print("■ 판정·가이드 분리 검사 (9k층)")
    print(f"\n① 대장 — 선언한 역할이 실제 시트와 맞는가")
    # 목록을 박아 두면 데이터가 자랄 때 검사가 사실을 못 따라간다. 그래서 '대장에만 있는 열'과
    # '시트에만 있는 열'을 양쪽으로 검사한다 — 열이 하나 생기면 여기서 바로 깨진다.
    chk('시트에 있는데 대장에 없는 열', sorted(set(cols) - set(roles)), [])
    chk('대장에 있는데 시트에 없는 열', sorted(set(roles) - set(cols)), [])
    chk('역할이 H·R·G 중 하나가 아닌 열',
        sorted(c for c, v in roles.items() if v['역할'] not in ('H', 'R', 'G')), [])

    H = [c for c in cols if roles[c]['역할'] == 'H']
    R = [c for c in cols if roles[c]['역할'] == 'R']
    G = [c for c in cols if roles[c]['역할'] == 'G']
    print(f"    사람 판단 {len(H)}열 · 규칙 {len(R)}열 · 가이드 {len(G)}열")

    print(f"\n② 사람 판단 열이 사람 소유 파일과 같은가")
    J = {r['ticker']: r for r in csv.DictReader(open(JUDG, encoding='utf-8-sig'))}
    # ★ 2026-09-07 저녁 — 사람 소유 파일이 judgment_scores.csv 하나가 아니게 됐다(core_watch.csv의
    #   「코어상태」). 대장의 「사람파일」이 있으면 그 파일을 읽는다. 없으면 채점표다.
    _srcfiles = {}
    def _human_rows(fname):
        if fname not in _srcfiles:
            _p = os.path.join(BASE, fname)
            import human_csv as _hc   # 사람 파일은 utf-8-sig → cp949 순으로 읽는다 (2026-09-08)
            _srcfiles[fname] = _hc.read_by_ticker(_p)[0]
        return _srcfiles[fname]
    mismatched = []
    for c in H:
        src = roles[c].get('사람열')
        if not src:
            continue                      # 워크북에서 오는 H열은 여기서 대조하지 않는다
        _rows = _human_rows(roles[c]['사람파일']) if roles[c].get('사람파일') else J
        _is_judg = not roles[c].get('사람파일')
        for t, r in base_rows.items():
            if t not in _rows:
                if _is_judg:
                    continue          # 채점 보류 종목은 9층이 「미채점」 관례로 채운다 — 대조 대상 아님
                _exp = ''             # 사람 파일에 없으면 열이 비어 있어야 한다 (파이프라인이 사람 값을 만들지 않는다)
            else:
                _exp = str(_rows[t][src]).strip()
            if str(r[c]).strip() != _exp:
                mismatched.append(f'{t}·{c}')
    chk('사람이 매긴 값이 시트에서 달라진 종목', sorted(mismatched)[:5], [])

    print(f"\n③ 가이드를 비우고 다시 만들어 본다 (절제 실험)")
    tmp = tempfile.mkdtemp(prefix='9k_')
    saved = []
    try:
        for path, empty in GUIDE_SOURCES:
            if not os.path.exists(path):
                continue
            keep = os.path.join(tmp, os.path.basename(path))
            shutil.copy2(path, keep)
            saved.append((path, keep))
            open(path, 'w', encoding='utf-8').write(empty)
        print(f"    비운 가이드 입력 {len(saved)}개")
        rebuild()
        abl_rows, _ = read_sheet()
    finally:
        for path, keep in saved:
            shutil.copy2(keep, path)
        try:
            rebuild()
        except Exception as e:                                   # 복원 실패는 숨기지 않는다
            print(f"  ✗ 복원 재생성 실패: {e}")
            ng += 1
        shutil.rmtree(tmp, ignore_errors=True)

    leaked = []
    for c in H + R:
        for t in base_rows:
            if t in abl_rows and base_rows[t][c] != abl_rows[t][c]:
                leaked.append(f'{t}·{c}')
    chk('가이드를 비웠더니 바뀐 판정·규칙 열 (샜다는 뜻)', sorted(leaked)[:8], [])

    changed_g = sorted({c for c in G for t in base_rows
                        if t in abl_rows and base_rows[t][c] != abl_rows[t][c]})
    # 절제가 아무 데도 안 닿았으면 위 결과는 아무것도 증명하지 못한다.
    chk('절제가 실제로 가이드 열을 바꿨다 (안 바뀌면 검사가 장식)', bool(changed_g), True)
    if changed_g:
        print(f"    영향받은 가이드 열: {', '.join(changed_g)}")
    # ★ 이 검사가 지금 어디까지만 닿는지 숨기지 않는다.
    #   비어 있는 가이드 열은 비워도 달라질 게 없어서 절제가 아무것도 못 물어본다.
    #   예약작업 전송이 살아나 그 열들이 채워지면 그때부터 실제로 검사된다.
    empty_g = [c for c in G if c not in changed_g
               and not any(base_rows[t][c] for t in base_rows)]
    if empty_g:
        print(f"    ※ 아직 검사가 못 닿는 가이드 열 {len(empty_g)}개 — 값이 비어 있어서다: "
              f"{', '.join(empty_g)}")

    print(f"\n④ 검사가 데이터를 망가뜨리지 않았는가")
    chk('시트가 검사 전과 같다', sha(SHEET), base_hash)

    json.dump({
        'checked_on': __import__('datetime').date.today().isoformat(),
        'roles': {'H': H, 'R': R, 'G': G},
        'guide_sources_blanked': len(saved),
        'guide_cols_affected': changed_g,
        'guide_cols_untested_empty': empty_g,
        'leaks': sorted(leaked),
        'ok': ok, 'ng': ng,
    }, open(REPORT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    print("\n" + "=" * 64)
    print(f"  OK {ok} · NG {ng}")
    if ng:
        sys.exit('  ✗ 9k층 실패 — 가이드가 판정에 새고 있다. 시트를 쓰지 않는다.')
    print(f"  ✅ 9k층 통과 — 가이드 {len(G)}열을 비워도 판정·규칙 {len(H) + len(R)}열은 그대로다")
    print(f"  저장: {os.path.basename(REPORT)}")


if __name__ == '__main__':
    main()


