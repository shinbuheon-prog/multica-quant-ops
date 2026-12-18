# 주간 자기진단 보고 2026-12-18

> `tools/self_diagnosis.py`가 기존 도구의 숫자를 모은 결정론 보고다. **해석하지 않는다** — 해석과 「이번 주 결정」은 주간 통합 점검(Cowork 예약) 몫이다. 「미측정」은 통과가 아니다.

- 보고일(Asia/Seoul): 2026-12-18
- Run pipeline 결론: failure
- 낡음 기준: 10일 (`tools/build_web_dash.py` STALE_DAYS)

## ① 관문 (`tools/roadmap_gate.py` judge 그대로)

loop_health 기준일 2026-10-13 · 관문 「자기진단 보고」는 이 보고를 포함해 센다.

| 단계 | 관문 | 값 | 문턱 | 판정 | 메모 |
|---|---|---|---|---|---|
| 0→1 | 밀림 · 임박 루틴 | 2 | = 0 | 미달 | loop_health.json — 밀린 루틴이 있으면 새 일을 얹기 전에 그것부터 |
| 0→1 | 증거 없음 · 사유 미기재 | 0 [] | = 0 | 통과 | 증거가 없는 것은 괜찮다. 왜 없는지 안 적힌 것이 문제다 |
| 0→1 | 지금 없음 자산 중 뜻 없는 것 | 0 | = 0 | 통과 | 되살릴 수 없는 산출물의 기록은 남겨 둔다 — 뜻만 있으면 된다 |
| 0→1 | 의미 빈칸 자산 | 0 | = 0 | 통과 | — |
| 0→1 | 주간 손작업 시간(기계적) | — | ≤ 30분 | 미측정 | 재는 자료가 없다 — 기기 06의 manual_time_log.csv에 금요일마다 적고 backup-ledgers로 가져온다 |
| 1→2 | 자기진단 보고 연속 도착 | 6주 (9건) | ≥ 4주 | 통과 | 보고 파일 ops/analysis/self_diagnosis_<날짜>.md — 아직 없으면 1단계 산출물이 없다는 뜻 |
| 1→2 | 결정함에서 사람이 처리한 행 | 0행 | > 0 / 주 | 미달 | 2026-12-12~2026-12-18 · 누적 처리 11 · 대기 0 · 마지막 처리 2026-10-09 |
| 2→3 | 판단 적중률(실현수익률 대조) | — | 측정 가능 | 측정불가 | 2027-01 이후에야 대조할 스냅샷이 쌓인다(제약 대장 outcome-axis-empty-until-2027) |

## ② 밀림 · 임박 루틴 (`ops/ledgers/loop_health.json`)

checked_on 2026-10-13 · 정상 5 · 임박 2 · 밀림 0 · 기록없음 15 · 수동확인 0

| id | 이름 | 상태 | 마지막 실행 | 경과일 | 허용 | 다음 예정 |
|---|---|---|---|---|---|---|
| constraints-refresh | 제약 대장의 낡은 숫자 맞추기 | 임박 | — | — | 0 | — |
| deep-analysis | 심층분석 1종목 (stock-deep-analysis 스킬) | 임박 | 2026-10-08 | 5 | 10 | 2026-10-15 |

## ③ NG 층 · 터진 층 (`ops/quant/run_summary.json` · 기준선 `ops/verify_floor.json`)

measured_on 2026-12-18

| 항목 | 값 | 기준선 | 판정 |
|---|---|---|---|
| OK | 765 | ≥ 604 | 안 |
| NG | 14 | ≤ 12 | 밖 |
| 터진 층 | 12 | ≤ 14 | 안 |

NG 층 10개 · NG 14건: build_ops.py 3, reproducibility_test.py 1, s1_normalize.py 1, s2_factors.py 1, s2b_panel.py 2, s5_costs.py 1, s9g_ticker_detail.py 1, s9o_ytd_reconcile.py 2, s9s_doc_guard.py 1, s9x_score_evidence.py 1
터진 층 12개: build_core_watch_tab.py, build_ops_dash.py, build_ops_index_tab.py, build_routine_tab.py, build_ticker_detail_dash.py, extract_manifest.py, gas_sim.js, mutation_test.py, s9j_dash_readability.py, s9r_headline_facts.py, stamp_checks.py, verify_pipeline.py

