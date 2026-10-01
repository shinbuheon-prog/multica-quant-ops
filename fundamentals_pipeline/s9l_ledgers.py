# -*- coding: utf-8 -*-
"""제약 대장·틀렸던 것 대장 검사 — 대장이 사실과 어긋나면 여기서 깨진다.

★ 대장은 왜 검사가 필요한가
  대장은 사람이 쓰는 파일이라 방치하면 금방 거짓말이 된다. 「이 검사가 막는다」고 적어 놓고
  그 검사를 지우면 대장만 남아 사람을 안심시킨다. 그건 없느니만 못하다.
  그래서 이 층은 대장에 적힌 것이 **코드에 실제로 있는지** 확인한다.

★ 두 대장
  ① `constraints_ledger.json` — 못 하는 일(FIXED)과 안 한 일(GOAL)을 나눈다.
     FIXED에는 실측 근거·관측일·재검토조건이 있어야 한다. 근거 없는 FIXED는
     안 한 일을 못 하는 일로 위장한 것이므로 NG다.
  ② `defect_ledger.json` — 실제로 틀렸던 일들. 각 항목이 지목한 검사가 그 파일에
     그 문구로 실제로 있는지 확인한다. 없으면 「안막힘」으로 드러낸다.

★ 안 막힌 항목이 있으면 실패인가 — 아니다
  검사가 없는 실수가 하나 있다는 사실은 **드러나야 할 사실**이지 숨길 실패가 아니다.
  대장이 거짓말을 할 때만 NG로 세운다(지목한 검사가 실제로는 없을 때).

2026-09-06 신설.
"""
import json
import os
import sys

BASE = '/home/claude'
CONS = f'{BASE}/constraints_ledger.json'
DEF = f'{BASE}/defect_ledger.json'
REPORT = f'{BASE}/pipeline/out/ledgers.json'

ok = ng = 0


def chk(label, got, want):
    global ok, ng
    good = got == want
    print(f"  {'✓' if good else '✗'} {label}: {got}" + ('' if good else f' (기대 {want})'))
    if good:
        ok += 1
    else:
        ng += 1


