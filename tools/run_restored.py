# -*- coding: utf-8 -*-
"""복원된 층만 순서대로 돌리고 집계한다 — 사고 이후의 임시 지휘자.

★ 왜 따로 있나 (2026-09-18)
  `run_pipeline.sh`는 94단계를 전부 부른다. 지금은 그중 39개가 없어서 그대로 돌리면
  「없는 파일」 오류가 40번 쏟아지고 **살아 있는 층이 통과했는지가 그 안에 묻힌다.**
  이 도구는 layer_graph에 적힌 **순서를 그대로 지키되 없는 층은 건너뛰고**, 건너뛴 것을
  숨기지 않고 세어 화면에 남긴다. 복원이 끝나면 이 파일은 버리고 run_pipeline.sh로 돌아간다.

★ 하지 않는 것
  · 순서를 바꾸지 않는다. 「읽는 것보다 먼저 돈다」가 이 시스템의 순서 원칙이고,
    그 순서는 run_pipeline.sh가 사실이다(layer_graph가 거기서 뽑아낸 것이다).
  · 실패를 삼키지 않는다. 한 층이 NG를 내도 다음 층을 계속 돌리되 **끝에 다시 센다** —
    앞 층의 NG가 뒷 층의 입력을 망가뜨렸는지 보려면 끝까지 가 봐야 한다.
  · 사람 소유 파일을 만들지 않는다. 없으면 없는 대로 돌리고 그 층이 스스로 말하게 둔다.
"""
import argparse, json, os, re, subprocess, sys, time

BASE = os.path.dirname(os.path.abspath(__file__))

def find(script, base):
    """layer_graph의 이름으로 실제 파일을 찾는다. pipeline/ · valuation_models/ 아래도 본다."""
    for p in (script, os.path.join('pipeline', os.path.basename(script)),
              os.path.join('valuation_models', os.path.basename(script))):
        full = os.path.join(base, p)
        if os.path.exists(full):
            return p
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default=BASE)
    ap.add_argument('--graph', default='')
    ap.add_argument('--stop-after', type=int, default=0, help='이 순번까지만 (0이면 전부)')
    a = ap.parse_args()
    graph = a.graph or os.path.join(a.base, 'layer_graph.json')
    G = json.load(open(graph, encoding='utf-8'))['그래프']
    steps = sorted(((v['order'], k, v['label']) for k, v in G.items()))
    if a.stop_after:
        steps = [s for s in steps if s[0] <= a.stop_after]

    ran, skipped, results = [], [], []
    t0 = time.time()
    for order, script, label in steps:
        p = find(script, a.base)
        if not p:
            skipped.append((order, script, label))
            continue
        print(f"\n════ {order:>2} {label} ════")
        r = subprocess.run([sys.executable, p], cwd=a.base,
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
    if died:
        print("  집계선 없이 끝난 층 (터졌을 수 있다 — 로그를 보십시오):")
        for x in died:
            print(f"     {x['order']:>2} {x['script']}")
    print(f"\n  건너뛴 층 {len(skipped)}개 — 아직 복원되지 않았습니다:")
    for order, script, label in skipped:
        print(f"     {order:>2} {script:<28} {label[:44]}")
    print("\n  ※ 이 도구는 복원 중에만 씁니다. 전부 돌아오면 run_pipeline.sh로 돌아가십시오.")
    return 1 if (tot_ng or died) else 0


if __name__ == '__main__':
    sys.exit(main())
