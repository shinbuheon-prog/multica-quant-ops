# 자산 라벨 — 구조

## 1. Claude Tag → 개인 환경 대응표

왼쪽을 흉내 내지 않는다. **같은 일을 하는 가장 값싼 대체물**을 오른쪽에 둔다.

| Claude Tag | 개인 대체물 | 왜 이것인가 |
|---|---|---|
| Slack 워크스페이스 | GitHub 레포 `multica-quant-ops` | 컨테이너가 사라져도 남는 유일한 자리 |
| 채널 (주제 구분 + 도구 범위) | **스코프** `quant`/`desk`/`stream`/`biz` | 라벨 어휘와 권한을 스코프 단위로 가른다 |
| 스레드 (세션 컨테이너) | GitHub Issue | 감사 기록이 저절로 남는다 |
| `@Claude` 멘션 | Issue 라벨 `tag-request` | 워크플로 트리거로 바로 쓸 수 있다 |
| 임시 샌드박스 | Claude Code 웹 컨테이너 / Actions runner | 이미 그렇게 쓰고 있다 |
| 스레드 체크리스트 | Actions가 갱신하는 Issue 코멘트 1개 | 진행이 한 자리에 쌓인다 |
| 채널 메모리 | 스코프별 원장 | git이 이력을 갖는다 |
| 워크스페이스 공유 메모리 | `terms.json` + `온톨로지.md` + `assets.jsonl` | 이미 있는 것을 승격 |
| 커넥터 | MCP (Drive·Gmail·Sheets) + 기존 provider | 세션에서만 닿는다는 제약 그대로 |
| 스킬/플러그인 | `skills/` | 이미 있음 |
| 예약 작업·트리거 | Actions cron | 이미 워크플로 6개가 돈다 |
| 권한 범위 (채널/조직) | 스코프별 허용 선언 + CI 검사 | 주장이 아니라 검사로 |
| 감사 로그 | git history + Issue 스레드 | 공짜 |

## 2. 설계 원칙 — 이 레포가 이미 증명한 것을 그대로 쓴다

1. **파생 라벨은 계산한다, 손으로 적지 않는다.**
   `MANIFEST.csv`의 미덕이 「스스로 낡지 않는다」인 이유다 — 층을 복원하면 그 파일이 다음
   실행에서 저절로 생산자유실에서 재생성가능으로 내려간다.

2. **H / R / G를 섞지 않는다.** `decision_roles.json`의 원칙을 라벨에도 적용한다.
   주장이 아니라 검사 대상이다.

3. **정의에는 「무엇이 아닌가」를 같이 적는다.** (`terms.json` 규칙 ④)

4. **헷갈리는 짝은 양쪽에 적는다.** (`terms.json` 규칙 ②)

5. **기준선을 올린다, 0을 기다리지 않는다.** (`ops/verify_floor.json` 방식)

## 3. 데이터 모델

### 3.1 파일 — `ops/ledgers/assets.jsonl`

JSON Lines. asset_id 오름차순 고정 정렬, 키 순서 고정, `ensure_ascii=False`, LF.

자산 하나가 한 줄이라 `git diff`가 「무엇이 바뀌었나」를 그대로 보여 준다. 단일 JSON 배열은
한 줄만 바뀌어도 들여쓰기 diff가 번지고, CSV는 세 블록의 중첩을 못 담는다. 게다가
`.gitattributes`가 `*.csv -text`로 CSV 바이트를 일부러 얼려 두고 있어, 새 CSV를 만들면 이유
없이 그 특례를 물려받는다.

키는 영문, 값은 한국어 — `MANIFEST.csv`가 이미 쓰는 방식이고 Python 식별자와 맞는다.
`class`·`bytes`·`not`은 파이썬 예약어·내장 이름이라 JSON 키와 필드 이름이 다르다
(`cls`·`size`·`not_`). 매핑은 `models.py` 머리글에 적혀 있다.

### 3.2 세 블록

| 블록 | 역할 | 누가 쓰나 | 스캔이 하는 일 |
|---|---|---|---|
| `rule` | **R** — 관측된 사실과 결정적 계산 | 스캐너 | 매 실행 통째로 대체 |
| `human` | **H** — 사람이 읽고 판단해 적은 값 | 사람 | **건드리지 않는다** |
| `guide` | **G** — LLM·휴리스틱 제안 | 세션 | `--with-guide`일 때만 갱신 |

`judgment_scores.csv`가 사라져 층 검사가 452 → 170으로 떨어졌던 일이 이 분리의 근거다.
`human` 블록은 어떤 수집기도 다시 만들지 못하는 값이므로 병합기가 손대면 안 된다.

### 3.3 병합 규칙

- `rule`은 **통째로 대체**한다. 부분 병합을 하면 낡은 필드가 남는다.
- `human`은 **스캔이 절대 수정하지 않는다.**
- 자산이 사라져도 **행을 지우지 않는다.** `rule.tracked=false`로 남긴다 —
  `ops/ledgers/README.md`의 「원본을 찾지 못한 행도 지우지 않는다, 무엇을 잃었는지가
  기록이다」와 같은 이유.
- 달라진 게 없으면 **이전 `measured_on`을 물려준다** (`carry_forward`).

## 4. 모듈 — `src/multica_quant_ops/tagging/`

stdlib만. `fundamentals_pipeline/`은 `/home/claude`를 하드코딩하고 pytest가 안 도는 별도
코드베이스라 새 작업을 섞지 않는다.

