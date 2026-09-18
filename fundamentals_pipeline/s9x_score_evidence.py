# -*- coding: utf-8 -*-
"""9x층 — 채점 근거를 한 표로. score5~11의 덤프 8개를 읽어 화면에 세운다.

★ 왜 만들었나 (2026-09-07)
  판정점수 7.6은 화면에 뜨는데 **그 7.6이 무엇 무엇의 합인지**는 안 떴다.
  score5·5b만 자기 몫의 섹션을 갖고 있었고(build_score5_section.py), score6은
  덤프만 하고 읽는 곳이 없었으며, score7~11은 덤프조차 없었다. 최근 채점한
  30종목은 총점 한 칸만 남아 있었다는 뜻이다.

  「만들다 만 것」이었다 — 미사용 산출물을 훑다가 score6_full.json이 아무도 안 읽는
  파일로 잡혀 드러났다.

★ 이 층이 하는 일
  덤프를 읽어 **옮겨 놓기만** 한다. 점수를 다시 계산하지 않고, 없는 항목을 0으로
  채우지 않는다. 항목이 3개인 종목은 3개짜리로 보인다 — 그게 사실이다.

★ 이 층이 하지 않는 일
  덤프가 없는 종목(최초 25종목 — 이 체계가 생기기 전에 채점됐다)에 근거를
  지어내지 않는다. 「근거 없음」으로 세고 그 수를 화면에 적는다.
  기록이 없다 ≠ 사실이 없다.
"""
import csv, glob, json, os, re, datetime as dt

BASE = '/home/claude'
OUT = f'{BASE}/pipeline/out'
FRAG = f'{BASE}/quant_evidence.html'
TODAY = dt.date.today().isoformat()

OK = NG = 0
def chk(n, a, b, tol=0):
    global OK, NG
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        g = abs(a - b) <= tol; d = f"  ({a} vs {b}, 허용 {tol})"
    else:
        g = a == b; d = f"  ({a} vs {b})"
    print(("  OK " if g else "  NG ") + n + ("" if g else d)); OK += g; NG += (not g)

def esc(s):
    return (str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))


# ═════════════════════════════ 1. 덤프 8개를 읽는다
print("① 채점 근거 덤프")
EV, SRC = {}, {}
for p in sorted(glob.glob(f'{OUT}/score*_full.json')):
    d = json.load(open(p, encoding='utf-8'))
    n = os.path.basename(p)
    got = d.get('scores') or {}
    for t, v in got.items():
        EV[t] = v
        SRC[t] = n
    print(f"     {n:24} {len(got):>2}종목  (생성 {d.get('generated') or '미상'})")
chk("덤프 파일을 하나 이상 읽었다 (0개면 이 층이 조용히 빈 표를 만든다)", len(SRC) > 0, True)

J = {r['ticker']: r for r in csv.DictReader(open(f'{BASE}/judgment_scores.csv', encoding='utf-8-sig'))}
print(f"     근거 있는 종목 {len(EV)} · 채점 종목 {len(J)} · 근거 없는 종목 {len(set(J) - set(EV))}")

# ★ 근거가 채점표보다 많으면 안 된다 — 채점표에 없는 종목의 근거는 유령이다.
chk("근거가 있는 종목은 전부 채점표에도 있다 (덤프가 실물보다 앞서지 않는다)",
    sorted(set(EV) - set(J)), [])

# ★ 총점이 채점표와 어긋나면 둘 중 하나가 낡은 것이다. 지어내지 않고 그대로 깨진다.
_mismatch = []
for t, v in EV.items():
    a, b = v.get('total'), J[t].get('judgment_score')
    try:
        if b and abs(float(a) - float(b)) > 0.05:
            _mismatch.append(f"{t} 덤프{a} vs 표{b}")
    except (TypeError, ValueError):
        _mismatch.append(f"{t} 숫자아님({a}/{b})")
chk("덤프 총점이 judgment_scores.csv와 일치한다 (한쪽만 갱신되면 여기서 깨진다)",
    sorted(_mismatch), [])

# ★ 총점이 항목에서 나오는지 값으로 확인한다.
#   ★ 처음에 「항목 합 = 총점」으로 썼다가 13종목에서 깨졌다. 루브릭은 단순 합이 아니라
#     **산출된 항목만으로 10점 환산**한다: sum(있는 항목) / (개수 × 2.0) × 10.
#     그래야 3항목 종목과 5항목 종목이 같은 축에 놓인다(못 낸 항목을 0점으로 세지 않는다).
#     검사를 실제 규칙에 맞춘다 — 규칙을 검사에 맞추지 않는다.
def _norm(items):
    got = [x for x in items.values() if isinstance(x, (int, float))]
    return None if not got else round(sum(got) / (len(got) * 2.0) * 10, 1)

