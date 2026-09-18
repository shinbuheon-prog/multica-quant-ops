/**
 * 주식 감시 시트 -- Google Apps Script  v5.11  (2026-09-11)
 * ================================================================
 * v5.10 -> v5.11 변경점 (2026-09-11, 2025-12에 만든 개인 시트 "투자 포트폴리오" 검수 후속.
 *   그 시트에서 가져올 건 "현재주가 수식"이 아니라 -- 그건 ② 시세 새로고침이 이미 더 잘 한다 --
 *   **종목별 목표투자금액(원) → 투자누적 → 부족금액 → 달성률**이라는 절대금액 축 하나였다.
 *   리밸런싱은 NAV 대비 비중%라 계좌가 대부분 현금인 구축 초기(그 시트는 10억 중 9.16억이
 *   현금)엔 전부 "확대"로 나와 정보가 없고, "계획한 자본을 얼마나 집행했나"가 맞는 렌즈다):
 *   ① **capitalPlan_() 신설 (PURE 블록).** 목표투자금액(사람 입력)과 취득원가(보유현황, 거래 시점
 *      환율로 굳은 값)의 뺄셈·나눗셈뿐이다. 상태(계획없음/미집행/집행중/계획도달)에 임계값이
 *      없다 -- 0과 100% 경계뿐. 정렬은 남은 집행액 큰 순(그 시트의 "미달성 TOP", #REF!였던
 *      표를 정렬만으로 대체). gas_verify ⑪ 절에서 node로 검증.
 *   ② **computeCapitalPlan() 신설** -- "자본계획" 결과 시트(종목별 표 + 요약 + 투자스타일별
 *      표, 전부 capitalPlan_ 한 배열에서 뽑아 서로 어긋날 수 없음). computeRebalancing() 끝에서
 *      try/catch로 같이 갱신하고(실패해도 리밸런싱은 유지) 메뉴로 단독 실행도 된다.
 *   ③ **"전략"에 「목표투자금액(원)」 열** -- readStrategy_/strategyHead_는 헤더 이름으로
 *      **읽기만** 한다(planIdx, 없으면 -1). 사람 소유 시트라 자동 경로에서 열을 만들지 않고,
 *      addCapitalPlanColumn() 메뉴로 사람이 한 번 추가한다. 열이 없으면 "자본계획" 시트에
 *      안내문만 쓴다 -- 계산하지 않는다.
 *   가져오지 않은 것: 그 시트의 투자누적(오늘 환율로 매일 다시 계산돼 움직임 -- 취득원가가
 *   정답), 실현손익(세 곳이 다른 값), 분할 횟수·1회 최소 매수금액(매수 권장으로 읽힐 소지 --
 *   검수에서 보류), 레이어 Trading/Core/Option(다섯 번째 분류축 대신 기존 「투자스타일」 태그로
 *   묶어 보여줌).
 *   ④ (첫 실행 직후 수정) addCapitalPlanColumn()이 처음엔 "마지막 열 + 1"에 헤더를 붙여, 표 옆에
 *      빈 열(H)을 두고 I~K에 옆 표(지역 목표·비중 합)를 둔 실제 시트에서는 L열에 생겼다 --
 *      "입력할 열이 없다"는 지적. 이제 「티커」 오른쪽으로 헤더가 이어지다 처음 비는 열(아래도
 *      비어 있을 때만)에 붙이고, 이미 떨어진 자리에 **빈** 헤더가 있으면 표 옆으로 옮긴다(값이
 *      있으면 옮기지 않는다). gas_sim ②e에 옆 표 시나리오 5건 추가.
 *   gas_verify ⑬ 신설 · gas_sim ②e 신설(열 없음 → 안내만 / 열 추가 → 계산 / 옆 표 / 두 번 돌려도 같음).
 * v5.9 -> v5.10 변경점 (2026-09-11, "예전에 만든 BioTech Trading System(GAS 프로토타입)을
 *   검토해서 쓸 만한 걸 AI투자시스템에 고쳐서 가져와 달라"는 요청 -- 그 프로토타입을 직접 열어
 *   실사한 결과 1) 자동 실행 125번 전부(2026-07-11~09-11) morningDataCollection 안에서
 *   SpreadsheetApp.getUi()를 트리거 컨텍스트에서 불러 조용히 죽어 있었고(Score_History가
 *   2개월간 0행), 2) "실제" 소셜 데이터라던 X/Threads/Reddit 점수가 사실은 Math.random()
 *   시뮬레이션이었다. 이 두 가지 교훈 + "쓸 만한 아이디어 두 가지"를 이 프로젝트 원칙(표시만,
 *   새 판단 안 만듦, 사람 소유 파일 불가침, 트리거 함수는 UI를 부르지 않음)에 맞게 다시 지었다.
 *   세 번째 후보였던 "GOOGLEFINANCE 실시간가"는 실사해 보니 ② 시세 새로고침(「시세」 탭)이
 *   이미 하고 있어서 불필요 -- 아무것도 추가하지 않았다.
 *   ① **원장 입력 다이얼로그 신설** (showLedgerEntryDialog/recordLedgerEntry). 프로토타입의
 *      매수/매도 다이얼로그에서 "평단가를 사람이 암산해서 셀에 옮겨 적다가 실수한다"는 UX
 *      의도만 가져왔다 -- 계산 자체는 새로 안 만든다(기존 foldLedger_()/rebuildPositions()를
 *      그대로 호출). 구분(매수/매도/입금/출금/배당/이자/기타비용)에 따라 KIND/CASH_KINDS
 *      기존 사전을 그대로 쓰고, 거래ID를 자동 생성해 "거래ID 없음 -- 중복을 못 잡음" 경고를
 *      원천적으로 줄인다. 저장은 원장 시트에 appendRow 한 줄뿐 -- 기존 행은 절대 안 건드리고,
 *      저장 직후 rebuildPositions()만 자동으로 한 번 돌려 보유현황에 반영한다(④ 평가는 사람이
 *      직접 누른다 -- 실시간가를 새로 조회하는 단계라 다이얼로그가 대신 누르지 않는다).
 *   ② **경고 즉시 이메일 알림 신설** (checkAndEmailWarnings + 트리거 관리 3종). computeValuation()
 *      이 이미 매번 계산하던 「경고」 열(⑤ 킬 기준 재평가·① 포지션 상한·④ 추세 이탈·⑥ 코어
 *      게이트 이탈)을 시트를 열어야만 볼 수 있었던 걸, 새로 생기거나 바뀐 경고만 골라 메일로
 *      민다. 새 판단이 아니다 -- 이미 있던 「경고」 문구를 더 빨리 보여줄 뿐이고, 자동 매도는
 *      여전히 하지 않는다. 프로토타입의 getUi() 버그를 그대로 피하려고 이 함수는 ss_().toast()
 *      만 쓰고 SpreadsheetApp.getUi()는 한 번도 안 부른다(그래서 메뉴로 수동 실행해도, 트리거로
 *      자동 실행해도 똑같이 안전하다 -- 수동 실행 자체가 테스트다). PropertiesService
 *      문서 속성('lastWarnEmail')에 지난번 경고 맵을 저장해 diff하므로 같은 경고를 시간마다
 *      반복 발송하지 않는다. 주말은 스프레드시트 타임존 기준으로 건너뛴다. 트리거 삭제는
 *      프로토타입의 deleteAllTriggers()(다른 트리거까지 몽땅 지움)와 달리 핸들러 이름
 *      'checkAndEmailWarnings'인 것만 골라 지운다.
 *   gas_verify · gas_sim 미재실행 -- 이 변경은 sheet_export.csv 열이나 지표 파싱 경로를 하나도
 *   안 건드려서(원장·보유현황·감사로그 세 시트만 손대고, 그나마도 기존 함수를 그대로 호출) 그
 *   둘의 시나리오 대상이 아니다. 대신 로컬 self-test 별도 첨부(node로 KIND/CASH_KINDS 파싱과
 *   경고 diff 로직만 떼어 검증 -- 아래 각주 참고).
 * v5.8 -> v5.9 변경점 (2026-09-11, "지표 A~AS가 데일리 루틴으로 병목 없이 자동 갱신되는
 *   구조인지 검증해 달라"는 요청 -- 실측 결과 "아니오"였고(시세 수집이 예약작업이 아니라
 *   세션 전용이라 prices.csv가 2026-09-04에서 정체, + 15개 안팎 열은 애초에 사람 재채점/
 *   워크북 편집 전용이라 자동화 대상이 아님), 그 갱신 메커니즘 3단을 sheet_export.csv 열
 *   순서 재배열 + 이 파일의 헤더 색상으로 같이 표시하기로 함. 근거는 온톨로지.md "왜 A~AS를
 *   갱신 메커니즘 3단으로 다시 묶었는가" 절):
 *   ① **applyMetricTierColors_() 신설.** 「지표」 헤더 행(1행)을 3단으로 색칠한다 -- 초록
 *      (#d9ead3) = 자동·병목없음, 호박색(#fce8b2) = 자동·시세/데이터수집 병목, 보라
 *      (#d9d2e9) = 사람 손(재채점·워크북·사람 소유 파일·외부 자료). 헤더 셀마다 왜 그 단인지
 *      한 줄 메모(setNote)도 같이 붙인다. refreshMetrics()가 매번 s.clear()로 서식까지
 *      지우므로, 데이터를 쓴 직후 매번 새로 칠한다 -- **값은 절대 건드리지 않는다.**
 *   ② 색칠 실패가 지표 갱신 자체를 막으면 안 되므로 try/catch로 감싼다 -- 헤더 이름 사전에
 *      없는 열이 있어도(신·구 CSV 버전 차이) 조용히 그 열만 건너뛰고 audit_ 경고만 남긴다.
 *   ③ **열 순서 자체는 sheet_export.csv(파이썬)가 정한다** -- 이 파일은 헤더 "이름"으로 찾아
 *      칠하기만 하므로 열 순서를 몰라도 된다(REQUIRED_METRIC_COLS와 같은 원칙).
 *   gas_verify · gas_sim 재검증 완료(신규 시나리오: 3단 사전에 없는 새 헤더가 섞인 CSV).
 * v5.7 -> v5.8 변경점 (2026-09-08 밤, 사용자가 'Who Cares Wins'(2004, UNGC -- ESG라는 말을
 *   처음 쓴 보고서) PDF와 MSCI·NBIM 링크를 올리고 "AI투자시스템에 차용" 요청 -- AskUserQuestion
 *   으로 확인한 결과 "관심종목에 ESG 관찰 열 1개 추가" 선택 후, 실제 대조 결과 지표 시트에도
 *   해당 종목이 있는 게 드러나 "양쪽 다 추가"로 확정):
 *   ① **ESG관찰 열 신설 (17번째 열).** 새 점수·판정이 아닙니다 -- NBIM(노르웨이 국부펀드) 공식
 *      제외목록을 이 시스템 종목과 대조한 결과만 표시합니다(공시신호·코어게이트와 같은 "표시만"
 *      대우). 파이프라인의 새 층 s9ai_nbim_esg.py가 nbim_exclusion_snapshot_YYYYMMDD.json
 *      (사람이 아니라 이 시스템이 nbim.no를 조회해 만든 날짜 스냅샷)을 대조해 만든
 *      nbim_esg_latest.json을, s9ag_watchlist_deep.py가 watchlist_priceonly_export.csv에
 *      옮겨 적습니다. 값이 없는(제외목록에 없는) 종목은 공란입니다 -- 지어내지 않습니다.
 *   ② **투자점수·판정·건전성등급·코어게이트 어느 것도 이 열이 바꾸지 않습니다.** 제3자(노르웨이
 *      국부펀드)가 공개적으로 내린 배제 결정을 그대로 옮겨 보여줄 뿐입니다.
 *   ③ 스킬점수·심층분석과 같은 이유로 REQUIRED에 안 넣습니다 -- 구버전 CSV(이 열이 없는)를
 *      올려도 새로고침이 죽지 않고, 그 열만 공란이 됩니다.
 *   gas_verify · gas_sim 재검증 완료(신규 시나리오: ESG관찰 열이 있는 CSV·없는 CSV 둘 다).
 * v5.6 -> v5.7 변경점 (2026-09-08 밤, "일본주식은 MUFG 이외에는 포트폴리오 브리프 시트로
 *   옮겨가는데 심층분석 내용이 반영이 안 된다"는 지적에 따른 수정):
 *   ① **드러난 사실 -- "관심종목(가격전용)" 시트엔 스킬점수·심층분석 열 자리가 아예 없었습니다.**
 *      「지표」 시트의 두 열은 s9_sheet_export.py가 sheet_export.csv(SEC 정기보고 대상 69종목)
 *      에만 만듭니다. 아지노모토(2802) 등 16개 관심종목은 SEC 비대상이라 이 시스템의 5항목
 *      투자점수 루브릭 자체가 없어 sheet_export.csv 행이 될 수 없고, 그래서 자기 시트로
 *      가는데 그 시트엔 옮겨 갈 열이 없었습니다(대시보드 "유니버스 밖 색인" 경고가 그 증상).
 *   ② **refreshWatchlist()에 스킬점수·심층분석 두 열 추가 (15·16번째 열).** 값은 새로 계산하지
 *      않습니다 -- 파이프라인의 새 층 s9ag_watchlist_deep.py가 watchlist_priceonly.csv(원본,
 *      안 건드림)와 deep_analysis_index.csv(사람이 쌓는 원장, 안 건드림)를 병합해 구운
 *      watchlist_priceonly_export.csv를 그대로 옮길 뿐입니다(sheet_export.csv가
 *      judgment_scores.csv 위에 앉은 것과 같은 관계 -- 09af/09ah와 함께 세 번째 갈래).
 *      값이 없는(색인에 아직 없는, 즉 리포트 승인 전) 티커는 두 열 다 공란입니다 -- 승인
 *      게이트가 시트에도 그대로 적용됩니다.
 *   ③ **CFG.WATCH_NAME을 'watchlist_priceonly.csv' → 'watchlist_priceonly_export.csv'로
 *      바꿨습니다.** Drive에 새 이름으로 업로드해야 합니다(기존 파일 이름을 바꿔 올려도 됩니다) --
 *      원본 15열 + 새 2열이 이 파일 하나에 다 들어 있습니다. 구버전 CSV(스킬점수·심층분석
 *      열이 없는)를 올려도 죽지 않습니다 -- 두 열 다 REQUIRED로 두지 않았습니다(기존
 *      ref_price·basket 처리와 같은 원칙, 구버전 호환).
 *   gas_verify 135 · gas_sim 278 OK / 0 NG (신규 시나리오: 두 열이 있는 CSV·없는 CSV 둘 다).
 * v5.5 -> v5.6 변경점 (2026-09-08 새벽, 파이프라인 세션의 앱스크립트 검수에서 나온 수정 4건 --
 *   기능 추가가 아니라 **이미 있다고 믿었던 것이 실제로는 안 돌던 자리**를 고친 것):
 *   ① **킬 기준 재평가 알림(⑤)이 한 번도 켜질 수 없었습니다.** 조건이 판정 === '매도' || '위험'
 *      이었는데, 파이프라인의 판정 값은 중립 상단·중립·중립 하단·고위험 투기·투기적·미채점 여섯
 *      가지뿐입니다 -- '매도'도 '위험'도 나온 적이 없습니다. gas_sim.js의 검사조차 지표에 '매도'를
 *      **심어서** 통과시키고 있었습니다(검사가 가짜 입력으로 통과한 것). 지금은 판정에 「투기」가
 *      들어가면(core_gate.json의 제외 트리거 「판정_변경어」와 같은 낱말) 켜집니다.
 *   ② **코어 게이트 이탈 경고 신설** -- 사람이 core_watch.csv에 편입·보유로 적은 종목인데 지표의
 *      「코어게이트」가 통과가 아니면 「경고」 열에 표시합니다. 새 판단이 아닙니다 -- 시트에 이미 있는
 *      두 열(코어상태=사람, 코어게이트=기계)을 나란히 놓아 어긋남을 드러낼 뿐입니다. 자동으로
 *      코어에서 빼지 않습니다(core_watch.csv는 사람 소유).
 *   ③ **GitHub 일일가격 브릿지가 조용히 빠지고 있었습니다.** REQUIRES_AUTH=true인데 PAT이 없으면
 *      Logger.log만 남기고 빈 맵을 돌려줬습니다 -- 로그를 열어 보지 않으면 「GitHub 단계가 매번
 *      건너뛰어진다」는 사실을 알 길이 없었습니다. 지금은 감사로그에 '주의'로 남깁니다(동작은 같음).
 *   ④ dailySnapshot이 runAll+snapshotNav만 돌려, 시간 트리거를 여기에 걸면 브리프(리스크·기여도·
 *      바구니차트 등)는 여전히 낡은 채 남습니다(v5.5 ①에서 발견한 바로 그 문제의 트리거판).
 *      runAllIncludingBrief를 부르도록 바꿨습니다 -- 그쪽이 snapshotNav를 포함합니다.
 *      snapshotNav의 누적지수·최고점 읽기도 고정 열 번호(hv[j][7], [8])에서 HEAD_HIST 이름 기반으로.
 *   gas_verify 130 · gas_sim 273 OK / 0 NG (⑤는 진짜 판정 값으로, 켜지는 경우와 안 켜지는 경우 둘 다).
 * v5.4 -> v5.5 변경점 ("포트폴리오 브리프도 자동으로 갱신되는 게 맞지?"라는 질문을
 *   확인해 보니 **아니었다**는 데서 나온 수정):
 *   ① **드러난 사실 -- 「전체 순서대로 실행」(runAll)은 브리프를 건드리지 않았습니다.**
 *      runAll = ①~⑤이고, 그 다섯은 전부 메인 스프레드시트에만 씁니다. "포트폴리오 브리프"
 *      스프레드시트(CFG.BRIEF_SS_ID)의 여섯 탭 -- NAV이력·리스크지표·기여도·바구니차트·
 *      Shin Invest·관심종목(가격전용) -- 은 메뉴 아래쪽 묶음을 **하나씩 눌러야만** 갱신됩니다.
 *      즉 ①~⑤만 돌려 온 동안 브리프는 조용히 옛 상태로 남아 있었습니다. 이 코드에는 시간
 *      트리거를 설치하는 부분이 없으므로(dailySnapshot은 함수만 있고 트리거 등록은 안 함),
 *      Apps Script 「트리거」 화면에서 사람이 직접 만들지 않았다면 자동 실행은 없습니다.
 *   ② **`runBriefAll` 신설 -- 아래 묶음 아홉 개를 올바른 순서로 한 번에.** 순서에 이유가
 *      있습니다(NAV 스냅샷→리스크 지표, 리밸런싱→바구니 시각화). 한 단계가 실패해도 멈추지
 *      않되 **조용히 넘어가지 않습니다** -- 실패는 감사로그에 개별 NG로 남고 요약창이 이름과
 *      이유를 그대로 보여 줍니다. 「유니버스밖 종목 정리」는 일부러 뺐습니다(사람 확인 후에만
 *      지우는 opt-in 기능이라, 일괄 실행 뒤에 숨으면 안 됩니다).
 *   ③ **`runAllIncludingBrief` 신설** -- ①~⑤ 다음에 ②를 이어서 돕니다. 메뉴 「전부 실행」.
 *   ④ gas_sim.js에 ㉕ 시나리오 추가 -- 확인하는 것은 "다 도는가"가 아니라 **"실패한 단계가
 *      실패로 보이는가"**입니다. 한 단계를 일부러 깨뜨리면 검사가 실제로 깨지는 것까지
 *      확인했습니다(변이 시험). 271 OK / 0 NG.
 * v5.3 -> v5.4 변경점 (같은 날, "리밸런싱 67종목 중 대체 전 3종목을 정리하면 어떤가" 질문에
 *   AskUserQuestion으로 "정리용 메뉴 추가"를 선택한 데 따른 수정):
 *   ① **"유니버스밖 종목 정리" 메뉴 신설 (`cleanupOrphanTickers`).** buildBasketMapping()이
 *      각주로만 알려주던 "전략에는 있지만 지금 유니버스(바구니매핑 그리드)에는 없는 티커"를
 *      이 메뉴로 실제로 지울 수 있습니다. **opt-in입니다** -- 메뉴를 사람이 직접 눌러야
 *      돌고, 대화상자에서 "예"를 누른 그 순간에만 지웁니다("아니오"나 닫기는 아무 것도
 *      안 바꿉니다). "사용자 소유 행은 어떤 경우에도 자동으로 지우지 않는다" 원칙의 유일한
 *      예외는 "그 순간 사용자가 명시적으로 확인"뿐이며, 자동 실행·트리거로는 절대 안 돕니다.
 * v5.2 -> v5.3 변경점 (같은 날, "5개 시트 역할이 겹쳐 보인다" 검수 요청에 따른 수정 2건):
 *   ① **"버킷" 열을 "투자스타일"로 개명.** "바구니"(B3_금융·인프라 등 섹터 묶음, 지표/
 *      관심종목 시트 소유)와 "버킷"(가치/트레이딩 투자스타일 태그, 전략 시트 소유)이 이름이
 *      거의 같아 헷갈린다는 지적을 받아, 후자를 "투자스타일"로 바꿨습니다. 데이터·열 위치는
 *      그대로 두고 헤더 셀 텍스트만 바꿉니다 -- readStrategy_()가 기존 "버킷" 헤더를 자동
 *      발견해 "투자스타일"로 1회만 갈아 끼웁니다(종목명 열 자동 생성과 같은 자가치유 패턴).
 *   ② **"지역배분"에 목표비중 열 추가.** 지금까지 "지역배분"은 보유현황(실제 현재비중)만
 *      장기 목표(60/30/10)와 비교했고, "전략"에 지금 적어 둔 목표비중들을 지역별로 합치면
 *      그 60/30/10에 맞는지는 확인할 길이 없었습니다("바구니현황"은 목표·현재 둘 다 보여주는
 *      것과 비대칭). computeRegionAllocation()에 "목표비중%합(전략기준)" 열을 추가해
 *      "바구니현황"과 대칭을 맞췄습니다 -- 새 계산이 아니라 "전략"의 지역 태그별 목표비중을
 *      합산해 보여줄 뿐입니다.
 * v5.1 -> v5.2 변경점 (같은 날, "전략" 시트 실제 열 순서 확인 후 긴급 수정 2건):
 *   ① **"전략" 시트를 고정 열 번호(A열=티커 등)로 읽던 버그를 없앴습니다.** 사용자의 실제
 *      시트는 지역-버킷-티커-목표비중%-허용편차%p 순서라 A열이 티커가 아니었고, 이 상태로는
 *      computeRebalancing()·computeRegionAllocation()이 사실상 빈 표를 냈고
 *      syncTargetsToStrategy_()는 목표비중 숫자를 「버킷」 열에 잘못 써넣을 뻔했습니다. 새
 *      헬퍼 strategyHead_()/readStrategy_()로 헤더 이름 기반 읽기로 바꿔, "전략" 열 순서가
 *      어떻든 안전합니다("종목명" 열도 없으면 자동으로 "티커" 옆에 만들어 채웁니다).
 *   ② **바구니매핑 ↔ 전략 자동 동기화.** "바구니매핑"(지표+관심종목 유니버스)에 있는데
 *      "전략"에는 없는 신규 티커를 빈 행으로 자동 추가합니다(목표비중은 0으로 지어내지
 *      않고 비워 둠). 반대로 "전략"에는 있는데 지금 유니버스엔 없는 티커(종목 교체 등)는
 *      **절대 지우지 않고** 각주에 이름을 나열해 사람이 직접 정리하게 합니다. 자세한 배경은
 *      온톨로지.md "「전략」 시트 열 순서 무관 읽기 + 바구니매핑 ↔ 전략 자동 동기화" 절.
 * v3 -> v4 변경점: "시세" 시트에 **등락%-추이(14일)** 두 열을 추가했습니다 (refreshPrices()
 *   안, 기존 열 끝에 덧붙임 -- 다른 함수의 고정 열 참조는 안 건드립니다).
 * v4 -> v5 변경점 (이번엔 두 가지):
 *   ① 「추이(14일)」 스파크라인이 같은 행의 등락%를 보고 파랑(상승)/주황(하락)/회색(조회
 *      실패)으로 자동 색칠됩니다 (refreshPrices() 안, sparkColorFx_ 참고).
 *   ② "메인 vs. 브리프" 스프레드시트 분리 -- 리스크지표-기여도-NAV이력-Shin Invest-
 *      관심종목(가격전용)-바구니차트, 이 6개 탭은 이제 메인이 아니라 별도의 "포트폴리오
 *      브리프" 스프레드시트(CFG.BRIEF_SS_ID)에 쓰입니다. briefSs_() 참고. 데일리로 보는
 *      나머지 탭(지표-시세-보유현황-전략-바구니매핑-리밸런싱-바구니현황-원장-피드백)은
 *      전부 그대로 메인에 남습니다.
 * v5 -> v5.1 변경점 -- investment_heuristics.md 인터뷰(고도화 3단계)의 「다음 구현 후보」
 *   5개를 전부 반영했습니다(온톨로지.md "인터뷰 구현 후보 5종" 절 참고):
 *   ① 포지션 20% 상한 경고(computeValuation, CFG.POSITION_CAP_PCT) ② 지역배분 현재 vs
 *   목표·장기(새 함수 computeRegionAllocation, "전략" 시트 새 열 「지역」) ③ 가치/트레이딩
 *   버킷 사람 태깅("전략" 시트 새 열 「버킷」, computeRebalancing 표에 전달) ④ 추세이탈
 *   재분배 검토(9e층 최근변화를 보유종목 경고로 전달) ⑤ 킬 기준 재평가 알림(킬기준 있는
 *   종목의 판정이 매도/위험이면 경고). 전부 자동 매매/자동 매도가 아니라 「경고」 열
 *   표시일 뿐입니다 -- 이 스크립트는 여전히 주문을 내지 않습니다.
 *
 * v2에서 사용자가 겪은 증상: **새로고침을 눌러도 현재가가 안 바뀐다.**
 *
 * 원인은 버그가 아니라 설계였습니다 -- 시트에 **시계가 하나뿐**이었습니다.
 * "현재가"를 파이프라인이 내보낸 CSV에서 읽고 있었으니,
 * 같은 파일을 다시 읽는 새로고침으로는 가격이 절대 움직일 수 없습니다.
 *
 * v3은 시계를 둘로 나눕니다.
 *
 *   + 가격 -- 시장의 것 -- GOOGLEFINANCE로 시트가 **직접** 가져온다 (약 20분 지연)
 *   + 지표 -- 파이프라인의 것 -- CSV를 덮어쓸 때만 움직인다
 *
 * 그래서 신선도 표시도 둘입니다. 하나로 합치면 둘 중 하나가 반드시 거짓말을 합니다.
 *
 * -- 소유 경계 (v2와 동일, 더 엄격해짐)
 *   시트가 소유    : 원장(거래-입출금-배당-이자) - 시작현금 - 목표비중  <- 사람만 아는 값
 *   시장이 소유    : 실시간가 - 실시간환율                              <- 시트가 직접 조회
 *   파이프라인 소유: 지표(점수-건전성-신뢰도-비용-기준종가)             <- 매번 통째로 덮어씀
 *   조인 키        : 티커
 *
 * 이 스크립트는 **주문을 내지 않습니다.** 증권사 연결도 자동매매도 없습니다.
 * 사용자 소유 행은 **어떤 경우에도 지우지 않습니다.** 지표에서 사라진 티커가 있어도
 *   사람이 적은 원장-전략 행은 그대로 둡니다 (경고만 띄웁니다).
 */

// ========================================== 설정
var CFG = {
  SHEET_TX:      '원장',
  SHEET_METRICS: '지표',
  SHEET_QUOTE:   '시세',
  SHEET_POS:     '보유현황',
  SHEET_STRAT:   '전략',
  SHEET_WATCH:   '관심종목(가격전용)',
  SHEET_FEEDBACK:'피드백',           // 2026-09-02 신설 -- 사용자 소유, 파이프라인이 절대 안 지움
  SHEET_BCHART:  '바구니차트',
  SHEET_BMAP:    '바구니매핑',
  SHEET_SHIN:    'Shin Invest',
  SHEET_RISK:    '리스크지표',
  SHEET_CONTRIB: '기여도',
  SHEET_CHECK:   '검증',
  SHEET_HIST:    'NAV이력',
  SHEET_AUDIT:   '감사로그',
  SHEET_META:    '_메타',
  SHEET_SCRATCH: '_임시계산',          // 히스토리 수식을 잠깐 적었다 지우는 숨김 시트 (fetchCloses_)

  // * 2026-09-03 신설 -- "브리프" 스프레드시트(주간/월간 추세 전용). 여기 적힌 6개 탭
  //   (리스크지표·기여도·NAV이력·Shin Invest·관심종목(가격전용)·바구니차트)은 이제 메인이
  //   아니라 이 File ID의 스프레드시트에 쓰인다 -- briefSs_() 참고. URL의
  //   .../spreadsheets/d/<여기>/edit 부분을 그대로 넣는다.
  BRIEF_SS_ID: '163i47Hb9QTQ3QnHkSGTzOQpzvd3VUUhE5K-jWiFHce8',

  WATCH_MA_WINDOW:        50,   // 50일 이동평균 -- 관심종목(가격전용) 시트 전용
  WATCH_MA_LOOKBACK_DAYS: 90,   // GOOGLEFINANCE 히스토리 조회창(달력일). 휴장일 감안해 50거래일보다 넉넉히 잡는다

  EXPORT_FILE_ID: '',                 // * 이 값을 채우면 이름 검색을 건너뜁니다 (권장)
  EXPORT_NAME:    'sheet_export.csv', // File ID가 비었을 때만 이름으로 찾습니다

  WATCH_FILE_ID: '',                                 // * 이 값을 채우면 이름 검색을 건너뜁니다 (권장)
  WATCH_NAME:    'watchlist_priceonly_export.csv',   // SEC 정기보고 비대상 관심종목(가격전용) --
  //  v5.7부터: 원본 15열 + 스킬점수·심층분석 2열이 합쳐진 파이프라인 산출물(s9ag_watchlist_
  //  deep.py). 원본 watchlist_priceonly.csv를 직접 가리키던 v5.6 이전 설정에서 바뀌었다 --
  //  Drive에 이 새 이름으로 올려야 한다.

  // * 2026-09-02 신설 -- 이 프로젝트 최초의 GAS->Drive **쓰기** 방향. 위 둘(EXPORT_*, WATCH_*)은
  //   파이프라인이 Drive에 올린 걸 시트가 읽기만 했지만, 피드백은 반대로 시트가 Drive에 쓴다.
  FEEDBACK_FILE_ID: '',                       // * 이 값을 채우면 이름 검색을 건너뜁니다 (권장)
  FEEDBACK_NAME:    'feedback_export.csv',    // "피드백" 시트를 내보낸 CSV -- 파이프라인이 읽어감

  BASE_CCY:      'KRW',               // 기준통화. 모든 금액 열은 이 통화입니다.
  QUOTE_CCY:     'USD',               // 종목 상장통화 기본값 (시세 시트에서 행별로 바꿀 수 있음)

  STALE_PRICE_MIN: 60,                // 실시간가가 이보다 오래되면 주의 (분)
  STALE_METRIC_DAY: 5,                // 지표 기준종가가 이보다 오래되면 주의 (일)
  TOL_ABS:       0.5,                 // 검증 허용오차 (절대, 원)
  TOL_REL:       1e-9,                // 검증 허용오차 (상대)

  TRADING_DAYS:     252,              // 리스크지표 연율화 가정 (미국 기준 영업일수 관례)
  RISK_FREE_ANNUAL: 0,                // 샤프-소르티노 계산의 무위험수익률 가정(연율). 바꾸고 싶으면 여기만.

  // * 2026-09-04 신설 -- investment_heuristics.md 인터뷰 결과 반영 (「다음 구현 후보」 ①).
  //   레버리지를 쓰지 않는 전제에서도 한 종목에 과도하게 쏠리면 개별 리스크가 커진다는 판단.
  //   자동 매도는 하지 않는다 -- computeValuation()의 「경고」 열에 표시만 한다.
  POSITION_CAP_PCT: 20,

  // * 2026-09-04 신설 -- 같은 인터뷰(질문 3): 원화 투자자인데 엔화 약세 국면의 기대수익도
  //   노려 지역 분산을 목표로 삼는다는 답변. 통화 != 지역이라는 점(MUFG는 USD ADR이지만
  //   지역은 일본)이 중요해서, 지역은 "전략" 시트에 사람이 직접 태깅한다
  //   (computeRegionAllocation() 참고). 이 목표%는 "지금 당장 맞춰야 할 리밸런싱 밴드"가
  //   아니라 인터뷰에서 밝힌 장기 목표다 -- 실행 여부는 사람이 정한다.
  REGION_TARGETS: { '미국': 60, '일본': 30, '한국': 10 },

  // * 2026-09-11 신설 -- 경고 즉시 이메일 알림(checkAndEmailWarnings). 비워 두면
  //   Session.getEffectiveUser().getEmail()(이 스크립트를 설치한 계정)을 쓴다 -- 대개는
  //   비워 둬도 된다. 다른 주소로 받고 싶을 때만 채운다.
  ALERT_EMAIL: '',
  // * 자동 알림 트리거의 실행 간격(시간). setupWarningEmailTrigger()가 이 값을 읽는다 --
  //   바꾼 뒤에는 "경고 자동 알림 설정"을 다시 눌러야 새 간격이 적용된다(기존 트리거를
  //   지우고 새로 만들기 때문). 주말은 요일 검사로 별도 건너뛴다.
  ALERT_CHECK_INTERVAL_HOURS: 2,

  // * 2026-09-11 신설 -- 절대금액 자본계획. "전략" 시트의 사람 입력 열 이름과 결과 시트 이름.
  //   STRAT_PLAN_COL은 readStrategy_가 헤더 이름으로 찾는다(열 위치 무관). 결과 시트는
  //   리밸런싱·바구니현황과 같은 "계산 결과 화면"이라 매번 통째로 다시 쓴다.
  STRAT_PLAN_COL: '목표투자금액(원)',
  SHEET_CAPPLAN:  '자본계획'
};

