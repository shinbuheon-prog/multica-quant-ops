# 남은 질문 3건 — 레포가 답하지 못하는 것

2026-09-18. 대체불가 91개에 의미를 붙이면서, **레포 어디에도 설명이 없고 읽던 층까지 유실된**
세 파일이 남았습니다. 원문을 아는 사람만 답할 수 있습니다.

처음에는 다섯이었는데 둘(`quant_extra.html`·`sa_probe.csv`)은 다시 찾아보니 레포가 답했습니다.
남은 셋은 읽던 층이 **전부 유실**이라 역산할 코드가 없습니다.

## 답한 뒤 할 일

1. `ops/ledgers/asset_meanings.seed.json`에서 그 행의 `블록`을 `H`로 바꾸고 `의미`·`아닌것`·`근거`를 채웁니다
   (근거는 「사람 기억 (2026-xx-xx 확인)」처럼 적으면 됩니다)
2. 레포 폴더에서 갱신합니다:

   ```powershell
   # 레포를 찾아 그리로 이동한다 (.git이 있는 것만 고른다)
   cd (Get-ChildItem $HOME -Recurse -Depth 4 -Directory -Filter multica-quant-ops -ErrorAction SilentlyContinue |
       Where-Object { Test-Path (Join-Path $_.FullName ".git") } |
       Select-Object -First 1 -ExpandProperty FullName)
   powershell -ExecutionPolicy Bypass -File .\ops\tag-refresh.ps1
   ```

   (세션·CI에서는 레포 뿌리에서 `python tools/seed_asset_meanings.py --write`)
3. **이 문서의 해당 절을 지웁니다.** 셋이 다 끝나면 이 문서도 지웁니다 —
   답이 끝났는데 질문지가 남아 있으면 그것도 낡은 포인터입니다.

---

## 1. `health5b.txt`

**남아 있는 단서**
- 읽던 층: `score5b_full.py` — **유실**
- 그 층의 지도 label: 「신규5b 정식 채점 (ETN·LHX·LLY·OKLO·TWST)」
- 형제: `health6.txt`(같이 유실). **`health5.txt`는 MANIFEST에도 없습니다** — 애초에 없었는지,
  이름이 달랐는지 불명
- 층의 `reads`: `health5b.txt` · `judgment_scores.csv` · `panel_pit.csv` · `prices.csv` · `universe.csv`

**제 추정 (확정 아님)**
신규5b 5종목의 **건전성 5항목 채점 원자료**로 보입니다. `judgment_scores.csv`가 결과(등급·점수)를
갖고 있으니, 이쪽은 그 등급을 매길 때 본 원문·근거 메모 쪽일 가능성이 큽니다.

**답해 주셔야 할 것**
> `health*.txt`에는 무엇이 들어 있었습니까? 건전성 루브릭 5항목의 근거 메모입니까,
> 아니면 외부에서 받아 온 원자료입니까?

---

## 2. `health6.txt`

**남아 있는 단서**
- 읽던 층: `score6_full.py` — **유실**
- 그 층의 지도 label: 「신규6 정식 채점 (NRIX·PSNL)」
- `health5b.txt`와 완전히 같은 구조 (같은 자리, 같은 읽기 패턴)

**제 추정 (확정 아님)**
1번과 같은 성격이고 대상만 신규6(NRIX·PSNL)입니다.

**답해 주셔야 할 것**
> 1번과 같은 것이라고 봐도 됩니까? 한 줄로 같이 정의해도 되는지, 아니면 성격이 다릅니까?

---

## 3. `review_report8.json`

**남아 있는 단서**
- 읽던 층 **둘 다 유실**: `build_hardening_section.py`(「섹션9 강화 3건 생성」) ·
  `build_sheet_section.py`(「섹션10 GAS 시트 생성」)
- 두 섹션이 같이 읽었다는 점이 단서입니다 — 한쪽 전용 자료는 아닙니다
- 이름의 `8`: 신규8 채점 회차로 보이지만 확정 못 했습니다

**제 추정 (확정 아님)**
8차 편입분 검토 결과이고, 강화 항목과 시트 반영 두 군데가 같이 참조한 **검토 기록**으로 보입니다.
`review_v21.json`(시세 시계 분리 v2.1 검토 기록)과 같은 부류일 수 있습니다.

**답해 주셔야 할 것**
> `8`은 무엇의 8입니까(채점 회차? 섹션? 버전?), 그리고 이 파일은 검토 **기록**입니까
> 아니면 섹션이 값을 꺼내 쓰는 **입력**입니까?
