# -*- coding: utf-8 -*-
"""코어(집중모니터링) 편입 게이트 — 계산 한 벌.

★ 왜 모듈인가 (2026-09-07 저녁)
  게이트를 시트 열로 내보내려면 9층(시트)이 계산해야 하고, 기계 스크린 층(9ac)은 시트를 읽어
  표를 만든다. 두 곳이 각자 판정 코드를 가지면 임계값이 둘로 갈라진다 — 9i를 시트 열로
  잇다가 순환이 될 뻔했던 것과 같은 자리라, **계산은 여기 한 벌**, 정책값은 core_gate.json
  한 곳, 검사는 각 층에 남긴다(rubric.py와 같은 분업).

★ 이 모듈이 하지 않는 일
  후보를 고르지 않는다. 통과/대기/미달을 **표시**할 뿐이다. 코어에 무엇을 넣을지는 사람이
  core_watch.csv에 적는다.

★ 「없는 값」의 처리 — 이 모듈의 핵심
  · 시세가 없어 신뢰도가 바닥인 종목 → 「시세 대기」 (미달이 아니다)
  · 건전성 공란 + 사유가 모델 비적용 → 통과 후보 (판정 불가 ≠ 미달)
  · 건전성 공란 + 사유가 자료 미확보 → 「자료 대기」
  · 건전성 공란 + 사유 없음 → 미달 (사유 없는 공란은 그냥 공란이다)
"""
import json
import os

_DIR = os.path.dirname(os.path.abspath(__file__))
POLICY_PATH = os.path.join(_DIR, 'core_gate.json')


def load_policy(path=POLICY_PATH):
    return json.load(open(path, encoding='utf-8'))


def _f(v):
    try:
        return float(str(v).replace('%', '').replace('⚠', '').strip())
    except (TypeError, ValueError):
        return None


# judgment_scores.csv의 score_basis → 건전성 공란의 「종류」
HEALTH_BLANK_KIND = {
    'rubric_1of5_bank_not_applicable': ('모델_비적용', '은행 — 산업기업 건전성 루브릭 비적용'),
    'rubric_1of5_reserve_structure_not_applicable': ('모델_비적용', '준비금 구조 — 건전성 루브릭 비적용'),
    'no_health_snapshot_source_unreachable': ('자료_미확보', '대차대조표 원문 미도달 — 자료 대기'),
}


def health_blank_why(score_basis):
    """건전성이 공란인 종목의 (종류, 사유). 모르는 basis면 (None, '')."""
    return HEALTH_BLANK_KIND.get((score_basis or '').strip(), (None, ''))


def evaluate(row, policy, gate=None):
    """한 종목의 게이트 결과 (결과, 사유).

    row: 투자점수 · 매력도 · 건전성등급 · score_basis · 신뢰도 · 판정 · 50일선괴리(%) 를 담은 dict
         (키는 한글 열 이름 그대로. 없으면 None으로 본다.)
    결과: '통과' | '대기(50일선 아래)' | '시세 대기' | '자료 대기' | '관찰(투기)' | '미달' | '미채점'
    """
    g = policy['게이트'][gate or policy['기본_게이트']]
    score = _f(row.get('투자점수'))
    if score is None:
        return '미채점', '투자점수 없음'
    verdict = str(row.get('판정') or '')
    if g['판정_제외어'] and g['판정_제외어'] in verdict:
        return '관찰(투기)', f"판정 「{verdict}」"
    conf = _f(row.get('신뢰도'))
    # ★ 신뢰도가 바닥인 것은 대개 시세가 없어서다 — 「미달」이 아니라 「시세 대기」.
    if conf is not None and conf < g['신뢰도_이상']:
        if not str(row.get('기준종가') or '').strip():
            return '시세 대기', f'기준종가 없음 (신뢰도 {conf:.3f})'
        return '미달', f"신뢰도 {conf:.3f} < {g['신뢰도_이상']}"
    fails = []
    if score < g['투자점수_이상']:
        fails.append(f"투자점수 {score} < {g['투자점수_이상']}")
    att = str(row.get('매력도') or '').strip()
    if att not in g['매력도']:
        fails.append(f"매력도 {att or '없음'} ∉ {'/'.join(g['매력도'])}")
    hg = str(row.get('건전성등급') or '').strip()
    if hg:
        if hg not in g['건전성']:
            fails.append(f"건전성 {hg} ∉ {'/'.join(g['건전성'])}")
    else:
        kind, why = health_blank_why(row.get('score_basis'))
        rule = policy['건전성_공란'].get(kind) if kind else None
        if rule == '대기':
            return '자료 대기', why
        if rule != '통과':
            fails.append('건전성 공란 (사유 없음)')
    if fails:
        return '미달', ' · '.join(fails)
    gap = _f(row.get('50일선괴리'))
    if policy['타이밍'].get('현재가_50일선_위') and gap is not None and gap <= 0:
        return '대기(50일선 아래)', f'50일선 대비 {gap:+.1f}%'
    return '통과', ('건전성 공란(모델 비적용)이지만 통과' if not hg else '')