// 열 번호를 코드 여기저기 흩어 놓으면 반드시 어긋납니다 --
//   v1에서 실제로 비중(L)을 M으로, 신뢰도(N)를 O로 잘못 읽고 있었습니다.
//   그래서 v3은 **머리글 배열 하나에서 열 번호를 파생**시킵니다. 손으로 적는 숫자가 없습니다.
var HEAD_POS = ['티커', '보유수량', '평균단가(현지)', '평균단가', '취득원가', '실현손익',
                '수수료누계', '거래건수', '현재가(현지)', '가격출처', '적용환율',
                '평가금액', '미실현손익', '수익률%', '비중%', '투자점수', '신뢰도', '경고'];
var COL = {};
for (var _i = 0; _i < HEAD_POS.length; _i++) COL[HEAD_POS[_i]] = _i;

var HEAD_TX = ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'];
// 원장과 같은 대우 -- append-only, 사용자 소유. 파이프라인은 이 시트를 절대 지우지 않고
//   내보낸 CSV(feedback_export.csv)를 읽어 다음 재채점 때 참고만 한다 -- 자동으로 점수를
//   바꾸지 않는다(온톨로지.md "피드백은 왜 점수를 자동으로 바꾸지 않는가" 참고).
var HEAD_FEEDBACK = ['일자', '티커', '의견'];
var HEAD_HIST = ['일자', 'NAV', '현금', '종목수', '최대비중%', '외부현금흐름',
                 '일간수익률%', '누적지수', '최고점', '드로다운%'];

// 지표 CSV가 반드시 가지고 있어야 하는 열. **덮어쓰기 전에** 확인합니다 --
// 확인을 나중에 하면 이미 옛 지표는 사라진 뒤입니다.
var REQUIRED_METRIC_COLS = ['티커', '종목명', '구글심볼', '기준종가', '가격일',
                            '투자점수', '판정', '건전성등급', '신뢰도', '거래비용bp'];

function onOpen() {
  SpreadsheetApp.getUi().createMenu('포트폴리오')
    .addItem('① 지표 새로고침 (Drive CSV)', 'refreshMetrics')
    .addItem('② 시세 새로고침 (실시간)', 'refreshPrices')
    .addItem('③ 원장 -> 보유현황', 'rebuildPositions')
    .addItem('④ 평가-비중-NAV', 'computeValuation')
    .addItem('⑤ 검증', 'runChecks')
    .addSeparator()
    .addItem('전체 순서대로 실행', 'runAll')
    .addItem('가격만 새로고침 (빠름)', 'refreshPricesAndRevalue')
    .addItem('전부 실행 (①~⑤ + 아래 브리프·분석 묶음)', 'runAllIncludingBrief')
    .addSeparator()
    // ★ v5.5 -- 아래 아홉 개를 한 번에 도는 항목을 묶음 맨 앞에 둡니다. 개별 항목도 그대로
    //   남깁니다(한 단계만 다시 돌리고 싶을 때가 있으므로). 「유니버스밖 종목 정리」는
    //   묶음에 안 들어갑니다 -- runBriefAll 주석 참고.
    .addItem('▶ 브리프·분석 전체 실행 (아래 9개를 순서대로)', 'runBriefAll')
    .addItem('NAV 스냅샷 기록', 'snapshotNav')
    .addItem('리스크 지표 (변동성-샤프-소르티노-구간MDD)', 'buildRiskMetrics')
    .addItem('기여도 상위-하위 5종목 (누적, ARK 리포트 스타일)', 'buildContribution')
    .addItem('리밸런싱 계산 (바구니별 요약 포함)', 'computeRebalancing')
    // ★ 2026-09-11 신설 -- 절대금액 자본계획. 리밸런싱 계산 끝에서 같이 갱신되지만 단독으로도 돌린다.
    .addItem('자본계획 (목표투자금액 대비 집행률 -- "전략"의 목표투자금액(원) 기준)', 'computeCapitalPlan')
    .addItem('전략에 목표투자금액(원) 열 추가 (최초 1회)', 'addCapitalPlanColumn')
    .addItem('지역배분 (현재 vs 목표·장기, "전략" 시트 지역 태깅 필요)', 'computeRegionAllocation')
    .addItem('바구니 시각화 (원형-막대 차트)', 'buildBasketCharts')
    .addItem('바구니매핑 표 (종목/종목명/목표비중% - 3열 배치, 목표비중 입력)', 'buildBasketMapping')
    .addItem('유니버스밖 종목 정리 ("전략"에만 남은 대체 전 티커, 확인 후에만 삭제)', 'cleanupOrphanTickers')
    .addItem('Shin Invest 보드 (바구니 우선순위-종목 성격표)', 'buildShinInvestBoard')
    .addSeparator()
    .addItem('관심종목 새로고침 (가격전용, 별도 시트)', 'refreshWatchlist')
    .addSeparator()
    .addItem('⑥ 피드백 내보내기 (Drive로 쓰기)', 'exportFeedback_')
    .addSeparator()
    // ★ 2026-09-11 신설 -- 원장 입력 다이얼로그. 계산은 새로 안 만든다(③ 원장 -> 보유현황을
    //   그대로 호출) -- 평단가를 암산해 셀에 옮겨 적다가 나는 실수만 줄이는 입력 보조다.
    .addItem('원장에 거래 기록 (다이얼로그)', 'showLedgerEntryDialog')
    .addSeparator()
    // ★ 2026-09-11 신설 -- 경고(④ 평가-비중-NAV의 「경고」 열) 즉시 이메일 알림. 새로
    //   생기거나 바뀐 경고만 메일로 민다 -- 자동 매도는 안 한다. checkAndEmailWarnings는
    //   getUi()를 부르지 않으므로 이 메뉴로 눌러도, 아래 트리거로 자동 실행해도 동일하게
    //   안전하다(수동 실행 자체가 테스트).
    .addItem('⑦ 경고 지금 확인 (새 경고 있으면 메일 발송)', 'checkAndEmailWarnings')
    .addItem('경고 자동 알림 설정 (' + CFG.ALERT_CHECK_INTERVAL_HOURS + '시간마다 · 평일만)',
             'setupWarningEmailTrigger')
    .addItem('경고 자동 알림 해제', 'removeWarningEmailTrigger')
    .addItem('경고 자동 알림 상태', 'listWarningEmailTriggers')
    .addToUi();
}

/** 전체 실행. 지표는 파일이 바뀔 때만 움직이므로 매번 다시 읽어도 손해는 없습니다. */
function runAll() {
  refreshMetrics(); refreshPrices(); rebuildPositions(); computeValuation(); runChecks();
}

/**
 * 사용자가 하루에 몇 번씩 누르게 될 버튼입니다.
 *   지표는 건드리지 않고 **가격만** 새로 가져와 다시 평가합니다.
 *   이것이 v2에서 불가능했던 동작입니다.
 */
function refreshPricesAndRevalue() {
  refreshPrices(); computeValuation(); runChecks();
}

// * 2026-09-08 (v5.6) -- 시간 트리거를 여기에 걸어도 브리프까지 갱신되게 runAllIncludingBrief를 부른다
//   (그쪽 runBriefAll이 snapshotNav를 포함한다). 예전엔 runAll+snapshotNav뿐이라 리스크·기여도·
//   바구니차트가 트리거로는 영영 안 돌았다 -- v5.5 ①에서 메뉴에 대해 발견한 것과 같은 병.
function dailySnapshot() { runAllIncludingBrief(); }

/**
 * v5.5 신설 -- 메뉴 아래쪽 묶음(브리프·분석 9개)을 **올바른 순서로 한 번에** 돌립니다.
 *
 * ★ 왜 필요했나 -- 「전체 순서대로 실행」(runAll)은 ①~⑤만 돕니다. 그 다섯은 전부 메인
 *   스프레드시트에만 씁니다. "포트폴리오 브리프" 스프레드시트(CFG.BRIEF_SS_ID)의 여섯 탭
 *   -- NAV이력·리스크지표·기여도·바구니차트·Shin Invest·관심종목(가격전용) -- 은 아래
 *   묶음의 항목을 **하나하나 눌러야만** 갱신됩니다. 그래서 ①~⑤만 돌려 온 동안 브리프
 *   스프레드시트는 조용히 옛 상태로 남아 있었습니다. 이 함수가 그 아홉을 한 번에 돕니다.
 *
 * ★ 순서에 이유가 있습니다(알파벳순도, 메뉴 순서도 아닙니다):
 *     · 관심종목 새로고침이 맨 앞 -- 바구니 데이터(basketMap_)의 원천 중 하나이고,
 *       Drive를 읽는 유일한 단계라 여기서 실패하면 뒤가 무슨 값을 쓰는지 알 수 있습니다.
 *     · NAV 스냅샷 → 리스크 지표 -- 리스크는 "NAV이력" 두 행 이상을 읽습니다. 뒤집으면
 *       오늘 행이 아직 없어서 실패합니다.
 *     · 리밸런싱 계산 → 바구니 시각화 -- 차트는 리밸런싱이 만드는 "바구니현황"을 읽습니다.
 *
 * ★ 「유니버스밖 종목 정리」(cleanupOrphanTickers)는 **일부러 뺐습니다.** 그건 사람이
 *   대화상자에서 "예"를 눌러야만 "전략" 시트의 행을 지우는 opt-in 기능입니다. 일괄 실행에
 *   넣으면 (a) 대화상자가 배치를 멈춰 세우고 (b) 무엇보다 "사용자 소유 행은 어떤 경우에도
 *   지우지 않는다"는 원칙이 한 번의 클릭 뒤로 숨어 버립니다. 지우는 일은 계속 따로 누릅니다.
 *
 * ★ 한 단계가 실패해도 멈추지 않고 나머지를 돕니다. 다만 **조용히 넘어가지 않습니다** --
 *   실패한 단계는 감사로그에 개별 NG로 남고, 끝나고 뜨는 요약창이 무엇이 왜 실패했는지
 *   그대로 보여 줍니다. (성공한 단계까지 예외로 되돌리지는 않습니다 -- 그것들은 실제로
 *   성공했으므로.) 전부 성공하면 성공만 적습니다.
 */
function runBriefAll() {
  var STEPS = [
    { name: '관심종목 새로고침', fn: refreshWatchlist },
    { name: 'NAV 스냅샷 기록',   fn: snapshotNav },
    { name: '리스크 지표',       fn: buildRiskMetrics },
    { name: '기여도',            fn: buildContribution },
    { name: '리밸런싱 계산',     fn: computeRebalancing },
    { name: '지역배분',          fn: computeRegionAllocation },
    { name: '바구니 시각화',     fn: buildBasketCharts },
    { name: '바구니매핑 표',     fn: buildBasketMapping },
    { name: 'Shin Invest 보드',  fn: buildShinInvestBoard }
  ];

  var okNames = [], bad = [];
  for (var i = 0; i < STEPS.length; i++) {
    try {
      STEPS[i].fn();
      okNames.push(STEPS[i].name);
    } catch (e) {
      var msg = (e && e.message) ? e.message : String(e);
      bad.push({ name: STEPS[i].name, msg: msg });
      audit_('runBriefAll/' + STEPS[i].name, 'NG', msg);
    }
  }

  var summary = '성공 ' + okNames.length + ' / ' + STEPS.length +
    (bad.length ? ' · 실패 ' + bad.length + ': ' +
      bad.map(function (b) { return b.name; }).join(', ') : '');
  audit_('runBriefAll', bad.length ? 'NG' : 'OK', summary);

  // 시간 트리거로 돌면 UI가 없습니다. 그때는 감사로그만 남기고 조용히 끝냅니다
  // (알림을 못 띄우는 것이지 실패를 숨기는 게 아닙니다 -- 위 audit_에 이미 남았습니다).
  try {
    var ui = SpreadsheetApp.getUi();
    var body = '성공 ' + okNames.length + '건\n  · ' + (okNames.join('\n  · ') || '(없음)');
    if (bad.length) {
      body += '\n\n실패 ' + bad.length + '건 -- 아래 이유를 보고 그 항목만 따로 눌러 주세요.\n';
      body += bad.map(function (b) { return '  ✗ ' + b.name + '\n      ' + b.msg; }).join('\n');
      body += '\n\n(실패한 단계는 아무것도 덮어쓰지 않았습니다. 감사로그에도 남았습니다.)';
    }
    ui.alert(bad.length ? '브리프·분석 전체 실행 -- ' + bad.length + '건 실패' : '브리프·분석 전체 실행 완료',
      body, ui.ButtonSet.OK);
  } catch (uiErr) { /* UI 없는 실행 경로 -- 감사로그로 충분하다 */ }
}

/**
 * v5.5 신설 -- ①~⑤와 브리프·분석 묶음을 이어서 전부 돕니다.
 * 앞의 runAll이 예외로 죽으면 브리프는 시작하지 않습니다 -- ①~⑤가 만드는 보유현황·NAV가
 * 뒤 단계 전부의 입력이라, 그게 없는 상태로 브리프를 돌리면 아홉 개가 나란히 실패합니다.
 */
function runAllIncludingBrief() {
  runAll();
  runBriefAll();
}

// ========================================== 유틸
function ss_() { return SpreadsheetApp.getActiveSpreadsheet(); }

// * 2026-09-03 신설 -- "브리프" 스프레드시트(주간/월간 추세 전용, 메인과 분리된 별도 파일).
//   CFG.BRIEF_SS_ID가 비어 있으면 명확한 에러로 죽는다 -- ID를 안 채운 채 조용히 메인에
//   쓰면(=ss_()로 폴백하면) "분리했다고 생각했는데 사실 메인에 계속 쌓이고 있었다"는, 알아채기
//   가장 어려운 종류의 사고가 난다. 캐시(_briefSsCache)는 같은 실행 안에서 openById를
//   여러 번 안 부르기 위한 것뿐 -- 실행마다 새로 연다(전역 상태를 실행 간에 안 들고 간다).
var _briefSsCache = null;
function briefSs_() {
  if (_briefSsCache) return _briefSsCache;
  if (!CFG.BRIEF_SS_ID) {
    throw new Error('CFG.BRIEF_SS_ID가 비어 있습니다. "포트폴리오 브리프" 스프레드시트의 File ID를 ' +
      'CFG.BRIEF_SS_ID에 채우세요 (URL의 /d/와 /edit 사이 문자열).');
  }
  _briefSsCache = SpreadsheetApp.openById(CFG.BRIEF_SS_ID);
  return _briefSsCache;
}

// targetSs를 생략하면 메인(활성) 스프레드시트, 넘기면(예: briefSs_()) 그쪽에 시트를 만들거나 찾는다.
// 기존 호출부(sheet_(name, headers))는 그대로 메인을 가리키므로 하나도 안 바뀐다 -- 이 함수를
// 쓰던 다른 모든 곳(지표·시세·원장 등)에 영향이 없다.
function sheet_(name, headers, targetSs) {
  var tss = targetSs || ss_();
  var s = tss.getSheetByName(name);
  if (!s) {
    s = tss.insertSheet(name);
    if (headers) {
      s.getRange(1, 1, 1, headers.length).setValues([headers]).setFontWeight('bold');
      s.setFrozenRows(1);
    }
  }
  return s;
}

function need_(name, step, targetSs) {
  var tss = targetSs || ss_();
  var s = tss.getSheetByName(name);
  if (!s) throw new Error('"' + name + '" 시트가 없습니다. ' + step + ' 을(를) 먼저 실행하세요.');
  return s;
}

function ymd_(d) {
  return Utilities.formatDate(d, ss_().getSpreadsheetTimeZone(), 'yyyy-MM-dd');
}
function stamp_(d) {
  return Utilities.formatDate(d, ss_().getSpreadsheetTimeZone(), 'yyyy-MM-dd HH:mm');
}

/** 라벨로 셀을 찾습니다. "AC4를 읽어라" 같은 하드코딩은 열이 하나만 밀려도 조용히 틀립니다. */
function labeled_(sheet, label, scanRows, scanCols) {
  var v = sheet.getRange(1, 1, Math.min(scanRows || 2, sheet.getMaxRows()),
                         Math.min(scanCols || 14, sheet.getMaxColumns())).getValues();
  for (var r = 0; r < v.length; r++)
    for (var c = 0; c < v[r].length - 1; c++)
      if (String(v[r][c]).trim() === label) return v[r][c + 1];
  return null;
}

function audit_(fn, result, detail) {
  var s = sheet_(CFG.SHEET_AUDIT, ['시각', '함수', '결과', '상세']);
  s.appendRow([stamp_(new Date()), fn, result, String(detail || '').slice(0, 400)]);
  if (s.getLastRow() > 2000) s.deleteRows(2, 500);   // 무한히 자라지 않게
}

// ============================== 순수 계산부 ==============================
// 아래 블록은 SpreadsheetApp을 전혀 쓰지 않습니다. 값만 받아 값만 돌려줍니다.
//   그래야 **시트 밖에서 숫자를 검증**할 수 있습니다. 실제로 node로 돌려 확인했습니다.
// ==PURE-START==

function num_(v) {
  if (v === '' || v === null || v === undefined) return null;
  if (v instanceof Date) return null;
  var n = Number(String(v).replace(/,/g, '').replace(/\s/g, ''));
  return (isNaN(n) || !isFinite(n)) ? null : n;
}

/** 절대-상대 허용오차를 함께 씁니다. 부동소수 오차를 오류로 세지 않기 위해서입니다. */
function near_(a, b, tolAbs, tolRel) {
  if (a === null || b === null || a === undefined || b === undefined) return false;
  var ta = (tolAbs === undefined) ? CFG.TOL_ABS : tolAbs;
  var tr = (tolRel === undefined) ? CFG.TOL_REL : tolRel;
  return Math.abs(a - b) <= Math.max(ta, tr * Math.max(Math.abs(a), Math.abs(b)));
}

var KIND = {
  '매수': 'BUY', 'BUY': 'BUY', 'B': 'BUY',
  '매도': 'SELL', 'SELL': 'SELL', 'S': 'SELL',
  '입금': 'DEP', 'DEPOSIT': 'DEP',
  '출금': 'WD', 'WITHDRAW': 'WD',
  '배당': 'DIV', 'DIVIDEND': 'DIV',
  '이자': 'INT', 'INTEREST': 'INT',
  '기타비용': 'FEE', 'FEE': 'FEE'
};
var CASH_KINDS = { DEP: 1, WD: -1, DIV: 1, INT: 1, FEE: -1 };
var EXTERNAL_KINDS = { DEP: 1, WD: -1 };   // * 성과 계산에서 **빼야 하는** 흐름

/**
 * 원장을 접어 포지션과 현금을 만듭니다.
 *
 * -- 왜 현금을 원장에서 계산하는가
 * v2는 현금을 사람이 셀에 적었습니다. 그러면 매수를 적고 현금을 안 고치는 순간
 * NAV가 조용히 틀립니다. **현금은 거래의 결과이지 입력이 아닙니다.**
 * 사람이 적는 것은 "원장 시작 시점의 잔고" 하나뿐입니다.
 *
 * -- 왜 환율을 거래마다 고정하는가
 * 취득원가는 **살 때의 환율**로 굳습니다. 오늘 환율로 과거 매수를 다시 계산하면
 * 환차손익이 취득원가에 섞여 들어가 실현손익이 틀립니다.
 * 평가금액만 **오늘 환율**을 씁니다.
 *
 * -- 평균단가는 이동평균법
 * 매도 시 평단은 그대로 두고 실현손익만 인식합니다. 선입선출이 필요하면 여기를
 * 고치면 되는데, **세금 신고 기준과 맞추는 것**이 중요합니다.
 *
 * @param rows [{row,date,id,kind,ticker,qty,price,fee,fx}]
 * @param openingCash 원장 이전의 시작 현금 (기준통화)
 */
function foldLedger_(rows, openingCash) {
  var pos = {}, errs = [], warns = [], seen = {};
  var cash = openingCash || 0;
  var flows = {};              // 일자 -> 외부 순유입 (기준통화)
  var cashEvents = 0;

  for (var i = 0; i < rows.length; i++) {
    var r = rows[i], tag = '행 ' + r.row + ': ';
    var kind = KIND[String(r.kind || '').trim().toUpperCase()] ||
               KIND[String(r.kind || '').trim()];
    if (!kind) { errs.push(tag + '구분이 매수/매도/입금/출금/배당/이자/기타비용 중 하나가 아님 («' + r.kind + '»)'); continue; }

    // * 거래ID 중복 -- 같은 거래를 두 번 적는 사고는 조용히 지나가면 영원히 안 보입니다.
    var id = String(r.id || '').trim();
    if (id) {
      if (seen[id]) { errs.push(tag + '거래ID 중복 (' + id + ', 먼저 나온 행 ' + seen[id] + ')'); continue; }
      seen[id] = r.row;
    } else {
      warns.push(tag + '거래ID 없음 -- 중복 입력을 잡을 수 없습니다');
    }

    var fx = (r.fx === null || r.fx === undefined || r.fx === '') ? 1 : r.fx;
    if (!(fx > 0)) { errs.push(tag + '거래환율이 양수가 아님'); continue; }

    if (CASH_KINDS[kind]) {
      // 현금 이벤트: 금액은 **단가 칸**에 적습니다. 수량 칸은 비워 둡니다.
      var amt = r.price;
      if (amt === null) { errs.push(tag + kind + '는 금액을 "단가" 칸에 적어야 합니다'); continue; }
      if (!(amt > 0)) { errs.push(tag + '금액은 양수로 적습니다 (방향은 구분이 정합니다)'); continue; }
      if (r.qty !== null) warns.push(tag + '현금 이벤트의 "수량"은 무시됩니다');
      cash += CASH_KINDS[kind] * amt * fx;
      cashEvents++;
      if (EXTERNAL_KINDS[kind]) {
        flows[r.date] = (flows[r.date] || 0) + EXTERNAL_KINDS[kind] * amt * fx;
      }
      continue;
    }

    var t = String(r.ticker || '').trim().toUpperCase();
    if (!t) { errs.push(tag + '티커 없음'); continue; }
    if (r.qty === null || r.price === null) { errs.push(tag + '수량/단가 없음'); continue; }
    if (!(r.qty > 0) || !(r.price > 0)) { errs.push(tag + '수량-단가는 양수로 적습니다 (매도도 양수)'); continue; }
    var fee = r.fee || 0;
    if (fee < 0) { errs.push(tag + '수수료가 음수'); continue; }

    if (!pos[t]) pos[t] = { qty: 0, costLocal: 0, costBase: 0, realized: 0, fees: 0, n: 0 };
    var P = pos[t];
    P.n++; P.fees += fee * fx;

    if (kind === 'BUY') {
      P.qty += r.qty;
      P.costLocal += r.qty * r.price + fee;
      P.costBase += (r.qty * r.price + fee) * fx;      // * 거래 시점 환율로 굳는다
      cash -= (r.qty * r.price + fee) * fx;
    } else {
      if (r.qty > P.qty + 1e-9) { errs.push(tag + t + ' 보유수량(' + P.qty + ')보다 많이 매도'); continue; }
      var avgL = P.qty > 0 ? P.costLocal / P.qty : 0;
      var avgB = P.qty > 0 ? P.costBase / P.qty : 0;
      P.realized += (r.qty * r.price * fx - fee * fx) - avgB * r.qty;
      P.costLocal -= avgL * r.qty;
      P.costBase -= avgB * r.qty;
      P.qty -= r.qty;
      cash += (r.qty * r.price - fee) * fx;
      if (P.qty < 1e-9) { P.qty = 0; P.costLocal = 0; P.costBase = 0; }
    }
  }
  return { pos: pos, cash: cash, errs: errs, warns: warns, flows: flows, cashEvents: cashEvents };
}

/**
 * 가격 하나를 정합니다. **여기서 0을 돌려주면 안 됩니다.**
 * 값이 없는 것과 0원은 다릅니다. 0으로 떨어지면 평가금액이 조용히 0이 되고,
 * 그건 "손실 100%"와 화면상 구별되지 않습니다.
 */
function resolvePrice_(live, csv, csvDate) {
  if (live !== null && live !== undefined && live > 0 && isFinite(live))
    return { price: live, src: '실시간', ok: true };
  if (csv !== null && csv !== undefined && csv > 0 && isFinite(csv))
    return { price: csv, src: 'CSV ' + (csvDate || ''), ok: true, fallback: true };
  return { price: null, src: '없음', ok: false };
}

/**
 * resolvePrice_의 3단계 확장판입니다 -- GitHub Actions가 매일 갱신하는
 * ops/prices/daily_prices.csv(fetchGithubDailyPrices_ 참고)를 실시간과 CSV
 * 기준종가 사이의 중간 단계로 끼워 넣습니다: 실시간 > GitHub 일일갱신 > CSV
 * 기준종가. resolvePrice_ 자신은 그대로 두고(다른 호출부에 영향 없음),
 * computeValuation()에서만 이걸로 바꿔 씁니다. 여기서도 0을 돌려주면 안 되는
 * 원칙은 동일합니다.
 */
function resolvePriceWithGithubTier_(live, github, csv, csvDate) {
  if (live !== null && live !== undefined && live > 0 && isFinite(live))
    return { price: live, src: '실시간', ok: true };
  if (github && github.close > 0 && !github.staleFromGithub)
    return { price: github.close, src: 'GitHub ' + github.date, ok: true, fallback: true };
  if (csv !== null && csv !== undefined && csv > 0 && isFinite(csv))
    return { price: csv, src: 'CSV ' + (csvDate || ''), ok: true, fallback: true };
  if (github && github.close > 0)
    // GitHub 쪽 값이 오래됐다는 표시(stale)가 있어도, 아예 없는 것보다는 낫습니다.
    return { price: github.close, src: 'GitHub(stale) ' + github.date, ok: true, fallback: true };
  return { price: null, src: '없음', ok: false };
}

/**
 * 외부현금흐름을 제거한 일간수익률.
 * 입금 100만원을 수익으로 세면 그날 수익률이 폭발합니다 -- 성과가 아니라 이체입니다.
 * 흐름은 **기말 발생**으로 봅니다(분모에 넣지 않음). 하루 단위에서는 차이가 작고,
 * 가정을 적어 두는 편이 정확한 척하는 것보다 낫습니다.
 */
function dailyReturn_(navPrev, navNow, externalFlow) {
  if (navPrev === null || navPrev === undefined || !(navPrev > 0)) return null;
  return (navNow - navPrev - (externalFlow || 0)) / navPrev;
}

/** 누적지수-최고점-드로다운. 지수는 수익률의 곱이므로 입출금에 오염되지 않습니다. */
function drawdownSeries_(returns) {
  var idx = 1, hwm = 1, out = [];
  for (var i = 0; i < returns.length; i++) {
    var r = returns[i];
    if (r !== null && r !== undefined) idx = idx * (1 + r);
    if (idx > hwm) hwm = idx;
    out.push({ idx: idx, hwm: hwm, dd: hwm > 0 ? idx / hwm - 1 : 0 });
  }
  return out;
}

/**
 * 연율화 변동성-샤프-소르티노-구간 최대낙폭. **새 데이터를 만들지 않습니다** --
 * 이미 "NAV이력"에 쌓인 일간수익률(외부현금흐름 제거된 값, dailyReturn_ 산출물)만 씁니다.
 * MDD는 drawdownSeries_를 그대로 재사용합니다 -- 리밸런싱-차트와 같은 원칙(계산은 한 곳에서만).
 *
 * 표본이 2개 미만이면 표준편차를 정의할 수 없으므로 전부 null을 돌려줍니다 --
 *   0이나 임의값으로 지어내지 않습니다(이 프로젝트 전체의 원칙과 같습니다).
 * 표본분산(n−1)을 씁니다. 포트폴리오는 관측치 전체가 아니라 표본이기 때문입니다.
 * 연율화 계수(252 영업일)와 무위험수익률(기본 0 가정)은 **가정**입니다 -- CFG에서 바꿀 수
 *   있고, 화면 각주에 그 가정을 그대로 적습니다. 가정을 감추는 것과 적어 두는 것은 다릅니다.
 */
