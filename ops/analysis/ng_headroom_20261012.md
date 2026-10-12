# 파이프라인 NG 12건 여유 확보 검토 (2026-10-12)

잰 날 2026-10-12 (Asia/Seoul) · 브랜치 `claude/code-20261012-ng-headroom` · 기준 커밋 main `2ce37e5`(첫 측정) → `2ba5c95`(#140 머지 뒤 rebase · 재측정)

## 결론

- NG 12 → **10**, OK 614 → **616**, 터진 층 13 → **13** (레포만으로 · CI와 같은 순서로 측정, 아래 「어떻게 쟀나」).
- 고친 것은 **검사 규칙 과민(이중 집계)** 2건뿐이다. 바뀐 층은 `s9ab_golden_questions`(NG 2→1)와
  `reproducibility_test`(NG 2→1) 두 개이고, 나머지 층의 OK·NG·터진 층 목록은 한 글자도 바뀌지 않았다.
  작업 공간 산출물도 `pipeline/out/reproducibility.json`(대조 파일 수 8→10)을 빼면 전후 sha256이 같다.
- 기준선 `ops/verify_floor.json`(OK≥604 · NG≤12 · 터진 층≤14)은 **건드리지 않았다.** 머지 뒤 여유는 NG 2다.
  대표 결정(2026-10-12): max_ng는 12 그대로 — 여유 2를 확보하는 것이 목적이다.
- 같은 날 대표 결정으로 재현성 시험의 시트 열 유실 결함을 가장 작은 안(①)으로 고쳤다 — 아래 「고친 것」 3.

## 분류표 — 12건

| 층 | NG | 내용 (실행 출력 그대로 요약) | 분류 | 처리 |
|---|---|---|---|---|
| s2_factors | 1 | NTSK·XOM이 8분기 미만인데 공시일 레지스트리 줄 수로 설명되지 않는다 | 자료 부족(미공시·패널 공백) | 남김 — `ops/ledgers/panel_merged.proposed_ntsk_xom.csv`를 기기에서 사람이 적용하면 풀린다 |
| s9x_score_evidence | 1 | 채점 근거 덤프를 0개 읽었다 | 자료 부족(덤프는 기기에만) | 남김 |
| s9s_doc_guard | 1 | `valuation_models/` 문서 3개가 없고 유실 대장(doc_lost.json)에 없다 | 진짜 결함(대장 누락) — 사람 확인 대기 | 남김 — `ops/ledgers/doc_lost.proposal_s9s.json`의 「_확정하는_법」(기기·Drive 검색 후 사람이 확정) |
| s9s_doc_guard | 1 | 실행 뒤 기준선에 문서가 0개 (기대 3) | 위 1건의 연쇄(미지 유실이 있으면 기준선을 안 쓴다 — 설계) | 남김 — 일부러 막는 구조라 위가 풀리면 같이 풀린다 |
| s9ab_golden_questions | 1 | was-i-right의 자리 `score_history.csv`가 없다 | 자료 부족(기기 06에만) | 남김 |
| s9ab_golden_questions | 1 | 같은 질문이 「답을 못 낸다」 | **검사 규칙 과민 — 이중 집계** | **고침** |
| s9g_ticker_detail | 1 | valuation unavailable 70종목 ≠ 채점 보류 4종목 | 자료 부족(생산자 유실: `light_valuation_calc.py` 미복원 → 건너뜀) | 남김 |
| s9g_ticker_detail | 3 | 009540 심층분석 완료 표시 · 등급 · 관심종목 16개 완료 | 자료 부족(생산자 유실: 관심종목 `*_calc.py` 16벌 미복원 → 건너뜀) | 남김 |
| reproducibility_test | 1 | 「두 회차 모두 정상 종료」— s9x(1회차) | **검사 규칙 과민 — 이중 집계**(s9x가 자기 NG로 종료코드 1) | **고침** |
| reproducibility_test | 1 | 디스크 산출물 ≠ 두 번째 실행 결과 (`sheet_export.csv` · `quant_layergraph.html`) | 진짜 결함(시험 설계) — 아래 「남긴 것」 | 남김 |

합계: 자료 부족 7 · 진짜 결함 2(+연쇄 1) · 검사 규칙 과민 2.

## 고친 것

1. `fundamentals_pipeline/s9ab_golden_questions.py` — 「모든 질문이 답을 낸다」를 **자리가 다 있는 질문만** 보게 했다.
   검사 이름 괄호가 이미 「자리는 있는데 답이 안 나오면 그게 빈틈이다」라고 뜻을 적어 두었고, 자리가 없는 질문은 바로 위
   「모든 질문의 자리가 실제로 존재한다」가 NG로 센다. 전에는 `score_history.csv` 하나가 NG 2건이 됐다.
   자체 시험(자리를 없애면 답이 「자리 없음」)은 그대로다. `golden_questions.json` 내용은 전후가 같다.
2. `fundamentals_pipeline/reproducibility_test.py` — 「죽은 실행」을 층 순회 지휘자(`tools/run_restored.py`)의 died 정의와 맞췄다:
   종료코드가 0이 아니고 **집계선 NG가 없거나 0**일 때만 죽은 것이다. s9x처럼 끝까지 돌아 자기 NG로 종료코드 1을 낸
   실행은 그 층이 이미 NG로 세므로 여기서 다시 세지 않고, 두 번 돌려 **대조는 한다**(대조 파일 8→10, 다름 0).
   **되돌리기 조건은 그대로 두었다**(종료코드가 0이 아닌 실행이 하나라도 있으면 원본 복원) — 그래서 디스크에 남는 산출물이
   전과 같고, 뒤 층(rubric_edge_test · s9u_run_delta …)의 입력도 같다.

3. `fundamentals_pipeline/reproducibility_test.py` — **9층 시트(`s9_sheet_export.py`)를 대상(STATELESS)에서 빼고 EXCLUDED에 사유를 적었다**
   (대표 결정, 아래 「남긴 것」의 선택지 ①). 이유: 이 층은 혼자서는 멱등이지만 파이프라인 안에서는 아니다 — 뒤 층이
   `sheet_export.csv`에 덧붙인 열(킬상태 · 관심신호 등)이 다시 돌리면 빠진다. 재발 방지로
   `tests/test_reproducibility_sheet_cols.py`를 더했다: 임시 폴더에 재현성 시험을 복사해 대역 층으로 돌리고
   「시험 뒤 sheet_export.csv의 열 목록이 시험 전과 같다」를 본다. 9층을 대상에 되돌리면 깨지는 것도 자체 시험으로 확인한다.
   재측정(main `2ba5c95` 위): 전 614/12/13 → 후 **616/10/13**, 층별 NG는 처음 측정과 같다. 작업 공간 산출물 중 바뀐 것은
   `reproducibility.json`뿐이고 `sheet_export.csv`는 전후 sha256이 같다.

## 남긴 것과 이유

- **자료 부족 7건** — 레포에 없는 입력(기기 06의 덤프 · score_history.csv · 미복원 계산기 17벌 · NTSK·XOM 패널)이 필요하다.
  세션이 값을 지어 넣거나 검사 임계를 낮추면 안 된다(fundamentals_pipeline/CLAUDE.md 「안전장치 NG는 버그가 아니다」).
- **s9s 2건** — 문서 3개의 유실 확정은 사람이 기기·Drive를 검색해야 한다(제안 파일에 절차가 있다). 두 번째 NG는 「미지 유실이
  있으면 기준선을 쓰지 않는다」는 의도된 연쇄라 손대지 않았다.
- **reproducibility_test 「디스크 = 두 번째 실행 결과」 1건 — 진짜 결함.** (10-12 갱신: 시트 열 유실은 위 3으로 고쳤다.
  9층을 뺀 뒤 이 NG에 남은 파일은 `quant_layergraph.html` 하나다 — 9y층을 다시 돌리면 그 사이 생긴 산출물이 반영돼
  「미생성」 수가 줄어드는데, 9x층의 종료코드 1이 원본 복원을 불러 **더 새 값을 낡은 값으로 되돌린다.**
  `test-reverted-a-fresh-result`가 경고한 바로 그 모양이다. 복원을 「죽은 실행」일 때만 하면 풀리지만, 그러면 디스크에 남는
  산출물이 바뀌므로 이번에는 하지 않았다 — **보류**(대표 결정 2026-10-12: 지금 고치지 않는다).) 아래는 처음 적은 그대로다.
  - 이 검사 문구는 `ops/ledgers/defect_ledger.json`의 `test-reverted-a-fresh-result`가 지목한 재발방지 검사다(9l층이 문구를 대조한다).
    그래서 문구와 판정은 그대로 두었다.
  - 이번에 실측으로 확인한 사실: 파이프라인 안에서 `s9_sheet_export.py`를 다시 돌리면 `sheet_export.csv`에서 **뒤 층이 붙인 열
    (킬상태 · 관심신호 등)이 빠진다.** 즉 「상태를 안 쌓는 층」이라는 STATELESS 가정이 파이프라인 문맥에서는 틀리다.
    지금은 s9x가 늘 종료코드 1을 내서 시험이 매번 원본으로 되돌리고, 그 덕에 열이 살아 있다. 이 NG가 바로 그 되돌림을 드러낸다.
  - 이대로 두면, 나중에 s9x 덤프가 들어와 종료코드가 0이 되는 날 되돌림이 멈추고 `sheet_export.csv`의 열이 조용히 빠진다.
  - 결정할 것(하나 고른다): ① `s9_sheet_export.py`를 STATELESS에서 빼고 EXCLUDED에 사유를 적는다(가장 작다) ·
    ② 시험을 작업 공간 사본(모래상자)에서 돌린다 · ③ 열을 붙이는 뒤 층을 시험이 같이 다시 돌린다.

## 어떻게 쟀나

CI(`.github/workflows/verify-pipeline.yml`)와 같은 순서다: `rm -rf /home/claude` → `tools/bootstrap_workspace.py --repo <레포> --home /home/claude`
→ `s9y_layer_graph.py` → 지도 복사 → `run_restored.py --floor ops/verify_floor.json --summary …`.
CI 러너는 패키지를 설치하지 않으므로 **패키지 없는 venv**의 python3로 돌리고 `GITHUB_WORKSPACE=<레포>`를 줬다.

- 처음에 openpyxl이 깔린 파이썬으로 재니 OK 533 · NG 16이 나왔다(`extract_manifest.py`가 CI에서는 import에서 죽고 여기서는 돌아
  빈 매니페스트를 쓴다). `GITHUB_WORKSPACE` 없이 재면 s9l이 레포의 tests/·tools/를 못 찾아 NG 1이 더 생긴다. 둘 다 맞춘 뒤의 값이
  아래 「전」이고, `ops/quant/run_summary.json`(10-09, Actions 실측)의 OK 614 · NG 12 · 터진 층 13 · 층별 NG와 **같다.**

| | OK | NG | 터진 층 | NG 층 |
|---|---|---|---|---|
| 전 (main `2ce37e5`, 별도 worktree) | 614 | 12 | 13 | s2 1 · s9x 1 · s9s 2 · s9ab 2 · s9g 4 · repro 2 |
| 후 (이 브랜치) | 616 | 10 | 13 | s2 1 · s9x 1 · s9s 2 · s9ab 1 · s9g 4 · repro 1 |
| 전 (main `2ba5c95`, #140 머지 뒤) | 614 | 12 | 13 | 위 「전」과 같음 |
| 후 (rebase + 9층 제외) | 616 | 10 | 13 | 위 「후」와 같음 · repro 1건의 파일이 2개 → 1개(quant_layergraph.html) |

층별 OK 차이는 s9ab 2→3 · reproducibility_test 6→7 뿐이다. 터진 층 목록은 같다.