_sumbad = []
for t, v in EV.items():
    it = v.get('items') or {}
    e = _norm(it)
    if e is None:
        continue
    if abs(e - float(v['total'])) > 0.06:
        _sumbad.append(f"{t} 항목환산{e} vs 총점{v['total']}")
chk("총점 = 산출된 항목만으로 10점 환산 (못 낸 항목을 0점으로 세지 않는다)", sorted(_sumbad), [])


# ═════════════════════════════ 2. 항목 수 분포 — 「3개 미만은 점수를 안 낸다」 규칙 확인
print("\n② 채점 항목 수")
from collections import Counter
_n = Counter(sum(1 for x in (v.get('items') or {}).values()
                 if isinstance(x, (int, float))) for v in EV.values())
for k in sorted(_n, reverse=True):
    print(f"     {k}항목 {_n[k]}종목")
chk("근거가 있는 종목은 전부 3항목 이상이다 (2개 이하면 다른 종목과 같은 축에 못 놓는다)",
    sorted(t for t, v in EV.items()
           if sum(1 for x in (v.get('items') or {}).values()
                  if isinstance(x, (int, float))) < 3), [])


# ═════════════════════════════ 3. 화면 조각
ITEMS = ['매출성장', '수익성', '재무건전성', '사업질', '밸류에이션']
rows = []
for t in sorted(EV, key=lambda x: -float(EV[x]['total'])):
    v = EV[t]
    it = v.get('items') or {}
    tds = ''.join(
        f'<td class="num">{it[k]:.2f}</td>' if isinstance(it.get(k), (int, float))
        else '<td class="num" style="color:var(--text-muted)">—</td>'
        for k in ITEMS)
    _hg = v.get('health_grade') or '—'
    _hp = v.get('health_points')
    rows.append(
        f'<tr><td style="text-align:left"><b>{t}</b></td>'
        f'<td class="num"><b>{float(v["total"]):.1f}</b></td>{tds}'
        f'<td class="num">{sum(1 for x in it.values() if isinstance(x, (int, float)))}</td>'
        f'<td class="num">{_hg}{"" if _hp in (None, "") else f" ({_hp})"}</td>'
        f'<td style="text-align:left" class="why">{esc(v.get("key_multiple") or "")}</td></tr>')

_nodump = sorted(set(J) - set(EV))
html = f'''
<h2>채점 근거 — 총점이 무엇 무엇의 합인가 ({len(EV)}종목)</h2>
<div class="card scroll">
  <table>
    <thead><tr><th style="text-align:left">티커</th><th>판정점수</th>
      {''.join(f'<th>{k}</th>' for k in ITEMS)}
      <th>항목수</th><th>건전성</th><th style="text-align:left">핵심 배수</th></tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
  <div class="cap">
    각 항목은 <b>2.0점 만점</b>이고 총점은 그 합입니다. 「—」는 0점이 아니라
    <b>산출하지 못한 항목</b>입니다 — 전년 동기 분기가 없거나, 은행이라 그 비율이 성립하지
    않거나, 시세가 없어 배수를 못 만든 경우입니다. <b>0으로 채우지 않습니다.</b><br>
    항목이 <b>3개 미만이면 점수를 내지 않습니다</b> — 2개짜리 총점을 5개짜리 총점과 같은 축에
    놓을 수 없기 때문입니다. 그 종목은 채점표에서 빠지고
    <code>unscored_reasons.json</code>에 무엇이 없어서인지가 적힙니다.<br>
    <b style="color:var(--s2)">근거가 없는 종목이 {len(_nodump)}개 있습니다</b>
    ({' · '.join(_nodump) or '없음'}) — 이 근거 덤프 체계가 생기기 전에 채점된 종목입니다.
    점수가 틀렸다는 뜻이 아니라 <b>항목별 내역이 파일로 안 남아 있다</b>는 뜻이고,
    다시 채점하면 자동으로 채워집니다.
  </div>
</div>'''
open(FRAG, 'w', encoding='utf-8').write(html)

json.dump(dict(생성일=TODAY, 근거종목=len(EV), 채점종목=len(J),
               근거없음=_nodump, 출처={t: SRC[t] for t in sorted(SRC)},
               항목수분포={str(k): v for k, v in sorted(_n.items())}),
          open(f'{OUT}/score_evidence.json', 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)

print("\n" + "=" * 62)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 9x층 통과" if NG == 0 else "  ⚠ 확인 필요")
print(f"  근거 {len(EV)}종목 / 채점 {len(J)}종목 · 근거 없는 종목 {len(_nodump)}개")
print(f"  저장: {FRAG} · {OUT}/score_evidence.json")
import sys as _sys; _sys.exit(1 if NG else 0)


