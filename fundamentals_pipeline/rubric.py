# -*- coding: utf-8 -*-
"""채점 루브릭의 **계산 부분** 한 벌. score5~11이 여기서 읽어 쓴다.

★ 왜 만들었나 (2026-09-07)
  이 프로젝트가 쌓아 온 판단 규칙 — TTM 창을 어떻게 잡는가, 전년 동기를 어떻게 찾는가,
  일회성 오염을 어떻게 탐지하는가, 주식수를 어떻게 역산하는가 — 은 사람이 원문을 읽고
  정한 것이고, 이 시스템이 가진 가장 값나가는 자산이다. 그런데 그 규칙이
  **여덟 개 파일에 각각 복사**돼 있었다(score*_full.py 합계 4,045줄).

  그 대가를 같은 날 두 번 치렀다:
    · 전년 동기를 인덱스로 잡던 버그 하나를 고치는 데 **일곱 파일**을 똑같이 고쳤다.
    · 종목 수를 박아 둔 검사 열두 개가 PLTR 복귀 한 번에 **동시에** 깨졌다.

  그리고 복사본은 이미 **갈라져 있었다.** 옮기기 전에 여덟 벌을 해시로 대조하니:
    · oneoff_of  — 세 가지 판(로직은 같고 **문구**가 달랐다: 「영업외 이익 · TTM 매출의」
                   vs 「TTM매출의」). 같은 규칙이 어느 스크립트가 채점했느냐에 따라
                   다른 문장으로 나가고 있었다.
    · shares_of  — 두 가지 판(score5b만 SHARES_XBRL_FALLBACK 표를 하나 더 본다).
                   이건 **진짜 동작 차이**라 없애지 않고 인자로 받는다.
  문구는 하나로 합치고(더 설명이 붙은 쪽), 동작 차이는 인자로 남긴다.

★ 여기 넣지 않은 것 — 검사
  각 스크립트의 chk() 검사는 **옮기지 않았다.** 이 프로젝트 원칙 중 하나가
  「검사는 깨질 수 있어야 한다」이고, 사본이 여덟이라 각 스크립트가 자기 종목군에서
  독립적으로 깨진다는 이점이 실재한다. 계산이 한 벌이 되면 그 검사 여덟 벌이
  **같은 계산을 여덟 각도에서 때리는** 구조가 된다 — 합치면 그 이점이 사라진다.

★ 인자로 받는 이유
  전에는 Q·WIN 같은 모듈 전역을 함수가 그냥 집어 썼다. 여기서는 전부 인자로 받는다.
  전역을 집어 쓰면 이 모듈이 호출한 스크립트의 내부 상태에 묶여, 뮤테이션 테스트
  샌드박스처럼 스크립트를 따로 돌리는 자리에서 조용히 다른 값을 준다.
"""
import datetime as dt

WFIELDS = ['revenue', 'op_income', 'net_income']

# 일회성 오염 탐지 기준 — 순이익이 영업이익에서 이만큼 벗어나고(NI_OI_NORM 대비),
# 그 벗어난 금액이 TTM 매출의 MATERIALITY를 넘으면 「영업 밖에서 온 손익」으로 본다.
MATERIALITY = 0.05
NI_OI_NORM = 0.65

# 인접 분기로 인정하는 간격(일). 분기는 90일 안팎이라 75~105일이면 연속으로 본다.
Q_MIN, Q_MAX = 75, 105
# 전년 동기로 인정하는 간격(일). 인덱스로 세면 안 된다 — 공시일이 확인된 분기만
# 계열에 들어오므로 구멍이 있고, 다섯 칸 앞이 1년 전이라는 보장이 없다.
Y_MIN, Y_MAX = 330, 400


def f(v):
    """숫자로 못 읽으면 None. 빈 문자열도 None — 0으로 바꾸지 않는다."""
    try:
        return float(v) if str(v).strip() else None
    except ValueError:
        return None


def days(a, b):
    """ISO 날짜 두 개 사이의 일수 (b − a)."""
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


def window(Q, t, fields=None, n=4):
    """t의 **인접 n분기** TTM 창. 최신 쪽부터 찾아 첫 번째로 성립하는 것을 준다.

    fields가 하나라도 비면 그 분기는 후보에서 빠진다 — 빠진 분기는 창을 끊는다.
    공시일이 확인 안 된 분기는 애초에 Q에 없으므로, 레지스트리를 채우면 창이
    저절로 앞으로 나간다(2026-09-07 XOM이 그 예 — 접수일 하나로 2분기 이동).
    """
    fields = fields or WFIELDS
    qs = [r for r in Q.get(t, []) if all(f(r[x]) is not None for x in fields)]
    for i in range(len(qs) - n, -1, -1):
        w = qs[i:i + n]
        if all(Q_MIN <= days(w[k - 1]['period_end'], w[k]['period_end']) <= Q_MAX
               for k in range(1, n)):
            return w
    return None


