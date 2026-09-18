# -*- coding: utf-8 -*-
"""9z층 — 사람이 이 시스템에 되돌려 준 것, 그리고 공란 열이 왜 비었는가.

★ 왜 만들었나 (2026-09-07 저녁)
  파트너사 세션의 마지막 문장: **「혁신은 새로운 기술을 도입하는 게 아니라 새로운 습관을
  형성하는 것」.** 그 기준으로 이 시스템을 보니, 사람이 손으로 쓰도록 만들어 둔 자리가
  두 곳인데 **둘 다 파일이 없다** — `feedback_log.csv`(의견)와
  `rebuild_queue_state.csv`(재빌드 처리 이력). 즉 지금까지 이 시스템은
  **한 방향으로만 흐른다.** 계산해서 보여 주기만 했고 되돌아온 것이 없다.

  그것 자체가 나쁜 것은 아니다. 나쁜 것은 **그 사실이 어디에도 안 보인다**는 것이다.
  시트에 공란 열이 넷 있는데, 2026-09-07에 사용자가 물었을 때 나는 넷을 뭉뚱그려
  「아직 그런 일이 없어서」라고 답했다. **넷의 이유가 서로 다르다** —
  하나는 감지된 일이 0건, 하나는 예약작업 산출물 미도착, 하나는 2027년 1월까지 구조적,
  하나는 **사람이 한 번도 안 적었다**. 뭉뚱그린 답은 마지막 것을 감춘다.

★ 이 층이 하는 일
  ① 사람이 쓰는 자리와 세션이 대신 쓰는 자리를 갈라 센다.
  ② 공란 열마다 **원천을 실제로 열어 보고** 이유를 정한다 — 파일이 없나, 있는데 비었나,
     찼는데 이 종목이 없나. 셋은 뜻이 완전히 다르다.

★ 이 층이 하지 않는 일
  사람을 재촉하지 않는다. 「의견을 적어야 한다」고 말하지 않는다 — 안 적는 것도 선택이다.
  다만 **안 적혔다는 사실**을 화면에 둔다.
"""
import csv
import json
import os
import sys

# ★ 경로는 **이 파일이 놓인 자리** 기준이다 — 절대경로로 박으면 모래상자(뮤테이션 시험)로
#   복사해 돌렸을 때 진짜 데이터를 고친다. 2026-09-07 hold_rule에서 그 새는 자리를 막았고,
#   같은 규칙을 새로 만드는 층에도 처음부터 적용한다. 평소 실행에서는 값이 그대로다.
BASE = os.path.dirname(os.path.abspath(__file__))
OUT = f'{BASE}/pipeline/out'

OK = NG = 0


def chk(n, a, b):
    global OK, NG
    g = a == b
    print(("  OK " if g else "  NG ") + n + ("" if g else f"  ({a!r} vs {b!r})"))
    OK += g
    NG += (not g)


import human_csv as _hc
_ENC = {}   # 파일 → 실제로 읽힌 인코딩 (utf-8-sig | cp949)


def _rows(p):
    if not os.path.exists(p):
        return None
    rows, enc = _hc.read_rows(p)
    _ENC[os.path.basename(p)] = enc
    return rows


print("① 사람이 되돌려 준 것 — 손으로 쓰는 자리")
# 「사람만 쓰는 자리」와 「세션이 대신 쓰는 자리」를 섞으면 안 된다. 섞으면 66행 채점표가
# 사람의 참여처럼 읽히는데, 그 66행은 이 세션이 대신 적은 것이다.
HUMAN_ONLY = [
    ('feedback_log.csv', '종목에 대한 의견', '시트 「최근의견」 열'),
    ('rebuild_queue_state.csv', '재빌드 대기열 처리 이력', '9i층이 항목을 닫는 근거'),
    # 2026-09-07 저녁 (투트랙 통합) — 코어(집중모니터링) 편입 상태. 진실값은 시트가 아니라 이 파일이다.
    ('core_watch.csv', '코어 편입 상태(관찰/대기/편입/보유/제외)', '시트 「코어상태」 열 · 대시보드 집중 탭'),
    # 2026-09-08 — stock-deep-analysis 스킬 보고서 색인. 스킬이 04에 보고서를 쌓으면 사람이 여기 한 줄 붙인다.
    ('deep_analysis_index.csv', '스킬 심층분석 색인(티커·분석일·스킬점수·판정·파일)', '시트 「스킬점수」·「심층분석」 열 · 대시보드 종목별 상세'),
]
SESSION_WRITES = [
    ('judgment_scores.csv', '채점표'),
    ('unscored_reasons.json', '채점 보류 사유'),
    ('workbook_exclusions.json', '워크북 제외 사유'),
]
human = []
for f, what, where in HUMAN_ONLY:
    r = _rows(f'{BASE}/{f}')
    n = None if r is None else len(r)
    human.append(dict(파일=f, 무엇=what, 어디에_쓰이나=where,
                      상태=('파일 없음' if n is None else f'{n}행'), 행=n or 0))
    print(f"     {f:<26} {what:<22} {'파일 없음' if n is None else str(n) + '행'}")
