# ops/metrics — API로 받아 온 지표

2026-09-18 신설. `tools/collect_metrics.py` + `Collect metrics` 워크플로가 채운다.

**이 폴더의 값은 아직 어떤 층도 읽지 않는다.** 기존 stockanalysis.com 스크래핑 값과
2주 병행 대조한 뒤에 바꾼다 — 한 번도 안 돌아간 경로는 검증된 경로가 아니다.

* `probe_YYYYMMDD.json` — 무료 티어에 무엇이 있는지 한 종목으로 찔러 본 기록.
  「Altman Z·Piotroski F가 무료 티어에 있는가」의 **근거 파일**이다. 지우지 않는다.
  값이 있다는 것과 우리 루브릭과 같은 공식이라는 것은 다르다 — 정의 대조는 사람이 한 번 한다.
* `metrics.csv` — 유니버스 전체. 값이 없는 종목은 반드시 `http_notes`에 사유가 붙는다.

키(`FMP_API_KEY`)는 GitHub Secrets에만 둔다. 프롬프트·지시문·시트에 적지 않는다.

---

## 탐침 결과 — 2026-09-18 (AAPL, `/stable/` 계열)

제안서 §9 검증표에 **미확인**으로 남아 있던 두 줄에 답이 나왔다.

| 엔드포인트 | 결과 | 비고 |
|---|---|---|
| `/stable/profile` (카나리아) | 200 | 키가 살아 있다는 증거 |
| `/stable/ratios-ttm` | 200 | 유동비율·부채자본·이자보상·영업이익률·순이익률·주당FCF — **60개 열** |
| `/stable/financial-scores` | 200 | **altmanZScore 13.22 · piotroskiScore 9** — 무료 티어에 있다 |
| `/stable/key-metrics-ttm` | 200 | 43개 열 (시총 열 이름은 `marketCap`) |
| `/stable/price-target-consensus` | 200 | targetConsensus 342.13 · targetMedian 362 — **제안서 추정과 달리 무료다** |

**즉 제안서 B1 항목이 엔드포인트 세 개로 거의 다 덮인다.** 69종목 × 3 = 207회로
하루 250회 한도 안에 든다.

### 그런데 탐침이 함정을 하나 더 잡았다

AAPL의 **`interestCoverageRatioTTM`이 0**으로 왔다. 애플의 이자보상배율은 수십~수백 배다.
이 0은 값이 아니라 **계산이 안 됐다는 뜻**인데, 그대로 받으면 「이자를 못 갚는 회사」가 되어
건전성 루브릭에 들어간다. 빈 값이 지어낸 값보다 낫다 — 그래서 `ZERO_IS_MISSING`에 넣어
이 열들의 0은 값이 아니라 결측으로 적고 사유를 남긴다.

### 아직 사람이 해야 할 것

**altmanZScore·piotroskiScore가 우리 건전성 루브릭과 같은 공식인지**는 값이 왔다고 답이 된 게
아니다. 한 종목을 골라 우리 산식과 FMP 값을 손으로 맞대 보는 일이 남아 있다.
그 전까지 이 값은 **참고**이고, 어떤 층도 읽지 않는다.