def ttm(WIN, t, field):
    """창이 있으면 그 4분기 합, 없으면 None. 부분 합을 만들지 않는다."""
    w = WIN.get(t)
    return None if not w else sum(f(r[field]) for r in w)


def win_end(WIN, t):
    w = WIN.get(t)
    return w[-1]['period_end'] if w else None


def has_adjacent(Q, t, n=4, fields=None):
    """t에 인접 n분기가 실제로 존재하는가 — 「창 없음」이 데이터 탓임을 증명할 때 쓴다."""
    fields = fields or WFIELDS
    qs = [r for r in Q.get(t, []) if all(f(r[x]) is not None for x in fields)]
    return any(all(Q_MIN <= days(qs[i + k - 1]['period_end'], qs[i + k]['period_end']) <= Q_MAX
                   for k in range(1, n))
               for i in range(len(qs) - n + 1))


def yoy_rev(Q, t):
    """전년 동기 대비 매출 증가율(%). 못 찾으면 None — 0으로 채우지 않는다.

    ★ 2026-09-07: 전에는 `qs[-5]`를 1년 전으로 가정했다. 공시일이 확인된 분기만
      계열에 들어오므로 구멍이 있고, PLTR은 **2년 전**, XOM은 **5분기 전**과
      비교되고 있었다. 원칙(모르는 공시일은 안 쓴다)이 만든 구멍을 그 원칙을 모르는
      코드가 훑고 있었다. 지금은 날짜 간격 330~400일로 찾는다.
    """
    qs = [r for r in Q.get(t, []) if f(r['revenue']) is not None]
    if not qs:
        return None
    last = qs[-1]
    base = next((r for r in reversed(qs[:-1])
                 if Y_MIN <= days(r['period_end'], last['period_end']) <= Y_MAX), None)
    if base is None:
        return None
    a, b = f(last['revenue']), f(base['revenue'])
    return None if (a is None or not b) else (a / b - 1) * 100


def oneoff_of(WIN, t, materiality=MATERIALITY, ni_oi_norm=NI_OI_NORM):
    """창 안에서 **영업 밖에서 온 손익**을 자동 탐지한다. 목록을 손으로 박지 않는다.

    ★ 문구는 여기 한 곳에만 있다. 전에는 여덟 벌 중 세 가지 문구가 돌고 있어서,
      같은 규칙이 어느 스크립트가 채점했느냐에 따라 다르게 읽혔다.
    """
    out = []
    w = WIN.get(t)
    if not w:
        return out
    rev = sum(f(r['revenue']) for r in w)
    if not rev:
        return out
    for r in w:
        a, b = f(r['net_income']), f(r['op_income'])
        if a is None or b is None or b <= 0:
            continue
        dev = abs(a - ni_oi_norm * b)
        if dev < materiality * abs(rev):      # 금액이 작으면 세지 않는다
            continue
        if a > b * 1.05:
            out.append(f"{r['period_end']} 순이익 {a/1e6:,.0f}M > 영업이익 {b/1e6:,.0f}M "
                       f"(영업외 이익 · TTM 매출의 {dev/abs(rev)*100:.0f}%)")
        elif a < -0.3 * b:
            out.append(f"{r['period_end']} 영업 흑자인데 순손실 {a/1e6:,.0f}M "
                       f"(영업외 손실 · TTM 매출의 {dev/abs(rev)*100:.0f}%)")
    return out


def shares_of(Q, t, fallback=None):
    """희석주식수 = 순이익 ÷ 희석EPS. 최신 분기부터 거슬러 첫 유효값.

    fallback은 score5b가 LLY에 쓰던 XBRL 보정표다. **동작이 다른 유일한 자리**라
    합치지 않고 인자로 남겼다 — 없애면 score5b의 결과가 조용히 바뀐다.
    """
    for r in reversed(Q.get(t, [])):
        ni, eps = f(r['net_income']), f(r['eps_diluted'])
        if ni is not None and eps not in (None, 0) and abs(ni) > 1e6:
            return ni / eps
    return (fallback or {}).get(t)