| 파일 | 책임 |
|---|---|
| `models.py` | `Scope`/`Locus`/`Kind`/`Role` · `RuleLabels`·`HumanLabels`·`GuideLabels`·`Asset` |
| `vocab.py` | 어휘 사전 로드와 사전 자체의 규칙 검사 |
| `registry.py` | JSONL 입출력 · `merge` · `carry_forward` |
| `derive.py` | `classify()` 이식본 — 대체가능성 계산 |
| `scanners/repo.py` | v1 유일 완전 구현 |
| `scanners/{desk,stream,biz}.py` | 선언된 스텁 — 입력 형태를 머리글에 적고 `ScannerNotReady` |
| `verify.py` | 검사 ①~⑥ |
| `cli.py` | `scan` / `verify` / `show` / `explain` |

### 4.1 분류는 어디서 오는가 — 계획을 고친 자리

처음 계획은 「계산하지 말고 `MANIFEST.csv`의 `class` 열을 읽자」였다. 실물을 세어 보니 그
전제가 틀렸다 — MANIFEST 91행은 전부 **되살릴 수 없는 것만** 담는다:

    고아입력 42 · 생산자유실 33 · 그래프밖 14 · 재생성가능·반드시 2

평범한 `재생성가능`은 한 행도 없다. `irreplaceable()`이 쓰기 전에 걸러 내기 때문이다.
MANIFEST를 입력으로 쓰면 추적 파일 300여 개 중 대부분이 「미분류」로 남는다.

그래서 `classify()`를 타입을 붙여 이식했다. 대신 **두 벌이 어긋나지 않는다는 것을 시험이
증명한다** — `tests/test_tagging_derive.py`가 ① `ledger_backup.py`의 자체검사와 같은
고정자료로 같은 답이 나오는지, ② 실물 `MANIFEST.csv` 91행과 판정이 일치하는지를 대조한다.
v2에서 `tools/ledger_backup.py`가 이 함수를 import 하면 두 벌이 한 벌이 된다.

### 4.2 함정 둘

**홑이름 함정.** `layer_graph.json`은 파일을 홑이름으로 적는다. 이 레포는 이미 한 번
밟았다 — `s1_normalize.py`가 두 벌로 있었고 「이름으로 찾는 도구가 낡은 루트본을 집는」
바람에 고친 검사가 계속 실패로 떴다 (`고도화현황점검_20260918.md` ③). 그래서 자산의 키는
**경로**이고, 홑이름이 여러 경로에 걸리면 `basename_ambiguous=true`로 같이 적는다.
계보를 지우지 않고 **믿을 수 없다는 사실을 같이 적는다.**

**자기참조 함정.** 레지스트리가 자기 지문을 적으면 쓰는 순간 그 지문이 틀려진다 — 다시
돌려도 안 멎는다. `SELF_REFERENTIAL`에 선언한 파일은 자산으로 남기되 지문과 크기를 비운다.

## 5. 검사

| 검사 | 무엇을 막나 |
|---|---|
| ① 어휘 미선언 | `tag_vocab.json`에 없는 값이 라벨에 들어오는 것 |
| ② 헷갈리는 짝 한쪽만 선언 | 반대쪽에서 볼 때 안 보이는 충돌 |
| ③ 「무엇이 아닌가」 누락 | 정의가 반쪽인 어휘 |
| ④ H 경계 | 기계가 사람 라벨을 만들거나 바꾸는 것 |
| ⑤ 레지스트리 누락 | git이 추적하는데 라벨이 없는 파일 |
| ⑥ 기준선 하회 | 자산 수가 줄거나(무음 실패) 의미 적힌 수가 되돌아가는 것 |

### ④가 실제로 잡는 것과 못 잡는 것

두 부분으로 나뉜다.

- **④-a 스캔 결과에 사람 라벨이 실려 있는가.** 스캐너는 R만 만들어야 한다.
  **여기가 실제로 잡는 쪽이다** — 스캐너에 `human=`을 채우는 줄이 하나 들어오면 걸린다.
- **④-b 겹친 뒤 사람 라벨이 그대로인가.** 지금 `merge()`는 언제나 기존 `human`을
  가져오므로 이 대조는 통과하게 돼 있다. **스스로는 아무것도 발견하지 못한다.**
  남겨 두는 이유는 병합기가 바뀌는 날을 위한 것이다.

이 구분을 적어 두는 이유: 검사가 무엇을 잡고 무엇을 못 잡는지 적지 않으면, 통과했다는
사실이 실제보다 많은 것을 뜻하게 된다.

### 기준선

`ops/tag_floor.json`. `min_assets`는 **무음 실패 가드**다 — 스캐너가 아무것도 못 찾고
성공하면 검사는 전부 통과하고 NG는 0이 된다. `unused_outputs.json`의 「층은 통과했고 타일도
떠 있었다, 아무 검사도 그래서 이게 화면에 닿았는가를 묻지 않았다」와 같은 함정이다.

`max_unmeaning`은 **진도 다이얼**이다. 분류(`rule.class`)로 진도를 재지 않는 이유: 분류는
스캔이 전부 채우므로 언제나 100%가 된다. 라벨링의 진도는 **사람이 의미를 적었는가**이고,
그것만 사람이 움직인다.

## 6. 쓰는 법

```bash
PYTHONPATH=src python -m multica_quant_ops.tagging.cli scan            # 점검만
PYTHONPATH=src python -m multica_quant_ops.tagging.cli scan --write    # 반영
PYTHONPATH=src python -m multica_quant_ops.tagging.cli verify          # 검사, 실패 시 exit 1
PYTHONPATH=src python -m multica_quant_ops.tagging.cli show 'repo:ops/ledgers/*'
PYTHONPATH=src python -m multica_quant_ops.tagging.cli explain 자산라벨
```

`ledger_backup.py`와 같은 자세다 — **기본은 점검이고, 쓰는 것은 명시할 때만이다.**

설치했다면 `multica-quant-ops-tag`로도 부를 수 있다.
