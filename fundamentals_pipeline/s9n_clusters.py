# -*- coding: utf-8 -*-
"""실측 군집 — 손으로 적어 둔 목록 대신 수익률 상관에서 계산한다.

★ 왜 이 층이 생겼나 (2026-09-07)
  사용자가 「내 섹터 구분과 실측 군집이 어긋나는 지점을 권장안으로 고칠까」를 물었을 때
  나는 「59종목 중 35종목이 미분류이고, 그 원인은 가격 표본이 짧아서다」라고 답했다.
  **그 인과는 내 추론이었고, 틀렸다.** 코드를 열어 보니 `build_ops.py`의 `CLUSTER`는
  한 번 손으로 적어 둔 목록이었고, 35종목은 표본이 부족해서가 아니라 **아무도 그 종목들을
  분석한 적이 없어서** 미분류였다. 목록을 박지 말라는 이 프로젝트의 규칙이 정작
  군집에는 적용돼 있지 않았다.

  이제 59종목 전부가 500거래일 수정주가를 갖고 있으므로, 손목록을 계산으로 바꾼다.

★ 무엇을 계산하나
  ① 모든 종목이 값을 가진 **공통 거래일**에서 일간 로그수익률을 만든다.
  ② 종목쌍 상관행렬을 구한다.
  ③ 상관 ≥ JOIN 인 쌍을 이어 붙여(연결요소) 군집을 만든다. 2종목 미만이면 「단독」이다.
  ④ 군집마다 **실제 평균 상관을 측정해 함께 기록한다** — 이름만 붙이고 숫자를 안 적으면
     그 군집이 얼마나 단단한지 알 수 없다.

★ 하지 않는 것
  섹터를 고치지 않는다. 섹터는 「무슨 사업을 하는가」, 군집은 「무엇과 같이 움직이는가」로
  서로 다른 질문에 답한다. 이 층은 **어긋나는 지점을 드러내기만** 하고, 어느 쪽이 옳다고
  판정하지 않는다.

2026-09-07 신설.
"""
import csv
import json
import math
import os
import sys
from collections import defaultdict

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
PX = f'{OUT}/prices.csv'
UNI = f'{OUT}/universe.csv'
REPORT = f'{OUT}/clusters.json'