function riskMetrics_(returns, tradingDays, riskFreeAnnual) {
  var TD = tradingDays || 252;
  var rf = riskFreeAnnual || 0;
  var rs = returns.filter(function (r) { return r !== null && r !== undefined && isFinite(r); });
  var n = rs.length;
  if (n < 2) return { n: n, avgDaily: null, volAnnual: null, sharpeAnnual: null, sortinoAnnual: null, mdd: null };

  var mean = rs.reduce(function (a, b) { return a + b; }, 0) / n;
  var variance = rs.reduce(function (a, b) { return a + (b - mean) * (b - mean); }, 0) / (n - 1);
  var std = Math.sqrt(variance);

  var downside = rs.filter(function (r) { return r < 0; });
  var downVar = downside.length > 1
    ? downside.reduce(function (a, b) { return a + b * b; }, 0) / (downside.length - 1)
    : (downside.length === 1 ? downside[0] * downside[0] : 0);
  var downStd = Math.sqrt(downVar);

  var volAnnual = std * Math.sqrt(TD);
  var rfDaily = rf / TD;
  var sharpeAnnual = std > 0 ? ((mean - rfDaily) / std) * Math.sqrt(TD) : null;
  var sortinoAnnual = downStd > 0 ? ((mean - rfDaily) / downStd) * Math.sqrt(TD) : null;

  var dd = drawdownSeries_(rs);
  var mdd = dd.reduce(function (m, x) { return Math.min(m, x.dd); }, 0);

  return { n: n, avgDaily: mean, volAnnual: volAnnual, sharpeAnnual: sharpeAnnual,
           sortinoAnnual: sortinoAnnual, mdd: mdd };
}

/**
 * 포트폴리오 드로다운(%, 음수)을 네 구간(정상-주의-경고-심각)으로 나눕니다 -- **새 판단이
 * 아니라 이미 계산된 드로다운%(NAV이력)를 문턱값으로 다시 이름 붙인 것뿐**입니다.
 * characterOf_와 같은 원칙: 기존 값을 재분류할 뿐, 매매 지시를 만들지 않습니다.
 * 문턱값(-5/-15/-25)은 **관례적 가정**입니다 -- 시장 법칙이 아니라 이 표를 읽기 쉽게
 *   만드는 편의상의 경계선입니다. CFG로 옮기지 않은 건 자주 바뀔 값이 아니기 때문입니다.
 */
function riskRegimeOf_(mddPct) {
  if (mddPct === null || mddPct === undefined) return '판정불가(데이터없음)';
  if (mddPct > -5) return '정상';
  if (mddPct > -15) return '주의';
  if (mddPct > -25) return '경고';
  return '심각';
}

/**
 * 종목별 "기여도" -- ARK 분기 리포트의 Biggest Contributors/Detractors 표를 본뜬 것.
 * 기여도%p = (실현손익 + 미실현손익) ÷ NAV × 100 -- **이미 "보유현황"이 계산해 둔 실현손익-
 * 미실현손익을 더해서 NAV로 나눌 뿐**, 새로 계산하는 값이 없다(computeValuation과 같은 원칙:
 * 계산은 한 곳에서만).
 *
 * ARK 리포트처럼 "이번 분기" 구간으로 끊지 않는다 -- 종목별 과거 시점 가격을 저장해 두지
 *   않으므로 특정 과거 날짜의 평가액을 알 수 없다. 그래서 이건 **원장 시작(계좌 개설) 이후
 *   누적** 기여도다. 분기로 끊은 것처럼 보이게 지어내느니, 정직하게 누적이라고 부른다.
 * NAV가 유효하지 않으면(0 이하) 계산 자체가 무의미하므로 빈 결과를 돌려준다 -- 0으로
 *   나누거나 임의 값을 만들지 않는다.
 * 상위-하위 둘 다 오름차순으로 한 번만 정렬한 sorted 배열에서 앞/뒤로 자른다 -- 상위
 *   집계와 하위 집계가 서로 다른 정렬 로직을 쓰면 그 자체가 버그의 시작이다.
 */
function contributionTable_(positions, nav, topN) {
  var n = (topN === undefined || topN === null) ? 5 : topN;
  if (nav === null || nav === undefined || !(nav > 0)) return { rows: [], top: [], bottom: [] };

  var rows = positions.map(function (p) {
    var realized = (p.realized === null || p.realized === undefined) ? 0 : p.realized;
    var unrealized = (p.unrealized === null || p.unrealized === undefined) ? 0 : p.unrealized;
    var pnl = realized + unrealized;
    return { ticker: p.ticker, realized: realized, unrealized: unrealized, pnl: pnl,
             contributionPct: (pnl / nav) * 100 };
  });

  var sorted = rows.slice().sort(function (a, b) { return b.contributionPct - a.contributionPct; });
  var top = sorted.slice(0, Math.min(n, sorted.length));
  var bottom = sorted.slice(Math.max(0, sorted.length - n)).reverse();   // 최악부터
  return { rows: sorted, top: top, bottom: bottom };
}

/** 리밸런싱. 목표비중은 **퍼센트 단위 숫자**(12.5 = 12.5%)로 통일합니다. */
function rebalance_(rows, nav) {
  var out = [];
  for (var i = 0; i < rows.length; i++) {
    var r = rows[i];
    var band = (r.band === null || r.band === undefined) ? 0 : r.band;
    // * 감사에서 발견: 목표비중이 없는 행(보유 중인데 전략 시트에 안 적은 종목)을
    //   그냥 건너뛰면 호출부의 주석("추가만 합니다. 지우지 않습니다")과 실제 동작이
    //   어긋난다 -- 화면에서 그 종목이 통째로 사라져 버린다. 지우지 않고 "목표없음"으로
    //   표시만 한다.
    if (r.target === null || r.target === undefined) {
      out.push({ ticker: r.ticker, target: null, current: r.current, gap: null, band: band,
                 act: '목표없음', amount: null });
      continue;
    }
    var gap = (r.current === null ? null : r.current - r.target);
    out.push({
      ticker: r.ticker, target: r.target, current: r.current, gap: gap, band: band,
      act: gap === null ? '가격없음' : (Math.abs(gap) <= band ? '유지' : (gap > 0 ? '축소' : '확대')),
      amount: (gap === null || nav === null) ? null : -gap / 100 * nav
    });
  }
  return out;
}

/**
 * 종목의 "성격"을 판정 문구-건전성등급만으로 분류합니다 -- **새 판단을 만들지 않습니다.**
 * 이미 지표 시트에 있는(사람이 검증한) 판정-건전성등급을 다른 각도로 다시 보여줄 뿐입니다.
 *
 * 이건 매수 추천이 아닙니다. "장기"는 기존 판정이 안정적(중립~중립 상단)이고 건전성이
 *   A-B인 종목을, "공격적"은 기존 판정 자체가 이미 고위험/투기적으로 채점된 종목을
 *   다시 이름 붙인 것뿐입니다 -- 둘 다 화면에 이미 있던 값에서 기계적으로 파생됩니다.
 *   미채점이거나 애매한 종목은 억지로 양쪽에 넣지 않고 "관망" 세 번째 칸에 둡니다.
 */
function characterOf_(verdict, grade) {
  if (verdict === '고위험 투기' || verdict === '투기적') return '공격적(비주류)';
  if ((verdict === '중립 상단' || verdict === '중립') && (grade === 'A' || grade === 'B'))
    return '장기(마켓체인저 후보)';
  if (!verdict) return '분류불가(미채점)';
  return '관망';
}

/**
 * 매력도(2026-09-02 신설) -- 새 원점수가 아니다. 투자점수-판정-건전성등급-신뢰도-
 * 애널리스트여력을 규칙표로 조합한 **파생 등급**이다. 규칙표 원본은 온톨로지.md에 있고,
 * s9_sheet_export.py의 attractiveness_of()가 같은 표를 옮긴 동등 함수다 -- 표를 고치면
 * 둘 다 고칠 것. 매매기간성향(horizon)은 등급 계산에 섞지 않고 표시할 때만 괄호로 병기한다
 * (예: "B(장기보유형)") -- attractivenessLabel_() 참고.
 *
 * sheet_export.csv에 이미 계산된 '매력도' 열이 있으면 그 값을 그대로 쓰는 게 맞다 --
 *   이 함수는 그 열이 없는 구버전 CSV에 대한 **동일 규칙 재현**이자, 시트 안에서 다른
 *   값(예: 사용자가 새로고침 없이 확인하고 싶을 때)으로 재계산이 필요할 때를 위한 것이다.
 */
function attractivenessOf_(score, verdict, grade, confidence, upside) {
  var TIERS = ['D', 'C', 'B', 'A', 'S'];
  function step(tier, delta) {
    var i = TIERS.indexOf(tier) + delta;
    return TIERS[Math.max(0, Math.min(TIERS.length - 1, i))];
  }
  if (score === null || score === undefined || score === '') return '평가불가';
  var sc = Number(score), tier;
  if (sc >= 8.5) tier = 'S';
  else if (sc >= 7.0) tier = 'A';
  else if (sc >= 6.0) tier = 'B';
  else if (sc >= 5.0) tier = 'C';
  else tier = 'D';
  if (verdict === '고위험 투기' && TIERS.indexOf(tier) > TIERS.indexOf('C')) tier = 'C';
  var conf = (confidence === null || confidence === undefined || confidence === '') ? null : Number(confidence);
  if (conf !== null && conf < 0.5) tier = step(tier, -1);
  if (grade === 'D' || grade === 'F') tier = step(tier, -1);
  var up = (upside === null || upside === undefined || upside === '') ? null : Number(upside);
  if (up !== null) {
    if (up <= -20) tier = step(tier, -1);
    else if (up >= 30 && (conf === null || conf >= 0.5) && verdict !== '고위험 투기') tier = step(tier, +1);
  }
  return tier;
}

/** 매력도 + 매매기간성향을 화면 표시용 한 문자열로 합친다. 판단보류는 괄호를 생략한다. */
function attractivenessLabel_(tier, horizon) {
  if (!horizon || horizon === '판단보류') return tier;
  return tier + '(' + horizon + ')';
}

// 바구니매핑 표 레이아웃 상수 -- 한 줄에 바구니 몇 개(BMAP_BLOCKS_PER_ROW), 바구니 하나가
// 칸을 몇 개 쓰는지(BMAP_COLS_PER_BLOCK = 종목-종목명-목표비중%-여백), 줄과 줄 사이 빈 행
// 몇 개(BMAP_ROW_GAP). bmapGrid_/buildBasketMapping/onEdit이 전부 이 상수만 보고 계산하므로
// 배치를 바꾸고 싶으면(예: 한 줄에 4개로) 여기 숫자만 고치면 된다 -- 세 함수를 따로따로
// 손댈 필요가 없다.
var BMAP_BLOCKS_PER_ROW = 3;
var BMAP_COLS_PER_BLOCK = 4;
var BMAP_ROW_GAP = 2;

/**
 * 바구니매핑 표의 칸 배치를 계산합니다. 바구니마다 (종목-종목명-목표비중%) 세 칸 + 여백
 * 한 칸을 쓰고, BMAP_BLOCKS_PER_ROW개마다 다음 "줄"로 넘어갑니다(가로 한 줄로 계속
 * 늘어나던 예전 배치 대신 3개씩 묶어 아래로 접어 내려가는 격자 배치 -- 바구니가 늘어나도
 * 화면 가로 폭이 무한정 넓어지지 않습니다). 줄이 바뀌면 그 줄에서 가장 종목이 많은
 * 바구니 높이에 맞춰 다음 줄이 시작합니다. 티커->바구니 매핑(basketMap_())만 받아
 * 그룹핑-정렬-좌표 계산만 하는 순수 함수입니다 -- 시트를 직접 건드리지 않으므로
 * onEdit()에서도 매번 다시 불러 "지금 이 칸이 어느 바구니의 어느 줄인지"를 안전하게
 * 재확인할 수 있습니다(정적 열 패턴 추측이 아니라 이 함수가 유일한 정답 소스입니다).
 */
function bmapGrid_(basketMap) {
  var groups = {};
  Object.keys(basketMap).forEach(function (t) {
    var b = basketMap[t];
    if (!groups[b]) groups[b] = [];
    groups[b].push(t);
  });
  var names = Object.keys(groups).sort();
  names.forEach(function (b) { groups[b].sort(); });

  var out = [];
  var rowCursor = 1;
  for (var gi = 0; gi < names.length; gi += BMAP_BLOCKS_PER_ROW) {
    var rowNames = names.slice(gi, gi + BMAP_BLOCKS_PER_ROW);
    var maxN = rowNames.reduce(function (m, b) { return Math.max(m, groups[b].length); }, 0);
    var titleRow = rowCursor, headRow = rowCursor + 1, dataStartRow = rowCursor + 2;
    var sumRow = dataStartRow + maxN;
    rowNames.forEach(function (b, j) {
      var baseCol = j * BMAP_COLS_PER_BLOCK + 1;
      out.push({
        basket: b, tickers: groups[b],
        tickerCol: baseCol, nameCol: baseCol + 1, weightCol: baseCol + 2,
        titleRow: titleRow, headRow: headRow, dataStartRow: dataStartRow, sumRow: sumRow
      });
    });
    rowCursor = sumRow + 1 + BMAP_ROW_GAP;
  }
  return out;
}

/** 열 번호(1부터) -> A1 표기 문자. 바구니 합계 SUM 수식을 짤 때만 쓴다. */
function columnToLetter_(col) {
  var s = '';
  while (col > 0) {
    var rem = (col - 1) % 26;
    s = String.fromCharCode(65 + rem) + s;
    col = Math.floor((col - 1) / 26);
  }
  return s;
}

/**
 * 종가 배열에서 이동평균을 계산합니다(기본 50일). GOOGLEFINANCE 히스토리를 실제로
 * 가져오는 부분(fetchCloses_, SpreadsheetApp 필요)과 분리해 시트 밖에서(node) 검증합니다
 * -- resolvePrice_처럼 여기도 **0으로 지어내지 않습니다**: closes가 비어 있으면(조회 실패-
 * 미지원 거래소) ok:false만 돌려주고 ma는 null입니다.
 * 이 함수는 어느 거래소가 되고 안 되고를 판단하지 않습니다 -- 받은 배열이 비어 있으면
 *   그대로 실패를 돌려줄 뿐입니다. TSE(도쿄)는 실시간가 기준으로 GOOGLEFINANCE 미지원이
 *   이미 확인됐지만(9/1 조사) 히스토리 함수도 똑같이 막히는지는 이번 세션에서 실측하지
 *   못했고, KRX/KOSDAQ은 실시간가-히스토리 둘 다 확인 전입니다 -- 그래서 여기서 어느 쪽으로도
 *   단정하지 않고, fetchCloses_가 실제로 받아온 값만 놓고 판단합니다.
 */
function ma50_(closes, window) {
  var w = window || 50;
  var valid = (closes || []).filter(function (v) {
    return typeof v === 'number' && isFinite(v) && v > 0;
  });
  if (valid.length === 0) return { ok: false, ma: null, n: 0 };
  var last = valid.slice(-w);
  var avg = last.reduce(function (a, b) { return a + b; }, 0) / last.length;
  return { ok: true, ma: avg, n: last.length };
}

/**
 * 현재가가 50일선 대비 몇 % 위/아래인지. 대시보드 인덱스 표의 "50일선" 열(ST 배열의
 * mo 필드)과 **같은 정의**를 씁니다 -- (가격/50일선-1)×100. 정의가 갈리면 같은 이름의
 * 열인데 화면마다 뜻이 달라지는 문제가 생깁니다.
 */
function momentumVsMa50_(price, ma) {
  if (price === null || price === undefined || !(price > 0)) return null;
  if (ma === null || ma === undefined || !(ma > 0)) return null;
  return Math.round((price / ma - 1) * 1000) / 10;   // 소수 첫째자리 %
}

/**
 * 절대금액 자본계획 (2026-09-11 신설) -- "계획한 자본을 얼마나 집행했는가".
 *
 * 리밸런싱(rebalance_)은 NAV 대비 **비중%**를 보지만, 계좌가 대부분 현금인 구축 초기에는
 *   모든 종목이 "확대"로 나와 정보가 없다. 이 함수는 사람이 "전략"에 적은 **목표투자금액(원)**
 *   과 보유현황의 **취득원가**(거래 시점 환율로 굳은 값 -- 오늘 환율로 다시 계산하지 않는다)를
 *   빼고 나눌 뿐이다. 새 판단·임계값이 없다:
 *     계획없음  = 목표투자금액이 비었거나 0 이하 (0은 "지금은 자본 안 붙임"이라는 사람의 뜻)
 *     미집행    = 계획은 있는데 취득원가 0
 *     집행중    = 0 < 취득원가 < 계획
 *     계획도달  = 취득원가 >= 계획 (초과분은 부족금액이 음수로 그대로 보인다)
 *   "남은 집행액"은 부족금액 > 0인 것만 더한다(초과분으로 상쇄하지 않는다 -- 다른 종목의
 *   초과가 이 종목의 부족을 메워 주지 않기 때문).
 *
 * @param rows [{ticker, plan(원|null), invested(원|null), style}]
 * @param cash 현금(원장계산, 원) 또는 null
 */
function capitalPlan_(rows, cash) {
  var out = [], byStyle = {};
  var T = { plan: 0, invested: 0, remaining: 0, over: 0, unplannedInvested: 0,
            nPlanned: 0, nNoPlan: 0, nUnstarted: 0, nInProgress: 0, nReached: 0 };
  for (var i = 0; i < rows.length; i++) {
    var r = rows[i];
    var plan = (r.plan === null || r.plan === undefined || !(r.plan > 0)) ? null : r.plan;
    var inv = (r.invested === null || r.invested === undefined) ? 0 : r.invested;
    var style = r.style || '(투자스타일 미태깅)';
    var o = { ticker: r.ticker, style: style, plan: plan, invested: inv, gap: null, pct: null, state: '' };
    if (plan === null) {
      o.state = '계획없음';
      T.nNoPlan++;
      if (inv > 0) T.unplannedInvested += inv;
    } else {
      o.gap = plan - inv;
      o.pct = Math.round(inv / plan * 1000) / 10;
      o.state = inv <= 0 ? '미집행' : (inv < plan ? '집행중' : '계획도달');
      T.nPlanned++;
      T.plan += plan; T.invested += inv;
      if (o.gap > 0) T.remaining += o.gap; else T.over += -o.gap;
      if (o.state === '미집행') T.nUnstarted++;
      else if (o.state === '집행중') T.nInProgress++;
      else T.nReached++;
      if (!byStyle[style]) byStyle[style] = { n: 0, plan: 0, invested: 0, remaining: 0 };
      byStyle[style].n++; byStyle[style].plan += plan; byStyle[style].invested += inv;
      if (o.gap > 0) byStyle[style].remaining += o.gap;
    }
    out.push(o);
  }
  // 정렬은 판단이 아니다 -- 남은 집행액이 큰 순으로 보여 주고(프로토타입의 "미달성 TOP"),
  //   계획없음은 맨 뒤에 둔다. 같은 값이면 티커 순으로 고정해 실행마다 순서가 안 흔들리게 한다.
  out.sort(function (a, b) {
    if ((a.gap === null) !== (b.gap === null)) return a.gap === null ? 1 : -1;
    if (a.gap !== null && b.gap !== null && a.gap !== b.gap) return b.gap - a.gap;
    return a.ticker < b.ticker ? -1 : (a.ticker > b.ticker ? 1 : 0);
  });
  Object.keys(byStyle).forEach(function (k) {
    var s = byStyle[k];
    s.pct = s.plan > 0 ? Math.round(s.invested / s.plan * 1000) / 10 : null;
  });
  T.pct = T.plan > 0 ? Math.round(T.invested / T.plan * 1000) / 10 : null;
  T.cash = (cash === null || cash === undefined) ? null : cash;
  T.cashMinusRemaining = T.cash === null ? null : T.cash - T.remaining;
  return { rows: out, byStyle: byStyle, total: T };
}
// ==PURE-END==

// ========================================== GitHub Actions 일일가격 브릿지 (Phase 10)
// multica-quant-ops 저장소의 refresh-daily-prices 워크플로가 매 영업일
// ops/prices/daily_prices.csv에 커밋하는 종가를, 실시간 조회와 CSV 기준종가
// 사이의 중간 단계로 끼워 넣습니다 (resolvePriceWithGithubTier_, 위 PURE 블록).
// 저장소가 공개(public)이므로 인증 없이 raw.githubusercontent.com에서 바로
// 읽습니다 -- 저장소가 비공개로 바뀌면 REQUIRES_AUTH를 true로 바꾸고
// 스크립트 속성(파일 > 프로젝트 속성 > 스크립트 속성)에 GITHUB_PAT를
// 추가하세요.
var GITHUB_PRICE_CSV_CONFIG = {
  RAW_URL: 'https://raw.githubusercontent.com/shinbuheon-prog/multica-quant-ops/main/ops/prices/daily_prices.csv',
  REQUIRES_AUTH: false,
};

/**
 * ops/prices/daily_prices.csv를 읽어
 * { 티커: { close, date, staleFromGithub, updatedAt } }로 파싱합니다.
 * 실패해도 절대 던지지 않고 빈 맵을 돌려줍니다 -- GitHub Actions가 잠깐
 * 멈추거나 ops/tickers.txt가 비어 있어도(무해한 무동작) 기존 갱신 흐름은
 * 깨지면 안 됩니다. 실패 사유는 Logger.log로 남깁니다.
 */
function fetchGithubDailyPrices_() {
  var headers = {};
  if (GITHUB_PRICE_CSV_CONFIG.REQUIRES_AUTH) {
    var pat = PropertiesService.getScriptProperties().getProperty('GITHUB_PAT');
    if (!pat) {
      // * 2026-09-08 (v5.6) -- Logger.log만 남기면 로그를 열어 보기 전엔 아무도 모른다. 감사로그에
      //   '주의'로 남긴다(동작은 그대로 -- 빈 맵을 돌려주고 CSV 기준종가로 내려간다).
      audit_('fetchGithubDailyPrices_', '주의', 'GITHUB_PAT 없음 -- GitHub 단계 건너뜀 (스크립트 속성에 PAT을 넣으면 켜집니다)');
      return {};
    }
    headers['Authorization'] = 'token ' + pat;
  }

  var response;
  try {
    response = UrlFetchApp.fetch(GITHUB_PRICE_CSV_CONFIG.RAW_URL, {
      headers: headers,
      muteHttpExceptions: true,
    });
  } catch (e) {
    audit_('fetchGithubDailyPrices_', '주의', 'fetch 실패 -- GitHub 단계 건너뜀: ' + e);
    return {};
  }

  if (response.getResponseCode() !== 200) {
    audit_('fetchGithubDailyPrices_', '주의', 'HTTP ' + response.getResponseCode() + ' -- GitHub 단계 건너뜀: ' +
      response.getContentText().slice(0, 120));
    return {};
  }

  var rows = Utilities.parseCsv(response.getContentText().replace(/^﻿/, ''));
  if (rows.length < 2) return {};

  var head = rows[0];
  var idx = {};
  for (var c = 0; c < head.length; c++) idx[String(head[c]).trim()] = c;
  var required = ['ticker', 'date', 'close', 'updated_at', 'stale'];
  for (var r = 0; r < required.length; r++) {
    if (!(required[r] in idx)) {
      Logger.log('fetchGithubDailyPrices_: ' + required[r] + ' 열이 없습니다 -- 스키마가 바뀌었나요?');
      return {};
    }
  }

  var out = {};
  for (var i = 1; i < rows.length; i++) {
    var row = rows[i];
    if (row.length < head.length) continue; // 꼬리 빈 행
    var ticker = String(row[idx['ticker']]).trim();
    if (!ticker) continue;
    var close = parseFloat(row[idx['close']]);
    if (!isFinite(close) || close <= 0) continue;
    out[ticker] = {
      close: close,
      date: String(row[idx['date']]).trim(),
      staleFromGithub: String(row[idx['stale']]).trim().toLowerCase() === 'true',
      updatedAt: String(row[idx['updated_at']]).trim(),
    };
  }
  return out;
}

// ========================================== ① 지표 새로고침 (파이프라인 시계)
/**
 * Drive의 sheet_export.csv를 읽어 "지표" 시트를 **통째로 덮어씁니다.**
 * 덧붙이지 않는 이유: 지표는 파이프라인이 소유하므로 옛 행이 살아남으면 유령 데이터입니다.
 *
 * 검증을 **덮어쓰기 전에** 합니다. 나중에 하면 이미 옛 지표는 사라진 뒤입니다.
 */
function refreshMetrics() {
  var file;
  if (CFG.EXPORT_FILE_ID) {
    file = DriveApp.getFileById(CFG.EXPORT_FILE_ID);
  } else {
    var files = DriveApp.getFilesByName(CFG.EXPORT_NAME), found = [];
    while (files.hasNext()) found.push(files.next());
    if (found.length === 0)
      throw new Error(CFG.EXPORT_NAME + ' 을(를) Drive에서 찾지 못했습니다. 먼저 업로드하세요.');
    // * 같은 이름 파일이 둘이면 **어느 쪽을 읽었는지 알 수 없습니다.** 조용히 하나 고르면 안 됩니다.
    if (found.length > 1)
      throw new Error(CFG.EXPORT_NAME + ' 이름의 파일이 ' + found.length + '개입니다. ' +
        '하나만 남기거나 CFG.EXPORT_FILE_ID에 File ID를 적으세요.');
    file = found[0];
  }

  // ﻿는 BOM입니다. 원본 문자를 그대로 적으면 편집기를 거치며 사라질 수 있어 코드로 씁니다.
  var csv = file.getBlob().getDataAsString('UTF-8').replace(/^﻿/, '');
  var rows = Utilities.parseCsv(csv);
  if (rows.length < 2) throw new Error('CSV에 데이터 행이 없습니다. (덮어쓰지 않았습니다)');

  var head = rows[0].map(function (h) { return String(h).trim(); });
  var W = head.length;
  var missing = REQUIRED_METRIC_COLS.filter(function (c) { return head.indexOf(c) < 0; });
  if (missing.length) {
    audit_('refreshMetrics', 'NG', '필수 열 누락: ' + missing.join(', '));
    throw new Error('CSV에 필수 열이 없습니다: ' + missing.join(', ') +
      '\n(덮어쓰지 않았습니다 -- 기존 지표는 그대로입니다)');
  }

  // * setValues는 **직사각형만** 받습니다. 한 행이라도 열 수가 다르면
  //   "The number of columns in the data does not match the number of columns in the range"로 죽습니다.
  //   파일이 개행으로 끝나면 parseCsv가 꼬리에 빈 행([""])을 붙일 수 있는데, 그게 정확히 이 경우입니다.
  //   Apps Script 문서에 보장된 동작이 아니므로 **양쪽 다 견디게** 만듭니다.
  var body = [], i, j;
  for (i = 1; i < rows.length; i++) {
    var r = rows[i], empty = true;
    for (j = 0; j < r.length; j++) if (String(r[j]).trim() !== '') { empty = false; break; }
    if (empty) continue;                       // 꼬리 빈 행 - 중간 빈 줄
    if (r.length > W)                          // 열이 더 많으면 자르지 않고 멈춥니다 -- 조용한 손실 금지
      throw new Error('CSV ' + (i + 1) + '행의 열 수(' + r.length + ')가 머리글(' + W + ')보다 많습니다.' +
        '\n(덮어쓰지 않았습니다)');
    var row = [];
    for (j = 0; j < W; j++) row.push(j < r.length ? r[j] : '');
    body.push(row);
  }
  if (!body.length) throw new Error('CSV에 실제 데이터 행이 없습니다. (덮어쓰지 않았습니다)');

  var ti = head.indexOf('티커'), dup = {}, dups = [];
  for (i = 0; i < body.length; i++) {
    var t = String(body[i][ti]).trim();
    if (!t) continue;
    if (dup[t]) dups.push(t); else dup[t] = 1;
  }
  if (dups.length) throw new Error('CSV에 티커가 중복입니다: ' + dups.slice(0, 5).join(', ') +
    '\n(덮어쓰지 않았습니다)');

  var out = [head].concat(body);
  var s = sheet_(CFG.SHEET_METRICS);
  s.clear();
  // * 이 시트의 크기는 **바깥 파일이 정합니다.** 새 시트의 기본은 1000행 × 26열이라,
  //   종목이나 열이 늘면 범위가 시트를 넘어 API가 그대로 죽습니다. 먼저 늘려 둡니다.
  if (W > s.getMaxColumns()) s.insertColumnsAfter(s.getMaxColumns(), W - s.getMaxColumns());
  if (out.length > s.getMaxRows()) s.insertRowsAfter(s.getMaxRows(), out.length - s.getMaxRows());
  s.getRange(1, 1, out.length, W).setValues(out);
  s.getRange(1, 1, 1, W).setFontWeight('bold');
  s.setFrozenRows(1);
  rows = out;                                   // 아래 행수 보고가 정리된 결과를 가리키게

  // * 2026-09-11 신설 -- 갱신 메커니즘 3단(자동·병목없음 / 자동·시세병목 / 사람 손)을 헤더
  //   색으로 표시한다. s.clear()가 서식까지 지웠으므로 데이터를 쓴 직후인 지금 다시 칠한다.
  //   실패해도 지표 갱신 자체는 이미 끝났으니 절대 여기서 죽지 않는다.
  try { applyMetricTierColors_(s, head); }
  catch (eTier) { audit_('applyMetricTierColors_', 'WARN', String(eTier)); }

  writeMeta_({ '지표 파일': file.getName(), '지표 파일 갱신': stamp_(file.getLastUpdated()),
               '지표 불러온 시각': stamp_(new Date()), '지표 행수': rows.length - 1 });
  audit_('refreshMetrics', 'OK', rows.length - 1 + '행');
  ss_().toast('지표 ' + (rows.length - 1) + '행 갱신 (파이프라인 시계)');
}

/**
 * 2026-09-11 신설 -- 「지표」 헤더 행(1행)을 갱신 메커니즘 3단으로 색칠한다.
 * 값은 절대 안 건드린다 -- 헤더 셀의 배경색·메모만 설정한다(표시만, 새 판단 아님).
 * 열 이름 사전이 sheet_export.csv(s9_sheet_export.py의 COLS)와 어긋나면 verify_pipeline.py
 * ㉞절이 잡는다 -- 이 함수 자체는 사전에 없는 헤더를 만나면 그냥 그 열만 건너뛴다(안 죽음).
 */
