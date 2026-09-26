# fundamentals_pipeline — 작업 규칙

README.md(이 폴더)를 먼저 읽는다. 이 폴더는 **부분 복구본**이다 — `run_pipeline.sh`는 없는 스크립트에서 멈춘다.

## 복원·수정할 때

- 산출물이 정답지다: `ops/fundamentals/sheet_export.csv`(69종목 45열) · `universe.csv` · 바탕화면 `06_데이터·대장`의 `run_baseline.json`·`score_history.csv`. 같은 입력에서 같은 값이 나오는지 행 단위로 대조한다
- 화면에 박힌 문장·숫자도 정답지다(예: 공시 지연 중앙값 36일, survivorship 문장). 글자 단위로 맞으면 규칙까지 맞은 것
- 유실 조사 때는 `run_pipeline.sh`가 **호출**하는 파일뿐 아니라 `import`로만 쓰는 모듈도 훑는다(factorlib.py를 그렇게 놓쳤다)
- `/home/claude` 절대경로는 원본 보존을 위해 그대로 두었다. 바꿀 때는 복원과 함께, 한 번에

## 층 규칙

- 각 층은 끝에 `OK n · NG n`을 찍는다. NG가 있으면 그 층의 산출물을 믿지 않는다
- 안전장치 NG(예: 「전 종목 49행 이상」)는 버그가 아니다 — 임계값을 낮춰서 통과시키지 않는다
- 파이프라인은 사람 소유 CSV를 읽기만 한다. 쓰는 곳은 `pipeline/out/`과 정해진 산출물뿐
- 입력 파일을 `pipeline/out/`(산출물 폴더)에 두지 않는다 — 컨테이너가 바뀌면 사라진다. 보존할 입력은 `detail_inputs/`처럼 따로 둔다

## 대시보드

- `portfolio-dashboard.html`은 섹션 빌더가 붙여 만든다(빌더는 두 번 돌리면 중복된다). 갱신은 바탕화면 `05_파이프라인코드/대시보드갱신_*`의 `dash_refresh.py`가 데이터 구간만 제자리에서 간다
- 화면을 바꾸면 스크린샷으로 확인하고, 스크립트 오류(pageerror)가 0인지 같이 본다
