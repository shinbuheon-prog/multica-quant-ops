# 주간 자기진단 보고 2026-10-08

> `tools/self_diagnosis.py`가 기존 도구의 숫자를 모은 결정론 보고다. **해석하지 않는다** — 해석과 「이번 주 결정」은 주간 통합 점검(Cowork 예약) 몫이다. 「미측정」은 통과가 아니다.

- 보고일(Asia/Seoul): 2026-10-08
- Run pipeline 결론: 미상(수동 실행)
- 낡음 기준: 10일 (`tools/build_web_dash.py` STALE_DAYS)

## ① 관문 (`tools/roadmap_gate.py` judge 그대로)

loop_health 기준일 2026-10-08 · 관문 「자기진단 보고」는 이 보고를 포함해 센다.

| 단계 | 관문 | 값 | 문턱 | 판정 | 메모 |
|---|---|---|---|---|---|
| 0→1 | 밀림 · 임박 루틴 | 4 | = 0 | 미달 | loop_health.json — 밀린 루틴이 있으면 새 일을 얹기 전에 그것부터 |
| 0→1 | 증거 없음 · 사유 미기재 | 0 [] | = 0 | 통과 | 증거가 없는 것은 괜찮다. 왜 없는지 안 적힌 것이 문제다 |
| 0→1 | 지금 없음 자산 중 뜻 없는 것 | 0 | = 0 | 통과 | 되살릴 수 없는 산출물의 기록은 남겨 둔다 — 뜻만 있으면 된다 |
| 0→1 | 의미 빈칸 자산 | 0 | = 0 | 통과 | — |
| 0→1 | 주간 손작업 시간(기계적) | — | ≤ 30분 | 미측정 | 재는 자료가 없다 — 기기 06의 manual_time_log.csv에 금요일마다 적고 backup-ledgers로 가져온다 |
| 1→2 | 자기진단 보고 연속 도착 | 1주 (1건) | ≥ 4주 | 미달 | 보고 파일 ops/analysis/self_diagnosis_<날짜>.md — 아직 없으면 1단계 산출물이 없다는 뜻 |
| 1→2 | 결정함에서 사람이 처리한 행 | 6행 | > 0 / 주 | 통과 | 2026-10-02~2026-10-08 · 누적 처리 6 · 대기 0 · 마지막 처리 2026-10-08 |
| 2→3 | 판단 적중률(실현수익률 대조) | — | 측정 가능 | 측정불가 | 2027-01 이후에야 대조할 스냅샷이 쌓인다(제약 대장 outcome-axis-empty-until-2027) |

## ② 밀림 · 임박 루틴 (`ops/ledgers/loop_health.json`)

checked_on 2026-10-08 · 정상 3 · 임박 4 · 밀림 0 · 기록없음 15

| id | 이름 | 상태 | 마지막 실행 | 경과일 | 허용 | 다음 예정 |
|---|---|---|---|---|---|---|
| pipeline-run | 파이프라인 실행 (Actions 주간 · 수동 실행 가능) | 임박 | 2026-10-02 | 6 | 2 | 2026-10-09 |
| deep-analysis | 심층분석 1종목 (stock-deep-analysis 스킬) | 임박 | 2026-09-29 | 9 | 10 | 2026-10-06 |
| external-jobs | 예약 작업 결과 확인 (주간 스냅샷 · 공시 감지) | 임박 | 2026-09-27 | 11 | 8 | 2026-10-04 |
| ark-refresh | ARK 보유 공시 갱신 (PDF 7종 → 빌더 → ARK_v3 GAS 교체) | 임박 | 2026-09-04 | 34 | 30 | 2026-10-04 |

## ③ NG 층 · 터진 층 (`ops/quant/run_summary.json` · 기준선 `ops/verify_floor.json`)

measured_on 2026-10-02

| 항목 | 값 | 기준선 | 판정 |
|---|---|---|---|
| OK | 613 | ≥ 604 | 안 |
| NG | 15 | ≤ 12 | 밖 |
| 터진 층 | 13 | ≤ 14 | 안 |

NG 층 7개 · NG 15건: reproducibility_test.py 3, s2_factors.py 1, s9ab_golden_questions.py 2, s9g_ticker_detail.py 4, s9s_doc_guard.py 2, s9u_run_delta.py 2, s9x_score_evidence.py 1
터진 층 13개: build_core_watch_tab.py, build_ops_dash.py, build_ops_index_tab.py, build_routine_tab.py, build_ticker_detail_dash.py, extract_manifest.py, gas_sim.js, gas_verify.js, mutation_test.py, s9j_dash_readability.py, s9r_headline_facts.py, stamp_checks.py, verify_pipeline.py

## ④ 낡은 입력 (기준일이 10일 이상 전)

### 웹 대시보드 입력 (build.json과 같은 계산)

