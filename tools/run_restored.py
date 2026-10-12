# -*- coding: utf-8 -*-
"""복원된 층만 순서대로 돌리고 집계한다 — 사고 이후의 임시 지휘자.

★ 왜 따로 있나 (2026-09-18)
  `run_pipeline.sh`는 전 층을 부른다. 지금은 그중 39개가 없어서 그대로 돌리면
  「없는 파일」 오류가 쏟아지고 **살아 있는 층이 통과했는지가 그 안에 묻힌다.**
  이 도구는 layer_graph에 적힌 **순서를 그대로 지키되 없는 층은 건너뛰고**, 건너뛴 것을
  숨기지 않고 세어 화면에 남긴다. 복원이 끝나면 이 파일은 버리고 run_pipeline.sh로 돌아간다.

★ 기준선(--floor) — CI가 이 도구로 되돌아감을 잡는다 (2026-09-18 추가)
  「NG가 하나도 없어야 한다」는 지금 참이 아니고, 참이 될 때까지 기다리면 그 사이에 생기는
  되돌아감을 아무도 못 잡는다. 그래서 **지금 측정한 값을 바닥으로 박고, 그보다 나빠지면
  실패시킨다.** 좋아지면 바닥을 올리라고 말한다 — 올리는 일은 사람이 한다.
  바닥 파일: `ops/verify_floor.json` {min_ok, max_ng, max_died, …}

★ 하지 않는 것
  · 순서를 바꾸지 않는다. 「읽는 것보다 먼저 돈다」가 이 시스템의 순서 원칙이고,
    그 순서는 run_pipeline.sh가 사실이다(layer_graph가 거기서 뽑아낸 것이다).
  · 실패를 삼키지 않는다. 한 층이 NG를 내도 다음 층을 계속 돌리되 **끝에 다시 센다** —
    앞 층의 NG가 뒷 층의 입력을 망가뜨렸는지 보려면 끝까지 가 봐야 한다.
  · 사람 소유 파일을 만들지 않는다. 없으면 없는 대로 돌리고 그 층이 스스로 말하게 둔다.
"""
import argparse, datetime as dt, json, os, re, shutil, subprocess, sys, time

BASE = os.path.dirname(os.path.abspath(__file__))


def find(script, base):
    """layer_graph의 이름으로 실제 파일을 찾는다. pipeline/ · valuation_models/ 아래도 본다."""
    for p in (script, os.path.join('pipeline', os.path.basename(script)),
              os.path.join('valuation_models', os.path.basename(script))):
        full = os.path.join(base, p)
        if os.path.exists(full):
            return p
    return None