var METRIC_TIER_COLORS_ = {
  '자동_병목없음':   { bg: '#d9ead3', note: '자동 · 병목없음 -- 시세가 며칠 밀려도 이 열은 매 파이프라인 재실행마다 정확하다.' },
  '자동_시세병목':   { bg: '#fce8b2', note: '자동 · 시세/데이터수집 병목 -- 계산 로직은 자동이지만, 입력(시세·컨센서스)이 예약작업이 아니라 세션에서만 수집돼 정체될 수 있다.' },
  '사람손':         { bg: '#d9d2e9', note: '사람 손 -- 재채점·밸류에이션 워크북 편집·사람 소유 파일 갱신·외부 자료(ARK·NBIM) 재조회처럼 신부헌님이 직접 움직여야만 바뀐다.' }
};
var METRIC_TIER_MAP_ = {
  // 1단 -- 자동 · 병목없음
  '티커': '자동_병목없음', '종목명': '자동_병목없음', '섹터': '자동_병목없음', '바구니': '자동_병목없음',
  '구글심볼': '자동_병목없음', '공시신호': '자동_병목없음', '건전성공란사유': '자동_병목없음',
  '밸류신선도': '자동_병목없음', '최근공시일': '자동_병목없음', '재무경과일': '자동_병목없음',
  '거래비용bp': '자동_병목없음', '감시시작': '자동_병목없음',
  // 2단 -- 자동 · 시세/데이터수집 병목
  '기준종가': '자동_시세병목', '가격일': '자동_시세병목', '50일선': '자동_시세병목',
  '50일선괴리': '자동_시세병목', '수정주가': '자동_시세병목', '가격관측치': '자동_시세병목',
  '신뢰도': '자동_시세병목', '매매기간성향': '자동_시세병목', '주간관측': '자동_시세병목',
  '최근변화': '자동_시세병목', '예측정확도': '자동_시세병목', '재빌드대기': '자동_시세병목',
  '코어게이트': '자동_시세병목', '현재가여력': '자동_시세병목', '기준가괴리': '자동_시세병목',
  '컨센서스괴리': '자동_시세병목',
  // 3단 -- 사람 손
  '판정': '사람손', '투자점수': '사람손', '매력도': '사람손', '건전성등급': '사람손',
  '건전성점수': '사람손', '핵심배수': '사람손', '채점일': '사람손', '목표주가': '사람손',
  '투자기간': '사람손', '논지': '사람손', '킬기준': '사람손', '코어상태': '사람손',
  '스킬점수': '사람손', '심층분석': '사람손', '최근의견': '사람손', 'ARK편입수': '사람손',
  'ESG관찰': '사람손'
};
function applyMetricTierColors_(s, head) {
  var W = head.length, unknown = [];
  for (var c = 0; c < W; c++) {
    var name = String(head[c]).trim();
    var tier = METRIC_TIER_MAP_[name];
    if (!tier) { unknown.push(name); continue; }     // 사전에 없는 새 열 -- 조용히 건너뜀
    var cell = s.getRange(1, c + 1);
    cell.setBackground(METRIC_TIER_COLORS_[tier].bg);
    cell.setNote(METRIC_TIER_COLORS_[tier].note);
  }
  if (unknown.length) audit_('applyMetricTierColors_', 'WARN', '티어 사전에 없는 열: ' + unknown.join(', '));
}

function metricsMap_() {
  var s = need_(CFG.SHEET_METRICS, '①');
  var v = s.getDataRange().getValues();
  var head = v[0], idx = {};
  head.forEach(function (h, i) { idx[String(h).trim()] = i; });
  function g(row, name) { return idx[name] === undefined ? '' : row[idx[name]]; }
  var out = {}, order = [];
  for (var i = 1; i < v.length; i++) {
    var t = String(g(v[i], '티커')).trim();
    if (!t) continue;
    order.push(t);
    out[t] = {
      name: g(v[i], '종목명'), sector: g(v[i], '섹터'),
      // * 바구니는 sheet_export.csv에 있으면 쓰고 없으면 빈 문자열이다 -- 구버전 CSV로도
      //   refreshMetrics가 죽지 않게 REQUIRED_METRIC_COLS에는 넣지 않았다(섹터와 같은 대우).
      basket: g(v[i], '바구니'),
      // * 매매기간성향(2026-09-02, pipeline/s3b_horizon.py 산출)도 바구니와 같은 대우 --
      //   구버전 CSV에는 없을 수 있으니 REQUIRED_METRIC_COLS에 넣지 않는다. characterOf_()의
      //   "성격"(장기/공격적/관망)과는 다른 축이니 혼동하지 말 것 -- 온톨로지.md 참고.
      horizon: g(v[i], '매매기간성향'),
      gf: String(g(v[i], '구글심볼') || t).trim(),
      csvPrice: num_(g(v[i], '기준종가')),
      csvDate: g(v[i], '가격일') instanceof Date ? ymd_(g(v[i], '가격일')) : String(g(v[i], '가격일')),
      score: num_(g(v[i], '투자점수')), verdict: g(v[i], '판정'),
      grade: g(v[i], '건전성등급'), conf: num_(g(v[i], '신뢰도')),
      costBps: num_(g(v[i], '거래비용bp')),
      // * 2026-09-04 신설 -- 「다음 구현 후보」 ④⑤가 쓴다. 최근변화(9e층 · 주간 스냅샷의
      //   50일선-200일선 돌파 이벤트)와 킬기준(9f층 · 밸류에이션 워크북 반증가능출력)은
      //   둘 다 구버전 CSV에는 없을 수 있으니(바구니-매매기간성향과 같은 대우)
      //   REQUIRED_METRIC_COLS에는 안 넣는다 -- 새 계산이 아니라 이미 파이프라인이 만든
      //   값을 computeValuation()의 「경고」 열로 옮겨 적을 뿐이다.
      recentChange: g(v[i], '최근변화'), kills: g(v[i], '킬기준'),
      // * 2026-09-08 (v5.6) -- 코어게이트(기계, core_gate.json 정책 판정)·코어상태(사람, core_watch.csv).
      //   둘 다 42열 이후 CSV에만 있으니 REQUIRED에는 안 넣는다. computeValuation()의 「경고」가
      //   둘의 어긋남만 표시한다 -- 판단은 사람 몫.
      coreGate: String(g(v[i], '코어게이트') || ''), coreStatus: String(g(v[i], '코어상태') || '')
    };
  }
  return { map: out, order: order };
}

// ========================================== ② 시세 새로고침 (시장 시계)
/**
 * v3의 핵심. 가격을 **시트가 직접** 가져옵니다.
 *
 * 알아 둘 것 -- 숨기면 안 되는 한계입니다:
 *   - GOOGLEFINANCE는 약 20분 지연되고 **비공식**입니다. 구글 스스로 매매 용도로 쓰지 말라고 씁니다.
 *   - 심볼을 못 찾으면 #N/A가 납니다. 그때 **CSV 기준종가로 되돌리고 행마다 출처를 적습니다.**
 *     0원으로 떨어뜨리지 않습니다.
 *   - 수식이 계산되기 전에 읽으면 빈 값이 나옵니다 -> flush() 뒤에 읽습니다.
 */
