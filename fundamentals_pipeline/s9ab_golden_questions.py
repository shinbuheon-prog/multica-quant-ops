# -*- coding: utf-8 -*-
"""9ab층 — 골든 질문: 사람이 실제로 묻는 질문과, 그 답이 나오는 자리.

★ 왜 만들었나 (2026-09-07 저녁)
  Dataiku E2A 세션의 시맨틱 모델 구성요소 여섯 중 하나가 **골든 쿼리(Golden Query)** —
  「자주 묻는 질문에 대해 미리 정의된 SQL과 결과물」이다. 용어집(Glossary)은 같은 날
  terms.json으로 이미 가져왔고, 남은 것이 이것이다.

  계기는 이 시스템 안에 있었다. 2026-09-07 사용자가 **「남은 태스크가 없을까?」**라고
  물었을 때, 나는 확보 큐·미사용 산출물·공란 열·외부 실행 대장을 각각 열어 손으로
  조합해 답했다. **그 답이 한 자리에 없다.** 다음에 같은 질문을 하면 또 뒤져야 하고,
  뒤지는 순서가 달라지면 답도 달라진다 — 실제로 그 직전 답에서 나는 공란 4열을
  뭉뚱그렸다.

★ 무엇을 고정하나
  질문 자체와 **답이 나오는 자리**를 고정한다. 답을 고정하지 않는다 — 답은 매번
  그 자리에서 다시 계산한다. 답을 박아 두면 그 순간부터 낡는다.

★ 이 층이 하지 않는 일
  새 판단을 만들지 않는다. 각 답은 이미 다른 층이 계산해 놓은 값을 **모아 읽을 뿐**이다.
  여기서만 나오는 숫자가 있으면 그것은 이 층이 몰래 판정을 하고 있다는 뜻이다.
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


MISSING = '자리 없음'


def _j(p):
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else None


def _c(p):
    return list(csv.DictReader(open(p, encoding='utf-8-sig'))) if os.path.exists(p) else None


# ── 질문 목록 ─────────────────────────────────────────────────────────────────
#   「누가 언제 물었나」를 적는다. 안 적으면 상상한 질문이 섞이고, 그러면 이 대장이
#   **사람이 묻는 것**이 아니라 **내가 답하기 편한 것**의 목록이 된다.
def q_remaining(P):
    dq, uo, hl, er = (_j(P[0]), _j(P[1]), _j(P[2]), _j(P[3]))
    if dq is None or uo is None or hl is None or er is None:
        return MISSING
    n_q = len(dq.get('항목') or [])
    n_un = sum(1 for x in uo.get('항목', []) if x.get('종류') == '미연결')
    n_blank = len(hl.get('공란열') or {})
    n_gap = sum(1 for i in er.get('항목', [])
                if '미도착' in (i.get('지금_상태') or ''))
    return (f"확보 큐 {n_q}건 · 미연결 산출물 {n_un}건 · 공란 열 {n_blank}개(이유 각각 기록) "
            f"· 성공↔미도착 불일치 {n_gap}건")


def q_this_week(P):
    dq, rq = _j(P[0]), _j(P[1])
    if dq is None or rq is None:
        return MISSING
    items = dq.get('항목') or []
    top = items[0] if items else None
    return (f"확보 큐 맨 위: {top['종류']} {top['대상']}" if top else '확보 큐 비어 있음') + \
           f" · 워크북 재빌드 대기 {rq.get('n_open', 0)}건"


def q_why_score(P):
    ev = _j(P[0])
    if ev is None:
        return MISSING
    return (f"채점 {ev.get('채점종목', '?')}종목 중 근거가 펼쳐진 것 {ev.get('근거종목', '?')}종목 "
            '(quant_evidence.html · 총점은 산출된 항목만으로 10점 환산). '
            f"근거 없는 종목 {len(ev.get('근거없음') or [])}개는 그 사실이 표에 적혀 있다")


def q_what_is_stale(P):
    sla, sh = _j(P[0]), _j(P[1])
    if sla is None or sh is None:
        return MISSING
    _f = (sh.get('신선도') or {})
    return (f"허용 경과일 {len(sla.get('항목', []))}종이 sla.json에 · "
            f"채점 재검토후보 {len(_f.get('재검토후보') or [])} · "
            f"만료임박 {len(_f.get('만료임박') or [])}")


def q_what_shrank(P):
    rb = _j(P[0])
    if rb is None:
        return MISSING
    m = rb.get('metrics') or {}
    return f"9u층이 지표 {len(m)}개의 기준선을 남긴다 — 줄면 이유를 적을 때까지 깨진다"


def q_was_i_right(P):
    hist, hl = _c(P[0]), _j(P[1])
    if hist is None or hl is None:
        return MISSING
    why = (hl.get('공란열') or {}).get('예측정확도', {}).get('왜', '')
    return f"재채점 이력 {len(hist)}행(대리 지표) · 예측정확도: {why or '아직 없음'}"


def q_blank_columns(P):
    hl = _j(P[0])
    if hl is None:
        return MISSING
    cols = hl.get('공란열') or {}
    return ' / '.join(f"{c}: {v['왜'] or v['원천상태']}" for c, v in cols.items()) or '공란 없음'


def q_finished_goal(P):
    cl = _j(P[0])
    if cl is None:
        return MISSING
    from collections import Counter
    c = Counter(x['종류'] for x in cl.get('항목', []))
    return (f"제약 대장에 FIXED {c.get('FIXED', 0)} · GOAL {c.get('GOAL', 0)} · "
            f"DONE {c.get('DONE', 0)} — 끝난 것은 지우지 않고 종류만 바꾼다")


QUESTIONS = [
    # ★ 2026-09-26 — 이 두 질문이 「자리는 있는데 답이 안 나온다」로 계속 걸렸다. 자리를
    #   {BASE}/data_queue.json 으로 적어 두었는데, 그 파일을 만드는 9v층은 {OUT}에 쓴다.
    #   질문이 빈 자리를 보고 있었던 것이다 — 답이 없는 게 아니라 **엉뚱한 곳을 봤다**.
    dict(id='remaining', 질문='남은 태스크가 없을까?',
         물은사람='사용자 (2026-09-07)',
         자리=[f'{OUT}/data_queue.json', f'{BASE}/unused_outputs.json',
               f'{OUT}/human_loop.json', f'{BASE}/external_runs.json'],
         답=q_remaining),
    dict(id='this-week', 질문='이번 주에 뭘 먼저 봐야 하나?',
         물은사람='매주 반복되는 질문 (운영 매뉴얼의 첫 항목)',
         자리=[f'{OUT}/data_queue.json', f'{OUT}/rebuild_queue_latest.json'],
         답=q_this_week),
    dict(id='why-score', 질문='이 종목 점수가 왜 이렇게 나왔나?',
         물은사람='RVMD 2항목 6.3점을 발견한 계기 (2026-09-07)',
         자리=[f'{OUT}/score_evidence.json'],
         답=q_why_score),
    dict(id='what-stale', 질문='지금 무엇이 낡았나?',
         물은사람='시세·워크북·채점 신선도를 각각 물어 온 이력',
         자리=[f'{BASE}/sla.json', f'{OUT}/score_history_latest.json'],
         답=q_what_is_stale),
    dict(id='what-shrank', 질문='지난 회차 대비 뭐가 줄었나?',
         물은사람='9u층을 만든 계기 — 검사 4층이 조용히 사라진 사고 (2026-09-07)',
         자리=[f'{BASE}/run_baseline.json'],
         답=q_what_shrank),
    dict(id='was-i-right', 질문='내 판단이 맞았나?',
         물은사람='제약대장 outcome-axis-empty-until-2027의 원 질문',
         자리=[f'{BASE}/score_history.csv', f'{OUT}/human_loop.json'],
         답=q_was_i_right),
    dict(id='blank-columns', 질문='시트에 빈 열들은 왜 비어 있나?',
         물은사람='사용자 (2026-09-07) — 내가 넷을 뭉뚱그려 답했던 그 질문',
         자리=[f'{OUT}/human_loop.json'],
         답=q_blank_columns),
    dict(id='finished-goal', 질문='끝난 일은 대장에서 어떻게 처리하나?',
         물은사람='사용자 (2026-09-07) — 「삭제해도 된다고 했지?」',
         자리=[f'{BASE}/constraints_ledger.json'],
         답=q_finished_goal),
]


print("① 골든 질문 — 물었던 질문과 지금의 답")
answers = {}
for q in QUESTIONS:
    a = q['답'](q['자리'])
    answers[q['id']] = a
    print(f"\n  ▸ {q['질문']}")
    print(f"     {a}")
    print(f"     자리: {' · '.join(os.path.basename(p) for p in q['자리'])}")

print("\n② 검사")
chk("모든 질문에 「누가 언제 물었나」가 적혀 있다 (상상한 질문을 섞지 않는다)",
    sorted(q['id'] for q in QUESTIONS if not (q.get('물은사람') or '').strip()), [])
chk("모든 질문의 자리가 실제로 존재한다",
    sorted(f"{q['id']}: {os.path.basename(p)}"
           for q in QUESTIONS for p in q['자리'] if not os.path.exists(p)), [])
# ★ 2026-10-12 — 자리가 없는 질문은 바로 위 검사가 이미 NG로 센다. 여기서 또 세면 원인 하나가
#   NG 둘이 됐다(was-i-right: score_history.csv 하나로 2건). 이 검사의 뜻은 괄호 안 그대로
#   「자리는 있는데 답이 안 나오는」 빈틈이므로, 자리가 다 있는 질문만 본다.
_has_place = {q['id'] for q in QUESTIONS if all(os.path.exists(p) for p in q['자리'])}
chk("모든 질문이 답을 낸다 (자리는 있는데 답이 안 나오면 그게 빈틈이다)",
    sorted(i for i, a in answers.items() if i in _has_place and (a == MISSING or not a.strip())), [])

# ★ 자체 시험 — 자리를 하나 없애면 그 질문의 답이 실제로 「자리 없음」이 되는가.
#   이게 없으면 위 검사는 「자리가 있으면 통과」라는 뜻이라, 자리를 안 읽고 답을
#   지어내도 통과한다. 원본은 건드리지 않는다 — 없는 경로를 넣어 본다.
_probe = q_blank_columns([f'{OUT}/__no_such_file__.json'])
chk("자리를 없애면 답이 「자리 없음」이 된다 (답을 자리에서 실제로 읽고 있다)",
    _probe, MISSING)
# ★ 이 층이 몰래 판정을 만들지 않는가 — 답에 쓰인 숫자는 전부 다른 층이 계산한 것이다.
#   구조로 강제할 수는 없으니, 최소한 **원천 파일 없이는 답이 없다**는 것을 위에서 보인다.

json.dump({'생성': __import__('datetime').date.today().isoformat(),
           '_설명': '사람이 실제로 물은 질문과, 답이 나오는 자리. 답은 매번 다시 계산한다.',
           '질문': [dict(id=q['id'], 질문=q['질문'], 물은사람=q['물은사람'],
                       자리=[os.path.basename(p) for p in q['자리']],
                       지금_답=answers[q['id']]) for q in QUESTIONS]},
          open(f'{OUT}/golden_questions.json', 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)

print("\n" + "=" * 62)
print(f"  OK {OK} · NG {NG}")
print("  ✅ 9ab층 통과" if NG == 0 else "  ⚠ 확인 필요")
print(f"  질문 {len(QUESTIONS)}개 — 전부 실제로 물었던 것이다")
print(f"  저장: {OUT}/golden_questions.json")
sys.exit(1 if NG else 0)


