# ops/metrics — API로 받아 온 지표

2026-09-18 신설. `tools/collect_metrics.py` + `Collect metrics` 워크플로가 채운다.

**이 폴더의 값은 아직 어떤 층도 읽지 않는다.** 기존 stockanalysis.com 스크래핑 값과
2주 병행 대조한 뒤에 바꾼다 — 한 번도 안 돌아간 경로는 검증된 경로가 아니다.

* `probe_YYYYMMDD.json` — 무료 티어에 무엇이 있는지 한 종목으로 찔러 본 기록.
  「Altman Z·Piotroski F가 무료 티어에 있는가」의 **근거 파일**이다. 지우지 않는다.
  값이 있다는 것과 우리 루브릭과 같은 공식이라는 것은 다르다 — 정의 대조는 사람이 한 번 한다.
* `metrics.csv` — 유니버스 전체. 값이 없는 종목은 반드시 `http_notes`에 사유가 붙는다.

키(`FMP_API_KEY`)는 GitHub Secrets에만 둔다. 프롬프트·지시문·시트에 적지 않는다.