## ④ 낡은 입력 (기준일이 10일 이상 전)

### 웹 대시보드 입력 (build.json과 같은 계산)

| 입력 | 경로 | 기준일 | 경과일 | 낡음 | 기준일 출처 |
|---|---|---|---|---|---|
| universe | ops/quant/universe_generated.csv | 2026-12-03 | 15 | 낡음 | px_last 최대 |
| sheet_export | ops/quant/sheet_export_generated.csv | 2026-12-03 | 15 | 낡음 | 가격일 최대 |
| candidates | ops/quant/candidates.csv | 2026-12-04 | 14 | 낡음 | 가격일 최대 |
| changes | ops/signals/local_change_events.csv | 2026-12-03 | 15 | 낡음 | run_date 최대 |
| run_summary | ops/quant/run_summary.json | 2026-12-18 | 0 | — | measured_on |
| loop_health | ops/ledgers/loop_health.json | 2026-10-13 | 66 | 낡음 | checked_on |
| kill_status | ops/quant/kill_status.csv | 2026-12-18 | 0 | — | run_summary.measured_on (run_summary 기준 · 돌았는지의 날짜이며 기준선 통과 아님) |
| health | ops/quant/health_generated.csv | 2026-12-18 | 0 | — | run_summary.measured_on (run_summary 기준 · 돌았는지의 날짜이며 기준선 통과 아님) |
| core_watch (사람 파일) | ops/ledgers/core_watch.csv | 2026-09-07 | 102 | 미측정 | 마지막 편입일 |
| priceonly (사람 파일) | ops/ledgers/watchlist_priceonly.csv | 2026-09-26 | 83 | 낡음 | 가격일 |
| deep_index (사람 파일) | ops/ledgers/deep_analysis_index.csv | 2026-10-08 | 71 | 낡음 | 마지막 분석일 |
| daily_prices | ops/prices/daily_prices.csv | 2026-12-17 | 1 | — | date 최대 |
| long_history | ops/prices/prices_long_history.csv | 2026-12-17 | 1 | — | timestamp 최대 |

빌드 경고 0건

### 시트 연결상태 (시트가 받는 파일의 마지막 커밋일 · git log)

| 이름 | 경로 | 마지막 커밋 | 경과일 | 판정 |
|---|---|---|---|---|
| 지표 | ops/quant/sheet_export_generated.csv | 2026-12-04 | 14 | 지연 |
| 관심종목 | ops/quant/watchlist_priceonly_export_generated.csv | 2026-12-04 | 14 | 지연 |

## ⑤ 결정함 (`ops/ledgers/decision_inbox.csv` · 제안 파일)

- 대기(사람 결정 전) 0행
- 지난 7일(2026-12-12~2026-12-18) 처리 0행 · 누적 처리 11 · 마지막 처리 2026-10-09
- 제안 파일 15개 · 시트에 아직 안 들어간 제안 242행
- 이 보고의 제안(source=self-diagnosis) 7행 → `ops/ledgers/decision_inbox_proposed_20261218.csv`

## ⑥ 사람이 할 일 (규칙 문장 — 위 표에서 기계적으로 뽑았다)