function refreshPrices() {
  var M = metricsMap_(), map = M.map, order = M.order;
  var HEAD_Q = ['티커', '구글심볼', '통화', '실시간가', '조회시각', '등락%', '추이(14일)'];
  var s = sheet_(CFG.SHEET_QUOTE, HEAD_Q);
  s.clear();
  s.getRange(1, 1, 1, HEAD_Q.length).setValues([HEAD_Q]).setFontWeight('bold');
  s.setFrozenRows(1);
  // * 등락%-추이(2026-09-02 추가)는 실시간가(4열)-조회시각(5열) **뒤에** 붙인다 -- quoteMap_()이
  //   v[i][3](실시간가)-v[i][4](조회시각)를 고정 열 번호로 읽으므로, 두 열 사이에 끼워 넣으면
  //   그 위치 의존 코드가 조용히 틀린 열을 읽게 된다. 끝에 붙이면 기존 인덱스는 안 바뀐다.
  // * 2026-09-03 추가 -- 추이 스파크라인 색상을 같은 행의 등락%(F열)를 보고 동적으로 정한다
  //   (양수/음수/조회실패-공란 세 갈래, 등락%가 공란이면 회색). 예전엔 전부 고정 파란색이라
  //   그래프만 보고는 오른 종목인지 내린 종목인지 구분이 안 됐다. F열은 SPARKLINE과 같은 행에서
  //   각자 독립적으로 GOOGLEFINANCE를 조회하므로, G열 수식이 F열 셀을 참조해도 순서 문제는
  //   없다 -- 시트가 알아서 의존관계대로 계산한다. row는 헤더가 1행이라 2부터 시작.
  // * 색은 초록/빨강이 아니라 파랑/주황이다 -- quant_backtest.html(섹션12) 생성 때 이미 한 번
  //   겪은 문제를 그대로 되풀이하지 않으려는 것이다: 그때 초록·빨강(#0ca30c/#d03b3b)을 썼다가
  //   자체 색상 검증기에 걸렸다(적록색약 분리도 ΔE 4.1, 합격선 8) -- 그래서 대시보드 팔레트의
  //   한랭/온난 극인 --s1(파랑 #2a78d6)/--s2(주황 #eb6834)로 바꿔 ΔE 24.7을 확보했다. 이 시트는
  //   그 검증기를 그대로 돌릴 수 없지만(구글시트 색은 CSS 변수를 못 씀), 같은 근거로 처음부터
  //   같은 색쌍을 쓴다 -- 나중에 색약 사용자가 또 걸려 넘어질 걸 알면서 초록/빨강을 넣을 이유가 없다.
  function sparkColorFx_(row) {
    return 'IF(ISNUMBER(F' + row + '),IF(F' + row + '>=0,"#2a78d6","#eb6834"),"#9e9e9e")';
  }
  var body = order.map(function (t, idx) {
    var gf = map[t].gf.replace(/"/g, '');
    var row = idx + 2;
    return [t, map[t].gf, CFG.QUOTE_CCY,
            '=IFERROR(GOOGLEFINANCE("' + gf + '","price"),"")', '',
            '=IFERROR(GOOGLEFINANCE("' + gf + '","changepct"),"")',
            '=IFERROR(SPARKLINE(GOOGLEFINANCE("' + gf + '","close",TODAY()-14,TODAY()),' +
              '{"charttype","line";"color",' + sparkColorFx_(row) + '}),"")'];
  });
  // 환율도 같은 자리에서 가져옵니다 -- 두 군데서 따로 가져오면 시점이 어긋납니다.
  // * CURRENCY: 심볼은 changepct-구간조회를 못 받는 경우가 있어 IFERROR로 빈칸 처리한다
  //   (0%나 가짜 그래프로 지어내지 않는다 -- 이 프로젝트의 "모르면 지운다가 아니라 모르면
  //   보여준다"와 짝을 이루는 반대쪽 원칙: 모르면 "빈칸으로 정직하게" 둔다).
  var fxSym = 'CURRENCY:' + CFG.QUOTE_CCY + CFG.BASE_CCY;
  var fxRow = body.length + 2;   // push 전이므로 body.length == order.length -- 이 행이 마지막 행이 된다
  body.push(['(환율)', CFG.QUOTE_CCY + CFG.BASE_CCY, CFG.BASE_CCY,
             '=IFERROR(GOOGLEFINANCE("' + fxSym + '"),"")', '',
             '=IFERROR(GOOGLEFINANCE("' + fxSym + '","changepct"),"")',
             '=IFERROR(SPARKLINE(GOOGLEFINANCE("' + fxSym + '","close",TODAY()-14,TODAY()),' +
               '{"charttype","line";"color",' + sparkColorFx_(fxRow) + '}),"")']);
  s.getRange(2, 1, body.length, HEAD_Q.length).setValues(body);
  s.getRange(2, 6, body.length, 1).setNumberFormat('0.00"%"');   // 등락% -- changepct는 이미 % 단위 값

  SpreadsheetApp.flush();      // * 이게 없으면 아래 읽기가 빈 값을 봅니다
  Utilities.sleep(1500);       //   GOOGLEFINANCE는 비동기라 flush만으로 부족할 때가 있습니다
  SpreadsheetApp.flush();

  var now = new Date();
  var got = s.getRange(2, 4, body.length, 1).getValues();
  var stampCol = got.map(function (r) { return [num_(r[0]) > 0 ? stamp_(now) : '조회실패']; });
  s.getRange(2, 5, body.length, 1).setValues(stampCol);

  var okN = stampCol.filter(function (r) { return r[0] !== '조회실패'; }).length;
  var fxOk = num_(got[got.length - 1][0]) > 0;
  // * 객체 리터럴의 키 자리에 식을 그냥 쓰면 **문법 오류**다 (`{ 'a' + b: 1 }`).
  //   그러면 파일 전체가 파싱되지 않아 메뉴의 모든 항목이 죽는다 -- 실제로 그렇게 났다.
  //   대괄호 계산 키를 쓸 수도 있지만, 먼저 만들고 나중에 넣는 쪽이 런타임을 안 가린다.
  var pmeta = { '가격 조회 시각': stamp_(now),
                '가격 조회 성공': okN + ' / ' + body.length };
  pmeta['환율 ' + CFG.QUOTE_CCY + CFG.BASE_CCY] = fxOk ? num_(got[got.length - 1][0]) : '조회실패';
  writeMeta_(pmeta);
  audit_('refreshPrices', okN === body.length ? 'OK' : '주의', okN + '/' + body.length + ' 성공');
  ss_().toast('시세 ' + okN + '/' + body.length + ' 갱신 (시장 시계)');
}

/** 시세 시트를 읽어 티커->실시간가 지도를 만듭니다. 수식 결과를 읽으므로 flush 뒤에 부릅니다. */
function quoteMap_() {
  var s = ss_().getSheetByName(CFG.SHEET_QUOTE);
  if (!s) return { px: {}, fx: null, at: null };
  var v = s.getDataRange().getValues();
  var px = {}, fx = null, at = null;
  for (var i = 1; i < v.length; i++) {
    var t = String(v[i][0] || '').trim();
    if (!t) continue;
    var p = num_(v[i][3]);
    if (t === '(환율)') { fx = p; continue; }
    px[t] = p;
    if (v[i][4] && v[i][4] !== '조회실패') at = v[i][4];
  }
  return { px: px, fx: fx, at: at };
}

/**
 * 종목의 최근 종가 시계열을 가져옵니다(50일선용). GOOGLEFINANCE는 시트 함수라 Apps
 * Script에서 직접 부를 수 없습니다 -- refreshPrices/refreshWatchlist가 실시간가에 쓰는
 * 것과 같은 트릭(숨긴 시트에 수식을 적고 flush->sleep->읽고->지우기)을 히스토리에도 그대로
 * 씁니다. 실패하면(#N/A, 미지원 거래소, 네트워크 등) 빈 배열을 돌려줄 뿐 예외를 던지지
 * 않습니다 -- 호출부(refreshWatchlist)가 그 결과를 ma50_에 넘겨 ok:false로 자연히 처리합니다.
 */
function fetchCloses_(gfSymbol, lookbackDays) {
  var sc = sheet_(CFG.SHEET_SCRATCH);
  try { sc.hideSheet(); } catch (e) { /* 마지막 남은 시트면 숨기기가 실패한다 -- 무시해도 안전 */ }
  sc.clear();
  var days = lookbackDays || CFG.WATCH_MA_LOOKBACK_DAYS;
  var formula = '=IFERROR(GOOGLEFINANCE("' + String(gfSymbol).replace(/"/g, '') +
                '","close",TODAY()-' + days + ',TODAY(),"DAILY"),"")';
  sc.getRange(1, 1).setFormula(formula);
  SpreadsheetApp.flush();
  Utilities.sleep(1200);
  SpreadsheetApp.flush();
  var v = sc.getDataRange().getValues();
  sc.clear();
  if (!v || v.length < 2) return [];   // 헤더도 없다 = IFERROR가 ""를 반환(완전 실패)
  // 정상일 때 1행은 "Date","Close" 머리글이다 -- 있으면 건너뛰고, 혹시 없어도(형식이 바뀌어도)
  // 숫자만 걸러내므로 안전하다.
  var startRow = (String(v[0][0]).trim() === 'Date') ? 1 : 0;
  return v.slice(startRow)
          .map(function (r) { return num_(r[1]); })
          .filter(function (n) { return n !== null && n > 0; });
}

// ========================================== 관심종목 (가격전용, SEC 정기보고 비대상)
/**
 * OXIG(옥스포드 인스트루먼츠)-4004(레조낙)-5802(스미토모전기)-6503(미쓰비시전기)-
 * 6762(TDK)는 SEC 정기보고 대상이 아니라 지표(투자점수-건전성-팩터-공시일 등)를
 * 애초에 만들 수가 없다 -- 그 값들을 빈칸이나 0으로 지어내면 지표 시트와 같은 자리에
 * 앉혀 놓는 순간 "점수가 없다"가 "점수가 0이다"로 오독된다.
 *
 * 그래서 이 함수는 "지표"와 완전히 분리된 별도 시트-별도 CSV-별도 메뉴로 만든다.
 *   refreshMetrics/refreshPrices 어느 쪽도 건드리지 않는다.
 *
 * 일본 종목(4004-5802-6503-6762)이 지표에 반영되지 않던 문제 (2026-09-01 조사-수정)
 *   원인은 심볼 표기가 아니라 **GOOGLEFINANCE(시트 함수) 자체가 도쿄증권거래소를
 *   사실상 지원하지 않는다**는 것이다 -- 오래전부터 보고된, 이 스크립트가 고칠 수 없는
 *   구글 쪽 제한이다. (LON의 OXIG는 이 문제가 없다 -- 거래소 문제이지 우리 심볼이 틀린 게
 *   아니라는 증거다.) 그래서 새 규칙을 만드는 대신 **이미 검증된 패턴을 재사용**한다 --
 *   메인 35종목에 쓰는 resolvePrice_(실시간 우선 -> CSV 기준가 대체 -> 그래도 없으면 공란,
 *   0원으로 절대 둔갑하지 않음)를 이 4종목에도 그대로 적용한다. CSV의 ref_price-
 *   ref_price_date가 그 대체용 스냅샷이며, 수동으로 채운 값이라 자동으로 최신화되지
 *   않는다 -- 날짜가 오래됐으면(가격조회시각과 별개로) 화면에서 그대로 드러난다.
 *
 * 원화 환산은 하지 않는다(가격 모니터링 목적이라 보유 평가가 필요 없고, GBP-JPY
 * 환율 인프라가 이 시트엔 없다 -- 없는 걸 있는 척하지 않는다).
 *
 * 50일선 확장 (task #119, 2026-09) -- 대시보드 45종목 통합표에 "50일선" 열은 있는데
 *   가격전용 10종목만 빈칸이라는 지적을 받고 추가했다. fetchCloses_로 GOOGLEFINANCE
 *   히스토리를 가져와 ma50_-momentumVsMa50_(둘 다 순수함수, PURE 블록)로 계산한다.
 *   TSE-KRX/KOSDAQ이 히스토리 함수까지 막혀 있는지는 실측하지 못했다 -- 그래서 성공-실패
 *   어느 쪽도 미리 정답으로 코드에 박지 않고, 실제로 받아온 결과를 그대로 쓴다(둘 다
 *   정상 동작하도록 짰다). 실패한 종목은 0이 아니라 빈칸 + "50일선비고" 사유로 남는다.
 */
function refreshWatchlist() {
  var file;
  if (CFG.WATCH_FILE_ID) {
    file = DriveApp.getFileById(CFG.WATCH_FILE_ID);
  } else {
    var files = DriveApp.getFilesByName(CFG.WATCH_NAME), found = [];
    while (files.hasNext()) found.push(files.next());
    if (found.length === 0)
      throw new Error(CFG.WATCH_NAME + ' 을(를) Drive에서 찾지 못했습니다. 먼저 업로드하세요.');
    if (found.length > 1)
      throw new Error(CFG.WATCH_NAME + ' 이름의 파일이 ' + found.length + '개입니다. ' +
        '하나만 남기거나 CFG.WATCH_FILE_ID에 File ID를 적으세요.');
    file = found[0];
  }

  var csv = file.getBlob().getDataAsString('UTF-8').replace(/^﻿/, '');
  var rows = Utilities.parseCsv(csv);
  if (rows.length < 2) throw new Error('CSV에 데이터 행이 없습니다. (덮어쓰지 않았습니다)');

  // 원본 열: ticker,name,name_ko,exchange,gf_symbol,currency,basket,basket_name,
  //          ref_price,ref_price_date,ref_price_note,note
  // * ref_price-ref_price_date는 REQUIRED로 두지 않는다 -- 구버전 CSV(이 두 열이 없는)로도
  //   새로고침이 죽지 않아야 한다(바구니 열을 REQUIRED_METRIC_COLS에 안 넣은 것과 같은 이유).
  //   없으면 CSV 대체가 그냥 안 걸릴 뿐이다.
  // * v5.7 -- skill_score·deep_analysis 두 열도 같은 이유로 REQUIRED에 안 넣는다. s9ag_
  //   watchlist_deep.py가 구운 watchlist_priceonly_export.csv엔 있지만, 원본 watchlist_
  //   priceonly.csv를 그대로 올려도(옛 습관) 새로고침이 죽지 않는다 -- 두 열만 공란이 된다.
  var srcHead = rows[0].map(function (h) { return String(h).trim(); });
  var need = ['ticker', 'name', 'name_ko', 'exchange', 'gf_symbol', 'currency', 'basket_name', 'note'];
  var missing = need.filter(function (c) { return srcHead.indexOf(c) < 0; });
  if (missing.length)
    throw new Error('CSV에 필수 열이 없습니다: ' + missing.join(', ') + '\n(덮어쓰지 않았습니다)');
  var idx = {}; srcHead.forEach(function (h, i) { idx[h] = i; });
  var hasRef = idx.ref_price !== undefined && idx.ref_price_date !== undefined;
  var hasDeep = idx.skill_score !== undefined && idx.deep_analysis !== undefined;
  var hasEsg = idx.nbim_flag !== undefined;   // v5.8

  var head = ['티커', '종목명', '종목명(한글)', '거래소', '구글심볼', '통화', '바구니',
              '가격', '가격출처', '가격조회시각', '비고',
              '50일선', '50일선대비%', '50일선비고',
              '스킬점수', '심층분석', 'ESG관찰'];   // * task #119 (2026-09) 확장 + v5.7 + v5.8 (2026-09-08) 확장
  var refOf = [];   // body와 같은 순서로 { p, d } -- setValues에는 못 넣고 자바스크립트 쪽에서만 쓴다
  var skillOf = [], deepOf = [];   // v5.7 -- 같은 순서로 스킬점수·심층분석 원문(계산 없이 옮기기만)
  var esgOf = [];   // v5.8 -- 같은 순서로 ESG관찰 원문(계산 없이 옮기기만 -- 새 판단 아님)
  var body = rows.slice(1).filter(function (r) {
    return r.some(function (c) { return String(c).trim() !== ''; });
  }).map(function (r) {
    var gf = String(r[idx.gf_symbol] || r[idx.ticker]).trim();
    refOf.push({ p: hasRef ? num_(r[idx.ref_price]) : null,
                 d: hasRef ? String(r[idx.ref_price_date] || '').trim() : '' });
    skillOf.push(hasDeep ? String(r[idx.skill_score] || '').trim() : '');
    deepOf.push(hasDeep ? String(r[idx.deep_analysis] || '').trim() : '');
    esgOf.push(hasEsg ? String(r[idx.nbim_flag] || '').trim() : '');
    return [r[idx.ticker], r[idx.name], r[idx.name_ko], r[idx.exchange], gf, r[idx.currency],
            r[idx.basket_name],
            '=IFERROR(GOOGLEFINANCE("' + gf.replace(/"/g, '') + '","price"),"")', '', '', r[idx.note]];
  });
  if (!body.length) throw new Error('CSV에 실제 데이터 행이 없습니다. (덮어쓰지 않았습니다)');

  // * 2026-09-03 -- 관심종목(가격전용)은 브리프 스프레드시트로 이전됐다(월간·가끔 보는 성격).
  var s = sheet_(CFG.SHEET_WATCH, head, briefSs_());
  s.clear();
  s.getRange(1, 1, 1, head.length).setValues([head]).setFontWeight('bold');
  // body는 아직 원본 11열뿐이다(50일선 3열 + 스킬점수·심층분석·ESG관찰 3열, 합쳐서 6열은 아래서
  // 따로 채운다) -- head.length(17)로 쓰면 열 수가 안 맞아 그대로 오류가 난다.
  s.getRange(2, 1, body.length, body[0].length).setValues(body);
  s.setFrozenRows(1);

  SpreadsheetApp.flush();
  Utilities.sleep(1500);
  SpreadsheetApp.flush();

  var priceCol = 8, srcCol = 9, atCol = 10;
  var now = new Date();
  var got = s.getRange(2, priceCol, body.length, 1).getValues();
  var priceOut = [], srcOut = [], atOut = [];
  for (var i = 0; i < body.length; i++) {
    var pr = resolvePrice_(num_(got[i][0]), refOf[i].p, refOf[i].d);
    priceOut.push([pr.ok ? pr.price : '']);
    srcOut.push([pr.src]);
    atOut.push([pr.ok ? stamp_(now) : '조회실패']);
  }
  s.getRange(2, priceCol, body.length, 1).setValues(priceOut);
  s.getRange(2, srcCol, body.length, 1).setValues(srcOut);
  s.getRange(2, atCol, body.length, 1).setValues(atOut);

  var okN = priceOut.filter(function (r) { return r[0] !== ''; }).length;
  var liveN = srcOut.filter(function (r) { return r[0] === '실시간'; }).length;
  var fbN = srcOut.filter(function (r) { return String(r[0]).indexOf('CSV') === 0; }).length;

  // -- 50일 이동평균 (task #119, 2026-09 확장) --
  // 실시간가와 같은 원칙: 시트가 직접 GOOGLEFINANCE 히스토리를 가져오게 하고, 실패하면
  // 0이나 다른 값으로 지어내지 않는다. TSE(도쿄 4종목)는 실시간가 기준으로 GOOGLEFINANCE
  // 미지원이 이미 확인돼 있지만 히스토리 함수까지 똑같이 막히는지는 이번에도 실측하지
  // 못했다 -- KRX/KOSDAQ(한국 5종목)도 마찬가지로 결과를 미리 가정하지 않는다. 어느 쪽이든
  // fetchCloses_가 실제로 받아온 값 그대로 판단한다(성공하면 성공, 실패하면 실패).
  var maOut = [], moOut = [], maStatusOut = [];
  for (var j = 0; j < body.length; j++) {
    var gfSym = body[j][4];
    var closes;
    try { closes = fetchCloses_(gfSym); } catch (e) { closes = []; }
    var ma = ma50_(closes, CFG.WATCH_MA_WINDOW);
    var finalPrice = num_(priceOut[j][0]);
    var mo = ma.ok ? momentumVsMa50_(finalPrice, ma.ma) : null;
    maOut.push([ma.ok ? ma.ma : '']);
    moOut.push([(mo === null || mo === undefined) ? '' : mo]);
    maStatusOut.push([ma.ok
      ? ('성공 (최근 ' + ma.n + '거래일 종가 평균, 조회창 ' + CFG.WATCH_MA_LOOKBACK_DAYS + '일)')
      : 'GOOGLEFINANCE 히스토리 조회 실패 또는 해당 거래소 미지원 -- 0으로 대체하지 않음(빈칸)']);
  }
  var maCol = 12, moCol = 13, maStatusCol = 14;
  s.getRange(2, maCol, body.length, 1).setValues(maOut);
  s.getRange(2, moCol, body.length, 1).setValues(moOut);
  s.getRange(2, maStatusCol, body.length, 1).setValues(maStatusOut);
  var maOkN = maOut.filter(function (r) { return r[0] !== ''; }).length;

  // -- 스킬점수·심층분석 (v5.7, 2026-09-08) --
  // 계산하지 않는다 -- s9ag_watchlist_deep.py가 이미 옮겨 둔 문자열을 그대로 쓴다. 새로고침
  // 자체가 GOOGLEFINANCE 실시간가·50일선처럼 "지금 다시 구하는" 값이 아니라 "CSV에 있던 걸
  // 시트로 옮기는" 값이라, 위 두 블록과 달리 재조회 루프가 없다.
  var skillCol = 15, deepCol = 16;
  s.getRange(2, skillCol, body.length, 1).setValues(skillOf.map(function (v) { return [v]; }));
  s.getRange(2, deepCol, body.length, 1).setValues(deepOf.map(function (v) { return [v]; }));
  var deepN = deepOf.filter(function (v) { return v !== ''; }).length;

  // -- ESG관찰 (v5.8, 2026-09-08) --
  // 계산하지 않는다 -- s9ag_watchlist_deep.py가 s9ai_nbim_esg.py 산출물(NBIM 공식 제외목록
  // 대조 결과)을 이미 옮겨 둔 문자열을 그대로 쓴다. 새 판단이 아니다 -- 위 심층분석 블록과
  // 같은 이유로 재조회 루프가 없다.
  var esgCol = 17;
  s.getRange(2, esgCol, body.length, 1).setValues(esgOf.map(function (v) { return [v]; }));
  var esgN = esgOf.filter(function (v) { return v !== ''; }).length;

  audit_('refreshWatchlist', okN === body.length ? 'OK' : '주의',
         okN + '/' + body.length + ' 성공 (실시간 ' + liveN + ' - CSV대체 ' + fbN + ') - ' +
         '50일선 ' + maOkN + '/' + body.length + ' 성공 - 심층분석 ' + deepN + '/' + body.length +
         ' - ESG관찰 ' + esgN + '/' + body.length + ' - 가격전용 - SEC 비대상');
  ss_().toast('관심종목(가격전용) ' + okN + '/' + body.length + ' 갱신' +
              (fbN ? ' (CSV 대체 ' + fbN + '건 -- 일본 종목 등)' : '') +
              ' - 50일선 ' + maOkN + '/' + body.length +
              (deepN ? ' - 심층분석 ' + deepN + '건' : '') +
              (esgN ? ' - ESG관찰 ' + esgN + '건' : ''));
}

// ========================================== ③ 원장 -> 보유현황
function rebuildPositions() {
  var tx = sheet_(CFG.SHEET_TX, HEAD_TX);
  var v = tx.getDataRange().getValues();
  var rows = [];
  for (var i = 1; i < v.length; i++) {
    if (!String(v[i][0] || '').trim() && !String(v[i][2] || '').trim() &&
        !String(v[i][3] || '').trim()) continue;
    rows.push({
      row: i + 1,
      date: v[i][0] instanceof Date ? ymd_(v[i][0]) : String(v[i][0] || '').trim(),
      id: v[i][1], kind: v[i][2], ticker: v[i][3],
      qty: num_(v[i][4]), price: num_(v[i][5]), fee: num_(v[i][6]) || 0, fx: num_(v[i][7])
    });
  }

  var s = sheet_(CFG.SHEET_POS);
  var opening = num_(labeled_(s, '시작현금')) || 0;
  var R = foldLedger_(rows, opening);

  s.clear();
  s.getRange('A1').setValue('시작현금').setFontWeight('bold');
  s.getRange('B1').setValue(opening);
  s.getRange('C1').setValue('현금(원장계산)').setFontWeight('bold');
  s.getRange('D1').setValue(R.cash);
  s.getRange(2, 1).setValue('※ 현금은 원장에서 계산됩니다. 시작현금만 사람이 적습니다.')
   .setFontSize(9);
  s.getRange(3, 1, 1, HEAD_POS.length).setValues([HEAD_POS]).setFontWeight('bold');
  s.setFrozenRows(3);

  var out = Object.keys(R.pos).sort().map(function (t) {
    var P = R.pos[t], row = [];
    for (var k = 0; k < HEAD_POS.length; k++) row.push('');
    row[COL['티커']] = t;
    row[COL['보유수량']] = P.qty;
    row[COL['평균단가(현지)']] = P.qty > 0 ? P.costLocal / P.qty : '';
    row[COL['평균단가']] = P.qty > 0 ? P.costBase / P.qty : '';
    row[COL['취득원가']] = P.costBase;
    row[COL['실현손익']] = P.realized;
    row[COL['수수료누계']] = P.fees;
    row[COL['거래건수']] = P.n;
    return row;
  });
  if (out.length) s.getRange(4, 1, out.length, HEAD_POS.length).setValues(out);

  PropertiesService.getDocumentProperties().setProperty('ledger',
    JSON.stringify({ errs: R.errs, warns: R.warns, flows: R.flows,
                     cash: R.cash, opening: opening, cashEvents: R.cashEvents }));
  audit_('rebuildPositions', R.errs.length ? 'NG' : 'OK',
         out.length + '종목 - 오류 ' + R.errs.length + ' - 주의 ' + R.warns.length);
  ss_().toast('보유 ' + out.length + '종목' + (R.errs.length ? ' - 원장 오류 ' + R.errs.length + '건' : ''));
}

// ========================================== ④ 평가-비중-NAV
function computeValuation() {
  var M = metricsMap_().map;
  var Q = quoteMap_();
  var GH = fetchGithubDailyPrices_(); // Phase 10 -- 실시간·CSV 사이의 GitHub 일일갱신 단계
  var s = need_(CFG.SHEET_POS, '③');
  var v = s.getDataRange().getValues();
  var L = JSON.parse(PropertiesService.getDocumentProperties().getProperty('ledger') || '{}');
  var cash = (L.cash === undefined || L.cash === null) ? (num_(labeled_(s, '현금(원장계산)')) || 0) : L.cash;

  var fxNow = Q.fx;
  var fxSrc = '실시간';
  if (!(fxNow > 0)) { fxNow = 1; fxSrc = '조회실패 -- 환산 없이 표시'; }

  var body = [], mv = [], invalid = [];
  for (var i = 3; i < v.length; i++) {
    var t = String(v[i][COL['티커']] || '').trim();
    if (!t) continue;
    var qty = num_(v[i][COL['보유수량']]) || 0;
    var cost = num_(v[i][COL['취득원가']]) || 0;
    var m = M[t];
    var pr = resolvePriceWithGithubTier_(Q.px[t], GH[t], m ? m.csvPrice : null, m ? m.csvDate : '');

    if (!pr.ok) {
      // * 여기서 0을 쓰면 안 됩니다. 빈칸이어야 "모른다"가 화면에 남습니다.
      body.push(['', pr.src, '', '', '', '', '', m ? m.score : '', m ? m.conf : '',
                 m ? '가격 조회 실패 -- 평가에서 제외' : '지표에 없는 종목 (원장 행은 지우지 않음)']);
      mv.push(null); invalid.push(t);
      continue;
    }
    var val = qty * pr.price * fxNow;
    mv.push(val);
    var warn = [];
    if (pr.fallback) warn.push('실시간 실패 -> ' + pr.src);
    if (!m) warn.push('지표에 없는 종목');
    // * 2026-09-04 신설 -- ④ 추세이탈 기반 재분배 신호. 새 계산이 아니라 9e층이 이미 만든
    //   최근변화(주간 스냅샷의 50일선-200일선 돌파 이벤트)를 보유 중인 종목에 한해 옮겨
    //   적을 뿐이다. "추세선이 꺾이면 조정을 검토한다"(인터뷰 질문4)는 방향 판단이 이미
    //   최근변화 문구 자체에 담겨 있으므로 여기서 상승/하락을 새로 해석하지 않는다.
    if (qty > 0 && m && m.recentChange && /50일선돌파|200일선돌파/.test(m.recentChange))
      warn.push('추세 이탈점 도달 -- 재분배 검토 (' + m.recentChange + ')');
    // * 2026-09-04 신설 -- ⑤ 킬 기준 재평가 알림. 밸류에이션 워크북의 킬 기준(사람이 적은
    //   논지 반증 조건)이 있는 종목인데 판정이 이미 매도/위험으로 나온 경우에만 띄운다 --
    //   킬 기준이 "실제로 틀렸다"는 자동 판정이 아니다(그건 사람 몫, 핵심 원칙: 매도는
    //   가격이 아니라 논지로 결정한다) -- 재확인해 볼 시점이라는 신호일 뿐이다.
    // * 2026-09-08 (v5.6) -- 조건을 판정 === '매도'/'위험'에서 「판정에 '투기'가 들어감」으로 바꿨다.
    //   파이프라인은 '매도'·'위험'이라는 판정을 낸 적이 없다(중립 상단·중립·중립 하단·고위험 투기·
    //   투기적·미채점뿐) -- 그래서 이 알림은 v5.1 이후 한 번도 켜질 수 없었다. 「투기」는
    //   core_gate.json 제외 트리거의 「판정_변경어」와 같은 낱말이다 -- 기준을 두 곳에 안 만든다.
    if (qty > 0 && m && m.kills && /투기/.test(String(m.verdict || '')))
      warn.push('킬 기준 재평가 필요 (판정 ' + m.verdict + ')');
    // * 2026-09-08 (v5.6) -- ⑥ 코어 게이트 이탈. 사람이 편입·보유로 적었는데(코어상태) 기계 게이트
    //   (코어게이트)가 통과가 아니면 표시한다. 대기(50일선 아래)·시세 대기도 「이탈」로 세는데, 그건
    //   게이트가 「지금은 편입 시점이 아니다」라고 말하는 것이지 「빼라」가 아니다 -- 문구에 게이트
    //   결과를 그대로 인용해 사람이 읽고 정한다. 보유수량이 0이어도 띄운다(편입 결정 자체가 대상).
    if (m && (m.coreStatus === '편입' || m.coreStatus === '보유') && m.coreGate &&
        m.coreGate.indexOf('통과') !== 0)
      warn.push('코어 게이트 이탈 -- 코어상태 ' + m.coreStatus + ' vs 게이트 ' + m.coreGate);
    body.push([pr.price, pr.src, fxNow, val, val - cost,
               cost > 0 ? (val - cost) / cost * 100 : '', '',
               m ? m.score : '', m ? m.conf : '', warn.join(' - ')]);
  }

  var sumMv = 0;
  for (var k = 0; k < mv.length; k++) if (mv[k] !== null) sumMv += mv[k];
  var nav = sumMv + cash;
  for (var k2 = 0; k2 < body.length; k2++) {
    if (mv[k2] === null) continue;
    var w2 = nav > 0 ? mv[k2] / nav * 100 : '';
    body[k2][6] = w2;
    // * 2026-09-04 신설 -- ① 포지션 20% 상한 경고. 비중%이 계산된 직후(=NAV를 다 더한
    //   뒤)에만 판정할 수 있어 이 두 번째 루프에 둔다 -- 첫 번째 루프에서는 아직 NAV를
    //   모른다. 자동으로 팔지 않는다 -- 「경고」 열에 표시만 한다.
    if (typeof w2 === 'number' && w2 >= CFG.POSITION_CAP_PCT) {
      var capMsg = '포지션 ' + w2.toFixed(1) + '% >= 상한 ' + CFG.POSITION_CAP_PCT + '%';
      body[k2][9] = body[k2][9] ? body[k2][9] + ' - ' + capMsg : capMsg;
    }
  }

  if (body.length) {
    // 현재가(현지) 열부터 끝까지 한 번에 씁니다. 시작 열도 COL에서 가져옵니다.
    s.getRange(4, COL['현재가(현지)'] + 1, body.length, 10).setValues(body);
  }
  s.getRange('F1').setValue('NAV').setFontWeight('bold');
  s.getRange('G1').setValue(nav);
  s.getRange('H1').setValue('현금비중%').setFontWeight('bold');
  s.getRange('I1').setValue(nav > 0 ? cash / nav * 100 : '');
  s.getRange('J1').setValue('평가불가').setFontWeight('bold');
  s.getRange('K1').setValue(invalid.length ? invalid.join(',') : 0);

  writeMeta_({ 'NAV': Math.round(nav), '현금': Math.round(cash),
               '적용환율': fxNow + ' (' + fxSrc + ')',
               '평가 시각': stamp_(new Date()),
               '평가불가 종목': invalid.length ? invalid.join(', ') : '없음' });
  audit_('computeValuation', invalid.length ? '주의' : 'OK',
         'NAV ' + Math.round(nav) + ' - 평가불가 ' + invalid.length);
  ss_().toast('NAV ' + Math.round(nav).toLocaleString() +
              (invalid.length ? ' - 평가불가 ' + invalid.length + '종목' : ''));
}

function writeMeta_(obj) {
  var s = sheet_(CFG.SHEET_META, ['항목', '값']);
  var v = s.getDataRange().getValues(), idx = {};
  for (var i = 1; i < v.length; i++) idx[String(v[i][0])] = i + 1;
  Object.keys(obj).forEach(function (k) {
    if (idx[k]) s.getRange(idx[k], 2).setValue(obj[k]);
    else { s.appendRow([k, obj[k]]); idx[k] = s.getLastRow(); }
  });
}

// ========================================== ⑤ 검증
/**
 * 파이프라인의 검사 규율을 시트에도 옮깁니다.
 * 중요한 것은 통과 개수가 아니라 **실패했을 때 눈에 띄는가**입니다.
 *
 * 그래서 결과를 세 가지로 나눕니다: OK - 주의 - NG.
 *   경고를 NG로 찍으면 NG가 일상이 되고, 그 순간 신호가 죽습니다.
 *   NG는 "숫자가 틀렸다"일 때만 씁니다.
 */
function runChecks() {
  var out = [], M = metricsMap_().map, Q = quoteMap_();
  var s = need_(CFG.SHEET_POS, '③');
  var v = s.getDataRange().getValues();
  var L = JSON.parse(PropertiesService.getDocumentProperties().getProperty('ledger') || '{}');
  var cash = num_(labeled_(s, '현금(원장계산)'));
  var nav = num_(labeled_(s, 'NAV'));
  var fxNow = Q.fx;

  function chk(name, ok, detail) { out.push([ok ? 'OK' : 'NG', name, detail || '']); }
  function warn(name, ok, detail) { out.push([ok ? 'OK' : '주의', name, detail || '']); }

  // ① 원장 파싱
  chk('원장 파싱 오류 0건', (L.errs || []).length === 0, (L.errs || []).slice(0, 3).join(' / '));
  warn('모든 거래에 거래ID가 있다', (L.warns || []).filter(function (w) {
    return w.indexOf('거래ID 없음') >= 0; }).length === 0, '중복 입력 탐지가 불가능해집니다');

  // ② 평가금액 = 수량 × 현재가 × 환율 -- **시트가 계산한 값을 다시 계산해 댄다**
  var bad = [], sumMv = 0, priced = 0, live = 0, fallback = 0, none = 0;
  for (var i = 3; i < v.length; i++) {
    var t = String(v[i][COL['티커']] || '').trim(); if (!t) continue;
    var qty = num_(v[i][COL['보유수량']]) || 0;
    var px = num_(v[i][COL['현재가(현지)']]);
    var fx = num_(v[i][COL['적용환율']]);
    var val = num_(v[i][COL['평가금액']]);
    var src = String(v[i][COL['가격출처']] || '');
    if (src === '실시간') live++; else if (src.indexOf('CSV') === 0) fallback++; else none++;
    if (px === null || val === null) continue;
    priced++; sumMv += val;
    if (!near_(qty * px * (fx || 1), val)) bad.push(t);
  }
  chk('평가금액 = 보유수량 × 현재가 × 환율', bad.length === 0, bad.slice(0, 5).join(', '));

  // ③ NAV = 현금 + 평가금액 합
  // * NAV가 없다는 것은 **④를 아직 안 돌렸다**는 뜻이지 숫자가 틀렸다는 뜻이 아닙니다.
  //   여기서 NG를 찍으면 순서만 바꿔 눌러도 NG가 뜨고, 그러면 NG가 일상이 되어 신호가 죽습니다.
  //   NG는 "숫자가 틀렸다"일 때만 씁니다.
  var valued = (nav !== null);
  if (!valued) {
    warn('평가가 아직 실행되지 않았습니다', false, '④ 평가-비중-NAV 를 먼저 실행하세요 -- 숫자 오류가 아닙니다');
  } else {
    chk('NAV = 현금 + 평가금액 합', near_((cash || 0) + sumMv, nav),
        '현금 ' + Math.round(cash || 0) + ' + 평가 ' + Math.round(sumMv) + ' vs NAV ' + Math.round(nav));
  }

  // ④ 비중 합 + 현금비중 = 100%  (평가불가 종목이 있으면 그만큼 못 채우는 게 정상)
  // * NAV가 0 이하이면 비중이라는 개념 자체가 성립하지 않습니다 --
  //   빈 포트폴리오(0)와 현금이 마이너스인 상태(신용-입력 누락)가 여기 해당합니다.
  //   비중이 정의되지 않는 상태를 "합이 100이 아니다"로 찍는 것은 거짓 경보입니다.
  var wsum = 0;
  for (var i2 = 3; i2 < v.length; i2++) {
    var w = num_(v[i2][COL['비중%']]); if (w !== null) wsum += w;
  }
  if (!valued) {
    /* 위에서 이미 안내함 */
  } else if (!(nav > 0)) {
    warn('비중 검증은 NAV가 양수일 때만 성립합니다', false,
         'NAV ' + Math.round(nav) + ' -- 포트폴리오가 비었거나 현금이 마이너스입니다. ' +
         '시작현금과 입금 행을 확인하세요');
  } else {
    var cashW = (cash || 0) / nav * 100;
    chk('비중 합 + 현금비중 = 100%', near_(wsum + cashW, 100, 0.01, 1e-9),
        '종목 ' + wsum.toFixed(2) + '% + 현금 ' + cashW.toFixed(2) + '%');
  }

  // ⑤ 음수 보유수량
  var neg = [];
  for (var i3 = 3; i3 < v.length; i3++) {
    var t3 = String(v[i3][COL['티커']] || '').trim(); if (!t3) continue;
    if ((num_(v[i3][COL['보유수량']]) || 0) < 0) neg.push(t3);
  }
  chk('음수 보유수량 없음', neg.length === 0, neg.join(', '));

  // ⑥ * 가격이 0원으로 떨어지지 않았는가 -- 가장 나쁜 실패 모드
  var zero = [];
  for (var i4 = 3; i4 < v.length; i4++) {
    var t4 = String(v[i4][COL['티커']] || '').trim(); if (!t4) continue;
    var p4 = v[i4][COL['현재가(현지)']];
    if (p4 !== '' && num_(p4) !== null && num_(p4) <= 0) zero.push(t4);
  }
  chk('가격 없음이 0원으로 둔갑하지 않았다', zero.length === 0, zero.join(', '));

  // ⑦ 시계 두 개를 **따로** 본다
  // * 조회시각 셀은 시트가 날짜로 바꿔 버릴 수도 있고 문자열로 남을 수도 있습니다.
  //   어느 쪽인지 가정하면, 파싱이 실패한 날 신선도 검사가 **영원히 주의**로 굳습니다.
  //   그건 "가격이 오래됐다"가 아니라 "검사가 죽었다"인데 화면에서 구별되지 않습니다.
  warn('실시간가가 ' + CFG.STALE_PRICE_MIN + '분 이내', (function () {
    var at = null;
    if (Q.at instanceof Date) at = Q.at;
    else if (Q.at) {
      at = new Date(String(Q.at).replace(' ', 'T'));
      if (isNaN(at.getTime())) at = new Date(String(Q.at));
    }
    if (!at || isNaN(at.getTime())) return false;
    return (new Date() - at) / 60000 <= CFG.STALE_PRICE_MIN;
  })(), '가격 조회 시각 ' + (Q.at || '없음') + ' -- ② 시세 새로고침');

  var maxAge = 0, oldest = '';
  Object.keys(M).forEach(function (t) {
    var d = M[t].csvDate; if (!d) return;
    var age = Math.round((new Date() - new Date(d)) / 86400000);
    if (age > maxAge) { maxAge = age; oldest = t; }
  });
  warn('지표 기준종가가 ' + CFG.STALE_METRIC_DAY + '일 이내', maxAge <= CFG.STALE_METRIC_DAY,
       '최대 ' + maxAge + '일 (' + oldest + ') -- 파이프라인을 돌려 CSV를 덮어쓰세요');

  warn('실시간 조회가 전부 성공', fallback === 0 && none === 0,
       '실시간 ' + live + ' - CSV대체 ' + fallback + ' - 실패 ' + none);
  warn('환율 조회 성공', fxNow > 0, fxNow > 0 ? String(fxNow) : '실패 -- 환산 없이 표시 중');

  // ⑧ 보유 종목이 감시 유니버스 안에 있는가 (밖이어도 **행은 지우지 않는다**)
  var outside = [];
  for (var i5 = 3; i5 < v.length; i5++) {
    var t5 = String(v[i5][COL['티커']] || '').trim(); if (!t5) continue;
    if ((num_(v[i5][COL['보유수량']]) || 0) > 0 && !M[t5]) outside.push(t5);
  }
  warn('보유 종목이 전부 지표에 있다', outside.length === 0,
       outside.join(', ') + ' -- 지표에 없어도 원장은 그대로 둡니다');

  // ⑨ 신뢰도가 낮은 종목에 큰 비중 (경고 성격)
  var risky = [];
  for (var i6 = 3; i6 < v.length; i6++) {
    var t6 = String(v[i6][COL['티커']] || '').trim(); if (!t6) continue;
    var w6 = num_(v[i6][COL['비중%']]), c6 = num_(v[i6][COL['신뢰도']]);
    if (w6 !== null && c6 !== null && w6 > 10 && c6 < 0.6)
      risky.push(t6 + ' (비중 ' + w6.toFixed(1) + '% - 신뢰도 ' + c6 + ')');
  }
  warn('신뢰도 0.6 미만 종목의 비중이 10% 이하', risky.length === 0, risky.join(' / '));

  // ⑩ 시작현금 이중계상 위험 -- 원장에 입금이 있는데 시작현금도 0이 아니다
  var opening = num_(labeled_(s, '시작현금')) || 0;
  warn('시작현금과 입금이 이중계상되지 않았는가', !(opening !== 0 && (L.cashEvents || 0) > 0),
       '시작현금 ' + opening + ' + 현금이벤트 ' + (L.cashEvents || 0) +
       '건 -- 둘 다 있으면 사람이 의도한 것인지 확인하세요');

  var cs = sheet_(CFG.SHEET_CHECK);
  cs.clear();
  cs.getRange(1, 1, 1, 3).setValues([['결과', '검사', '상세']]).setFontWeight('bold');
  cs.getRange(2, 1, out.length, 3).setValues(out);
  cs.setFrozenRows(1);
  var ng = out.filter(function (r) { return r[0] === 'NG'; }).length;
  var wn = out.filter(function (r) { return r[0] === '주의'; }).length;
  cs.getRange(out.length + 3, 1).setValue(
    ng === 0 ? '✅ 숫자 검사 전부 통과 (' + out.length + '건 중 주의 ' + wn + ')'
             : '⚠ 실패 ' + ng + '건 -- 위 표 확인');
  for (var i7 = 0; i7 < out.length; i7++) {
    cs.getRange(i7 + 2, 1).setFontColor(
      out[i7][0] === 'OK' ? '#199e70' : (out[i7][0] === 'NG' ? '#c0392b' : '#b7791f')
    ).setFontWeight('bold');
  }
  audit_('runChecks', ng ? 'NG' : (wn ? '주의' : 'OK'), 'NG ' + ng + ' - 주의 ' + wn);
  ss_().toast(ng === 0 ? '검증 통과 - 주의 ' + wn + '건' : '검증 실패 ' + ng + '건');
}

// ========================================== ⑥ 피드백 내보내기 (2026-09-02 신설)
/**
 * 이 프로젝트 최초의 **GAS->Drive 쓰기** 방향 함수입니다. 나머지는 전부 Drive->시트 읽기였습니다.
 *
 * "피드백"시트는 원장과 같은 대우입니다 -- append-only, 사용자 소유, 파이프라인이 절대
 * 지우지 않습니다. 이 함수는 그 시트를 CSV로 통째로 내보내 Drive에 씁니다. 파이프라인은
 * 그 CSV를 읽어 feedback_log.csv에 누적하고, 지표 시트의 "최근의견" 열로만 보여줍니다 --
 * **투자점수를 자동으로 바꾸지 않습니다** (온톨로지.md "피드백은 왜 점수를 자동으로
 * 바꾸지 않는가" 참고). 다음 재채점 때 사람이 참고하는 입력일 뿐입니다.
 *
 * EXPORT_FILE_ID/WATCH_FILE_ID와 같은 이유로 FEEDBACK_FILE_ID를 우선한다 -- 이름 검색은
 *   같은 이름 파일이 여럿이면(Drive의 "업로드 시 Google 문서로 변환" 설정 등으로) 어느 걸
 *   썼는지 알 수 없어진다. File ID를 채워 두면 그 모호함 자체가 없어진다.
 */
function exportFeedback_() {
  var s = sheet_(CFG.SHEET_FEEDBACK, HEAD_FEEDBACK);
  var v = s.getDataRange().getValues();
  if (v.length <= 1) {
    ss_().toast('"' + CFG.SHEET_FEEDBACK + '" 시트에 의견을 먼저 적어주세요' +
      (v.length === 1 ? '' : ' (방금 시트를 만들었습니다)') + '.');
    return;
  }
  var csv = v.map(function (row) {
    return row.map(function (cell) {
      var t = (cell instanceof Date) ? ymd_(cell) : String(cell === null || cell === undefined ? '' : cell);
      return /[",\n]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t;
    }).join(',');
  }).join('\n');
  // ﻿는 BOM -- refreshMetrics()가 읽을 때 벗겨내는 것과 짝을 맞춘다(엑셀-시트 호환).
  var blob = Utilities.newBlob('﻿' + csv, 'text/csv', CFG.FEEDBACK_NAME);

  var file;
  if (CFG.FEEDBACK_FILE_ID) {
    file = DriveApp.getFileById(CFG.FEEDBACK_FILE_ID);
    file.setContent(blob.getDataAsString());
  } else {
    var files = DriveApp.getFilesByName(CFG.FEEDBACK_NAME), found = [];
    while (files.hasNext()) found.push(files.next());
    if (found.length === 0) {
      file = DriveApp.createFile(blob);
    } else if (found.length === 1) {
      found[0].setContent(blob.getDataAsString());
      file = found[0];
    } else {
      throw new Error(CFG.FEEDBACK_NAME + ' 이름의 파일이 ' + found.length + '개입니다. ' +
        '하나만 남기거나 CFG.FEEDBACK_FILE_ID에 File ID를 적으세요.');
    }
  }
  writeMeta_({ '피드백 내보낸 시각': stamp_(new Date()), '피드백 행수': v.length - 1 });
  audit_('exportFeedback_', 'OK', (v.length - 1) + '행 - ' + file.getName());
  ss_().toast('피드백 ' + (v.length - 1) + '행을 Drive로 내보냈습니다 (' + CFG.FEEDBACK_NAME + ')');
}

// ========================================== NAV 스냅샷 - 성과
/**
 * 매일 한 줄씩 쌓습니다. 쌓이면 **포지션의 시계열**이 생깁니다 --
 * 지금 파이프라인에 전혀 없는 것이고, 성과 귀속-드로다운의 전제입니다.
 *
 * 입출금을 수익으로 세지 않습니다. 100만원을 넣은 날 수익률이 +30%가 되면
 *   그 지표는 그날로 죽습니다.
 */
function snapshotNav() {
  var s = need_(CFG.SHEET_POS, '④');
  var v = s.getDataRange().getValues();
  var cash = num_(labeled_(s, '현금(원장계산)')) || 0;
  var nav = num_(labeled_(s, 'NAV'));
  if (nav === null) throw new Error('NAV가 없습니다. ④를 먼저 실행하세요.');

  var L = JSON.parse(PropertiesService.getDocumentProperties().getProperty('ledger') || '{}');
  // * 2026-09-03 -- NAV이력은 브리프 스프레드시트로 이전됐다(월간·가끔 보는 추세 데이터).
  var h = sheet_(CFG.SHEET_HIST, HEAD_HIST, briefSs_());
  var n = 0, maxW = 0, maxT = '';
  for (var i = 3; i < v.length; i++) {
    var t = String(v[i][COL['티커']] || '').trim(); if (!t) continue;
    if ((num_(v[i][COL['보유수량']]) || 0) > 0) n++;
    var w = num_(v[i][COL['비중%']]);
    if (w !== null && w > maxW) { maxW = w; maxT = t; }
  }
  var today = ymd_(new Date());
  var flow = (L.flows || {})[today] || 0;

  var hv = h.getDataRange().getValues();
  var prevNav = null, at = -1;
  for (var j = 1; j < hv.length; j++) {
    var d = hv[j][0] instanceof Date ? ymd_(hv[j][0]) : String(hv[j][0]);
    if (d === today) { at = j + 1; continue; }
    if (d < today) prevNav = num_(hv[j][1]);
  }
  var r = dailyReturn_(prevNav, nav, flow);
  var prevIdx = 1, prevHwm = 1;
  // * 2026-09-08 (v5.6) -- 고정 열 번호(7, 8) 대신 HEAD_HIST에서 찾는다(HEAD_POS/COL과 같은 원칙).
  var _ci = HEAD_HIST.indexOf('누적지수'), _hi = HEAD_HIST.indexOf('최고점');
  for (var j2 = 1; j2 < hv.length; j2++) {
    var d2 = hv[j2][0] instanceof Date ? ymd_(hv[j2][0]) : String(hv[j2][0]);
    if (d2 < today) {
      prevIdx = num_(hv[j2][_ci]) || prevIdx;
      prevHwm = num_(hv[j2][_hi]) || prevHwm;
    }
  }
  var idx = r === null ? prevIdx : prevIdx * (1 + r);
  var hwm = Math.max(prevHwm, idx);
  var row = [today, nav, cash, n, maxW, flow,
             r === null ? '' : r * 100, idx, hwm, hwm > 0 ? (idx / hwm - 1) * 100 : 0];

  // 같은 날 두 번 기록하지 않습니다 -- 중복 행은 나중에 수익률 계산을 조용히 망칩니다.
  if (at > 0) h.getRange(at, 1, 1, HEAD_HIST.length).setValues([row]);
  else h.appendRow(row);
  audit_('snapshotNav', 'OK', today + ' NAV ' + Math.round(nav));
}

/**
 * NAV이력의 가장 최근 드로다운%(음수 또는 0)를 읽는다. 데이터가 없으면 지어내지 않고 null.
 * * 2026-09-03 -- NAV이력이 브리프 스프레드시트로 옮겨간 뒤에도 이 함수를 계속 쓰는 호출부
 *   (computeRebalancing의 참고용 리스크 레짐 각주 등)가 있어서, briefSs_()로 다시 연결한다.
 *   다만 브리프 자체를 못 열면(ID 미설정-권한 문제) 이 함수는 여기서 죽지 않고 null을
 *   돌려준다 -- 참고용 각주 하나 때문에 리밸런싱 계산 전체가 멈추면 안 된다.
 */
function latestDrawdownPct_() {
  var brief;
  try { brief = briefSs_(); } catch (e) { return null; }
  var s = brief.getSheetByName(CFG.SHEET_HIST);
  if (!s) return null;
  var v = s.getDataRange().getValues();
  if (v.length < 2) return null;
  var head = v[0], di = head.indexOf('드로다운%');
  if (di < 0) return null;
  for (var i = v.length - 1; i >= 1; i--) {
    var x = num_(v[i][di]);
    if (x !== null) return x;
  }
  return null;
}

// ========================================== 리스크 지표 (변동성-샤프-소르티노-MDD)
/**
 * "NAV이력"에 이미 쌓인 일간수익률만으로 포트폴리오 전체의 리스크를 정량화한다.
 * 새 데이터를 수집하지 않는다 -- snapshotNav()가 매일 쌓아 온 값을 그대로 쓴다.
 *   그래서 스냅샷을 며칠 안 쌓았으면 표본이 적고, 표본이 적으면 riskMetrics_가
 *   스스로 null을 돌려준다(지어내지 않는다) -- 아래 표에도 표본일수를 항상 같이 적어
 *   숫자만 보고 과신하지 않게 한다.
 * 종목별-바구니별 변동성은 여기 없다 -- 그러려면 종목별 가격 시계열이 있어야 하는데
 *   지금 시트는 포트폴리오 NAV의 시계열만 갖고 있다(가격은 매번 새로 조회하는 스냅샷).
 *   그건 다음 단계 과제로 남겨 둔다(바구니매핑처럼 이 파일에 이유를 적어 둔다).
 * 이건 매매 신호가 아니다 -- 무위험수익률-연율화 계수 가정을 각주에 명시하고,
 *   구간별(30-90-전체 영업일) 표본일수를 항상 옆에 적어 참고용임을 분명히 한다.
 */
function buildRiskMetrics() {
  // * 2026-09-03 -- NAV이력-리스크지표 둘 다 브리프 스프레드시트로 이전됐다.
  var h = need_(CFG.SHEET_HIST, 'NAV 스냅샷 기록', briefSs_());
  var hv = h.getDataRange().getValues();
  if (hv.length < 2) throw new Error('"NAV이력"에 데이터가 없습니다. NAV 스냅샷 기록을 먼저 실행하세요.');
  var head = hv[0], ri = head.indexOf('일간수익률%');
  if (ri < 0) throw new Error('"NAV이력"에 "일간수익률%" 열이 없습니다 -- 시트 구조가 예상과 다릅니다.');

  var allReturns = [];
  for (var i = 1; i < hv.length; i++) {
    var pct = num_(hv[i][ri]);
    allReturns.push(pct === null ? null : pct / 100);   // 표에는 %로 저장, 계산은 소수로
  }

  var windows = [
    { label: '최근 30영업일', n: 30 },
    { label: '최근 90영업일', n: 90 },
    { label: '전체 (' + allReturns.length + '영업일 누적)', n: allReturns.length }
  ];
  var r1 = function (x) { return x === null ? '' : Math.round(x * 1000) / 1000; };
  var pct1 = function (x) { return x === null ? '' : Math.round(x * 1000) / 10; };  // 소수 -> % 표시

  var body = windows.map(function (w) {
    var slice = allReturns.slice(Math.max(0, allReturns.length - w.n));
    var m = riskMetrics_(slice, CFG.TRADING_DAYS, CFG.RISK_FREE_ANNUAL);
    return [w.label, m.n, pct1(m.volAnnual), r1(m.sharpeAnnual), r1(m.sortinoAnnual), pct1(m.mdd)];
  });

  var head2 = ['구간', '표본일수(영업일)', '연율화 변동성%', '연율화 샤프', '연율화 소르티노', '구간 내 최대낙폭%'];
  var s = sheet_(CFG.SHEET_RISK, head2, briefSs_());
  s.clear();
  s.getRange(1, 1, 1, head2.length).setValues([head2]).setFontWeight('bold');
  s.getRange(2, 1, body.length, head2.length).setValues(body);
  s.setFrozenRows(1);

  var dd = latestDrawdownPct_();
  var regime = riskRegimeOf_(dd);
  var foot = body.length + 3;
  s.getRange(foot, 1).setValue(
    '※ 현재 리스크 레짐: ' + regime +
    (dd === null ? ' (NAV이력 데이터 없음)' : ' (최근 드로다운 ' + dd.toFixed(1) + '%, NAV이력 기준)') +
    ' -- 문턱값(-5/-15/-25%)은 관례적 가정이며, 밴드 판정(유지/축소/확대)을 바꾸지 않습니다.');
  s.getRange(foot + 1, 1).setValue(
    '※ 무위험수익률 연 ' + (CFG.RISK_FREE_ANNUAL * 100).toFixed(1) + '%, 연율화 ' + CFG.TRADING_DAYS +
    '영업일 가정입니다(CFG에서 바꿀 수 있습니다). 표본일수가 적으면(특히 30일 미만) 참고용일 뿐입니다. ' +
    '이 표는 매매 신호가 아니라 이미 쌓인 NAV 시계열을 다른 각도로 계산해 보여줄 뿐입니다.');

  audit_('buildRiskMetrics', 'OK', body.map(function (b) { return b[0] + ' n=' + b[1]; }).join(' - '));
  ss_().toast('리스크 지표 갱신 완료 -- 현재 레짐: ' + regime);
}

// ========================================== 기여도 상위-하위 (ARK 리포트 스타일)
/**
 * ARK 4Q25 리포트의 "Biggest Contributors/Detractors" 표를 본떴다 -- 펀드별로 그 분기
 * 수익률에 몇 %p를 기여했는지 상위 5-하위 5를 보여주는 표다.
 *
 * "보유현황"이 이미 계산해 둔 실현손익-미실현손익만 쓴다 -- 새 계산이 아니다.
 * ARK와 달리 분기로 끊지 않는다(원장 시작 이후 누적) -- 이유는 contributionTable_ 주석 참고.
 * 청산한 종목(보유수량 0)도 포함한다 -- foldLedger_는 완전 매도 후에도 실현손익을 지우지
 *   않으므로, 지금은 안 갖고 있어도 과거에 벌었거나 잃은 돈은 누적 기여도에 남아야 정직하다.
 * 가격 조회에 실패해 "보유현황"에서 평가 자체가 빠진 종목(미실현손익 빈칸)은 여기서도
 *   뺀다 -- 0으로 지어내면 "손실도 이익도 없었다"는 거짓 신호가 된다.
 */
function buildContribution() {
  var s = need_(CFG.SHEET_POS, '④');
  var v = s.getDataRange().getValues();
  var nav = num_(labeled_(s, 'NAV'));
  if (nav === null) throw new Error('NAV가 없습니다. ④를 먼저 실행하세요.');

  var positions = [], excluded = [];
  for (var i = 3; i < v.length; i++) {
    var t = String(v[i][COL['티커']] || '').trim(); if (!t) continue;
    var realized = num_(v[i][COL['실현손익']]);
    var unrealized = num_(v[i][COL['미실현손익']]);
    if (unrealized === null) { excluded.push(t); continue; }
    positions.push({ ticker: t, realized: realized === null ? 0 : realized, unrealized: unrealized });
  }

  var CT = contributionTable_(positions, nav, 5);
  var r1 = function (x) { return Math.round(x * 10) / 10; };
  var head = ['순위', '티커', '기여도(%p)', '손익(원)'];

  // * 2026-09-03 -- 기여도는 브리프 스프레드시트로 이전됐다(월간·가끔 보는 추세 데이터).
  var sh = sheet_(CFG.SHEET_CONTRIB, null, briefSs_());
  sh.clear();
  var row = 1;
  sh.getRange(row, 1).setValue('종목별 누적 기여도 -- 상위-하위').setFontWeight('bold'); row += 2;

  sh.getRange(row, 1).setValue('상위 기여 (수익 기여 순)').setFontWeight('bold'); row++;
  sh.getRange(row, 1, 1, head.length).setValues([head]).setFontWeight('bold'); row++;
  var topBody = CT.top.map(function (x, i) { return [i + 1, x.ticker, r1(x.contributionPct), Math.round(x.pnl)]; });
  if (topBody.length) { sh.getRange(row, 1, topBody.length, head.length).setValues(topBody); row += topBody.length; }
  row += 2;

  sh.getRange(row, 1).setValue('하위 기여 (손실 기여 순)').setFontWeight('bold'); row++;
  sh.getRange(row, 1, 1, head.length).setValues([head]).setFontWeight('bold'); row++;
  var botBody = CT.bottom.map(function (x, i) { return [i + 1, x.ticker, r1(x.contributionPct), Math.round(x.pnl)]; });
  if (botBody.length) { sh.getRange(row, 1, botBody.length, head.length).setValues(botBody); row += botBody.length; }
  row += 2;

  sh.getRange(row, 1).setValue(
    '※ 기여도(%p) = (실현손익+미실현손익) ÷ 현재 NAV × 100 -- 원장 시작(계좌 개설) 이후 누적 기준입니다. ' +
    'ARK 분기 리포트처럼 "이번 분기"로 끊은 값이 아닙니다 -- 종목별 과거 시점 가격을 저장해 두지 않아서 ' +
    '지금은 정확한 분기 구간을 계산할 수 없습니다(지어내는 대신 누적으로 정직하게 표시했습니다). ' +
    '보유 종목 수가 10개 미만이면 상위-하위 표에 같은 종목이 겹쳐 나올 수 있습니다.'); row++;
  if (excluded.length) {
    sh.getRange(row, 1).setValue(
      '※ 가격 조회 실패로 "보유현황" 평가에서 제외된 종목은 기여도 계산에도 포함하지 않았습니다: ' +
      excluded.join(', '));
  }

  audit_('buildContribution', 'OK', 'top ' + CT.top.length + ' - bottom ' + CT.bottom.length +
         (excluded.length ? ' - 제외 ' + excluded.length : ''));
  ss_().toast('기여도 상위-하위 표 갱신 완료' + (excluded.length ? ' (제외 ' + excluded.length + '종목)' : ''));
}

// ========================================== 바구니 (50종목 - B1-B2 9개 + B3-B4 8개 + B5 11개 + B6 5개)
// 2026-09-02: NRIX-PSNL-ABBN-IPSEY-ARQQ 5종목이 더해져 45->50종목, B1-B2-B5가 8개
//   균등에서 벗어났다 -- basketMap_()/bmapGrid_()는 바구니 개수-크기를 가정하지 않는 순수
//   함수라 코드 변경은 필요 없다(아래 주석 참고). CSV만 다시 올리면 그대로 반영된다.
/**
 * "지표"와 "관심종목(가격전용)" 두 시트 모두 바구니 열을 갖고 있다(파이프라인이
 * basket_build.py에서 계산해 CSV로 내려보낸 값 -- 시트에서 손으로 고치지 않는다).
 * 여기서는 둘을 합쳐 티커->바구니 매핑만 만든다. 시트가 하나 없어도(예: 관심종목을
 * 아직 새로고침하지 않음) 죽지 않고 있는 것만 쓴다.
 */
function basketMap_() {
  var out = {};
  // * 2026-09-03 -- 관심종목(가격전용)이 브리프 스프레드시트로 옮겨간 뒤에도 바구니 매핑은
  //   여전히 두 시트(지표=메인, 관심종목=브리프)를 합쳐서 만들어야 한다. 브리프를 못 열면
  //   (ID 미설정-권한 문제) 그 쪽만 조용히 건너뛴다 -- 지표만으로도 바구니매핑 자체는 계속
  //   동작해야 하므로, 여기서 예외를 던져 buildBasketMapping-computeRebalancing을 통째로
  //   멈추면 안 된다.
  var sources = [{ name: CFG.SHEET_METRICS, ss: ss_() }];
  try { sources.push({ name: CFG.SHEET_WATCH, ss: briefSs_() }); } catch (e) { /* 브리프 접근 불가 -- 건너뜀 */ }
  sources.forEach(function (src) {
    var s = src.ss.getSheetByName(src.name);
    if (!s) return;
    var v = s.getDataRange().getValues();
    if (!v.length) return;
    var head = v[0], bi = head.indexOf('바구니'), ti = head.indexOf('티커');
    if (bi < 0 || ti < 0) return;
    for (var i = 1; i < v.length; i++) {
      var t = String(v[i][ti] || '').trim();
      if (t && v[i][bi]) out[t] = String(v[i][bi]);
    }
  });
  return out;
}

/**
 * 티커->종목명 매핑(바구니매핑 표의 읽기전용 "종목명" 칸용). basketMap_()과 같은 방식으로
 * "지표"-"관심종목(가격전용)" 두 시트를 합쳐 만든다 -- 새로 조회하지 않고 이미 시트에
 * 표시돼 있는 이름만 그대로 가져온다(지어내지 않는다 원칙, resolvePrice_-bmapGrid_와 동일).
 * 관심종목 시트는 '종목명(한글)'이 있으면 그걸 우선하고 없으면 '종목명'을 쓴다. 두 시트
 * 모두에 있는 티커는 나중에 읽는 관심종목 쪽 값으로 덮어써진다(한글명이 더 읽기 편하므로).
 */
function nameOf_() {
  var out = {};
  var s1 = ss_().getSheetByName(CFG.SHEET_METRICS);
  if (s1) {
    var v1 = s1.getDataRange().getValues();
    if (v1.length) {
      var head1 = v1[0], ti1 = head1.indexOf('티커'), ni1 = head1.indexOf('종목명');
      if (ti1 >= 0 && ni1 >= 0) {
        for (var i1 = 1; i1 < v1.length; i1++) {
          var t1 = String(v1[i1][ti1] || '').trim();
          if (t1 && v1[i1][ni1]) out[t1] = String(v1[i1][ni1]);
        }
      }
    }
  }
  // * 2026-09-03 -- 관심종목(가격전용)은 브리프 스프레드시트에 있다. 브리프를 못 열어도
  //   지표 쪽 이름 매핑(위 s1)은 그대로 살아 있어야 하므로 예외를 삼킨다.
  var briefForNames_;
  try { briefForNames_ = briefSs_(); } catch (e) { briefForNames_ = null; }
  var s2 = briefForNames_ ? briefForNames_.getSheetByName(CFG.SHEET_WATCH) : null;
  if (s2) {
    var v2 = s2.getDataRange().getValues();
    if (v2.length) {
      var head2 = v2[0], ti2 = head2.indexOf('티커');
      var nkoI = head2.indexOf('종목명(한글)'), nI = head2.indexOf('종목명');
      var nameIdx = (nkoI >= 0) ? nkoI : nI;
      if (ti2 >= 0 && nameIdx >= 0) {
        for (var i2 = 1; i2 < v2.length; i2++) {
          var t2 = String(v2[i2][ti2] || '').trim();
          if (t2 && v2[i2][nameIdx]) out[t2] = String(v2[i2][nameIdx]);
        }
      }
    }
  }
  return out;
}

// ========================================== "전략" 시트 공통 접근 (2026-09-04 신설)
/**
 * "전략" 시트는 **사람이 열 순서를 마음대로 바꿔도 되는** 시트다 -- 실제로 사용자가
 *   「지역」「투자스타일」을 「티커」보다 앞에 두는 걸 확인했다. 그래서 이 시트를 읽고 쓰는
 *   4개 함수(computeRebalancing-computeRegionAllocation-buildBasketMapping-
 *   syncTargetsToStrategy_) 전부 고정 열 번호(sv[j][0] 같은)를 쓰면 안 된다 -- 헤더
 *   이름으로 찾는다(metricsMap_-basketMap_과 같은 원칙). 이 헬퍼가 그 유일한 원본이다.
 */
function strategyHead_(st) {
  var lastCol = Math.max(st.getLastColumn(), 1);
  var head = st.getRange(1, 1, 1, lastCol).getValues()[0];
  return {
    head: head,
    tIdx: head.indexOf('티커'), nameIdx: head.indexOf('종목명'),
    targetIdx: head.indexOf('목표비중%'), bandIdx: head.indexOf('허용편차%p'),
    regionIdx: head.indexOf('지역'), styleIdx: head.indexOf('투자스타일'),
    // * 2026-09-11 -- 절대금액 자본계획(computeCapitalPlan). 없으면 -1 -- readStrategy_는 이 열을
    //   **만들지 않는다**(사람 소유 시트의 모양을 조용히 바꾸지 않는다). addCapitalPlanColumn()
    //   메뉴로 사람이 한 번 추가한다.
    planIdx: head.indexOf(CFG.STRAT_PLAN_COL)
  };
}

/**
 * "전략" 시트를 표준화해서 읽는다. 부수효과 하나: 「종목명」 열이 없으면 "티커" 바로
 *   오른쪽에 새로 만들고(요청: "티커 옆에 종목명이 있으면 직관적"), 있으면 매번
 *   nameOf_()로 다시 채운다 -- 사람이 직접 입력하는 열이 아니라 지표-바구니매핑처럼
 *   읽기전용 참고용이라 매번 덮어써도 안전하다(못 찾은 티커는 지어내지 않고 빈칸).
 */
function readStrategy_() {
  var st = sheet_(CFG.SHEET_STRAT, ['티커', '종목명', '목표비중%', '허용편차%p', '지역', '투자스타일']);
  var H = strategyHead_(st);
  if (H.tIdx < 0) throw new Error('"전략" 시트에 "티커" 열이 없습니다 -- 헤더를 확인하세요.');
  if (H.nameIdx < 0) {
    st.insertColumnAfter(H.tIdx + 1);
    st.getRange(1, H.tIdx + 2).setValue('종목명').setFontWeight('bold');
    H = strategyHead_(st);
  }
  // * 2026-09-04 -- "버킷"을 "투자스타일"로 개명(위 v5.2->v5.3 changelog ① 참고). 기존
  //   시트에 옛 이름("버킷")으로 된 열이 있으면 헤더 셀 텍스트만 갈아 끼운다(데이터·열
  //   위치는 안 건드림) -- 한 번만 실행되고 이후엔 styleIdx가 바로 잡힌다(멱등, 종목명
  //   자동 생성과 같은 자가치유 패턴).
  if (H.styleIdx < 0) {
    var oldStyleIdx = H.head.indexOf('버킷');
    if (oldStyleIdx >= 0) {
      st.getRange(1, oldStyleIdx + 1).setValue('투자스타일');
      H = strategyHead_(st);
    }
  }

  var v = st.getDataRange().getValues();
  var NM = nameOf_();
  var rows = [], nameBody = [];
  for (var j = 1; j < v.length; j++) {
    var t = String(v[j][H.tIdx] || '').trim().toUpperCase();
    nameBody.push([t ? (NM[t] || '') : '']);
    if (!t) continue;
    rows.push({
      ticker: t,
      target: H.targetIdx >= 0 ? num_(v[j][H.targetIdx]) : null,
      band: (H.bandIdx >= 0 && num_(v[j][H.bandIdx]) !== null) ? num_(v[j][H.bandIdx]) : 1,
      region: (H.regionIdx >= 0 && v[j][H.regionIdx]) ? String(v[j][H.regionIdx]).trim() : '',
      style: (H.styleIdx >= 0 && v[j][H.styleIdx]) ? String(v[j][H.styleIdx]).trim() : '',
      plan: H.planIdx >= 0 ? num_(v[j][H.planIdx]) : null     // 2026-09-11 -- 목표투자금액(원), 없으면 null
    });
  }
  if (v.length > 1) st.getRange(2, H.nameIdx + 1, v.length - 1, 1).setValues(nameBody);

  // * 2026-09-04 -- 4개 시트(전략-바구니매핑-리밸런싱-바구니현황) 역할 재정의 요청에 따라,
  //   "전략"에는 역할 안내를 셀 값이 아니라 **노트**(코멘트)로만 붙인다 -- 이 시트는 사람이
  //   직접 소유한 데이터라 셀 값이나 행을 함부로 늘리지 않는다는 원칙을 그대로 지킨다.
  //   매번 덮어써도 안전하다(읽기전용 안내문일 뿐, 데이터가 아니다).
  st.getRange(1, H.tIdx + 1).setNote(
    '이 시트의 역할: 목표비중(및 지역-투자스타일 태그)의 유일한 원본입니다 -- 사람이 직접 입력합니다. ' +
    '"바구니매핑" 시트에서 바구니별로 묶어 입력해도 결과는 그 즉시 여기로 반영됩니다(반대 방향 -- ' +
    '여기를 고친다고 그 표가 자동으로 안 바뀜 -- 그 표를 다시 새로고침해야 보입니다). "리밸런싱"과 ' +
    '"바구니현황"은 여기 값을 읽어 계산만 하는 결과 화면입니다 -- 거기서 직접 고쳐도 다음 재계산 ' +
    '때 덮어써지고 여기엔 반영되지 않습니다.');

  return { rows: rows, hasRegion: H.regionIdx >= 0, hasStyle: H.styleIdx >= 0, hasPlan: H.planIdx >= 0 };
}

// ========================================== 리밸런싱
/**
 * 목표비중은 **사람이 정합니다** -- 전략 시트는 사용자 소유입니다.
 * 지표에서 사라진 티커가 있어도 **행을 지우지 않습니다.** 표시만 합니다.
 *
 * 단위를 하나로 못 박습니다: 목표비중-현재비중-허용편차 전부 **퍼센트 단위 숫자**입니다.
 *   (12.5 = 12.5%) 한쪽만 비율(0.125)로 두면 화면에 1250%가 찍힙니다.
 *
 * 바구니별 요약도 여기서 같이 만든다. 종목별 리밸런싱과 **같은 res 배열**에서 집계하므로
 *   둘이 서로 다른 숫자를 낼 수가 없다 -- 별도로 다시 계산하면 그게 어긋남의 시작이다.
 */
function computeRebalancing() {
  var s = need_(CFG.SHEET_POS, '④');
  var v = s.getDataRange().getValues();
  var nav = num_(labeled_(s, 'NAV'));
  if (nav === null) throw new Error('NAV가 없습니다. ④를 먼저 실행하세요.');

  var cur = {};
  for (var i = 3; i < v.length; i++) {
    var t = String(v[i][COL['티커']] || '').trim(); if (!t) continue;
    cur[t] = num_(v[i][COL['비중%']]);
  }

  // * 2026-09-04 -- 「지역」-「투자스타일」 두 열을 추가했다. readStrategy_()가
  //   헤더 이름으로 읽으므로 사용자가 열 순서를 바꿔도(실제로 지역-투자스타일을 티커보다
  //   앞에 둔 사례를 확인했다) 안 깨진다 -- 구버전 "전략" 시트(지역-투자스타일 없음)에서도
  //   죽지 않는다.
  var S = readStrategy_();
  var rows = [], have = {}, styleByTicker = {};
  S.rows.forEach(function (r) {
    have[r.ticker] = 1;
    styleByTicker[r.ticker] = r.style || '';
    rows.push({ ticker: r.ticker, target: r.target, band: r.band,
                current: cur[r.ticker] === undefined ? null : cur[r.ticker] });
  });
  // 보유 중인데 전략에 없는 종목은 **추가**만 합니다. 지우지 않습니다.
  Object.keys(cur).forEach(function (t3) {
    if (!have[t3]) rows.push({ ticker: t3, target: null, band: 1, current: cur[t3] });
  });

  var res = rebalance_(rows, nav);
  // * 2026-09-04 -- 「투자스타일」(가치/트레이딩)을 표시열로 붙인다. rebalance_()는
  //   순수 계산부(node로 독립 검증됨)라 손대지 않는다 -- ticker로 다시 찾아 붙일 뿐, 새 판단이
  //   아니라 "전략" 시트에 사람이 적은 태그를 그대로 옮기는 것이다.
  var head = ['티커', '목표비중%', '현재비중%', '차이%p', '허용편차%p', '조치', '금액', '투자스타일'];
  var body = res.map(function (r) {
    return [r.ticker, r.target, r.current === null ? '' : r.current,
            r.gap === null ? '' : r.gap, r.band, r.act,
            r.amount === null ? '' : Math.round(r.amount), styleByTicker[r.ticker] || ''];
  });
  var rb = sheet_('리밸런싱', head);
  rb.clear();
  rb.getRange(1, 1, 1, head.length).setValues([head]).setFontWeight('bold');
  if (body.length) rb.getRange(2, 1, body.length, head.length).setValues(body);
  rb.setFrozenRows(1);
  rb.getRange(body.length + 3, 1).setValue(
    '※ 계산일 뿐 주문이 아닙니다. 목표비중 합 = ' +
    res.reduce(function (a, b) { return a + (b.target || 0); }, 0).toFixed(1) + '%');
  // * 체계적 리밸런싱을 위한 참고 정보 -- 종목별 판정(유지/축소/확대)에는 관여하지 않는다.
  //   NAV이력의 드로다운%를 riskRegimeOf_로 재분류해 보여줄 뿐, 새 계산이 아니다.
  var _dd = latestDrawdownPct_();
  rb.getRange(body.length + 4, 1).setValue(
    '※ 참고용 리스크 레짐: ' + riskRegimeOf_(_dd) +
    (_dd === null ? ' (NAV이력 데이터 없음)' : ' (최근 드로다운 ' + _dd.toFixed(1) + '%)') +
    ' -- 밴드 판정(유지/축소/확대)에 영향을 주지 않습니다. 상세는 "리스크지표" 시트를 보세요.');
  // * 2026-09-04 -- 4개 시트(전략-바구니매핑-리밸런싱-바구니현황) 역할 재정의 요청에 따라,
  //   구조는 그대로 두고 각 시트에 역할 안내문만 추가한다. 이 시트가 "종목별" 결과라는 점과
  //   "바구니현황"이 그 짝(바구니별 결과)이라는 점을 명시한다.
  rb.getRange(body.length + 6, 1).setValue(
    '※ 이 시트의 역할: "전략"에 사람이 적은 목표비중과 "보유현황"의 현재비중을 종목별로 비교한 ' +
    '계산 결과입니다(입력이 아니라 결과 화면 -- 여기서 직접 고쳐도 다음 재계산 때 덮어써집니다). ' +
    '같은 계산을 바구니 단위로 묶어 보려면 "바구니현황" 시트를, 목표비중을 바구니별로 편하게 ' +
    '입력하려면 "바구니매핑" 시트를 보세요.');

  // -- 바구니별 요약. 전략 시트에 종목별로 적은 목표비중을 바구니 단위로 묶어서 보여줄 뿐,
  //   여기서 새 숫자를 계산하지 않는다(res를 그대로 집계) -- 종목별 표와 절대 어긋나지 않는다.
  var BM = basketMap_();
  var bs = {};
  res.forEach(function (r) {
    var b = BM[r.ticker] || '(바구니 미배정)';
    if (!bs[b]) bs[b] = { n: 0, target: 0, current: 0, haveTarget: false, haveCurrent: false };
    bs[b].n++;
    if (r.target !== null) { bs[b].target += r.target; bs[b].haveTarget = true; }
    if (r.current !== null) { bs[b].current += r.current; bs[b].haveCurrent = true; }
  });
  var r1 = function (x) { return Math.round(x * 10) / 10; };
  var bHead = ['바구니', '종목수', '목표비중%합', '현재비중%합', '차이%p'];
  var bBody = Object.keys(bs).sort().map(function (b) {
    var x = bs[b];
    var t = x.haveTarget ? r1(x.target) : '';
    var c = x.haveCurrent ? r1(x.current) : '';
    return [b, x.n, t, c, (x.haveTarget && x.haveCurrent) ? r1(x.target - x.current) : ''];
  });
  var bk = sheet_('바구니현황', bHead);
  bk.clear();
  bk.getRange(1, 1, 1, bHead.length).setValues([bHead]).setFontWeight('bold');
  if (bBody.length) bk.getRange(2, 1, bBody.length, bHead.length).setValues(bBody);
  bk.setFrozenRows(1);
  bk.getRange(bBody.length + 3, 1).setValue(
    '※ 이 시트의 역할: "리밸런싱"(종목별 결과)과 짝을 이루는 바구니별 결과 화면입니다. ' +
    '"전략" 시트의 종목별 목표비중을 바구니로 묶어 합산했을 뿐, 여기서 새로 계산하지 않습니다. ' +
    '바구니 자체에 목표비중을 직접 입력하는 기능은 아닙니다 -- 종목별 입력("전략" 또는 ' +
    '"바구니매핑")이 유일한 소유 값입니다.');

  audit_('computeRebalancing', 'OK', body.length + '행 - 바구니 ' + bBody.length + '개');

  // * 2026-09-11 -- 절대금액 자본계획을 같은 자리에서 같이 갱신한다(리밸런싱의 "옆 표").
  //   실패해도 리밸런싱 결과를 되돌리지 않는다 -- 감사로그에만 남긴다.
  try { computeCapitalPlan(); } catch (e) { audit_('computeCapitalPlan', 'NG', String(e)); }
}

// ========================================== 절대금액 자본계획 (2026-09-11 신설)
/**
 * "계획한 자본을 얼마나 집행했는가" -- "투자 포트폴리오"(2025-12 개인 시트) 검토에서 유일하게
 *   가져온 설계 축. 그 시트는 %-of-NAV가 아니라 종목별 **목표투자금액(원)**을 적고 투자누적·
 *   부족금액·달성률을 봤다. 계좌가 대부분 현금인 구축 초기에 맞는 렌즈다(NAV 대비 비중은
 *   전부 "확대"로 나와 정보가 없다).
 *
 * 그 시트의 결함은 가져오지 않는다: ① 투자누적을 오늘 환율로 다시 계산해 매일 움직였다 --
 *   여기서는 보유현황 「취득원가」(foldLedger_가 거래 시점 환율로 굳힌 값)를 그대로 쓴다.
 *   ② 실현손익이 세 곳에서 달랐다 -- 여기는 한 배열(capitalPlan_ 결과)에서 종목별 표·
 *   투자스타일별 표·합계를 전부 뽑아 어긋날 수가 없다. ③ "미달성 TOP"이 #REF!였다 --
 *   여기는 정렬만으로 같은 표를 만든다.
 *
 * 새 판단이 없다: 사람이 적은 목표금액과 이미 계산된 취득원가의 뺄셈·나눗셈뿐이다. 매수
 *   권장 금액·분할 횟수 같은 건 넣지 않았다(검토에서 보류). "계산일 뿐 주문이 아닙니다".
 */
function computeCapitalPlan() {
  var S = readStrategy_();
  var cp = sheet_(CFG.SHEET_CAPPLAN);
  cp.clear();

  if (!S.hasPlan) {
    // 열이 없으면 계산하지 않고 안내만 -- "전략" 시트는 사람 소유라 여기서 열을 만들지 않는다.
    cp.getRange(1, 1).setValue('자본계획 -- 아직 계산할 수 없습니다').setFontWeight('bold');
    cp.getRange(2, 1).setValue(
      '"전략" 시트에 「' + CFG.STRAT_PLAN_COL + '」 열이 없습니다. 메뉴 > "전략에 목표투자금액(원) 열 추가"를 ' +
      '한 번 실행한 뒤 종목별 목표 금액(원)을 적고, 이 메뉴(또는 리밸런싱 계산)를 다시 실행하세요. ' +
      '비워 두거나 0인 종목은 "계획없음"으로 표시됩니다(0 = 지금은 자본을 붙이지 않는다는 뜻).');
    audit_('computeCapitalPlan', 'OK', '전략에 ' + CFG.STRAT_PLAN_COL + ' 열 없음 -- 안내만');
    return;
  }

  // 투자누적 = 보유현황 취득원가 (없으면 0 -- 보유하지 않은 종목). 보유현황이 없으면 ③을 먼저.
  var ps = need_(CFG.SHEET_POS, '③ 원장 -> 보유현황');
  var pv = ps.getDataRange().getValues();
  var invested = {}, held = {};
  for (var i = 3; i < pv.length; i++) {
    var t = String(pv[i][COL['티커']] || '').trim();
    if (!t) continue;
    held[t] = 1;
    invested[t] = num_(pv[i][COL['취득원가']]) || 0;
  }
  var cash = num_(labeled_(ps, '현금(원장계산)'));

  var rows = [], inStrat = {};
  S.rows.forEach(function (r) {
    inStrat[r.ticker] = 1;
    rows.push({ ticker: r.ticker, plan: r.plan, invested: invested[r.ticker] || 0, style: r.style });
  });
  // 보유 중인데 전략에 없는 종목은 **추가**만 한다(리밸런싱과 같은 원칙). 지우지 않는다.
  Object.keys(held).forEach(function (t) {
    if (!inStrat[t]) rows.push({ ticker: t, plan: null, invested: invested[t] || 0, style: '' });
  });

  var R = capitalPlan_(rows, cash);
  var NM = nameOf_();
  var head = ['티커', '종목명', '투자스타일', CFG.STRAT_PLAN_COL, '투자누적(원·취득원가)',
              '부족금액(원)', '달성률%', '상태'];
  var body = R.rows.map(function (o) {
    return [o.ticker, NM[o.ticker] || '', o.style === '(투자스타일 미태깅)' ? '' : o.style,
            o.plan === null ? '' : o.plan, Math.round(o.invested),
            o.gap === null ? '' : Math.round(o.gap), o.pct === null ? '' : o.pct, o.state];
  });
  cp.getRange(1, 1, 1, head.length).setValues([head]).setFontWeight('bold');
  if (body.length) cp.getRange(2, 1, body.length, head.length).setValues(body);
  cp.setFrozenRows(1);

  var T = R.total, r0 = body.length + 3;
  var sum = [
    ['목표금액 합(계획 있는 ' + T.nPlanned + '종목)', Math.round(T.plan)],
    ['투자누적 합(같은 종목)', Math.round(T.invested)],
    ['달성률%', T.pct === null ? '' : T.pct],
    ['남은 집행액 합(부족금액 > 0만)', Math.round(T.remaining)],
    ['계획 초과분 합', Math.round(T.over)],
    ['계획 밖 투자누적(계획없음 ' + T.nNoPlan + '종목)', Math.round(T.unplannedInvested)],
    ['현금(원장계산)', cash === null ? '' : Math.round(cash)],
    ['현금 - 남은 집행액', T.cashMinusRemaining === null ? '' : Math.round(T.cashMinusRemaining)],
    ['상태별 종목수', '미집행 ' + T.nUnstarted + ' · 집행중 ' + T.nInProgress + ' · 계획도달 ' + T.nReached]
  ];
  cp.getRange(r0, 1).setValue('요약').setFontWeight('bold');
  cp.getRange(r0 + 1, 1, sum.length, 2).setValues(sum);

  var r1 = r0 + 1 + sum.length + 2;
  var sHead = ['투자스타일', '종목수', '목표금액합', '투자누적합', '남은 집행액합', '달성률%'];
  var sBody = Object.keys(R.byStyle).sort().map(function (k) {
    var s = R.byStyle[k];
    return [k, s.n, Math.round(s.plan), Math.round(s.invested), Math.round(s.remaining),
            s.pct === null ? '' : s.pct];
  });
  cp.getRange(r1, 1).setValue('투자스타일별 (전략 시트의 태그를 그대로 묶음)').setFontWeight('bold');
  cp.getRange(r1 + 1, 1, 1, sHead.length).setValues([sHead]).setFontWeight('bold');
  if (sBody.length) cp.getRange(r1 + 2, 1, sBody.length, sHead.length).setValues(sBody);

  var r2 = r1 + 2 + sBody.length + 2;
  cp.getRange(r2, 1).setValue(
    '※ 계산일 뿐 매수 지시가 아닙니다. 목표투자금액(원)은 "전략" 시트에 사람이 적은 값이고, ' +
    '투자누적은 "보유현황"의 취득원가(거래 시점 환율로 굳은 값 -- 오늘 환율로 다시 계산하지 않음)입니다. ' +
    '"리밸런싱"(NAV 대비 비중%)과 축이 다릅니다 -- 이 표는 "계획한 자본을 얼마나 집행했나"만 봅니다. ' +
    '부족금액이 음수면 계획을 넘어 집행한 것이고, 그 초과분은 다른 종목의 부족을 메우지 않습니다.');

  audit_('computeCapitalPlan', 'OK',
         body.length + '행 - 계획 ' + T.nPlanned + ' - 남은 집행액 ' + Math.round(T.remaining));
  ss_().toast('자본계획 ' + body.length + '종목 -- 남은 집행액 ' + Math.round(T.remaining).toLocaleString() + '원');
}

/**
 * "전략" 표 **바로 오른쪽 빈 열**에 「목표투자금액(원)」 헤더를 한 번 추가한다(값은 사람이 적는다).
 *   사람 소유 시트라 자동 실행 경로(readStrategy_)에서는 절대 만들지 않고, 이 메뉴로만 만든다.
 *
 * * 2026-09-11 (v5.11 첫 실행 직후 수정) -- 처음엔 "헤더 행의 마지막 열 + 1"에 붙였는데, 실제
 *   "전략" 시트는 표(A~G) 오른쪽에 빈 열(H)을 두고 I~K에 지역 목표 60/30/10과 목표비중 합
 *   (K1=100.017)을 따로 두고 있어서 헤더가 표에서 떨어진 L열에 생겼다 -- 사람이 보면 "입력할
 *   열이 없다". 그래서 「티커」 오른쪽으로 헤더가 이어지다가 **처음 비는 열**(그 열 아래도 전부
 *   비어 있을 때만)에 붙인다. 이미 다른 자리에 헤더가 있는데 그 열이 비어 있으면(값을 아직
 *   안 적었으면) 표 옆으로 옮긴다 -- 값이 하나라도 있으면 옮기지 않고 그 자리를 알려만 준다.
 */
function addCapitalPlanColumn() {
  var st = sheet_(CFG.SHEET_STRAT, ['티커', '종목명', '목표비중%', '허용편차%p', '지역', '투자스타일']);
  var H = strategyHead_(st);
  if (H.tIdx < 0) throw new Error('"전략" 시트에 "티커" 열이 없습니다 -- 헤더를 확인하세요.');
  var v = st.getDataRange().getValues();
  var maxC = Math.max(st.getLastColumn(), H.head.length);

  function columnEmptyBelowHeader(cIdx) {          // 0-based 열 인덱스, 2행부터 끝까지 비었는가
    for (var r = 1; r < v.length; r++) {
      if (String((v[r] && v[r][cIdx] !== undefined) ? v[r][cIdx] : '').trim() !== '') return false;
    }
    return true;
  }
  // 「티커」 오른쪽으로 헤더가 이어지다가 처음 비는 열. 그 열 아래도 비어 있어야 한다(옆 표를
  //   덮어쓰지 않기 위해). 끝까지 못 찾으면 마지막 열 + 1.
  var want = -1;
  for (var c = H.tIdx + 1; c <= maxC; c++) {
    var hv = String((H.head[c] === undefined || H.head[c] === null) ? '' : H.head[c]).trim();
    if (hv === '' && columnEmptyBelowHeader(c)) { want = c; break; }
  }
  if (want < 0) want = maxC;

  var note = '종목별로 붙이려는 자본의 절대금액(원). 사람이 직접 적습니다. 비우거나 0이면 "자본계획" 표에서 ' +
             '"계획없음"으로 표시됩니다. 목표비중%(NAV 대비)와 다른 축입니다 -- 둘 다 적어도 되고 하나만 적어도 됩니다.';

  if (H.planIdx >= 0) {
    if (H.planIdx === want || H.planIdx < want) {
      ss_().toast('"전략"에 「' + CFG.STRAT_PLAN_COL + '」 열이 이미 있습니다 (' + (H.planIdx + 1) + '번째 열)');
      return;
    }
    if (!columnEmptyBelowHeader(H.planIdx)) {
      ss_().toast('「' + CFG.STRAT_PLAN_COL + '」 열이 ' + (H.planIdx + 1) + '번째 열에 이미 있고 값도 있어 옮기지 않았습니다.');
      return;
    }
    // 헤더만 있고 값이 없는 떨어진 열 -> 표 옆으로 옮긴다(값이 없으니 잃을 것이 없다)
    st.getRange(1, H.planIdx + 1).clearContent().clearNote();
    st.getRange(1, want + 1).setValue(CFG.STRAT_PLAN_COL).setFontWeight('bold').setNote(note);
    audit_('addCapitalPlanColumn', 'OK', (H.planIdx + 1) + '번째 열(빈 열) -> ' + (want + 1) + '번째 열로 이동');
    ss_().toast('「' + CFG.STRAT_PLAN_COL + '」 헤더를 표 옆 ' + (want + 1) + '번째 열로 옮겼습니다 -- 종목별 금액(원)을 적으세요.');
    return;
  }

  st.getRange(1, want + 1).setValue(CFG.STRAT_PLAN_COL).setFontWeight('bold').setNote(note);
  audit_('addCapitalPlanColumn', 'OK', (want + 1) + '번째 열에 추가');
  ss_().toast('"전략" ' + (want + 1) + '번째 열에 「' + CFG.STRAT_PLAN_COL + '」을 추가했습니다 -- 종목별 금액(원)을 적으세요.');
}

// ========================================== 지역배분 (다음 구현 후보 ②, 2026-09-04)
/**
 * 지역배분 현재 vs 목표(장기) 괴리 뷰.
 *
 * 통화 != 지역이다 -- MUFG는 USD로 상장된 ADR이지만 지역은 일본이다(밸류에이션 워크북 자체가
 *   엔화 기준, duckdb_setup.py에서 실제로 잡은 통화 혼동 버그와 같은 함정). 그래서 지역은
 *   환율-구글심볼에서 자동으로 뽑아내지 않는다 -- "전략" 시트에 사람이 티커별로 직접
 *   태깅한다(「투자스타일」과 같은 자리, 같은 원칙: 파이프라인이 지어내지 않고 사람이 적는다).
 *
 * CFG.REGION_TARGETS(60/30/10)는 인터뷰에서 사용자가 밝힌 **장기 목표**이지 지금 당장
 *   강제할 리밸런싱 밴드가 아니다 -- computeRebalancing()처럼 "축소/확대"를 자동 판정하지
 *   않고 괴리%p만 보여준다. 실행 여부는 사람이 정한다.
 *
 * 새 숫자를 계산하지 않는다. "보유현황"의 비중%을 지역별로 묶어 합산할 뿐이다
 *   (computeRebalancing()의 바구니현황과 같은 패턴 -- 계산은 한 곳에서만).
 */
function computeRegionAllocation() {
  var s = need_(CFG.SHEET_POS, '④');
  var v = s.getDataRange().getValues();
  var nav = num_(labeled_(s, 'NAV'));
  if (nav === null) throw new Error('NAV가 없습니다. ④를 먼저 실행하세요.');
  var cash = num_(labeled_(s, '현금(원장계산)')) || 0;

  var cur = {};
  for (var i = 3; i < v.length; i++) {
    var t = String(v[i][COL['티커']] || '').trim(); if (!t) continue;
    cur[t] = num_(v[i][COL['비중%']]);
  }

  var S = readStrategy_();
  var regionByTicker = {};
  S.rows.forEach(function (r) { if (r.region) regionByTicker[r.ticker] = r.region; });

  // * 2026-09-04(추가) -- "바구니현황"은 목표비중%합(전략 기준)과 현재비중%합을 나란히
  //   보여주는데, 여기는 그동안 현재비중%합만 있고 목표는 CFG.REGION_TARGETS(장기 정책)
  //   뿐이었다 -- "지금 「전략」에 적어 둔 목표비중들을 지역별로 합치면 장기 목표에 맞는가"를
  //   확인할 길이 없는 비대칭이었다("검수" 요청으로 발견). computeRebalancing()의 바구니별
  //   집계와 같은 패턴으로 S.rows의 target을 지역별로 더해 "목표비중%합(전략기준)" 열을
  //   추가한다 -- 새 계산이 아니라 "전략" 값을 지역 태그로 묶어 합산할 뿐이다.
  var byRegion = {}, stTickerSet = {};
  S.rows.forEach(function (r) {
    stTickerSet[r.ticker] = 1;
    var rg2 = r.region || '(지역 미태깅)';
    if (!byRegion[rg2]) byRegion[rg2] = { n: 0, current: 0, haveCurrent: false, target: 0, haveTarget: false };
    byRegion[rg2].n++;
    if (r.target !== null) { byRegion[rg2].target += r.target; byRegion[rg2].haveTarget = true; }
  });
  Object.keys(cur).forEach(function (t3) {
    var w = cur[t3];
    var r = regionByTicker[t3] || '(지역 미태깅)';
    if (!byRegion[r]) byRegion[r] = { n: 0, current: 0, haveCurrent: false, target: 0, haveTarget: false };
    // "전략"에 아예 없고 보유만 있는 종목은 위 루프에서 n이 안 세어졌으니 여기서 보정한다
    //   (전략에는 있는데 지역 태그만 없는 종목은 위에서 이미 "(지역 미태깅)"으로 세어졌다 --
    //   여기서 또 세면 중복이다).
    if (!stTickerSet[t3]) byRegion[r].n++;
    if (w !== null) { byRegion[r].current += w; byRegion[r].haveCurrent = true; }
  });

  var r1 = function (x) { return Math.round(x * 10) / 10; };
  // 목표는 있는데 보유가 0인 지역도 행으로 보여준다 -- 없으면 "여기가 완전히 비어 있다"는
  //   가장 중요한 신호가 화면에서 사라진다.
  var regionSet = {};
  Object.keys(byRegion).forEach(function (r) { regionSet[r] = 1; });
  Object.keys(CFG.REGION_TARGETS).forEach(function (r) { regionSet[r] = 1; });
  var bHead = ['지역', '종목수', '목표비중%합(전략기준)', '현재비중%합', '목표비중%(장기)',
               '차이%p(현재-장기)', '차이%p(전략목표-장기)', '비고'];
  var bBody = Object.keys(regionSet).sort().map(function (r) {
    var x = byRegion[r] || { n: 0, current: 0, haveCurrent: false, target: 0, haveTarget: false };
    var c = x.haveCurrent ? r1(x.current) : (x.n ? '' : 0);
    var st2 = x.haveTarget ? r1(x.target) : (x.n ? '' : 0);
    var tgt = CFG.REGION_TARGETS[r];
    var note = (!S.hasRegion) ? '"전략" 시트에 지역 열이 없습니다 -- 추가하세요' :
               (r === '(지역 미태깅)' ? '"전략" 시트에서 이 종목들의 지역을 태깅하세요' : '');
    return [r, x.n, st2, c, tgt === undefined ? '(목표 미설정)' : tgt,
            (typeof c === 'number' && tgt !== undefined) ? r1(c - tgt) : '',
            (typeof st2 === 'number' && tgt !== undefined) ? r1(st2 - tgt) : '', note];
  });
  bBody.push(['현금 (' + CFG.BASE_CCY + ')', '', '', nav > 0 ? r1(cash / nav * 100) : '', '', '', '',
              '지역 배분 집계에서 제외 (통화 보유일 뿐 지역 투자가 아님)']);

  var rg = sheet_('지역배분', bHead);
  rg.clear();
  rg.getRange(1, 1, 1, bHead.length).setValues([bHead]).setFontWeight('bold');
  if (bBody.length) rg.getRange(2, 1, bBody.length, bHead.length).setValues(bBody);
  rg.setFrozenRows(1);
  rg.getRange(bBody.length + 3, 1).setValue(
    '※ "전략" 시트의 지역 태깅(사람 입력)을 "보유현황" 비중%·"전략" 목표비중%과 묶어 ' +
    '합산했을 뿐입니다. "목표비중%(장기)"는 장기 정책 목표이지 지금 당장의 리밸런싱 강제 ' +
    '기준이 아닙니다 -- 실행 여부는 사람이 정합니다. "차이%p(전략목표-장기)"가 크면, ' +
    '지금 "전략"에 적어 둔 목표비중들을 실제로 다 채워도 장기 목표에서 벗어난다는 뜻입니다 ' +
    '("차이%p(현재-장기)"는 이미 보유한 것 기준이라 이 신호를 못 잡습니다 -- 둘은 다른 질문에 ' +
    '답합니다).');

  audit_('computeRegionAllocation', 'OK', bBody.length + '행');
}

// ========================================== 바구니 시각화 (원형-막대)
/**
 * "바구니현황"(computeRebalancing이 만든 비중 집계)과 "지표"(투자점수)를 합쳐
 * 바구니별 요약표를 만들고, 그 위에 차트 세 개를 얹는다.
 *   ① 원형 -- 바구니별 목표비중 구성
 *   ② 막대(그룹) -- 바구니별 목표비중 vs 현재비중 (리밸런싱 이탈이 한눈에 보인다)
 *   ③ 막대 -- 바구니별 평균 투자점수 (미채점 종목은 평균에서 제외)
 *
 * 새 숫자를 계산하지 않는다. 비중은 "바구니현황" 값을 그대로 가져다 쓴다 --
 *   여기서 다시 합산하면 리밸런싱 표와 어긋날 수 있다(같은 사고가 computeRebalancing
 *   주석에도 적혀 있다: 계산은 한 곳에서만).
 * 두 번 눌러도 차트가 쌓이지 않는다 -- 그리기 전에 이 시트의 기존 차트를 전부 지운다
 *   (프로젝트의 "두 번 돌려도 같은가" 규율, gas_sim.js ⑭와 같은 원칙).
 * 평균 투자점수는 "지표"에 실제로 있는 종목만 센다 -- 가격전용 10종목(일본 4-영국 1-국내 5)은
 *   구조적으로 투자점수가 없으므로(SEC 비대상) 채점종목수 분모에서 자연히 빠진다.
 *   0점으로 세면 안 되고, 분모를 8로 우기면 안 된다.
 */
function buildBasketCharts() {
  var bk = need_('바구니현황', '리밸런싱 계산 (바구니별 요약 포함)');
  var bv = bk.getDataRange().getValues();
  if (bv.length < 2) throw new Error('"바구니현황"에 데이터가 없습니다. 리밸런싱 계산을 먼저 실행하세요.');
  var bhead = bv[0], bidx = {};
  bhead.forEach(function (h, i) { bidx[String(h).trim()] = i; });
  ['바구니', '종목수', '목표비중%합', '현재비중%합'].forEach(function (c) {
    if (bidx[c] === undefined)
      throw new Error('"바구니현황"에 "' + c + '" 열이 없습니다 -- 시트 구조가 예상과 다릅니다.');
  });

  var M = metricsMap_().map;
  var BM = basketMap_();
  var scoreAgg = {};
  Object.keys(M).forEach(function (t) {
    var b = BM[t]; if (!b) return;
    if (!scoreAgg[b]) scoreAgg[b] = { sum: 0, n: 0, total: 0 };
    scoreAgg[b].total++;
    var sc = M[t].score;
    if (sc !== null) { scoreAgg[b].sum += sc; scoreAgg[b].n++; }
  });
  var r1 = function (x) { return Math.round(x * 10) / 10; };

  // * 시트 차트는 데이터 범위 안에 빈 칸(공백 문자열)이 하나라도 있으면 통째로 렌더링을
  //   거부한다 -- "열 N에는 숫자를 입력해야 합니다"로 죽고 차트가 아예 안 그려진다.
  //   그런데 "바구니현황"은 목표비중이 없으면 **일부러 빈칸**을 남긴다(0%로 지어내지
  //   않으려고 -- computeRebalancing 주석 참고). 그 원칙 자체는 맞다. 문제는 차트 엔진이
  //   빈칸을 못 받아 준다는 것뿐이다. 그래서 **표에는 그대로 두되(원본은 안 건드린다)**,
  //   차트에 넣는 값만 0으로 채운다 -- 그리고 그 사실을 아래 각주에 명시한다. 조용히
  //   지어내는 것과 "0으로 대체했다고 적어 두고 대체하는 것"은 다르다.
  var numOr0 = function (v) { return (v === '' || v === null || v === undefined) ? 0 : v; };

  var rows = [];
  for (var i = 1; i < bv.length; i++) {
    var name = String(bv[i][bidx['바구니']] || '').trim();
    if (!name) continue;
    var sa = scoreAgg[name];
    var avgScore = (sa && sa.n > 0) ? r1(sa.sum / sa.n) : '';
    rows.push([
      name, bv[i][bidx['종목수']],
      numOr0(bv[i][bidx['목표비중%합']]), numOr0(bv[i][bidx['현재비중%합']]), numOr0(avgScore),
      (sa ? sa.n : 0) + '/' + (sa ? sa.total : 0)
    ]);
  }
  if (!rows.length) throw new Error('바구니 데이터가 비어 있습니다. 리밸런싱 계산을 다시 실행하세요.');

  var head = ['바구니', '종목수', '목표비중%합', '현재비중%합', '평균투자점수', '채점종목수'];
  // * 2026-09-03 -- 바구니차트는 브리프 스프레드시트로 이전됐다. 읽어오는 "바구니현황"은
  //   그대로 메인에 있다(리밸런싱 직후 바로 보는 결과물이라 메인에 남기기로 함) -- 그래서
  //   이 함수는 메인에서 읽고 브리프에 쓰는, 방향이 다른 유일한 케이스다.
  var cs = sheet_(CFG.SHEET_BCHART, head, briefSs_());
  // * 차트는 clear()로 안 지워진다 -- 시트 값과 별개 객체다. 먼저 지우지 않으면
  //   재실행마다 차트가 겹쳐 쌓인다(실제로 그렇게 나는 실패 모드다).
  cs.getCharts().forEach(function (c) { cs.removeChart(c); });
  cs.clear();
  cs.getRange(1, 1, 1, head.length).setValues([head]).setFontWeight('bold');
  cs.getRange(2, 1, rows.length, head.length).setValues(rows);
  cs.setFrozenRows(1);

  var nR = rows.length;
  var labelRange = cs.getRange(1, 1, nR + 1, 1);              // 바구니 (머리글 포함 -- 범례에 쓰인다)
  var targetRange = cs.getRange(1, 3, nR + 1, 1);              // 목표비중%합
  var targetCurRange = cs.getRange(1, 3, nR + 1, 2);           // 목표비중%합 - 현재비중%합 (연속열)
  var scoreRange = cs.getRange(1, 5, nR + 1, 1);               // 평균투자점수

  var pie = cs.newChart()
    .setChartType(Charts.ChartType.PIE)
    .addRange(labelRange).addRange(targetRange)
    .setPosition(nR + 4, 1, 0, 0)
    .setOption('title', '바구니별 목표비중 구성 (%)')
    .setOption('pieHole', 0.4)
    .setOption('width', 480).setOption('height', 320)
    .build();
  cs.insertChart(pie);

  var bar1 = cs.newChart()
    .setChartType(Charts.ChartType.COLUMN)
    .addRange(labelRange).addRange(targetCurRange)
    .setPosition(nR + 4, 9, 0, 0)
    .setOption('title', '바구니별 목표비중 vs 현재비중 (%)')
    .setOption('width', 480).setOption('height', 320)
    .build();
  cs.insertChart(bar1);

  var bar2 = cs.newChart()
    .setChartType(Charts.ChartType.COLUMN)
    .addRange(labelRange).addRange(scoreRange)
    .setPosition(nR + 22, 1, 0, 0)
    .setOption('title', '바구니별 평균 투자점수 (미채점 종목 제외)')
    .setOption('legend', { position: 'none' })
    .setOption('vAxis', { minValue: 0, maxValue: 10 })
    .setOption('width', 480).setOption('height', 320)
    .build();
  cs.insertChart(bar2);

  cs.getRange(nR + 40, 1).setValue(
    '※ 비중은 "바구니현황"(리밸런싱 계산) 값을 그대로 가져왔습니다 -- 여기서 다시 계산하지 않습니다. ' +
    '평균 투자점수는 SEC 정기보고 대상(지표에 있는) 종목만으로 계산했습니다 -- ' +
    '가격전용 관심종목(일본 4-영국 1-국내 5)은 구조적으로 투자점수가 없어 분모에서 빠집니다. ' +
    '차트 렌더링 제약상 목표비중-현재비중-평균투자점수의 빈 값(데이터 없음)은 0으로 표시했습니다 -- ' +
    '실제 "0%/0점"이 아니라 "아직 값이 없다"는 뜻입니다. 정확한 값은 "바구니현황"-"지표" 원본을 보세요.');

  audit_('buildBasketCharts', 'OK', rows.length + '개 바구니 - 차트 3개 (원형1-막대2)');
  ss_().toast('바구니 시각화 ' + rows.length + '개 바구니 - 차트 3개 갱신');
}

// ========================================== 바구니매핑 (목표비중 입력 창구)
/**
 * "전략" 시트는 종목이 세로로 45여 줄 나열돼 있어 바구니별로 비중을 맞춰보기 불편하다는
 * 요청으로 만든 표다. 바구니(B1~B6) 6개를 가로로, 그 안의 종목(B1~B5는 8개, B6는 5개)을
 * 세로로 배치한 매트릭스 -- 여기 "목표비중%" 칸에 숫자를 적으면 **같은 티커의 "전략" 시트 목표비중%가
 * 즉시 갱신**된다(아래 onEdit 참고). 그래서 이제부터는 "전략" 시트를 직접 열 필요 없이
 * 이 표 하나로 비중을 정하고 조정하면 된다 -- "전략"은 계산 엔진(computeRebalancing)이
 * 읽는 내부 저장소로만 남는다.
 *
 * 새 숫자를 지어내지 않는다. 바구니 소속(basketMap_)은 파이프라인이 이미 내려보낸 값이고,
 *   목표비중은 여전히 100% 사람이 정한다 -- 이 표는 입력 UI를 바꿀 뿐 판단을 대신하지 않는다.
 * 재실행해도 값이 사라지지 않는다 -- 매번 "전략" 시트의 **현재** 목표비중%를 다시 읽어
 *   그리드를 채운다(전략이 source of truth, 이 표는 그 위에 얹은 편집용 뷰).
 * 바구니별 합계 행은 참고용 SUM 수식이다 -- 100%를 넘거나 모자라도 막지 않는다
 *   (여러 바구니에 걸친 전체 배분은 사람의 선택 영역).
 */
function buildBasketMapping() {
  var BM = basketMap_();
  if (!Object.keys(BM).length)
    throw new Error('바구니 데이터가 없습니다. ①지표 새로고침 또는 관심종목 새로고침을 먼저 실행하세요.');
  var grid = bmapGrid_(BM);
  var NM = nameOf_();

  // * 2026-09-04 -- 고정 열 번호로 읽던 걸 헤더 이름 기반(strategyHead_)으로 바꿨다 --
  //   "전략" 시트가 지역-투자스타일을 티커보다 앞에 두는 등 열 순서가 바뀌어도 안 깨진다.
  // * 2026-09-04 -- readStrategy_()를 먼저 호출해 "종목명" 열이 없으면 만들고 채운다.
  //   리밸런싱 계산을 한 번도 안 돌리고 바구니매핑부터 눌러도 "전략"에 종목명 열이 생기게
  //   해서, 어느 메뉴를 먼저 실행하든 동작이 같아지게 한다(반환값은 안 쓴다 -- 여기 필요한
  //   건 부수효과인 열 생성-채우기뿐이고, 목표비중은 아래에서 원본 셀 값을 그대로 다시 읽는다
  //   -- num_()으로 한번 걸러진 값을 쓰면 빈칸이 null로 바뀌어 "0으로 지어내지 않는다" 원칙이
  //   깨진다).
  readStrategy_();
  var st = sheet_(CFG.SHEET_STRAT);
  var H = strategyHead_(st);
  if (H.tIdx < 0 || H.targetIdx < 0)
    throw new Error('"전략" 시트에 "티커"-"목표비중%" 열이 필요합니다.');
  var sv = st.getDataRange().getValues();
  var curTarget = {}, stTickers = {};
  for (var i = 1; i < sv.length; i++) {
    var t = String(sv[i][H.tIdx] || '').trim().toUpperCase();
    if (!t) continue;
    curTarget[t] = sv[i][H.targetIdx];
    stTickers[t] = 1;
  }

  // * 2026-09-04 신설 -- 유니버스(바구니매핑 그리드)에 새로 나타난 티커를 "전략"에도
  //   빈 행으로 만들어 둔다(목표비중은 비워 둔다 -- 사람이 아직 안 정했다는 뜻을 그대로
  //   보존, 0으로 지어내지 않는다). 반대로 "전략"에는 있는데 지금 유니버스 그리드에는
  //   없는 티커(종목 교체-상장폐지 등, 예: OXIG-ABBN 대체)는 **지우지 않는다** -- 이
  //   프로젝트의 "사용자 소유 행은 어떤 경우에도 지우지 않는다" 원칙 그대로다. 대신
  //   아래 각주에 이름을 나열해 사람이 직접 정리 여부를 판단하게 한다("표시만 한다").
  var gridTickers = {};
  grid.forEach(function (g) { g.tickers.forEach(function (t) { gridTickers[t] = 1; }); });
  var addedTickers = [];
  Object.keys(gridTickers).sort().forEach(function (t) {
    if (stTickers[t]) return;
    var row = [];
    for (var k = 0; k < H.head.length; k++) row.push('');
    row[H.tIdx] = t;
    if (H.nameIdx >= 0) row[H.nameIdx] = NM[t] || '';
    st.appendRow(row);
    stTickers[t] = 1;
    addedTickers.push(t);
  });
  var orphanTickers = Object.keys(stTickers).filter(function (t) { return !gridTickers[t]; }).sort();

  var s = sheet_(CFG.SHEET_BMAP);
  s.clear();

  grid.forEach(function (g) {
    s.getRange(g.titleRow, g.tickerCol, 1, 3).merge().setValue(g.basket).setFontWeight('bold')
      .setHorizontalAlignment('center').setBackground('#e8eaed');
    s.getRange(g.headRow, g.tickerCol, 1, 3).setValues([['종목', '종목명', '목표비중%']]).setFontWeight('bold');
    var body = g.tickers.map(function (t) {
      return [t, NM[t] || '', (curTarget[t] === undefined) ? '' : curTarget[t]];
    });
    if (body.length) s.getRange(g.dataStartRow, g.tickerCol, body.length, 3).setValues(body);
    var wCol = columnToLetter_(g.weightCol);
    s.getRange(g.sumRow, g.tickerCol).setValue('합계').setFontWeight('bold');
    s.getRange(g.sumRow, g.weightCol)
      .setFormula('=SUM(' + wCol + g.dataStartRow + ':' + wCol + (g.sumRow - 1) + ')')
      .setFontWeight('bold');
  });

  s.setFrozenRows(2);
  SpreadsheetApp.flush();   // * 합계(SUM) 수식이 이 실행이 끝나기 전에 눈에 보이는 값으로 계산되게 한다
  var lastRow = grid.reduce(function (m, g) { return Math.max(m, g.sumRow); }, 0);
  var noteLines = [
    '※ 이 시트의 역할: "전략"을 바구니별로 묶어서 보여주는 대체 입력 창구입니다 -- "전략"을 ' +
    '대신하지 않고, 여기서 입력한 값은 그 즉시 "전략"에 그대로 반영됩니다(반대 방향은 안 됩니다 -- ' +
    '"전략"을 직접 고쳐도 이 표는 다음 새로고침 때에만 따라옵니다).',
    '※ "종목명"은 참고용 읽기전용 칸입니다 -- 파이프라인이 채우며, 여기서 직접 고쳐도 다음 갱신 때 ' +
    '덮어써집니다. "목표비중%" 칸에 입력하면 같은 티커의 "전략" 시트 목표비중%가 셀 편집 즉시 자동 ' +
    '갱신됩니다 -- "전략"을 직접 열어 고치실 필요가 없습니다. 이 표는 매수-매도 추천이 아니라 입력 ' +
    '창구일 뿐이며, 비중은 여전히 전적으로 사람이 정합니다. "합계" 행은 참고용 수식이라 100%를 넘거나 ' +
    '모자라도 막지 않습니다. 바구니는 한 줄에 ' + BMAP_BLOCKS_PER_ROW + '개씩 배치되며 그보다 많아지면 ' +
    '자동으로 다음 줄로 넘어갑니다. 반영 확인-최종 계산은 메뉴의 "리밸런싱 계산"을 실행해 ' +
    '"바구니현황"-"리밸런싱" 시트에서 보세요.'
  ];
  if (addedTickers.length)
    noteLines.push('※ 유니버스에 새로 나타난 ' + addedTickers.length + '종목을 "전략"에 빈 행으로 추가했습니다 (' +
      addedTickers.join(', ') + ') -- 목표비중은 비어 있으니 이 표나 "전략"에서 직접 입력하세요.');
  if (orphanTickers.length)
    noteLines.push('※ "전략"에는 있지만 지금 유니버스(이 표)에는 없는 ' + orphanTickers.length + '종목이 ' +
      '있습니다 (' + orphanTickers.join(', ') + ') -- 종목 교체-상장폐지 등으로 빠졌을 수 있습니다. ' +
      '"전략" 행은 자동으로 안 지우니, 필요 없으면 "전략"에서 직접 삭제하세요.');
  noteLines.forEach(function (line, idx) { s.getRange(lastRow + 2 + idx, 1).setValue(line); });

  audit_('buildBasketMapping', 'OK', grid.length + '개 바구니 - ' +
         Math.ceil(grid.length / BMAP_BLOCKS_PER_ROW) + '줄 - 신규 ' + addedTickers.length +
         ' - 유니버스밖 ' + orphanTickers.length);
  ss_().toast('바구니매핑 표 갱신 완료 -- 여기서 목표비중을 입력하세요.', 'buildBasketMapping', 5);
}

/**
 * "유니버스밖 종목 정리" -- buildBasketMapping()이 각주로만 알려주던 "전략에는 있지만 지금
 * 유니버스(바구니매핑 그리드)에는 없는 티커"(종목 교체·상장폐지 등, 예: OXIG/ABBN/IPSEY 대체
 * 전 티커)를 이 메뉴에서 실제로 지울 수 있게 한다. 2026-09-04 -- 사용자가 "대체 종목은 삭제
 * 하고 관리하면 어때?"라고 물어 opt-in 메뉴 방식을 골랐다(자동 삭제도, 방치도 아닌 절충).
 *
 * "사용자 소유 행은 어떤 경우에도 자동으로 지우지 않는다" 원칙은 그대로 지킨다 -- 이 함수는
 * **그 순간 사용자가 대화상자에서 직접 "예"를 눌렀을 때만** 지운다(자동 실행·트리거 경유
 * 호출은 없음, 메뉴를 사람이 직접 눌러야만 도는 함수). 대상이 있어도 "아니오"를 누르거나
 * 대화상자를 닫으면 아무 것도 안 바뀐다.
 *
 * 대상 판정 로직은 buildBasketMapping()의 orphanTickers 계산과 동일하다(basketMap_()→
 * bmapGrid_()로 지금 유니버스 그리드를 다시 모으고, "전략"의 티커 중 거기 없는 것만 고른다) --
 * 새 판단을 만들지 않고 이미 각주로 보여주던 것과 같은 기준을 그대로 쓴다.
 */
function cleanupOrphanTickers() {
  var BM = basketMap_();
  var grid = bmapGrid_(BM);
  var gridTickers = {};
  grid.forEach(function (g) { g.tickers.forEach(function (t) { gridTickers[t] = 1; }); });

  readStrategy_();   // "종목명" 열이 없으면 만들어 채운다(buildBasketMapping과 같은 부수효과) -- 반환값은 안 씀
  var st = sheet_(CFG.SHEET_STRAT);
  var H = strategyHead_(st);
  if (H.tIdx < 0) throw new Error('"전략" 시트에 "티커" 열이 필요합니다.');
  var sv = st.getDataRange().getValues();
  var orphanRows = [];   // {row, ticker, name} -- row는 1-based 시트 행 번호
  for (var i = 1; i < sv.length; i++) {
    var t = String(sv[i][H.tIdx] || '').trim().toUpperCase();
    if (!t || gridTickers[t]) continue;
    orphanRows.push({ row: i + 1, ticker: t, name: H.nameIdx >= 0 ? String(sv[i][H.nameIdx] || '') : '' });
  }

  var ui = SpreadsheetApp.getUi();
  if (!orphanRows.length) {
    ui.alert('정리할 종목이 없습니다', '"전략"의 모든 티커가 지금 유니버스(바구니매핑 그리드) 안에 있습니다.',
      ui.ButtonSet.OK);
    audit_('cleanupOrphanTickers', 'OK', '대상 없음');
    return;
  }

  var listText = orphanRows.map(function (r) { return r.ticker + (r.name ? '(' + r.name + ')' : ''); }).join(', ');
  var resp = ui.alert(
    '유니버스밖 종목 ' + orphanRows.length + '개를 "전략"에서 지울까요?',
    listText + '\n\n종목 교체·상장폐지 등으로 지금 유니버스(바구니매핑 그리드)에는 없지만 "전략"에는 ' +
    '남아 있는 행입니다. "예"를 누르면 이 행들을 "전략"에서 즉시 삭제합니다(되돌리려면 시트 편집 ' +
    '기록을 직접 여셔야 합니다). "아니오"를 누르면 아무 것도 지우지 않습니다.',
    ui.ButtonSet.YES_NO);
  if (resp !== ui.Button.YES) {
    audit_('cleanupOrphanTickers', '취소', listText);
    return;
  }

  // 뒤에서부터 지운다 -- 위에서부터 지우면 아직 안 지운 뒤쪽 행들의 실제 행 번호가 하나씩
  // 당겨져 orphanRows에 미리 적어 둔 row 값과 어긋난다.
  orphanRows.slice().sort(function (a, b) { return b.row - a.row; })
    .forEach(function (r) { st.deleteRows(r.row, 1); });

  audit_('cleanupOrphanTickers', 'OK', orphanRows.length + '개 삭제: ' + listText);
  ss_().toast(orphanRows.length + '개 종목을 "전략"에서 지웠습니다.', 'cleanupOrphanTickers', 5);
}

/**
 * "바구니매핑" 시트를 사람이 직접 편집했을 때만 반응하는 심플 트리거다.
 * (스크립트가 buildBasketMapping()으로 값을 쓸 때는 onEdit이 발동하지 않는다 --
 *  Apps Script의 기본 동작이며, 그래서 표를 다시 그려도 무한루프에 빠지지 않는다.)
 *
 * 다른 시트 편집에는 전혀 관여하지 않는다 -- 맨 처음에 시트 이름부터 확인하고 아니면 즉시 반환.
 * 여러 칸을 한번에 붙여넣어도(범위 편집) 목표비중% 열에 해당하는 칸만 골라 반영한다.
 *
 * 어느 칸이 "목표비중%" 입력 칸인지 정적 열 패턴(짝수 열이다 등)으로 추측하지 않는다 --
 *   basketMap_()으로 바구니를 다시 모으고 bmapGrid_()로 지금 배치를 다시 계산해, 편집된
 *   칸이 그 배치에서 어느 바구니의 weightCol-데이터 행 범위 안에 있는지로 판정한다. 배치가
 *   바뀌어도(한 줄에 몇 개씩 두는지, 바구니가 몇 개인지) onEdit을 따로 손볼 필요가 없다 --
 *   bmapGrid_()가 유일한 정답 소스이기 때문이다.
 */
function onEdit(e) {
  try {
    if (!e || !e.range) return;
    var sh = e.range.getSheet();
    if (sh.getName() !== CFG.SHEET_BMAP) return;

    var grid = bmapGrid_(basketMap_());
    var startRow = e.range.getRow(), startCol = e.range.getColumn();
    var nRows = e.range.getNumRows(), nCols = e.range.getNumColumns();
    var changed = {};
    for (var r = 0; r < nRows; r++) {
      for (var c = 0; c < nCols; c++) {
        var row = startRow + r, col = startCol + c;
        var block = null;
        for (var gi = 0; gi < grid.length; gi++) {
          var g = grid[gi];
          if (col === g.weightCol && row >= g.dataStartRow && row < g.sumRow) { block = g; break; }
        }
        if (!block) continue;
        var ticker = String(sh.getRange(row, block.tickerCol).getValue() || '').trim().toUpperCase();
        if (!ticker) continue;
        changed[ticker] = sh.getRange(row, col).getValue();
      }
    }
    if (Object.keys(changed).length) syncTargetsToStrategy_(changed);
  } catch (err) {
    // onEdit은 실패해도 사용자가 방금 친 입력 자체는 막지 않는다 -- 감사로그에만 조용히 남긴다.
    try { audit_('onEdit', '실패', String(err)); } catch (e2) { /* 로그마저 실패하면 포기 */ }
  }
}

/** 바구니매핑에서 바뀐 {티커: 목표비중%}를 "전략" 시트에 그대로 옮겨 적는다. 판단은 없다 -- 값 전달뿐. */
function syncTargetsToStrategy_(changed) {
  // * 2026-09-04 -- 고정 열(2번째 = 목표비중%라는 가정)로 쓰면, "전략" 열 순서가 바뀐
  //   실사용 시트에서 엉뚱한 열(예: 투자스타일)에 목표비중 값을 덮어쓰는 사고가 난다. 헤더
  //   이름으로 열을 찾아 쓴다(strategyHead_).
  var st = sheet_(CFG.SHEET_STRAT, ['티커', '종목명', '목표비중%', '허용편차%p', '지역', '투자스타일']);
  var H = strategyHead_(st);
  if (H.tIdx < 0 || H.targetIdx < 0)
    throw new Error('"전략" 시트에 "티커"-"목표비중%" 열이 필요합니다.');
  var sv = st.getDataRange().getValues();
  var rowOf = {};
  for (var i = 1; i < sv.length; i++) {
    var t = String(sv[i][H.tIdx] || '').trim().toUpperCase();
    if (t) rowOf[t] = i + 1;
  }
  Object.keys(changed).forEach(function (t) {
    var v = changed[t];
    if (rowOf[t]) {
      st.getRange(rowOf[t], H.targetIdx + 1).setValue(v);
    } else {
      // 새 행도 열 순서에 안 얽매인다 -- 헤더 폭만큼 빈 배열을 만들고 티커-목표비중% 칸만 채운다.
      var row = [];
      for (var k = 0; k < H.head.length; k++) row.push('');
      row[H.tIdx] = t; row[H.targetIdx] = v;
      st.appendRow(row);
      rowOf[t] = st.getLastRow();
    }
  });
  audit_('onEdit->전략동기화', 'OK', Object.keys(changed).join(',') + ' 목표비중 갱신');
}

// ========================================== Shin Invest 보드
/**
 * "바구니 우선순위 + 종목 성격표" -- 사용자가 요청한 바구니 넘버링-성격 분류를
 * 하나의 시트에 담는다.
 *
 * 여기서 새로 만드는 판단은 없다. 두 가지를 재배열해서 보여줄 뿐이다:
 *   ① 바구니 우선순위 = 그 바구니 소속 종목들의 **기존 투자점수 평균**으로 5개 바구니를
 *      1~5위로 줄 세운 것. (buildBasketCharts의 평균투자점수와 같은 계산 -- 새 숫자 아니다)
 *   ② 종목 성격 = 그 종목의 **기존 판정-건전성등급**을 characterOf_()로 다시 이름 붙인 것.
 *      (PURE 블록 -- node로 별도 검증됨)
 * 리밸런싱/전략 시트에 의존하지 않는다 -- 지표-관심종목(가격전용)만 있으면 돈다.
 *   그래서 "전체 순서대로 실행" 직후 곧바로 눌러도 된다(computeRebalancing 불필요).
 * 이건 매수 추천이 아니다. 각주에 그 사실과 판정-건전성등급의 출처를 명시한다.
 */
function buildShinInvestBoard() {
  var MM = metricsMap_(), M = MM.map, order = MM.order;
  var BM = basketMap_();

  // 관심종목(가격전용) -- 있으면 성격표에 같이 올린다(분류불가로, SEC 비대상이라 판정 자체가 없다).
  // * 2026-09-03 -- 관심종목은 브리프 스프레드시트에 있다. 브리프를 못 열어도(ID 미설정 등)
  //   이 보드는 지표만으로 계속 만들어져야 하므로 watch는 그냥 빈 배열로 남긴다.
  var watch = [];
  var wss; try { wss = briefSs_(); } catch (e) { wss = null; }
  var ws = wss ? wss.getSheetByName(CFG.SHEET_WATCH) : null;
  if (ws) {
    var wv = ws.getDataRange().getValues();
    if (wv.length > 1) {
      var wh = wv[0], wi = {}; wh.forEach(function (h, i) { wi[String(h).trim()] = i; });
      for (var wr = 1; wr < wv.length; wr++) {
        var wt = String(wv[wr][wi['티커']] || '').trim();
        if (wt) watch.push({ ticker: wt, name: wv[wr][wi['종목명']] });
      }
    }
  }

  var basketAgg = {};
  order.forEach(function (t) {
    var b = M[t].basket; if (!b) return;
    if (!basketAgg[b]) basketAgg[b] = { sum: 0, n: 0, total: 0 };
    basketAgg[b].total++;
    if (M[t].score !== null) { basketAgg[b].sum += M[t].score; basketAgg[b].n++; }
  });
  var r1 = function (x) { return Math.round(x * 10) / 10; };
  var basketList = Object.keys(basketAgg).map(function (b) {
    var a = basketAgg[b];
    return { name: b, avg: a.n > 0 ? r1(a.sum / a.n) : null, scored: a.n, total: a.total };
  });
  if (!basketList.length)
    throw new Error('바구니 데이터가 없습니다. ① 지표 새로고침을 먼저 실행하세요.');
  // 평균투자점수가 없는(전부 미채점인) 바구니는 맨 뒤로 -- null을 -Infinity 취급.
  basketList.sort(function (a, b) { return (b.avg === null ? -Infinity : b.avg) -
                                            (a.avg === null ? -Infinity : a.avg); });
  var priorityOf = {};
  basketList.forEach(function (b, i) { priorityOf[b.name] = i + 1; });

  var head1 = ['우선순위', '바구니', '평균투자점수', '채점종목수', '성격 분포(장기/공격적/관망/미채점)'];
  var body1 = basketList.map(function (b) {
    var counts = { '장기(마켓체인저 후보)': 0, '공격적(비주류)': 0, '관망': 0, '분류불가(미채점)': 0 };
    order.forEach(function (t) {
      if (M[t].basket !== b.name) return;
      counts[characterOf_(M[t].verdict, M[t].grade)]++;
    });
    return [priorityOf[b.name], b.name, b.avg === null ? '' : b.avg, b.scored + '/' + b.total,
            counts['장기(마켓체인저 후보)'] + '/' + counts['공격적(비주류)'] + '/' +
            counts['관망'] + '/' + counts['분류불가(미채점)']];
  });

  var head2 = ['바구니우선순위', '바구니', '티커', '종목명', '판정', '건전성등급', '투자점수', '신뢰도', '성격'];
  var body2 = order.map(function (t) {
    var b = M[t].basket || '(바구니 미배정)';
    return [priorityOf[b] || '', b, t, M[t].name, M[t].verdict, M[t].grade,
            M[t].score === null ? '' : M[t].score, M[t].conf === null ? '' : M[t].conf,
            characterOf_(M[t].verdict, M[t].grade)];
  }).concat(watch.map(function (w) {
    var b = BM[w.ticker] || '(바구니 미배정)';
    return [priorityOf[b] || '', b, w.ticker, w.name, '', '', '', '', '분류불가(SEC 비대상)'];
  }));
  // 우선순위 -> 바구니 안에서는 투자점수 내림차순(미채점은 맨 뒤)으로 보기 좋게 정렬.
  body2.sort(function (a, b) {
    if (a[0] !== b[0]) return (a[0] || 999) - (b[0] || 999);
    var sa = a[6] === '' ? -Infinity : a[6], sb = b[6] === '' ? -Infinity : b[6];
    return sb - sa;
  });

  // * 2026-09-03 -- Shin Invest 보드는 브리프 스프레드시트로 이전됐다.
  var s = sheet_(CFG.SHEET_SHIN, null, briefSs_());
  s.clear();
  s.getRange(1, 1).setValue('Shin Invest -- 바구니 우선순위').setFontWeight('bold');
  s.getRange(2, 1, 1, head1.length).setValues([head1]).setFontWeight('bold');
  if (body1.length) s.getRange(3, 1, body1.length, head1.length).setValues(body1);

  var r2 = body1.length + 5;
  s.getRange(r2, 1).setValue('종목별 성격표').setFontWeight('bold');
  s.getRange(r2 + 1, 1, 1, head2.length).setValues([head2]).setFontWeight('bold');
  if (body2.length) s.getRange(r2 + 2, 1, body2.length, head2.length).setValues(body2);
  s.setFrozenRows(0);

  var footR = r2 + 2 + body2.length + 2;
  s.getRange(footR, 1).setValue(
    '※ 이 보드는 투자 자문이 아닙니다 -- 매수-매도 추천을 새로 만들지 않았습니다. ' +
    '"바구니 우선순위"는 그 바구니 소속 종목들의 기존 투자점수 평균으로 5개를 줄 세운 것이고, ' +
    '"성격"은 기존 판정-건전성등급(둘 다 "지표" 시트에 이미 있는, 사람이 검증한 값)을 ' +
    'characterOf_() 규칙으로 다시 이름 붙인 것뿐입니다 -- 장기=판정 중립~중립상단 & 건전성 A/B, ' +
    '공격적=판정이 이미 고위험 투기/투기적로 채점된 종목, 그 외는 관망. ' +
    '가격전용 관심종목(일본 4-영국 1-국내 5)은 SEC 비대상이라 판정 자체가 없어 분류불가로 둡니다. ' +
    '최종 판단과 매매는 본인 책임입니다.');

  audit_('buildShinInvestBoard', 'OK',
         basketList.length + '개 바구니 - 종목 ' + body2.length + '행');
  ss_().toast('Shin Invest 보드 갱신 -- 바구니 ' + basketList.length + '개 - 종목 ' + body2.length + '개');
}

// ========================================== 원장 입력 다이얼로그 (2026-09-11 신설)
//
// BioTech Trading System(GAS 프로토타입) 검토에서 가져온 UX 의도 하나 -- "평단가를 암산해서
// 셀에 옮겨 적다가 실수한다"는 부분만 없앤다. 계산은 새로 안 만든다: 저장은 원장 시트에
// appendRow 한 줄뿐이고, 그 뒤 실제 포지션 재계산은 기존 rebuildPositions()(③)를 그대로
// 부른다. ④ 평가-비중-NAV는 실시간가를 새로 조회하는 단계라 여기서 대신 누르지 않는다 --
// 사람이 원할 때 직접 누른다.

/** 원장에 거래를 기록하는 모달 다이얼로그를 띄웁니다. 메뉴에서만 호출합니다(getUi 필요). */
function showLedgerEntryDialog() {
  var today = ymd_(new Date());
  var html = HtmlService.createHtmlOutput(
    '<style>' +
    'body{font-family:Arial,sans-serif;padding:16px;font-size:13px;color:#202124;}' +
    '.row{margin-bottom:10px;}' +
    'label{display:block;margin-bottom:4px;font-weight:bold;}' +
    'input,select{width:100%;padding:6px;border:1px solid #ccc;border-radius:4px;box-sizing:border-box;font-size:13px;}' +
    'button{background:#1a73e8;color:#fff;padding:9px 16px;border:none;border-radius:4px;' +
    'cursor:pointer;width:100%;font-size:14px;margin-top:6px;}' +
    'button:disabled{background:#9aa0a6;cursor:default;}' +
    '.hint{font-size:11px;color:#666;margin-top:2px;}' +
    '.err{color:#c5221f;font-size:12px;margin-top:8px;white-space:pre-wrap;}' +
    '</style>' +
    '<div class="row"><label>구분</label>' +
    '<select id="kind" onchange="toggleFields()">' +
    '<option value="매수">매수</option>' +
    '<option value="매도">매도</option>' +
    '<option value="입금">입금</option>' +
    '<option value="출금">출금</option>' +
    '<option value="배당">배당</option>' +
    '<option value="이자">이자</option>' +
    '<option value="기타비용">기타비용</option>' +
    '</select></div>' +
    '<div class="row"><label>일자</label><input type="date" id="date" value="' + today + '"></div>' +
    '<div class="row" id="tickerRow"><label>티커</label><input type="text" id="ticker" placeholder="예: AAPL"></div>' +
    '<div class="row" id="qtyRow"><label>수량</label><input type="number" id="qty" step="any" placeholder="매도도 양수로 적습니다"></div>' +
    '<div class="row"><label id="priceLabel">단가</label><input type="number" id="price" step="any"></div>' +
    '<div class="row"><label>수수료</label><input type="number" id="fee" step="any" value="0"></div>' +
    '<div class="row"><label>거래환율</label><input type="number" id="fx" step="any" placeholder="비우면 1로 처리(원화 거래 등)">' +
    '<div class="hint">해외주식 매수 시점의 환율입니다. 취득원가에 그대로 굳습니다(오늘 환율로 다시 계산하지 않습니다).</div></div>' +
    '<div class="row"><label>메모</label><input type="text" id="memo"></div>' +
    '<button id="submitBtn" onclick="submit_()">원장에 기록</button>' +
    '<div class="err" id="err"></div>' +
    '<script>' +
    'var CASH_KIND = {"입금":1,"출금":1,"배당":1,"이자":1,"기타비용":1};' +
    'function toggleFields(){' +
    '  var k = document.getElementById("kind").value;' +
    '  var isCash = !!CASH_KIND[k];' +
    '  document.getElementById("tickerRow").style.display = isCash ? "none" : "block";' +
    '  document.getElementById("qtyRow").style.display = isCash ? "none" : "block";' +
    '  document.getElementById("priceLabel").textContent = isCash ? "금액" : "단가";' +
    '}' +
    'toggleFields();' +
    'function submit_(){' +
    '  var btn = document.getElementById("submitBtn");' +
    '  var errEl = document.getElementById("err");' +
    '  errEl.textContent = "";' +
    '  var data = {' +
    '    kind: document.getElementById("kind").value,' +
    '    date: document.getElementById("date").value,' +
    '    ticker: document.getElementById("ticker").value,' +
    '    qty: document.getElementById("qty").value,' +
    '    price: document.getElementById("price").value,' +
    '    fee: document.getElementById("fee").value,' +
    '    fx: document.getElementById("fx").value,' +
    '    memo: document.getElementById("memo").value' +
    '  };' +
    '  btn.disabled = true; btn.textContent = "기록 중...";' +
    '  google.script.run' +
    '    .withSuccessHandler(function(res){' +
    '      if (res && res.ok) { google.script.host.close(); }' +
    '      else {' +
    '        errEl.textContent = (res && res.message) || "알 수 없는 오류";' +
    '        btn.disabled = false; btn.textContent = "원장에 기록";' +
    '      }' +
    '    })' +
    '    .withFailureHandler(function(e){' +
    '      errEl.textContent = String(e);' +
    '      btn.disabled = false; btn.textContent = "원장에 기록";' +
    '    })' +
    '    .recordLedgerEntry(data);' +
    '}' +
    '</script>'
  ).setWidth(360).setHeight(580);
  SpreadsheetApp.getUi().showModalDialog(html, '원장에 거래 기록');
}

/**
 * 다이얼로그에서 google.script.run으로 호출되는 서버 콜백. 검증 규칙은 foldLedger_()와
 * 똑같이 맞춘다(수량-단가는 매도도 양수, 현금성 구분은 금액을 "단가" 칸에 적는다 등) --
 * 여기서 새 규칙을 만들지 않는다. 원장 시트는 append만 하고 기존 행은 절대 안 건드린다.
 */
function recordLedgerEntry(data) {
  try {
    var kindLabel = String((data && data.kind) || '').trim();
    var kind = KIND[kindLabel.toUpperCase()] || KIND[kindLabel];
    if (!kind) return { ok: false, message: '구분을 다시 선택하세요.' };

    var date = String((data && data.date) || '').trim() || ymd_(new Date());

    var feeRaw = data && data.fee;
    var fee = (feeRaw === '' || feeRaw === undefined || feeRaw === null) ? 0 : Number(feeRaw);
    if (isNaN(fee) || fee < 0) return { ok: false, message: '수수료는 0 이상이어야 합니다.' };

    var fxRaw = data && data.fx;
    var fx = (fxRaw === '' || fxRaw === undefined || fxRaw === null) ? '' : Number(fxRaw);
    if (fx !== '' && (isNaN(fx) || !(fx > 0)))
      return { ok: false, message: '거래환율은 양수여야 합니다 (비우면 1로 처리됩니다).' };

    var memo = String((data && data.memo) || '').trim();
    var row;

    if (CASH_KINDS[kind]) {
      var amt = Number(data && data.price);
      if (isNaN(amt) || !(amt > 0))
        return { ok: false, message: kindLabel + '는 "금액"을 양수로 적어야 합니다.' };
      row = [date, '', kindLabel, '', '', amt, fee, fx, memo];
    } else {
      var ticker = String((data && data.ticker) || '').trim().toUpperCase();
      var qty = Number(data && data.qty), price = Number(data && data.price);
      if (!ticker) return { ok: false, message: '티커를 적으세요.' };
      if (isNaN(qty) || !(qty > 0))
        return { ok: false, message: '수량은 양수여야 합니다 (매도도 양수로 적습니다).' };
      if (isNaN(price) || !(price > 0)) return { ok: false, message: '단가는 양수여야 합니다.' };
      row = [date, '', kindLabel, ticker, qty, price, fee, fx, memo];
    }

    // 거래ID 자동 생성 -- 프로토타입 검토 이전에도 있던 "거래ID 없음 -- 중복을 못 잡음"
    // 경고(foldLedger_)를 다이얼로그 입력에서는 원천적으로 없앤다.
    var id = 'TX' + Utilities.formatDate(new Date(), ss_().getSpreadsheetTimeZone(), 'yyyyMMdd-HHmmss') +
             '-' + Math.random().toString(36).slice(2, 5).toUpperCase();
    row[1] = id;

    var tx = sheet_(CFG.SHEET_TX, HEAD_TX);
    tx.appendRow(row);

    var rebuildMsg = '';
    try {
      rebuildPositions();
    } catch (e) {
      rebuildMsg = ' (보유현황 재계산 실패 -- "③ 원장 -> 보유현황"을 직접 실행하세요: ' + e + ')';
    }

    audit_('recordLedgerEntry', 'OK', id + ' ' + kindLabel + ' ' + ((data && data.ticker) || '') + rebuildMsg);
    ss_().toast('원장에 기록했습니다 (' + id + ')' + rebuildMsg);
    return { ok: true, id: id };
  } catch (e) {
    audit_('recordLedgerEntry', 'NG', String(e));
    return { ok: false, message: '저장 실패: ' + e };
  }
}

// ========================================== 경고 즉시 이메일 알림 (2026-09-11 신설)
//
// computeValuation()(④)이 이미 매번 계산하던 「경고」 열(⑤ 킬 기준 재평가 · ① 포지션 상한 ·
// ④ 추세 이탈 · ⑥ 코어 게이트 이탈, 전부 기존 로직 -- 여기서 새로 판단하지 않는다)을 시트를
// 열어야만 볼 수 있었던 걸, 새로 생기거나 바뀐 경고만 골라 메일로 민다. 자동 매도는 여전히
// 안 한다 -- "매도는 가격이 아니라 논지로 결정한다"는 원칙 그대로다.
//
// BioTech Trading System(GAS 프로토타입) 실사에서 자동 실행 125번이 전부 같은 지점
// (트리거 컨텍스트에서 SpreadsheetApp.getUi() 호출)에서 조용히 죽어 있었던 걸 확인했다 --
// 그래서 이 아래 함수들은 ss_().toast()만 쓰고 SpreadsheetApp.getUi()를 절대 안 부른다.
// 메뉴로 수동 실행해도 트리거로 자동 실행해도 100% 동일한 코드 경로다 -- 수동 실행 자체가
// 그대로 테스트다.

/** 「보유현황」의 「경고」 열을 {티커: 경고문구} 맵으로 모읍니다. 빈 경고는 뺍니다. */
function collectCurrentWarnings_() {
  var s = need_(CFG.SHEET_POS, '④ 평가-비중-NAV');
  var v = s.getDataRange().getValues();
  var out = {};
  for (var i = 3; i < v.length; i++) {
    var t = String(v[i][COL['티커']] || '').trim();
    if (!t) continue;
    var w = String(v[i][COL['경고']] || '').trim();
    if (w) out[t] = w;
  }
  return out;
}

/**
 * 경고를 다시 계산하고, 지난번(PropertiesService에 저장된)과 달라진 것만 메일로 보냅니다.
 * 메뉴에서 수동으로도, 시간 트리거로 자동으로도 똑같이 안전합니다(getUi 미사용).
 */
function checkAndEmailWarnings() {
  var tz = ss_().getSpreadsheetTimeZone();
  var wd = new Date().toLocaleDateString('en-US', { timeZone: tz, weekday: 'short' });
  if (wd === 'Sat' || wd === 'Sun') {
    audit_('checkAndEmailWarnings', 'OK', '주말(' + wd + ') -- 건너뜀');
    return;
  }

  try {
    rebuildPositions();
    computeValuation();
  } catch (e) {
    audit_('checkAndEmailWarnings', 'NG', '보유현황/평가 갱신 실패 -- ' + e);
    return;
  }

  var current;
  try {
    current = collectCurrentWarnings_();
  } catch (e) {
    audit_('checkAndEmailWarnings', 'NG', '경고 열 읽기 실패 -- ' + e);
    return;
  }

  var prevRaw = PropertiesService.getDocumentProperties().getProperty('lastWarnEmail');
  var prev = prevRaw ? JSON.parse(prevRaw) : {};

  var changed = [];
  for (var t in current) {
    if (current[t] !== prev[t]) changed.push(t + ': ' + current[t]);
  }
  // 지난번 맵은 매번 "현재" 전체로 덮어쓴다 -- 그래야 경고가 사라졌다가 나중에 똑같은
  // 문구로 다시 떠도 "새 경고"로 다시 잡힌다(사라진 순간의 기록은 감사로그에 안 남기지만,
  // 재발은 놓치지 않는다).
  PropertiesService.getDocumentProperties().setProperty('lastWarnEmail', JSON.stringify(current));

  if (!changed.length) {
    audit_('checkAndEmailWarnings', 'OK', '새 경고 없음 (유지 중 ' + Object.keys(current).length + '건)');
    return;
  }

  var to = CFG.ALERT_EMAIL || Session.getEffectiveUser().getEmail();
  if (!to) {
    audit_('checkAndEmailWarnings', 'NG',
           '새 경고 ' + changed.length + '건이나 수신 이메일을 찾을 수 없음 -- CFG.ALERT_EMAIL을 채우세요');
    return;
  }

  var subject = '[AI투자시스템] 새 경고 ' + changed.length + '건';
  var body = changed.join('\n') +
             '\n\n스프레드시트: ' + ss_().getUrl() +
             '\n\n이 메일은 새로 생기거나 바뀐 경고에만 발송됩니다. 자동 매도는 하지 않습니다 -- ' +
             '매도는 가격이 아니라 논지로 사람이 결정합니다.';
  try {
    MailApp.sendEmail({ to: to, subject: subject, body: body });
    audit_('checkAndEmailWarnings', 'OK', '이메일 발송 -- ' + changed.length + '건 -- ' + to);
  } catch (e) {
    audit_('checkAndEmailWarnings', 'NG', '이메일 발송 실패 -- ' + e);
  }
}

/** 경고 알림용 시간 트리거를 (다시) 설정합니다. 같은 핸들러의 기존 트리거만 먼저 지웁니다. */
function setupWarningEmailTrigger() {
  var removed = removeWarningEmailTrigger_();
  ScriptApp.newTrigger('checkAndEmailWarnings')
    .timeBased()
    .everyHours(CFG.ALERT_CHECK_INTERVAL_HOURS)
    .create();
  audit_('setupWarningEmailTrigger', 'OK',
         CFG.ALERT_CHECK_INTERVAL_HOURS + '시간마다 (기존 ' + removed + '개 교체)');
  ss_().toast('경고 자동 알림 트리거 설정 완료 (' + CFG.ALERT_CHECK_INTERVAL_HOURS + '시간마다, 평일만)');
}

/**
 * 핸들러가 'checkAndEmailWarnings'인 트리거만 지웁니다(내부용). 프로토타입의
 * deleteAllTriggers()처럼 다른 트리거까지 몽땅 지우지 않습니다 -- 지금은 이거 하나뿐이지만
 * 나중에 다른 트리거가 생겨도 안전하도록 처음부터 이렇게 짭니다.
 */
function removeWarningEmailTrigger_() {
  var triggers = ScriptApp.getProjectTriggers();
  var n = 0;
  for (var i = 0; i < triggers.length; i++) {
    if (triggers[i].getHandlerFunction() === 'checkAndEmailWarnings') {
      ScriptApp.deleteTrigger(triggers[i]);
      n++;
    }
  }
  return n;
}

/** 메뉴에서 호출 -- 경고 알림 트리거를 해제합니다. */
function removeWarningEmailTrigger() {
  var n = removeWarningEmailTrigger_();
  audit_('removeWarningEmailTrigger', 'OK', n + '개 삭제');
  ss_().toast('경고 자동 알림 트리거 ' + n + '개 삭제');
}

/** 메뉴에서 호출 -- 경고 알림 트리거 설정 상태를 알려줍니다. */
function listWarningEmailTriggers() {
  var triggers = ScriptApp.getProjectTriggers();
  var mine = triggers.filter(function (t) { return t.getHandlerFunction() === 'checkAndEmailWarnings'; });
  var msg = mine.length
    ? '경고 자동 알림 ' + mine.length + '개 설정됨 (' + CFG.ALERT_CHECK_INTERVAL_HOURS + '시간마다, 평일만)'
    : '설정된 경고 알림 트리거가 없습니다. 메뉴 > "경고 자동 알림 설정"을 실행하세요.';
  SpreadsheetApp.getUi().alert(msg);
}