def main():
    global ok, ng
    cons = json.load(open(CONS, encoding='utf-8'))['항목']
    defects = json.load(open(DEF, encoding='utf-8'))['항목']

    print("■ 대장 검사 (9l층)")

    print("\n① 제약 대장 — 못 하는 일과 안 한 일이 갈라져 있는가")
    kinds = [c['종류'] for c in cons]
    chk('종류가 FIXED·GOAL·DONE 중 하나가 아닌 항목',
        sorted(c['id'] for c in cons if c['종류'] not in ('FIXED', 'GOAL', 'DONE')), [])
    # FIXED는 증명 책임이 무겁다 — 근거 없이 '못 한다'고 적으면 안 한 일이 숨는다.
    chk('근거·관측일·재검토조건이 빠진 FIXED',
        sorted(c['id'] for c in cons if c['종류'] == 'FIXED'
               and not all(c.get(k) for k in ('근거', '관측일', '재검토조건'))), [])
    # ★ 2026-09-07 신설 — 「이게_사라지면」.
    #   기존 세 칸은 **이 제약이 언제 풀리나**를 묻는다(재검토조건). 그건 좋아지는 쪽만 본다.
    #   나빠지는 쪽을 묻는 칸이 없었다: 지금 기대고 있는 것이 내일 없어지면 무엇이 멈추는가.
    #   실제로 하루 사이에 넷이 터졌다 — AV 하루 한도 소진 · 원종가 100거래일 · Drive 업로드가
    #   모델 타이핑을 거침 · stockanalysis egress 403. 전부 대장에 FIXED로 적혀 있었지만,
    #   「그래서 대신 뭘 쓰나」는 어디에도 안 적혀 있었다. 「유료 플랜 전환, 또는 다른 출처
    #   확보」는 방향이지 대안이 아니다 — 이름이 없으면 없는 것과 같다.
    #
    #   빈칸을 못 채워도 된다. **「대안 없음 — 이 기능이 통째로 멈춘다」라고 적으면 통과한다.**
    #   그게 적혀 있다는 사실 자체가 정보다. 이 검사가 막는 것은 대안이 없는 상태가 아니라,
    #   대안을 **생각해 본 적 없는 상태**다.
    chk('「이게_사라지면」이 빠진 FIXED (없으면 「대안 없음」이라고 적는다 — 안 적은 것과 다르다)',
        sorted(c['id'] for c in cons if c['종류'] == 'FIXED' and not c.get('이게_사라지면')), [])
    _no_alt = [c['id'] for c in cons
               if c['종류'] == 'FIXED' and '대안 없음' in (c.get('이게_사라지면') or '')]
    print(f"    그중 대안이 아예 없는 것 {len(_no_alt)}개: {_no_alt or '—'}")
    chk('다음행동이 빠진 GOAL',
        sorted(c['id'] for c in cons if c['종류'] == 'GOAL' and not c.get('다음행동')), [])
    ids = {c['id'] for c in cons}
    chk('없는 항목을 차단요인으로 가리키는 GOAL',
        sorted(c['id'] for c in cons if c.get('차단요인') and c['차단요인'] not in ids), [])

    # ── DONE — 끝난 것은 지우지 않고 종류만 바꾼다 (2026-09-07 저녁 신설) ─────────────
    #   ★ 왜 지우지 않나: 확보 큐(9v)는 GOAL만 담으므로 DONE으로 바꾸면 큐에서는 빠진다.
    #     행을 지우면 큐도 똑같이 줄지만 **왜 어려웠는지와 어떻게 풀렸는지**가 함께 사라진다.
    #     repo-visibility는 특히 그렇다 — 2026-09-03~08 공개 기간에 복제됐을 수 있다는 사실이
    #     이 시스템 어디에도 다시 적혀 있지 않다. 그 행이 유일한 기록이다.
    #   ★ 그래서 DONE에는 증명 책임을 붙인다. 안 그러면 DONE이 「안 한 일을 치우는 칸」이 된다.
    _done = [c for c in cons if c['종류'] == 'DONE']
    chk('해소일·「무엇이_해소됐나」가 빠진 DONE (증거 없는 완료는 완료가 아니다)',
        sorted(c['id'] for c in _done
               if not all(c.get(k) for k in ('해소일', '무엇이_해소됐나'))), [])
    #   남은 것이 없으면 「없음」이라고 적는다 — 빈칸은 안 적은 것이지 없는 것이 아니다.
    chk('「남은_것」이 빠진 DONE (없으면 「없음」이라고 적는다)',
        sorted(c['id'] for c in _done if not (c.get('남은_것') or '').strip()), [])
    #   막혀 있는데 끝났다고 적을 수는 없다. 차단요인이 남아 있으면 아직 GOAL이다.
    chk('차단요인이 남아 있는데 DONE인 항목',
        sorted(c['id'] for c in _done if c.get('차단요인')), [])
    #   ★ 이 검사는 깨지라고 넣는다 — 해소일이 오늘보다 뒤면 아직 안 일어난 일을 완료로 적은 것이다.
    _today = TODAY.isoformat() if 'TODAY' in dir() else __import__('datetime').date.today().isoformat()
    chk('해소일이 오늘보다 뒤인 DONE (아직 안 일어난 일을 끝났다고 적지 않는다)',
        sorted(c['id'] for c in _done if (c.get('해소일') or '') > _today), [])

    n_fixed, n_goal = kinds.count('FIXED'), kinds.count('GOAL')
    blocked = [c['id'] for c in cons if c.get('차단요인')]
    print(f"    바꿀 수 없는 것 {n_fixed} · 끌어올릴 것 {n_goal} · 끝난 것 {len(_done)}"
          f" (그중 {len(blocked)}개는 위 FIXED에 막혀 있다)")

    print("\n② 틀렸던 것 대장 — 지목한 검사가 코드에 실제로 있는가")
    # ★ 2026-10-01 — 대장이 지목한 검사 중 일부는 작업 공간(BASE)이 아니라 레포 루트의 tests/·tools/에 있다
    #   (test_discord_notify.py · tools/check_constraints_ledger.py 등 11건, Run #12 NG 1). BASE에서만 찾으면
    #   실재하는 검사를 「없다」고 했다. 레포 클론 경로를 아는 경우(QUANT_REPO 또는 Actions의 GITHUB_WORKSPACE)
    #   그 루트 · tests/ · tools/ 에서도 찾는다. 모르면 예전처럼 BASE만 본다 — 못 찾은 것을 있다고 하지 않는다.
    _REPO_ROOTS = [r for r in dict.fromkeys((os.environ.get('QUANT_REPO', '').strip(),
                                             os.environ.get('GITHUB_WORKSPACE', '').strip()))
                   if r and os.path.isdir(r)]
    _REPO_SUBDIRS = ('tests', 'tools')
    print("    찾는 자리: BASE" + ''.join(f" · {r} (루트·tests/·tools/)" for r in _REPO_ROOTS)
          + ("" if _REPO_ROOTS else " — 레포 경로 모름(QUANT_REPO·GITHUB_WORKSPACE 없음)"))
    lying, unguarded = [], []
    for d in defects:
        g = d.get('막는 검사')
        if not g:
            unguarded.append(d['id'])
            continue
        _cands = [os.path.join(BASE, g['파일'])]
        for _r in _REPO_ROOTS:
            _cands += [os.path.join(_r, g['파일'])] + [os.path.join(_r, sub, g['파일']) for sub in _REPO_SUBDIRS]
        if not any(os.path.exists(p) and g['문구'] in open(p, encoding='utf-8').read() for p in _cands):
            lying.append(f"{d['id']} → {g['파일']}")
    # 대장이 거짓말을 하는 것만 NG다. '아직 못 막는다'는 사실은 드러내되 세우지 않는다.
    chk('대장이 지목했으나 코드에 없는 검사', sorted(lying), [])
    print(f"    실수 {len(defects)}건 중 검사로 막힌 것 {len(defects) - len(unguarded)}건"
          f" · 아직 안 막힌 것 {len(unguarded)}건"
          + (f" — {', '.join(unguarded)}" if unguarded else ""))

    json.dump({
        'constraints': {'fixed': n_fixed, 'goal': n_goal, 'blocked': blocked,
                        # 대안이 아예 없는 의존 — 대시보드가 이 숫자를 띄운다.
                        'no_alt': _no_alt,
                        'items': [{k: c.get(k) for k in
                                   ('id', '제목', '종류', '차단요인', '이게_사라지면')}
                                  for c in cons]},
        'defects': {'total': len(defects), 'guarded': len(defects) - len(unguarded),
                    'unguarded': unguarded,
                    'items': [{'id': d['id'], '날짜': d['날짜'], '무엇이': d['무엇이'],
                               '막힘': bool(d.get('막는 검사'))} for d in defects]},
        'ok': ok, 'ng': ng,
    }, open(REPORT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    print("\n" + "=" * 64)
    print(f"  OK {ok} · NG {ng}")
    if ng:
        sys.exit('  ✗ 9l층 실패 — 대장이 사실과 어긋난다')
    print(f"  ✅ 9l층 통과 — 제약 {len(cons)}건·실수 {len(defects)}건 대장이 코드와 일치")
    print(f"  저장: {os.path.basename(REPORT)}")


if __name__ == '__main__':
    main()