def command(path):
    """층 파일을 무엇으로 돌릴지. (명령, 못 돌리는 이유) — 이유가 있으면 명령은 None.

    ★ 2026-10-12 — 전에는 무엇이든 파이썬으로 돌렸다. gas_verify.js · gas_sim.js가 첫 줄에서
      SyntaxError로 죽어 「터진 층」 13개 중 2개가 **이 도구의 결함**이었다(층의 결함이 아니다).
      node로 돌리면 gas_verify는 OK 150 · NG 0을 낸다.
      node가 없는 자리(기기 등)에서는 돌리지 않고 「건너뜀(node 없음)」으로 따로 센다 —
      돌려 보지도 못한 층을 터진 층으로 세면 층의 고장과 실행기의 사정이 섞인다.
    """
    if path.endswith('.js'):
        node = shutil.which('node')
        return ([node, path], None) if node else (None, 'node 없음')
    return [sys.executable, path], None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default=BASE)
    ap.add_argument('--graph', default='')
    ap.add_argument('--stop-after', type=int, default=0, help='이 순번까지만 (0이면 전부)')
    ap.add_argument('--summary', metavar='OUT',
                    help='집계를 JSON으로 남긴다 (ok·ng·died·측정일). '
                         '★ 왜: 이 숫자는 지금까지 Actions 로그를 사람이 펼쳐야만 '
                         '볼 수 있었다. 기준선을 올리려면 매번 사람에게 물어야 했고, '
                         '물어보지 않으면 아무도 모르는 채로 지나간다. 파일로 남기면 '
                         '레포를 읽는 누구나(다음 세션 포함) 그 값을 본다.')
    ap.add_argument('--floor', default='', help='ops/verify_floor.json — 이보다 나빠지면 실패')
    a = ap.parse_args()
    graph = a.graph or os.path.join(a.base, 'layer_graph.json')
    G = json.load(open(graph, encoding='utf-8'))['그래프']
    steps = sorted(((v['order'], k, v['label']) for k, v in G.items()))
    if a.stop_after:
        steps = [s for s in steps if s[0] <= a.stop_after]

    ran, skipped, results, no_runtime = [], [], [], []
    t0 = time.time()
    for order, script, label in steps:
        p = find(script, a.base)
        if not p:
            skipped.append((order, script, label))
            continue
        print(f"\n════ {order:>2} {label} ════")
        cmd, why = command(p)
        if cmd is None:
            print(f"     건너뜀({why}) — 터진 층으로 세지 않는다")
            no_runtime.append((order, script, why))
            continue
        r = subprocess.run(cmd, cwd=a.base,
                           capture_output=True, text=True, timeout=1800)
        out = (r.stdout or '') + (r.stderr or '')
        tail = [ln for ln in out.splitlines() if ln.strip()][-3:]
        print('\n'.join('     ' + ln for ln in tail))
        m = re.search(r'OK\s+(\d+)\s*·\s*NG\s+(\d+)', out)
        ok, ng = (int(m.group(1)), int(m.group(2))) if m else (None, None)
        results.append(dict(order=order, script=script, label=label, rc=r.returncode,
                            ok=ok, ng=ng, died=(r.returncode != 0 and ng in (None, 0))))
        ran.append(script)

    print("\n" + "=" * 70)
    tot_ok = sum(x['ok'] or 0 for x in results)
    tot_ng = sum(x['ng'] or 0 for x in results)
    died = [x for x in results if x['died']]
    ngs = [x for x in results if (x['ng'] or 0) > 0]
    print(f"  돈 층 {len(ran)} · 건너뛴 층 {len(skipped)} / 전체 {len(steps)} "
          f"· {time.time()-t0:.0f}초")
    print(f"  검사 합계 OK {tot_ok} · NG {tot_ng}")
    if ngs:
        print("  NG가 난 층:")
        for x in ngs:
            print(f"     {x['order']:>2} {x['script']:<24} NG {x['ng']}")
    if no_runtime:
        print("  돌릴 실행기가 없어 건너뛴 층 (터진 층으로 세지 않는다 — 그 층의 OK도 없다):")
        for order, script, why in no_runtime:
            print(f"     {order:>2} {script:<24} 건너뜀({why})")
    if died:
        print("  집계선 없이 끝난 층 (터졌을 수 있다 — 로그를 보십시오):")
        for x in died:
            print(f"     {x['order']:>2} {x['script']}")
    if a.summary:
        # ★ 이 숫자가 파일로 남지 않으면, 기준선을 올릴 때마다 사람이 Actions 로그를
        #   펼쳐 읽어 주어야 한다. 그 한 걸음이 빠지면 좋아진 것도 나빠진 것도
        #   아무도 모르는 채로 지나간다 — 오늘까지 잡은 조용한 실패들과 같은 모양이다.
        os.makedirs(os.path.dirname(os.path.abspath(a.summary)) or '.', exist_ok=True)
        json.dump({'measured_on': dt.date.today().isoformat(),
                   'ok': tot_ok, 'ng': tot_ng, 'died': len(died),
                   'ran': len(ran), 'skipped': len(skipped), 'steps': len(steps),
                   'seconds': round(time.time() - t0),
                   # ★ 2026-09-21 — 합계만으로는 「어디서 줄었는지」를 알 수 없다.
                   #   09-18에 518이던 것이 09-21에 513이 됐는데 어느 층인지 못 짚었다.
                   #   층별 OK를 남기면 다음 회차가 스스로 답한다.
                   'layer_ok': {x['script']: x['ok'] for x in results if x['ok']},
                   'died_layers': [x['script'] for x in died],
                   'ng_layers': {x['script']: x['ng'] for x in ngs},
                   'skipped_layers': [sc for _, sc, _ in skipped],
                   # ★ 2026-10-12 — 실행기가 없어 못 돌린 층(예: node 없는 자리의 .js). 터진 층과 따로 센다
                   'no_runtime_layers': {sc: why for _, sc, why in no_runtime},
                   '_뜻': '이 회차의 집계. 기준선(ops/verify_floor.json)을 올릴 때 이 값을 쓴다 — '
                          'Actions 로그를 사람이 펼쳐 읽지 않아도 되게 하려고 남긴다.'},
                  open(a.summary, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print(f"\n  집계 저장: {a.summary}  (OK {tot_ok} · NG {tot_ng} · 터진 층 {len(died)})")

    print(f"\n  건너뛴 층 {len(skipped)}개 — 아직 복원되지 않았습니다:")
    for order, script, label in skipped:
        print(f"     {order:>2} {script:<28} {label[:44]}")

    if a.floor:
        return _floor(a.floor, tot_ok, tot_ng, len(died), no_runtime=len(no_runtime))
    print("\n  ※ 이 도구는 복원 중에만 씁니다. 전부 돌아오면 run_pipeline.sh로 돌아가십시오.")
    return 1 if (tot_ng or died) else 0


def _floor(path, ok, ng, died, no_runtime=0):
    """측정값이 바닥보다 나빠지면 실패. 좋아지면 바닥을 올리라고 말한다.

    ★ 2026-10-12 (PR #162 Codex 리뷰) — 실행기가 없어 안 돈 층이 있으면 「좋아졌다」고 말하지 않는다.
      그 층은 터진 층으로도 OK로도 세지 않으므로, 그 값으로 바닥을 올리면 실행기가 있는 자리(CI)의
      바닥이 틀어진다. 막지는 않는다 — 돌려 보지 못한 것을 고장으로 세지 않는다는 규칙은 그대로다.
    """
    if not os.path.exists(path):
        print(f"\n  ⚠ 기준선 파일이 없습니다: {path}")
        return 2
    F = json.load(open(path, encoding='utf-8'))
    bad = []
    if ok < F['min_ok']:
        bad.append(f"통과 검사가 {F['min_ok']} → {ok}로 줄었다")
    if ng > F['max_ng']:
        bad.append(f"실패 검사가 {F['max_ng']} → {ng}로 늘었다")
    if died > F['max_died']:
        bad.append(f"집계선 없이 끝난 층이 {F['max_died']} → {died}로 늘었다")
    print(f"\n  기준선({F.get('measured_on','?')} 실측) OK≥{F['min_ok']} · "
          f"NG≤{F['max_ng']} · 터진 층≤{F['max_died']}")
    print(f"  이번 실행     OK {ok} · NG {ng} · 터진 층 {died}")
    if bad:
        print("  ✗ 되돌아갔습니다:")
        for b in bad:
            print(f"     · {b}")
        return 1
    if no_runtime:
        print(f"  ✓ 기준선 유지 — 단, 실행기가 없어 {no_runtime}개 층을 돌리지 못했습니다. "
              "이 회차 값으로 기준선을 올리지 마십시오")
        return 0
    better = (ok > F['min_ok'], ng < F['max_ng'], died < F['max_died'])
    print("  ✓ 기준선 유지" + (" — 좋아졌습니다. 기준선을 올리십시오 "
                              f"({path})" if any(better) else ""))
    return 0


if __name__ == '__main__':
    sys.exit(main())