1. 관문 0→1 「밀림 · 임박 루틴」 미달 (2, 문턱 = 0) — loop_health.json — 밀린 루틴이 있으면 새 일을 얹기 전에 그것부터
2. 관문 0→1 「주간 손작업 시간(기계적)」 미측정 (—, 문턱 ≤ 30분) — 재는 자료가 없다 — 기기 06의 manual_time_log.csv에 금요일마다 적고 backup-ledgers로 가져온다
3. 관문 1→2 「결정함에서 사람이 처리한 행」 미달 (0행, 문턱 > 0 / 주) — 2026-12-12~2026-12-18 · 누적 처리 11 · 대기 0 · 마지막 처리 2026-10-09
4. 루틴 「제약 대장의 낡은 숫자 맞추기」 임박 — 다음 예정 —
5. 루틴 「심층분석 1종목 (stock-deep-analysis 스킬)」 임박 — 다음 예정 2026-10-15 · 밀리면: 종목별 상세 머리 카드의 커버리지가 멈춘다
6. 파이프라인 NG 14이 기준선(≤ 12) 밖 — ops/verify_floor.json · run_summary.json의 층별 값을 본다
7. 입력 ops/quant/universe_generated.csv 기준일 2026-12-03 (15일 전, 낡음 기준 10일) — 상류 확인
8. 입력 ops/quant/sheet_export_generated.csv 기준일 2026-12-03 (15일 전, 낡음 기준 10일) — 상류 확인
9. 입력 ops/quant/candidates.csv 기준일 2026-12-04 (14일 전, 낡음 기준 10일) — 상류 확인
10. 입력 ops/signals/local_change_events.csv 기준일 2026-12-03 (15일 전, 낡음 기준 10일) — 상류 확인
11. 입력 ops/ledgers/loop_health.json 기준일 2026-10-13 (66일 전, 낡음 기준 10일) — 상류 확인
12. 사람 파일 ops/ledgers/watchlist_priceonly.csv 기준일 2026-09-26 (83일 전) — 갱신이 필요한지 사람이 본다
13. 사람 파일 ops/ledgers/deep_analysis_index.csv 기준일 2026-10-08 (71일 전) — 갱신이 필요한지 사람이 본다
14. 시트 연결 지표 ops/quant/sheet_export_generated.csv 마지막 커밋 2026-12-04 (14일 전) — 지연
15. 시트 연결 관심종목 ops/quant/watchlist_priceonly_export_generated.csv 마지막 커밋 2026-12-04 (14일 전) — 지연
16. 시트에 아직 안 들어간 제안 242행 — 시트 「결정함」 탭을 새로고침한다
17. 이 보고의 결정함 제안 7행 — ops/ledgers/decision_inbox_proposed_20261218.csv (시트 「결정함」 탭에서 처리)
18. 테마 「시대의 주식」 티커 33개가 세션 기억으로 적혀 있다(미확인) — 편입 전에 거래소 코드를 확인한다
19. 테마 등록 종목 34개 중 26개는 실측 손익이 없다(가격전용 · SEC 비대상) — 이익 조건을 이 시스템으로 재지 못한다
20. 테마 등록 종목 34개 중 환원을 잰 것은 16개 — 배당 조회 기록 · XBRL 배당 지급 · 자사주 매입 수집 범위를 본다
21. 테마 장표와 실측이 어긋난 곳 2건 — ops/quant/era_theme.csv의 이익대조 · 환원대조 열

## ⑦ 테마 「시대의 주식」 (`ops/quant/era_theme.json` · tools/era_theme.py 그대로)

측정일 2026-12-04 · 장표 등재 67 · 시스템 등록 34(코어 3 · 코어 대기·관찰 3 · 유니버스 13 · 가격전용 15) · 미등록 33
이익 대조 8/8 (불일치 0) · 환원 대조 14/16 (불일치 2) · 티커 미확인 33 — 재지 못한 칸은 통과가 아니다

| 장표 | 묶음 | 등재 | 시스템 등록 | 코어 | 미등록 |
|---|---|---|---|---|---|
| 4-15 | 빅테크·메모리 | 14 | 12 | 3 | 2 |
| 4-16 | 피지컬 AI | 5 | 3 | 0 | 2 |
| 4-16 | 전력기기 | 11 | 6 | 0 | 5 |
| 4-17 | 원전 | 9 | 4 | 0 | 5 |
| 4-17 | AIDC 건설 | 9 | 4 | 0 | 5 |
| 4-18 | ESS | 9 | 3 | 0 | 6 |
| 4-18 | 반도체 기판 | 10 | 2 | 0 | 8 |

이 테마 제안에 대한 사람 결정: 0건