_total_human = sum(h['행'] for h in human)
print(f"     → 사람이 직접 적은 것 **{_total_human}건**")
# ★ (2026-09-08) 사용자가 core_watch.csv를 Excel에서 저장하자 CP949가 됐다. 사람 파일은 사람의 도구가
#   저장한 모양 그대로 온다 — 읽는 쪽(human_csv.py)이 받아 주되, 그 사실은 여기서 드러낸다.
_legacy = sorted(f for f, e in _ENC.items() if e and e != 'utf-8-sig')
if _legacy:
    print(f"     ⚠ UTF-8이 아닌 인코딩(cp949)으로 저장된 사람 파일 {len(_legacy)}: {' · '.join(_legacy)} — "
          "읽었지만 「—」 같은 글자는 깨졌을 수 있다. Excel 「CSV UTF-8」로 저장하거나 메모장으로 고칠 것")
chk("사람이 쓰는 파일이 전부 읽힌다 (UTF-8이 아니면 cp949로라도 — 죽지 않고 경고한다)",
    sorted(f for f, _, _ in HUMAN_ONLY if os.path.exists(f'{BASE}/{f}') and _ENC.get(f) is None), [])

session = []
for f, what in SESSION_WRITES:
    p = f'{BASE}/{f}'
    if not os.path.exists(p):
        n = None
    elif f.endswith('.json'):
        d = json.load(open(p, encoding='utf-8'))
        n = len(d.get('종목') or d.get('항목') or d)
    else:
        n = len(_rows(p) or [])
    session.append(dict(파일=f, 무엇=what, 행=n or 0))
print(f"     (세션이 대신 적은 것: " +
      ' · '.join(f"{s['무엇']} {s['행']}" for s in session) + ")")

print("\n② 공란 열은 왜 비었나 — 원천을 실제로 열어 본다")
HEAD = list(csv.reader(open(f'{BASE}/sheet_export.csv', encoding='utf-8-sig')))[0]
ROWS = list(csv.DictReader(open(f'{BASE}/sheet_export.csv', encoding='utf-8-sig')))
TERMS = json.load(open(f'{BASE}/terms.json', encoding='utf-8'))['용어']

# 원천 파일을 열어 「있나 / 비었나 / 몇 종목인가」를 본다. 원천 이름은 terms.json이 갖고 있다.
def _probe(term):
    src = (TERMS.get(term, {}).get('원천') or '').split(':')[0].strip()
    for cand in (f'{OUT}/{src}', f'{BASE}/{src}'):
        if os.path.exists(cand):
            try:
                d = json.load(open(cand, encoding='utf-8'))
            except (json.JSONDecodeError, UnicodeDecodeError):
                return src, '있음', len(_rows(cand) or [])
            return src, '있음', len(d if isinstance(d, dict) else [])
    return src, '없음', 0


# 손으로 적는 보충 설명 — 「파일이 없다」만으로는 왜 없는지가 안 나오는 열이 있다.
WHY_EXTRA = {
    '예측정확도': '가장 오래된 채점 + 90거래일이 2027년 1월이라 구조적으로 비어 있다',
    '최근의견': '사람이 feedback_log.csv에 한 번도 적지 않았다 — 고장이 아니라 미사용이다',
    '최근변화': '예약작업 산출물이 워크스페이스에 도착하지 않는다(제약대장 scheduled-task-transport)',
    '공시신호': '9d층이 계산은 했고, 재채점이 아직 못 따라잡은 공시가 0건이다',
}
empty, reasons = [], {}
for c in HEAD:
    n = sum(1 for r in ROWS if (r.get(c) or '').strip())
    if n:
        continue
    empty.append(c)
    src, exists, cnt = _probe(c)
    if exists == '없음':
        base = f'원천 {src} 없음'
    elif cnt == 0:
        base = f'원천 {src} 있으나 비었음'
    else:
        base = f'원천 {src}에 {cnt}건 있으나 이 시트 종목에 해당 없음'
    reasons[c] = {'원천': src, '원천상태': base, '왜': WHY_EXTRA.get(c, '')}
    print(f"     {c:<10} {base}")
    if WHY_EXTRA.get(c):
        print(f"                 └ {WHY_EXTRA[c]}")

