#!/bin/bash
# 전체 파이프라인. 각 층은 아래 층 산출물만 읽는다.
# 원천을 갱신한 뒤 이 스크립트 하나만 돌리면 화면까지 반영된다.
#
# ★ 순서 규칙 — 「읽는 것보다 먼저 돈다」
#   전에는 s6b가 costs.csv를, 섹션9가 mutation.json을 **직전 실행의 것**으로 읽고 있었다.
#   파이프라인이 결정적이라 값은 맞았지만, 빈 out/에서 처음 돌리면 깨진다.
#   생산자를 소비자 앞으로 옮겨 그 의존을 실제 순서와 맞췄다.
set -euo pipefail   # ★ pipefail이 없으면 `| tail`이 실패를 삼킨다
cd /home/claude
LOG=/home/claude/pipeline/out/run.log; : > "$LOG"
exec > >(tee -a "$LOG") 2>&1

# ★ 2026-09-26 — 2026-09-18 컨테이너 초기화로 이 스크립트가 부르는 103개 중 **29개가
#   사라졌다**(화면 조립부 8 · 개별 심층분석 계산기 20 · duckdb 1). 사본이 바탕화면
#   05_파이프라인코드에도 레포 fundamentals_pipeline에도 없다.
#   없는 파일 하나에 `set -e`가 회차 전체를 세우면, 그 뒤 40여 층은 **한 번도 못 돈다** —
#   유실 하나가 나머지를 전부 가린다. 그래서 **대장에 이름이 적힌 것만** 건너뛰고,
#   목록 밖의 스크립트가 없으면 예전처럼 그 자리에서 멈춘다. 건너뛴 것은 매번 화면에
#   찍고 끝에 모아서 다시 말한다 — 조용히 넘어가지 않는다.
_LOST_JSON=/home/claude/pipeline_lost_steps.json
_SKIPPED=()
python3() {
  if [[ "$1" == -* || -f "$1" ]]; then command python3 "$@"; return; fi
  if command python3 - "$1" "$_LOST_JSON" <<'PYEOF' >/dev/null 2>&1
import json, sys
tgt, led = sys.argv[1], sys.argv[2]
d = json.load(open(led, encoding='utf-8'))
names = {n for k, v in d.items() if not k.startswith('_') for n in v}
sys.exit(0 if tgt in names else 1)
PYEOF
  then
    echo "  ⚠ 건너뜀 — $1 이 없습니다 (2026-09-18 유실 · pipeline_lost_steps.json에 기록)"
    _SKIPPED+=("$1")
    return 0
  fi
  echo "  ✗ $1 이 없는데 유실 대장에도 없습니다 — 새로 사라진 것입니다."
  return 1
}
_skipped_summary() {
  if [ ${#_SKIPPED[@]} -gt 0 ]; then
    echo
    echo "════ 이번 회차에 건너뛴 단계 ${#_SKIPPED[@]}개 (전부 2026-09-18 유실) ════"
    printf '  · %s\n' "${_SKIPPED[@]}"
    echo "  되찾으면 pipeline_lost_steps.json에서 지우십시오 — 그래야 다시 돕니다."
  fi
}
trap _skipped_summary EXIT
echo "════ 0층 유니버스 (진입·퇴출) ════";       python3 pipeline/s0_universe.py  | tail -3
echo "════ 0b층 가격 펼치기 (한 파일 → 종목별) ════"; python3 pipeline/s0b_prices.py | tail -3
echo "════ 1층 정규화 (공시일·수정주가) ════";   python3 pipeline/s1_normalize.py | tail -3
echo "════ 1b층 vintage (리스테이트먼트) ════";  python3 pipeline/s1b_vintage.py  | tail -3
echo "════ 2층 팩터 ════";                      python3 pipeline/s2_factors.py   | tail -3
echo "════ 2b층 팩터 패널 (기준일 시계열) ════"; python3 pipeline/s2b_panel.py | tail -3
echo "════ 5층 거래비용 ════";                  python3 pipeline/s5_costs.py     | tail -3
echo "════ 6층 팩터 평가 (IC·분위수) ════";     python3 pipeline/s6_ic.py       | tail -3
echo "════ 신규5 정식 채점 (5항목) ════";       python3 score5_full.py | tail -3
echo "════ 신규5b 정식 채점 (ETN·LHX·LLY·OKLO·TWST) ════"; python3 score5b_full.py | tail -3
echo "════ 신규6 정식 채점 (NRIX·PSNL) ════";   python3 score6_full.py | tail -3
echo "════ 신규7 정식 채점 (OII·CRCL) ════";    python3 score7_full.py | tail -3
echo "════ 신규8 정식 채점 (INSM·AMZN·GOOGL·TSLA·RVMD) ════"; python3 score8_full.py | tail -3
echo "════ 신규9 정식 채점 (BEAM·TEM·CRWD·RKLB·QBTS·RGTI·JPM) ════"; python3 score9_full.py | tail -3
echo "════ 신규10 정식 채점 (ANET·PLTR·PFE·ALAB·MSFT·FORM·AAOI·ORCL) ════"; python3 score10_full.py | tail -3
echo "════ 신규11 정식 채점 (XOM·ENPH·MP·NTSK·AVGO·ABT·PATH·TENB · CCJ·SOFI는 보류) ════"; python3 score11_full.py | tail -3
# 9w층은 채점 8개가 **다 끝난 뒤**에 와야 한다 — 각 스크립트가 자기 몫만 다시 쓰므로,
# 회차 전체의 순변화는 마지막 채점이 끝난 judgment_scores.csv 하나로만 잴 수 있다.
echo "════ 9w층 채점 이력 (재채점 진폭 — 결과를 기다리지 않고 재는 품질 축) ════"; python3 s9w_score_history.py | tail -8
echo "════ 9y층 층 의존 지도 (읽는 것보다 먼저 도는지 값으로 검사) ════"; python3 s9y_layer_graph.py | tail -6
echo "════ 9x층 채점 근거 (총점이 무엇 무엇의 합인가) ════"; python3 s9x_score_evidence.py | tail -8
echo "════ 9c층 예측 로그 적재 ════";           python3 s9c_predict_log.py | tail -6
echo "════ 6b층 벤치마크 (EW·IV) ════";         python3 pipeline/s6b_bench.py | tail -3
echo "════ 7층 백테스트 (자산곡선) ════";       python3 pipeline/s7_backtest.py | tail -3
echo "════ 3층 시그널 ════";                    python3 pipeline/s3_signals.py   | tail -3
echo "════ 3b층 매매기간성향 (단기/장기 정량분류) ════"; python3 pipeline/s3b_horizon.py | tail -4
echo "════ 4층 화면 주입 ════";                 python3 pipeline/s4_view.py      | tail -3
# 9n·9o층은 build_ops보다 **앞**에 와야 한다 — build_ops가 그 결과를 읽어
# 손으로 적어 둔 군집 목록과 미해결 문구를 대체한다.
echo "════ 9n층 실측 군집 (손목록 대신 상관에서 계산) ════"; python3 s9n_clusters.py | tail -22
echo "════ 9o층 누계/분기 3자 대조 (규칙을 먼저 검증하고 적용한다) ════"; python3 s9o_ytd_reconcile.py | tail -22
echo "════ 9p층 수정주가 교차검증 (남의 조정을 우리 배당 기록으로 검산) ════"; python3 s9p_adj_verify.py | tail -14
echo "════ 큐·검수 데이터 ════";                python3 build_ops.py             | tail -3
echo "════ 바구니 (75종목 · B1 17개 + B2 13개 + B3 15개 + B4 10개 + B5 14개 + B6 6개) ════";   python3 basket_build.py | tail -4
# ★ basket_build.py는 pipeline/out/에만 쓴다. s9_sheet_export.py는 sheet_export.csv를
#   루트에 직접 쓰지만 watchlist_priceonly.csv·baskets.csv는 그 짝이 없었다 — gas_sim.js와
#   실제 Drive 업로드가 루트 사본을 읽는데, 그게 basket_build.py 실행 뒤에도 안 갱신돼
#   9/1 이전(구 가격·국내5종목 빠짐) 스냅샷에 머물러 있었다. 여기서 즉시 동기화한다.
echo "════ 바구니 산출물 루트 동기화 (gas_sim.js·Drive 업로드가 읽는 자리) ════"
# ★ 2026-09-26 — 여기에 `cp pipeline/out/watchlist_priceonly.csv .` 이 있었고 매 회차 죽었다.
#   basket_build가 그 파일을 「읽기만 했습니다 — 사람 소유」라고 스스로 말한다. 즉 out/에
#   만들어지지 않는다. 만들어졌다면 오히려 **사람 소유 파일을 덮어쓰는 것**이라 더 나쁘다.
#   동기화할 것은 파이프라인이 만든 baskets.csv 하나뿐이다.
cp pipeline/out/baskets.csv baskets.csv
echo "baskets.csv $(wc -l < baskets.csv)줄 동기화 완료 · watchlist_priceonly.csv는 사람 소유라 건드리지 않습니다($(wc -l < watchlist_priceonly.csv)줄)"
echo "════ 9b층 사용자 피드백 수집 ════";        python3 s9b_feedback.py | tail -6
echo "════ 9d층 공시 신호 (자동 감지 결과 반영, 재채점되면 자동 해제) ════"; python3 s9d_filing_alert.py | tail -6
echo "════ 9f층 밸류에이션 반증가능출력 (74개 워크북 Summary → 매니페스트 + 신선도) ════"; python3 valuation_models/extract_manifest.py
# ★ 2026-09-05: 가격키는 매니페스트를 읽어 만들므로 반드시 그 다음이다(「읽는 것보다 먼저 돈다」 규칙).
#   워크북 통화와 시세 피드 통화가 어긋난 종목을 여기서 매번 다시 판정한다 — MUFG(도쿄 원주 엔화
#   워크북 vs NYSE ADR 달러 시세)를 사람이 눈으로 잡았던 걸 이제 기계가 매 실행 잡는다.
echo "════ 9f층 가격키 (워크북 통화 ↔ 시세 피드 통화 대조) ════"; python3 valuation_models/build_price_keys.py
echo "════ 9f층 밸류에이션 반증가능출력 (매니페스트 → 신호) ════"; python3 s9f_valuation_signal.py | tail -8
# 9aj층은 9f(워크북 투자기간 각주)·9c(prediction_log)·1층(prices.csv) 뒤, 그리고 9e층 **앞**이어야 한다 —
#   2026-09-11 밤부터 prediction_accuracy.csv의 유일한 작성자가 이 층이고 9e가 그 파일을 읽는다
#   (9y층 의존 지도가 순서를 검사한다). 9q와의 정의 일치는 verify_pipeline ㉟이 대조한다.
echo "════ 9aj층 판정 성과표 (사람 판정에 팩터와 같은 검증 잣대) ════"; python3 s9aj_judgment_scorecard.py | tail -8
echo "════ 9e층 주간관측·최근변화·예측정확도 (자동 감지 결과 반영) ════"; python3 s9e_snapshot_signal.py | tail -6
# 9q층은 9e층이 못 채우는 같은 세 열을 이미 가진 데이터로 계산한다. 9층(시트)보다 앞이어야 한다.
echo "════ 9q층 주간관측·최근변화·예측정확도 (받아오지 않고 계산) ════"; python3 s9q_local_signals.py | tail -12
# ★ 2026-09-06 신설: 재빌드 대기열. 설계의 T2는 원래 예약작업이 파일을 넣어 주는
#   구조였는데, 그 전송이 안 되는 것이 확인돼 "받아오지 말고 계산한다"로 바꿨다.
# ★ 2026-09-07 저녁 **9층 앞으로 옮겼다**. 전에는 시트에서 「최근공시일」·「기준가괴리」를
#   읽어 9층 뒤에 섰는데, 대기열을 시트 열로 내보내려면 그 순서가 순환이 된다.
#   두 칸의 원천(signals.json · valuation_signal_latest.json)을 직접 읽게 바꿔 풀었다 —
#   값은 한 글자도 안 바뀌었고(전후 items 동일 확인) 순환만 사라졌다.
echo "════ 9i층 밸류에이션 재빌드 대기열 (공시·드리프트·신선도·이벤트) ════"; python3 s9i_rebuild_queue.py | tail -8
# ★ 2026-09-08 밤: NBIM(노르웨이 국부펀드) ESG 제외목록 관찰 — 지표 시트·관심종목 시트 둘 다
#   이 층의 산출물(nbim_esg_latest.json)을 읽으므로 둘보다 앞이어야 한다.
echo "════ 9ai층 NBIM ESG 제외목록 관찰 (표시만, 새 점수 없음) ════"; python3 s9ai_nbim_esg.py | tail -12
echo "════ 9층 시트 내보내기 ════";             python3 s9_sheet_export.py | tail -3
# ★ 2026-09-26 A7 — 킬상태·관심신호 두 열. 판정은 tools/kill_check.py(러너가 층 전에 만들어 둔 kill_status.csv),
#   정책은 signal_rules.json·kill_rules.json(사람 소유). 새 점수를 만들지 않는다 — 있는 열에서 참/거짓을 셀 뿐.
echo "════ 9an층 킬상태·관심신호 (시트 두 열) ════"; python3 s9an_signals.py | tail -4
# ★ 2026-09-07 저녁 신설(투트랙 통합): 코어 게이트 현황 + 사람이 고른 코어 대조. 시트 열을 읽으므로 9층 뒤. 시트에 돌려주는 것 없음(순환 아님).
echo "════ 9ac층 코어 기계 스크린 (게이트 통과 현황 · 사람 선택 대조) ════"; python3 s9ac_core_screen.py | tail -6
# 9k는 가이드 입력을 잠시 비우고 시트를 다시 만들어 본다(절제 실험). 그래서 시트를
# 만드는 9f·9층보다 반드시 뒤에 와야 하고, 끝나면 시트를 바이트 단위로 되돌려 놓는다.
echo "════ 9m층 태그 정지 감지 (상태코드 말고 값의 기간으로 본다) ════"; python3 s9m_tag_stall.py | tail -18
echo "════ 9k층 판정·가이드 분리 (가이드가 판정에 새는지 값으로 확인) ════"; python3 s9k_decision_boundary.py | tail -14
echo "════ 9s층 문서 축소 가드 (절·바이트가 줄면 실패) ════"; python3 s9s_doc_guard.py | tail -6
echo "════ 9l층 대장 검사 (제약 FIXED/GOAL · 틀렸던 것 ↔ 재발방지 검사) ════"; python3 s9l_ledgers.py | tail -10
echo "════ 9v층 데이터 확보 큐 (무엇을 구하면 무엇이 풀리는가) ════"; python3 s9v_data_queue.py | tail -6
# ★ 2026-09-07 저녁 신설: 사람이 되돌려 준 것과 공란 열의 이유. 시트를 읽으므로 9층 뒤다.
# ★ 2026-09-08 (LEI v1): 매크로 국면 표시 — macro_series.csv(세션이 AV MCP로 받아 적은 사본)를 읽어
#   방향·스프레드·전년비만 낸다. 파일이 없으면 빈 결과를 남기고 지나간다. 점수·비중은 이 층을 읽지 않는다.
echo "════ 9ad층 매크로 국면 (LEI v1 · 표시만) ════"; python3 s9ad_macro_regime.py | tail -8
python3 build_macro_card.py
echo "════ 9z층 사람이 되돌려 준 것 (공란 열이 왜 비었는가) ════"; python3 s9z_human_loop.py | tail -8
# ★ 2026-09-07 저녁 신설: 사람이 실제로 물은 질문과 답이 나오는 자리. 다른 층의 산출물을 모아 읽는다.
echo "════ 9ab층 골든 질문 (물었던 질문에 지금 답이 나오는가) ════"; python3 s9ab_golden_questions.py | tail -8
echo "════ 9h층 DuckDB 뷰 (2단계 자연어 질의) ════"; python3 duckdb_setup.py | tail -12
echo "════ Stage 2 공식형 적정가치 (그레이엄 넘버, 동적 대상 — 현재 29종목) ════"; python3 light_valuation_calc.py | tail -10
echo "════ 관심종목 심층분석 -- 009540 HD한국조선해양 ════"; python3 hd_009540_calc.py | tail -12
echo "════ 관심종목 심층분석 -- 012450 한화에어로스페이스 ════"; python3 hanwha_012450_calc.py | tail -12
echo "════ 관심종목 심층분석 -- 022100 포스코DX ════"; python3 posco_022100_calc.py | tail -12
echo "════ 관심종목 심층분석 -- 090360 로보스타 ════"; python3 robostar_090360_calc.py | tail -12
echo "════ 관심종목 심층분석 -- 307950 현대오토에버 ════"; python3 hyundaiautoever_307950_calc.py | tail -12
echo "════ 관심종목 심층분석 -- 4004 레조낙 홀딩스(일본) ════"; python3 resonac_4004_calc.py | tail -12
echo "════ 관심종목 심층분석 -- 5802 스미토모 전기공업(일본) ════"; python3 sumitomo_5802_calc.py | tail -12
echo "════ 관심종목 심층분석 -- 6503 미쓰비시전기(일본) ════"; python3 mitsubishielectric_6503_calc.py | tail -12
echo "════ 관심종목 심층분석 -- 6762 TDK(일본) ════"; python3 tdk_6762_calc.py | tail -12
echo "════ 관심종목 심층분석 -- ABBN ABB(스위스) ════"; python3 abb_ABBN_calc.py | tail -14
echo "════ 관심종목 심층분석 -- ARQQ 아킷퀀텀 ════"; python3 arqit_ARQQ_calc.py | tail -14
echo "════ 관심종목 심층분석 -- IPSEY 입센(프랑스) ════"; python3 ipsen_IPSEY_calc.py | tail -14
echo "════ 관심종목 심층분석 -- OXIG 옥스포드인스트루먼츠(영국) ════"; python3 oxford_OXIG_calc.py | tail -14
echo "════ 관심종목 심층분석 -- 5801 후루카와전기공업(일본) ════"; python3 furukawa_5801_calc.py | tail -14
echo "════ 관심종목 심층분석 -- 6268 나브테스코(일본) ════"; python3 nabtesco_6268_calc.py | tail -14
echo "════ 관심종목 심층분석 -- 6674 GS유아사(일본) ════"; python3 gsyuasa_6674_calc.py | tail -14
echo "════ 관심종목 심층분석 -- 010140 삼성중공업 ════"; python3 samsungheavy_010140_calc.py | tail -14
echo "════ 관심종목 심층분석 -- 2802 아지노모토(일본) ════"; python3 ajinomoto_2802_calc.py | tail -14
echo "════ 관심종목 심층분석 -- 6324 하모닉드라이브시스템즈(일본) ════"; python3 hds_6324_calc.py | tail -14
echo "════ 9g층 종목별 상세 (75종목 breakout, 새 숫자 계산 없음) ════"; python3 s9g_ticker_detail.py | tail -14
echo "════ Drive 무결성 매니페스트 (해시 기준값만 남김, 업로드는 안 함) ════"; python3 build_drive_manifest.py | tail -6
echo "════ 9t층 Drive 동기화 감지 (어긋남·경과일 계산, 업로드는 안 함) ════"; python3 s9t_drive_sync.py | tail -8
# ★ 2026-09-08 밤: 운영 캘린더 — routines.json(정책)과 실물 파일 날짜로 루틴별 다음 예정·상태. 9t(Drive)·9ad(매크로) 뒤여야 한다.
echo "════ 9ae층 운영 캘린더 (루틴 · 다음 예정 · 밀림) ════"; python3 s9ae_routine_calendar.py | tail -9
# ★ 2026-09-08 밤(투트랙): 색인 원본은 사람이 아래로 쌓고, 그림은 매 실행 다시 굽는다.
echo "════ 9af층 심층분석 색인 집계 (커버리지 · 신선도 · 두 점수 대조) ════"; python3 s9af_deep_index.py | tail -9
# ★ 2026-09-08 밤: 종목별 그래프(deep_chart_data/*.json) — 9af 뒤여야 한다(색인 매칭 필요).
echo "════ 9ah층 심층분석 종목별 그래프 집계 (승인·색인 편입된 종목만) ════"; python3 s9ah_deep_chart.py | tail -8
python3 build_deep_card.py
# ★ 2026-09-08 밤: "포트폴리오 브리프" 시트(관심종목·가격전용)엔 스킬점수·심층분석 열 자리가
#   아예 없었다 — sheet_export.csv(SEC 채점 69종목)만 그 두 열을 갖고, 나머지 16종목은 갈 곳이
#   없었다(대시보드 "유니버스 밖 색인" 경고가 그 증상). watchlist_priceonly_export.csv를 새로
#   구워 GAS refreshWatchlist()가 그걸 읽게 한다(Code.gs v5.7 · CFG.WATCH_NAME 갱신 필요).
echo "════ 9ag층 관심종목 스킬점수·심층분석 병합 (Drive 업로드용 export, 원본 미변경) ════"; python3 s9ag_watchlist_deep.py | tail -9
# ★ 2026-09-07 저녁 신설: 상수를 흔들어 **판정이 얼마나 움직이는가**를 잰다.
#   경계 시험(판정이 어떻게 행동하나)·뮤테이션(검사가 잡나)과 묻는 것이 다르다.
# ★ 순서 주의: 이 층은 재현 가능성 시험보다 **앞**에서 돈다. 재현 가능성 시험은 대상 층의 산출물이
#   디스크에 이미 있어야 「산출물을 하나 이상 갖는다」를 센다. 이 층이 뒤에 있으면 새로 세운 작업 공간
#   (러너·부트스트랩 직후)에서는 민감도 산출물이 아직 없어 0개로 잡혀 시험이 깨졌다.
echo "════ 루브릭 상수 민감도 (이 숫자를 바꾸면 무엇이 얼마나 움직이나) ════"; python3 rubric_sensitivity.py | tail -8
# ★ 2026-09-07 저녁 신설: 「입력이 같으면 같은 결과인가」. 상태를 안 쌓는 층만 두 번 돌려 대조한다.
echo "════ 재현 가능성 (같은 입력으로 두 번 돌려 같은가) ════"; python3 reproducibility_test.py | tail -6
echo "════ 루브릭 경계 시험 (판정에 일부러 이상한 입력을 먹인다) ════"; python3 rubric_edge_test.py | tail -4
echo "════ 뮤테이션 테스트 (검사가 오류를 잡는가) ════"; python3 mutation_test.py | tail -4
echo "════ GAS 수치 검증 (시트 밖에서) ════";   node gas_verify.js | tail -3
echo "════ GAS 모의 실행 (시트 API 경계) ════"; node gas_sim.js | tail -3
echo "════ 섹션7 IC 생성 ════";                 python3 build_ic_section.py
echo "════ 섹션8 신규5 채점 생성 ════";         python3 build_score5_section.py
echo "════ 섹션8b 신규5b 채점 생성 ════";        python3 build_score5b_section.py
echo "════ 섹션9 강화 3건 생성 ════";           python3 build_hardening_section.py
echo "════ 섹션10 GAS 시트 생성 ════";          python3 build_sheet_section.py
echo "════ 섹션11 시세 시계 분리 ════";         python3 build_price_section.py
echo "════ 섹션12 백테스트 생성 ════";          python3 build_backtest_section.py
echo "════ 탭 조립 ════";                       python3 build_ops_dash.py
echo "════ 탭 조립 -- 종목별 상세(5번째 탭) ════"; python3 build_ticker_detail_dash.py
echo "════ 탭 조립 -- 인덱스(6번째 탭) ════";      python3 build_ops_index_tab.py
echo "════ 탭 조립 -- 가격전용 비중(7번째 탭) ════"; python3 build_priceonly_panel_tab.py
# ★ 2026-09-07 저녁(투트랙 통합): 코어 게이트 현황 + 사람이 적은 코어. 9ac층 산출물을 그대로 그린다.
echo "════ 탭 조립 -- 집중모니터링(8번째 탭) ════"; python3 build_core_watch_tab.py
echo "════ 탭 조립 -- 운영 캘린더(9번째 탭) ════"; python3 build_routine_tab.py
# 9j층은 탭 조립이 **다 끝난 뒤**에 와야 한다 — 완성된 화면 하나를 훑어서
# .warn/.pend 를 남김없이 접기 때문이다(조립 스크립트마다 따로 고치면 새 탭에서 또 빠뜨린다).
echo "════ 9r층 표제 사실 맞추기 (날짜·종목수를 산출물에서 계산) ════"; python3 s9r_headline_facts.py | tail -10
echo "════ 9j층 가독성 (긴 안내 접기 · 핵심 숫자 상단 배치) ════"; python3 s9j_dash_readability.py | tail -10
echo "════ 독립 검증 ════";                     python3 verify_pipeline.py   | tail -3
sync; sleep 0.3
echo "════ 검사 집계 주입 ════";                python3 stamp_checks.py
# ★ 9u층은 stamp_checks **뒤에** 와야 한다 — 로그에 이번 회차 집계선이 다 찍힌 뒤라야
#   검사 수를 셀 수 있다. 자기 자신과 final_check는 그 수에 안 들어가지만, 매 회차
#   똑같이 빠지므로 회차 간 비교에는 지장이 없다(s9u 머리말 참고).
echo "════ 9u층 지난 실행 대비 (줄어든 것을 드러낸다) ════"; python3 s9u_run_delta.py | tail -12
echo "════ 최종 산출물 점검 ════";              python3 final_check.py       | tail -2