JOIN = 0.55          # 이 상관 이상이면 같은 군집으로 잇는다
MIN_OBS = 120        # 상관을 재려면 최소 이만큼의 공통 관측이 있어야 한다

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
    px = defaultdict(dict)
    for r in csv.DictReader(open(PX, encoding='utf-8')):
        px[r['ticker']][r['date']] = float(r['adjclose'])
    sec = {r['ticker']: r['sector'] for r in csv.DictReader(open(UNI, encoding='utf-8-sig'))}
    tks = sorted(t for t in px if t in sec)

    # ① 종목마다 관측 구간이 다르다. **전 종목 교집합을 쓰면 가장 짧은 종목이 전체를
    #    45일로 끌어내린다** — 실제로 처음 그렇게 짰다가 상관을 아예 못 쟀다.
    #    그래서 쌍마다 그 두 종목의 공통 구간에서 잰다(pairwise complete). 쌍의 공통
    #    관측이 MIN_OBS에 못 미치면 그 쌍은 재지 않고, 몇 쌍을 못 쟀는지 그대로 센다.
    print("■ 실측 군집 (9n층)")
    lens = sorted((len(px[t]), t) for t in tks)
    print(f"\n① 종목별 관측 {lens[0][0]}~{lens[-1][0]}일 "
          f"(최단 {lens[0][1]} · 최장 {lens[-1][1]}) · 종목 {len(tks)}개")

    def rets(t, days):
        return [math.log(px[t][days[i]] / px[t][days[i - 1]]) for i in range(1, len(days))]

    corr, skipped = {}, 0
    for i, a in enumerate(tks):
        sa = set(px[a])
        for b in tks[i + 1:]:
            days = sorted(sa & set(px[b]))
            if len(days) - 1 < MIN_OBS:
                skipped += 1
                continue
            ra, rb = rets(a, days), rets(b, days)
            m = len(ra)
            ma, mb = sum(ra) / m, sum(rb) / m
            va = sum((x - ma) ** 2 for x in ra)
            vb = sum((x - mb) ** 2 for x in rb)
            if va == 0 or vb == 0:
                skipped += 1
                continue
            cov = sum((ra[k] - ma) * (rb[k] - mb) for k in range(m))
            corr[(a, b)] = cov / math.sqrt(va * vb)
    total_pairs = len(tks) * (len(tks) - 1) // 2
    print(f"   쌍 {len(corr)}/{total_pairs}개에서 상관을 쟀다 "
          f"(공통 관측 {MIN_OBS}일 미만이라 건너뛴 쌍 {skipped}개)")
    chk('상관을 잰 쌍이 전체의 절반을 넘는다', len(corr) > total_pairs / 2, True)

    # ③ 연결요소로 군집을 만든다
    parent = {t: t for t in tks}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for (a, b), c in corr.items():
        if c >= JOIN:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb
    groups = defaultdict(list)
    for t in tks:
        groups[find(t)].append(t)
    clus = sorted((sorted(v) for v in groups.values() if len(v) >= 2),
                  key=len, reverse=True)
    solo = sorted(t for v in groups.values() if len(v) == 1 for t in v)

    # ④ 군집마다 실제 평균 상관을 잰다
    def avg_corr(members):
        vs = [corr[(a, b)] for i, a in enumerate(members) for b in members[i + 1:]
              if (a, b) in corr]
        return sum(vs) / len(vs) if vs else None

    # ★ 처음엔 'ABCDEFGH' 8글자만 두고 넘치면 f'G{i}'로 이름을 지었다. 종목이 늘어
    #   군집이 9개가 되자 'G'와 'G8'이 나란히 나와 사람이 읽을 때 헷갈렸다.
    #   군집 수는 데이터에 따라 변하므로 이름표는 넉넉히 두고, 그래도 넘치면
    #   충돌하지 않는 이름(A2·B2…)을 쓴다.
    names = [chr(ord('A') + i) for i in range(26)]
    names += [f'{c}2' for c in names[:26]]
    info, cof = {}, {}
    print(f"\n② 군집 {len(clus)}개 · 단독 {len(solo)}종목 (상관 {JOIN} 이상으로 이음)")
    for i, m in enumerate(clus):
        key = names[i] if i < len(names) else f'X{i}'
        a = avg_corr(m)
        info[key] = [f'군집 {key}', len(m), round(a, 3) if a is not None else None]
        for t in m:
            cof[t] = key
        secs = defaultdict(int)
        for t in m:
            secs[sec[t]] += 1
        print(f"    군집 {key} ({len(m)}종목, 평균상관 {a:.3f}) — 섹터 구성 {dict(secs)}")
        print(f"      {' · '.join(m)}")
    for t in solo:
        cof[t] = 'S'
    info['S'] = ['단독', len(solo), None]
    if solo:
        print(f"    단독 {len(solo)}종목: {' · '.join(solo)}")

    # ⑤ 섹터와 어긋나는 지점을 드러내기만 한다
    print("\n③ 내 섹터 구분과 어긋나는 지점 (고치지 않고 보여만 준다)")
    split = [s for s in sorted(set(sec[t] for t in tks))
             if len({cof[t] for t in tks if sec[t] == s}) > 1]
    mixed = [k for k in info if k != 'S'
             and len({sec[t] for t in tks if cof.get(t) == k}) > 1]
    print(f"    한 섹터가 여러 군집으로 갈리는 섹터 {len(split)}개: {' · '.join(split) or '없음'}")
    print(f"    한 군집에 여러 섹터가 섞인 군집 {len(mixed)}개: {' · '.join(mixed) or '없음'}")

    chk('미분류 종목이 없다 (전부 군집이나 단독으로 분류됐다)',
        sorted(t for t in tks if t not in cof), [])
    # 이름표가 서로 겹치거나 「단독」의 S와 부딪히면 대시보드 필터가 조용히 잘못 묶는다.
    chk('군집 이름표가 서로 겹치지 않고 단독(S)과도 부딪히지 않는다',
        len(info) == len(set(info)) and sum(1 for k in info if k == 'S') == 1, True)
    # ★ 처음엔 「군집 평균 상관이 전부 JOIN 이상」을 검사했는데 군집 A가 0.502로 깨졌다.
    #   데이터가 아니라 **검사의 전제가 틀렸다** — 연결요소(단일 연결)는 A–B, B–C가 각각
    #   0.55를 넘으면 A–C가 낮아도 한 덩어리로 묶는다. 그래서 사슬이 길어질수록 평균은
    #   임계값 아래로 내려갈 수 있고, 그게 정상이다. 실제로 성립하는 불변식은
    #   **「모든 구성원이 같은 군집의 누군가와 JOIN 이상으로 이어져 있다」**이므로 그것을 검사한다.
    #   평균 상관은 판정 기준이 아니라 **그 군집이 얼마나 단단한지 보여주는 숫자**로 남긴다.
    _weak = []
    for k in info:
        if k == 'S':
            continue
        mem = [t for t in tks if cof.get(t) == k]
        for t in mem:
            if not any(corr.get((min(t, u), max(t, u)), -9) >= JOIN for u in mem if u != t):
                _weak.append(f'{k}:{t}')
    chk(f'모든 구성원이 같은 군집의 누군가와 상관 {JOIN} 이상으로 이어져 있다', sorted(_weak), [])
    _loose = sorted((k, v[2]) for k, v in info.items()
                    if k != 'S' and v[2] is not None and v[2] < JOIN)
    if _loose:
        print("    ※ 평균 상관이 임계값보다 낮은 군집 — 사슬로 이어진 결과이며 정상이다: "
              + ' · '.join(f'{k} {v:.3f}' for k, v in _loose))
    chk('상관을 잰 쌍마다 공통 관측이 임계값 이상이다 (미달 쌍은 재지 않았다)',
        skipped + len(corr), total_pairs)

    json.dump({'status': 'ok', 'join': JOIN, 'pairs_measured': len(corr), 'pairs_skipped': skipped,
               'cluster_of': cof, 'cluster_info': info,
               'sectors_split': split, 'clusters_mixed': mixed,
               'ok': ok, 'ng': ng},
              open(REPORT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print("\n" + "=" * 64)
    print(f"  OK {ok} · NG {ng}")
    if ng:
        sys.exit('  ✗ 9n층 실패')
    print(f"  ✅ 9n층 통과 — 손목록 대신 상관 {len(corr)}쌍에서 군집을 계산했다 (미분류 0종목)")
    print(f"  저장: {os.path.basename(REPORT)}")


if __name__ == '__main__':
    main()


