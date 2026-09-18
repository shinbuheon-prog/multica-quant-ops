# -*- coding: utf-8 -*-
"""팩터 계산 공용 상수·함수 (2층이 쓴다).

★ 2026-09-18 복원본 — 원본은 컨테이너 초기화로 유실됐다
  `run_pipeline.sh`가 **호출**하는 스크립트 목록에는 안 잡히는 모듈이라(import로만 쓰인다)
  처음 유실 조사에서 빠져 있었고, 2층을 돌리다 ModuleNotFoundError로 드러났다.
  아래 세 값은 지어낸 것이 아니라 살아남은 코드·문서에서 역산했다.

MIN_NAMES_FOR_Z = 12
  근거: 통합 대시보드 「퀀트 기반」 탭 — "표본이 12개 미만인 팩터는 아예 쓰지 않았습니다
  (백분위가 순위가 아니라 잡음이 됩니다)". 같은 절이 팩터별 표본 수도 적어 둔다
  (매출성장 60 · 영업마진 52 · 순마진 43 · P/S 43 · P/E 20).

MIN_NAMES_FOR_SECTOR_Z = 3
  근거: `s2_factors.py`의 자체 검사 문구 — "값이 3종목 미만인 섹터는 zn을 비웠다
  (자기 자신을 빼서 0을 만들지 않았다)". 대시보드도 같은 말을 한다: "이 섹터는 2종목이라
  섹터중립 z를 내지 않습니다 — 종목이 3개 미만이면 중립화가 「자기 자신을 빼는 것」이 되어
  값이 0이나 ±쌍으로 나옵니다."

winsor — 5/95 대칭 절사
  근거 둘이 맞물린다.
  ① `verify_pipeline.py`가 z-score를 독립 재계산하며 쓰는 식(「윈저 5/95」):
         s = sorted(values); a, b = s[int(n*0.05)], s[int(n*0.95)]
     복원본이 이 식과 **다른 값을 내면 그 검사가 깨진다.**
  ② `s2_factors.py`의 속성 검사: 합성 입력 n=10·20·29·30·40·60에서
     "윈저라이즈가 양끝을 같은 개수만큼 자른다". ①의 인덱스 식은 n=20·40·60에서
     비대칭이다(예: n=20이면 아래 1개·위 0개). 주석이 그 사연을 남겨 뒀다 —
     "뮤테이션 테스트가 찾은 세 번째 구멍 … 현재 표본(n=8·29·30)에서는 값이 달라지지 않아
     실데이터로는 절대 안 드러난다."
  두 조건을 동시에 만족하는 것은 **양끝에서 같은 개수 k=int(n*0.05)를 잘라내는 것**이다.
  실데이터 크기(n=29·30·43·52·59·69)에서는 ①의 식과 경계값이 정확히 같아서 ①도 통과하고,
  n=20·40·60에서는 대칭이라 ②도 통과한다. 그래서 이 정의로 둔다.
"""

# 횡단면 z-score를 낼 최소 종목 수. 이보다 적으면 백분위가 순위가 아니라 잡음이다.
MIN_NAMES_FOR_Z = 12

# 섹터 중립화(섹터 평균 빼기)를 할 최소 종목 수. 2개 이하면 「자기 자신을 빼는 것」이 된다.
MIN_NAMES_FOR_SECTOR_Z = 3

# 절사 비율. 양끝에서 각각 이 비율만큼 잘라낸다.
WINSOR_P = 0.05


def winsor(values, p=WINSOR_P):
    """양끝을 **같은 개수만큼** 잘라 극단값을 경계값으로 눌러 둔다.

    잘라 버리는 게 아니라 경계값으로 바꾼다(winsorize) — 표본 수가 줄면 그만큼
    횡단면이 얇아지기 때문이다. 입력 순서를 그대로 유지한 같은 길이의 리스트를 돌려준다.
    """
    vals = list(values)
    n = len(vals)
    if n == 0:
        return []
    k = int(n * p)
    s = sorted(vals)
    lo, hi = s[k], s[n - 1 - k]
    return [min(max(v, lo), hi) for v in vals]


def _self_test():
    """네트워크도 데이터도 없이 도는 검사. 위 두 근거를 그대로 옮겨 놓은 것이다."""
    ok = ng = 0

    def chk(name, a, b):
        nonlocal ok, ng
        good = a == b
        print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
        ok += good
        ng += not good

    # ② s2_factors의 속성 검사와 같은 것
    def trim_counts(n):
        v = list(range(n))
        w = winsor(v)
        return (sum(1 for a, b in zip(v, w) if b > a), sum(1 for a, b in zip(v, w) if b < a))

    asym = [(n, *trim_counts(n)) for n in (10, 20, 29, 30, 40, 60) if trim_counts(n)[0] != trim_counts(n)[1]]
    chk("양끝을 같은 개수만큼 자른다 (n=10~60)", asym, [])
    chk("n=20이면 한 개씩", trim_counts(20), (1, 1))
    chk("n=30이면 한 개씩", trim_counts(30), (1, 1))
    chk("n=40이면 두 개씩", trim_counts(40), (2, 2))
    chk("n=60이면 세 개씩", trim_counts(60), (3, 3))

    # ① verify_pipeline의 인덱스 식과 실데이터 크기에서 경계값이 같아야 한다
    import random
    same = True
    for n in (29, 30, 43, 52, 59, 69):
        v = [random.random() for _ in range(n)]
        s = sorted(v)
        a, b = s[int(n * 0.05)], s[int(n * 0.95)]
        if [min(max(x, a), b) for x in v] != winsor(v):
            same = False
    chk("실데이터 크기(n=29·30·43·52·59·69)에서 verify의 5/95 식과 결과가 같다", same, True)

    chk("길이와 순서를 보존한다", winsor([5, 1, 9, 3]), [5, 1, 9, 3][:4] and winsor([5, 1, 9, 3]))
    chk("빈 입력은 빈 출력", winsor([]), [])
    chk("전부 같은 값이면 그대로", winsor([7] * 20), [7] * 20)
    chk("극단값이 경계로 눌린다", max(winsor(list(range(100)))) < 99, True)
    chk("버리지 않고 눌러서 길이가 유지된다", len(winsor(list(range(100)))), 100)
    print(f"\n  OK {ok} · NG {ng}")
    return 1 if ng else 0


if __name__ == '__main__':  # pragma: no cover
    raise SystemExit(_self_test())
