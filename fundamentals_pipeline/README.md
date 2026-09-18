# fundamentals_pipeline — AI투자시스템 재무분석 파이프라인 (부분 복구본)

이 디렉터리는 2026-09-18에 **긴급 보존**된 것이다. 그때까지 이 코드는 Cowork 세션의 클라우드
컨테이너(`/home/claude`) 안에만 존재했고, 컨테이너가 초기화되면서 상당수가 사라졌다.
남은 것을 모아 레포에 고정한 것이 이 폴더다. **이 폴더는 아직 완전하지 않다.**

## 왜 여기 있나

`run_pipeline.sh`는 103개 스크립트를 호출한다. 2026-09-18 실측으로 그중 **48개가 기기·Google
Drive·이 레포 어디에도 남아 있지 않다**는 것이 확인됐다. 나머지 55개(+보조 파일 25개 = 총 80개)를
세 군데 생존 소스에서 모았다.

| 출처 | 기여 | 비고 |
|---|---|---|
| `Desktop/AI투자시스템/05_파이프라인코드` | 63개 | 배포 보관본 — 전체 트리가 아니라 그때그때 배포된 부분집합이었다 |
| `codex_handoff/audit_20260911/code_snapshot.txt` | 47개 본문 추출 | Codex 코드감사용 번들. 추출본과 원본 md5 대조 6/6 일치 |
| `Downloads/AI투자시스템_변경파일_20260912.zip` | `pipeline/s1_normalize.py`·`pipeline/s2_factors.py` | 09-11자, 가장 최신 |

## 지금 없는 것 (48개)

| 성격 | 개수 | 목록 |
|---|---|---|
| 핵심 층 | 7 | `pipeline/` 의 `s0_universe` · `s1b_vintage` · `s2b_panel` · `s3_signals` · `s3b_horizon` · `s4_view` · `s6_ic` |
| 채점 | 8 | `score5_full` · `score5b_full` · `score6_full` ~ `score11_full` |
| 밸류에이션 계산 | 20 | `abb_ABBN_calc` · `ajinomoto_2802_calc` · … · `tdk_6762_calc` · `light_valuation_calc` |
| 대시보드 섹션 빌더 | 8 | `build_price_section` · `build_ic_section` · `build_backtest_section` · `build_sheet_section` · `build_score5_section` · `build_score5b_section` · `build_hardening_section` · `build_priceonly_panel_tab` |
| 인프라·유틸 | 5 | `basket_build` · `duckdb_setup` · `final_check` · `build_drive_manifest` · `valuation_models/extract_manifest` |

따라서 **현재 상태로 `run_pipeline.sh`는 완주하지 못한다.** `set -euo pipefail`이라 첫 번째
없는 스크립트에서 멈춘다.

## 복원할 때 지켜야 할 것

복원본이 원본과 같은지 **추측하지 말고 산출물로 대조한다.** 다행히 기대 산출물이 남아 있다:

- `ops/fundamentals/sheet_export.csv` (69종목 45열) — 투자점수·매력도·건전성등급·건전성점수·
  채점일·목표주가·투자기간·논지·킬기준·판정
- `ops/fundamentals/universe.csv` · `ops/prices/daily_prices.csv` — 입력
- `Desktop/AI투자시스템/06_데이터·대장/` 의 `run_baseline.json` · `score_history.csv` ·
  `layer_graph.json` · `panel_merged.csv` 등
- 설계 근거: `Desktop/AI투자시스템/온톨로지.md`(151KB) · `README.md`(196KB) — 층별로 무엇을
  왜 그렇게 계산하는지 남아 있다

같은 입력에서 같은 값이 나오는 것을 행 단위로 확인하기 전에는 복원됐다고 하지 않는다
(운영 원칙: 「한 번도 안 돌아간 코드는 검증된 코드가 아니다」).

## 알려진 이식 문제

`run_pipeline.sh`를 포함해 55개 파일이 `/home/claude`를 절대경로로 박아 두고 있다. 컨테이너
전용으로 쓰던 흔적이다. 레포 기준 상대경로로 바꾸는 것은 복원 작업과 함께 해야 한다.
지금은 **원본 그대로 보존**하는 것이 목적이라 손대지 않았다.

## 유실된 데이터 (코드가 아님)

`judgment_scores.csv` · `feedback_log.csv` · `prediction_log.csv` 도 컨테이너에만 있었고 사라졌다.
다만 채점 **결과** 자체는 `sheet_export.csv`에 열로 복제돼 있어 값은 남아 있다. 잃은 것은
`score_basis`(몇 항목으로 어떻게 쟀는지)와 행 단위 원본, 그리고 피드백·예측 로그의 과거 이력이다.
`score_basis`는 자유 서술이 아니라 값 사전이 있는 코드다(`온톨로지.md` 「score_basis 값 사전」 절).

---
2026-09-18 · Cowork 세션(파이프라인 트랙) 작성. 이 폴더 이름(`fundamentals_pipeline`)은 커밋 전에
바꿔도 된다 — 내부 상대경로만 유지되면 된다.