| 입력 | 경로 | 기준일 | 경과일 | 낡음 | 기준일 출처 |
|---|---|---|---|---|---|
| universe | ops/quant/universe_generated.csv | 2026-09-25 | 13 | 낡음 | px_last 최대 |
| sheet_export | ops/quant/sheet_export_generated.csv | 2026-09-25 | 13 | 낡음 | 가격일 최대 |
| candidates | ops/quant/candidates.csv | 2026-09-25 | 13 | 낡음 | 가격일 최대 |
| changes | ops/signals/local_change_events.csv | 2026-09-25 | 13 | 낡음 | run_date 최대 |
| run_summary | ops/quant/run_summary.json | 2026-10-02 | 6 | — | measured_on |
| loop_health | ops/ledgers/loop_health.json | 2026-10-08 | 0 | — | checked_on |
| kill_status | ops/quant/kill_status.csv | 2026-10-02 | 6 | — | run_summary.measured_on (run_summary 기준 · 돌았는지의 날짜이며 기준선 통과 아님) |
| health | ops/quant/health_generated.csv | 2026-10-02 | 6 | — | run_summary.measured_on (run_summary 기준 · 돌았는지의 날짜이며 기준선 통과 아님) |
| core_watch (사람 파일) | ops/ledgers/core_watch.csv | 2026-09-07 | 31 | 미측정 | 마지막 편입일 |
| priceonly (사람 파일) | ops/ledgers/watchlist_priceonly.csv | 2026-09-26 | 12 | 낡음 | 가격일 |
| deep_index (사람 파일) | ops/ledgers/deep_analysis_index.csv | 2026-10-08 | 0 | — | 마지막 분석일 |
| daily_prices | ops/prices/daily_prices.csv | 2026-10-08 | 0 | — | date 최대 |
| long_history | ops/prices/prices_long_history.csv | 2026-10-06 | 2 | — | timestamp 최대 |

빌드 경고 0건

### 시트 연결상태 (시트가 받는 파일의 마지막 커밋일 · git log)

| 이름 | 경로 | 마지막 커밋 | 경과일 | 판정 |
|---|---|---|---|---|
| 지표 | ops/quant/sheet_export_generated.csv | 2026-10-02 | 6 | 정상 |
| 관심종목 | ops/quant/watchlist_priceonly_export_generated.csv | 2026-09-26 | 12 | 지연 |

## ⑤ 결정함 (`ops/ledgers/decision_inbox.csv` · 제안 파일)

- 대기(사람 결정 전) 0행
- 지난 7일(2026-10-02~2026-10-08) 처리 6행 · 누적 처리 6 · 마지막 처리 2026-10-08
- 제안 파일 1개 · 시트에 아직 안 들어간 제안 5행
- 이 보고의 제안(source=self-diagnosis) 5행 → `ops/ledgers/decision_inbox_proposed_20261008.csv`

## ⑥ 사람이 할 일 (규칙 문장 — 위 표에서 기계적으로 뽑았다)

1. 관문 0→1 「밀림 · 임박 루틴」 미달 (4, 문턱 = 0) — loop_health.json — 밀린 루틴이 있으면 새 일을 얹기 전에 그것부터
2. 관문 0→1 「주간 손작업 시간(기계적)」 미측정 (—, 문턱 ≤ 30분) — 재는 자료가 없다 — 기기 06의 manual_time_log.csv에 금요일마다 적고 backup-ledgers로 가져온다
3. 관문 1→2 「자기진단 보고 연속 도착」 미달 (1주 (1건), 문턱 ≥ 4주) — 보고 파일 ops/analysis/self_diagnosis_<날짜>.md — 아직 없으면 1단계 산출물이 없다는 뜻
4. 루틴 「파이프라인 실행 (Actions 주간 · 수동 실행 가능)」 임박 — 다음 예정 2026-10-09 · 밀리면: 상단 「데이터 기준」과 모든 탭의 숫자가 그대로 머문다
5. 루틴 「심층분석 1종목 (stock-deep-analysis 스킬)」 임박 — 다음 예정 2026-10-06 · 밀리면: 종목별 상세 머리 카드의 커버리지가 멈춘다
6. 루틴 「예약 작업 결과 확인 (주간 스냅샷 · 공시 감지)」 임박 — 다음 예정 2026-10-04 · 밀리면: 루프 카드가 회색 — 예약작업 결과를 확인하지 못한 상태
7. 루틴 「ARK 보유 공시 갱신 (PDF 7종 → 빌더 → ARK_v3 GAS 교체)」 임박 — 다음 예정 2026-10-04 · 밀리면: 시트 「ARK편입수」에 ⚠만료
8. 파이프라인 NG 15이 기준선(≤ 12) 밖 — ops/verify_floor.json · run_summary.json의 층별 값을 본다
9. 입력 ops/quant/universe_generated.csv 기준일 2026-09-25 (13일 전, 낡음 기준 10일) — 상류 확인
10. 입력 ops/quant/sheet_export_generated.csv 기준일 2026-09-25 (13일 전, 낡음 기준 10일) — 상류 확인
11. 입력 ops/quant/candidates.csv 기준일 2026-09-25 (13일 전, 낡음 기준 10일) — 상류 확인
12. 입력 ops/signals/local_change_events.csv 기준일 2026-09-25 (13일 전, 낡음 기준 10일) — 상류 확인
13. 사람 파일 ops/ledgers/watchlist_priceonly.csv 기준일 2026-09-26 (12일 전) — 갱신이 필요한지 사람이 본다
14. 시트 연결 관심종목 ops/quant/watchlist_priceonly_export_generated.csv 마지막 커밋 2026-09-26 (12일 전) — 지연
15. 시트에 아직 안 들어간 제안 5행 — 시트 「결정함」 탭을 새로고침한다
16. 이 보고의 결정함 제안 5행 — ops/ledgers/decision_inbox_proposed_20261008.csv (시트 「결정함」 탭에서 처리)