print(f"\n     공란 {len(empty)}열 · 서로 다른 이유 "
      f"{len({(v['원천상태'].split()[-1], v['왜'][:12]) for v in reasons.values()})}가지")

print("\n③ 검사")
# ★ 이 층의 존재 이유 — 공란 열을 한 덩어리로 뭉뚱그리지 않는다.
chk("공란 열마다 이유가 정해졌다 (뭉뚱그린 설명을 만들지 않는다)",
    sorted(c for c in empty if not reasons[c]['원천상태']), [])
# ★ 이유가 전부 똑같으면 그건 이유를 안 본 것이다 — 실제로 넷의 원인이 다르다는 것이
#   이 층을 만든 계기였다.
chk("공란이 둘 이상이면 이유가 한 가지로 뭉쳐 있지 않다",
    len(empty) < 2 or len({v['원천상태'] + v['왜'] for v in reasons.values()}) > 1, True)
# ★ 손으로 적은 보충 설명이 실제 공란 열만 가리키는가 — 열이 채워졌는데 설명이 남아 있으면
#   설명이 실물보다 오래 산다.
# ★ 2026-09-09 코덱스 코드감사 critical #3 수정 — 옛 검사는 "완전히 공란은 아니게 됐다"
#   (한 종목이라도 값이 생기면)을 곧바로 NG로 쳤다. 그러면 이 시스템이 바라는 정상적인
#   진전(예: 공시신호가 처음으로 실제로 감지됨)이 일어나는 그 순간 파이프라인이 멈춘다
#   (원칙 3·4·8 위반, 재현됨: finish_audit.py). 설명이 정말 낡은 건 그 열이 **전부** 채워져
#   구조적 공백이 완전히 해소됐을 때뿐이다 — 일부만 채워진 과도기는 정상 상태다.
_why_full = {c: sum(1 for r in ROWS if (r.get(c) or '').strip()) for c in WHY_EXTRA if c in HEAD}
chk("보충 설명이 이미 「전부」 채워진 열을 가리키지 않는다 (일부만 채워진 과도기는 정상, "
    "설명은 열이 완전히 안 빌 때만 낡은 것으로 본다)",
    sorted(c for c, n in _why_full.items() if ROWS and n == len(ROWS)), [])
# ★ 사람이 쓰는 자리가 실제로 코드에서 읽히는가 — 안 읽히면 「안 적혔다」가 아니라
#   「적어도 소용없다」이고, 그건 완전히 다른 문제다.
_src = ''.join(open(f'{BASE}/{f}', encoding='utf-8').read()
               for f in ('s9b_feedback.py', 's9i_rebuild_queue.py', 's9_sheet_export.py')
               if os.path.exists(f'{BASE}/{f}'))
chk("사람이 쓰는 자리를 실제로 읽는 코드가 있다 (적어도 소용없는 자리를 두지 않는다)",
    sorted(f for f, _, _ in HUMAN_ONLY if f not in _src), [])

json.dump({'생성': __import__('datetime').date.today().isoformat(),
           '_설명': '사람이 되돌려 준 것과, 공란 열이 각각 왜 비었는가.',
           '사람이_쓰는_자리': human,
           '사람이_적은_것': _total_human,
           '세션이_적은_것': session,
           '공란열': reasons},
          open(f'{OUT}/human_loop.json', 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)

print("\n" + "=" * 62)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 9z층 통과" if NG == 0 else "  ⚠ 확인 필요")
print(f"  사람이 직접 적은 것 {_total_human}건 · 공란 {len(empty)}열(이유 각각 기록)")
print(f"  저장: {OUT}/human_loop.json")
sys.exit(1 if NG else 0)


