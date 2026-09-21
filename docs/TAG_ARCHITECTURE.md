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

## 4.3 의미는 누가 적는가 — 근거 등급이 블록을 정한다

「의미 적기는 사람만」이라는 처음 규칙은 반만 맞았다. **판단**은 사람만 하지만
**옮겨 적기**는 판단이 아니다. 레포가 이미 「이 파일에 무엇이 들었는가」를 말하고 있으면
근거 포인터와 함께 베끼는 것은 기계가 해도 된다.

| 근거 | 블록 | 누가 올리나 | 91개 중 |
|---|---|---|---:|
| 레포가 **내용을 말한다** | H, `evidence`에 출처 | 씨앗 도구가 바로 | 83 |
| **닿는 층만** 안다 | G, `by="추론"` | 사람이 `promote`로 | 3 |
| 레포 어디에도 없다 | 「설명없음」 (`by="조사"`) | 사람이 직접 적어야 | 5 |

셋째가 중요하다. 그냥 비우면 무명 자산 수백 개에 묻혀 다음 사람이 같은 조사를 다시 한다.
그래서 `promote`는 「설명없음」을 **일부러 거부한다** — 그걸 `meaning`으로 올리면 의미를
적은 것처럼 보이면서 실제로는 아무것도 안 적은 자산이 생기고 진도 숫자가 거짓말을 한다.

### 근거 원천 여섯 자리 — 순서대로 본다

처음 조사는 아래 ⑤⑥을 안 봐서 5건을 잘못 떨어뜨렸다. 순서까지 적어 두는 이유다.

| # | 어디 | 무엇을 준다 |
|---|---|---|
| ① | `온톨로지.md` | 절 단위 근거 |
| ② | `폴더안내.md` 06 표 | 대장 파일 한 줄 정의 |
| ③ | 파이프라인 모듈 docstring | 그 층이 무엇을 쓰는가 |
| ④ | `unused_outputs.json`의 `사유` | 왜 아무도 안 읽는가 |
| ⑤ | **데이터 파일 자체의 머리글 주석** | 파일이 스스로 적어 둔 출처·경계 조건 |
| ⑥ | **읽는 층의 코드 (살아 있다면)** | 열 이름·앵커 같은 구조 그 자체 |
| ⑦ | `layer_graph.json`의 층 `label` | 만드는 층이 무엇을 하는 층인가 |

⑦은 마지막이다. 층 label은 **층이 무엇을 하는지**만 말하지 파일에 무엇이 들었는지는 말하지
않는다. ⑤⑥을 건너뛰고 ⑦으로 가면 「닿는 층만 안다」가 되어 G로 떨어진다.

## 4.4 사라진 것도 원장에 남긴다

`scanners/manifest.py`가 `MANIFEST.csv`의 이름 중 **레포 스캐너가 못 만든 것**을
`locus=container`·`tracked=false` 자산으로 만든다. 56개다.

여기서는 분류를 **계산하지 않고 인용한다.** `derive.classify()`는 「만드는 층이 지금 살아
있는가」로 판정하는데, 이 56개는 실물이 없어 판정할 대상 자체가 없다. 레포 스캐너와 규칙이
다른 이유가 이것이고 두 스캐너 머리글에 각각 적어 두었다.

**한계**: 56개를 전부 `container`로 두지만 `judgment_scores.csv`처럼 사람이 기기에서
적었을 수도 있는 것이 섞여 있다. 어느 쪽이었는지 레포는 모른다.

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

**④에는 구멍이 하나 더 있다.** ④-a는 *스캐너*만 본다. 씨앗 도구
(`tools/seed_asset_meanings.py`)는 스캐너가 아니라서 걸리지 않는다. 그 구멍은 검사가 아니라
시험으로 막았다 — `tests/test_seed_asset_meanings.py`가 「기존 H는 `--force` 없이 안 덮는다」를
건다. 검사로 옮기는 것은 v2 항목이다.

### 기준선

`ops/tag_floor.json`. `min_assets`는 **무음 실패 가드**다 — 스캐너가 아무것도 못 찾고
성공하면 검사는 전부 통과하고 NG는 0이 된다. `unused_outputs.json`의 「층은 통과했고 타일도
떠 있었다, 아무 검사도 그래서 이게 화면에 닿았는가를 묻지 않았다」와 같은 함정이다.

`max_unmeaning`은 **진도 다이얼**이다. 분류(`rule.class`)로 진도를 재지 않는 이유: 분류는
스캔이 전부 채우므로 언제나 100%가 된다. 라벨링의 진도는 **사람이 의미를 적었는가**이고,
그것만 사람이 움직인다.

## 6. 쓰는 법

### 먼저 — 어느 폴더에서 돌리는가

아래 예제는 **레포 폴더 안**에서 돌린다는 전제다. 다른 곳에서 `.\ops\...`를 부르면
PowerShell이 스크립트를 못 찾는다:

```
The argument '.\ops\tag-refresh.ps1' to the -File parameter does not exist.
```

어느 사본에 무엇이 있는지 **보여 주고 사람이 고른다.** 자동으로 골라 주지 않는다:

```powershell
Get-ChildItem $HOME -Recurse -Depth 4 -Directory -Filter multica-quant-ops -ErrorAction SilentlyContinue |
  Where-Object { Test-Path (Join-Path $_.FullName ".git") } |
  ForEach-Object {
    [pscustomobject]@{
      경로   = $_.FullName
      브랜치 = (git -C $_.FullName rev-parse --abbrev-ref HEAD)
      변경   = (git -C $_.FullName status --porcelain | Measure-Object -Line).Lines
    }
  } | Format-Table -AutoSize
```

```powershell
cd "C:\Users\...\projects\multica-quant-ops"
```

**여기에 고정된 경로를 적지도, 첫 번째를 자동으로 고르지도 않는 이유**: 클론 위치는
기기마다 다르고 한 기기에 여러 벌이 있을 수 있다. 2026-09-18 안내에서
`$HOME\multica-quant-ops`라는 **있지도 않은 경로를** 예로 들어 실패했고,
2026-09-21에는 「첫 번째를 고르는」 한 줄이 **쓰려던 것과 다른 사본을** 골랐다.
확인하지 않은 값을 적지 않고, 추측해서 고르지도 않는다.

위 목록이 브랜치와 변경 수까지 내는 이유도 같다 — 이번 실패 셋
(폴더가 아님 · 경로가 없음 · 사본이 다름)과 그 다음 실패(`main`에는 파일이 없음)를
**한 화면에서 전부 볼 수 있게** 하려는 것이다.

새 탭이나 재부팅 뒤라면 `ops\bootstrap-session.ps1`을 먼저 돌리는 것이 이 레포의 관례다 —
폴더 이동·`.venv` 활성화·`PYTHONPATH`를 한 번에 해 준다.

### 기기에서 (PowerShell)

레포 폴더 안에서:

```powershell
powershell -ExecutionPolicy Bypass -File .\ops\tag-refresh.ps1          # 갱신 + 검사
powershell -ExecutionPolicy Bypass -File .\ops\tag-refresh.ps1 -Check   # 쓰지 않고 점검만
powershell -ExecutionPolicy Bypass -File .\ops\tag-show.ps1             # 검토 대기
.\ops\tag-show.ps1 -Asset 'repo:ops/ledgers/*'
.\ops\tag-show.ps1 -Term 자산라벨
```

**레포 밖에서 부르려면 전체 경로를 준다.** 스크립트 자체는 `$PSScriptRoot`로 레포를 찾아
그리로 옮겨 가므로, 경로만 맞으면 현재 폴더는 상관없다:

```powershell
powershell -ExecutionPolicy Bypass -File C:\경로\multica-quant-ops\ops\tag-refresh.ps1
```

`tag-refresh.ps1`은 **기본이 반영**이다. `ops\backup-ledgers.ps1`이 `--pull`을 기본으로
두는 것과 같은 자세 — 래퍼는 「루틴」이고 CLI는 「도구」다. **커밋은 하지 않는다.**
달라진 것을 보여 주고 커밋 명령을 알려 줄 뿐이다.

**래퍼는 숫자보다 먼저 「지금 서 있는 커밋」을 찍는다** (2026-09-21). 브랜치·커밋 해시·
날짜·커밋 안 된 변경 수 한 줄이다. 2026-09-21 기기 실행이 「되살릴 수 없는 파일 77개」를
냈는데 같은 시각 레포에서는 72개였다 — 체크아웃이 뒤처져 있었고, 화면에는 그 사실이
어디에도 없었다. **`git fetch`는 하지 않는다**: 네트워크에 기대면 오프라인에서 죽고
`$ErrorActionPreference='Stop'`이라 백업 자체가 멈춘다. 「origin보다 몇 커밋 뒤」는
fetch 없이는 그 값이 낡으므로 안 찍는다 — 낡은 숫자를 하나 더 만드는 셈이다.

`param()`은 스크립트의 **첫 실행문**이어야 한다. 이 함수를 그 위에 뒀다가 기기에서
파싱 단계부터 죽을 뻔했고, `tests/test_ops_script_encoding.py`가 그 한 가지를 막는다.
이 컨테이너에 PowerShell이 없어 **문법 전체는 여기서 검증할 수 없다** — 괄호 짝·따옴표·
cmdlet 이름은 기기에서만 안다.

**`.ps1`은 UTF-8 BOM으로 저장한다.** Windows PowerShell 5.1은 BOM이 없으면 UTF-8을
ANSI(한국어 환경은 CP949)로 읽어 한글이 깨지고, 깨진 바이트가 파서까지 망가뜨린다 —
2026-09-21 기기에서 `tag-refresh.ps1`이 그렇게 났다. `ops/*.ps1` 중 한글이 든 것은
`tag-refresh.ps1`·`tag-show.ps1`·`backup-ledgers.ps1` 셋이고, **셋 다 BOM을 넣었다**(2026-09-21).

`backup-ledgers.ps1`은 미관 문제가 아니었다 — 그 파일의 한글은 주석만이 아니라
**경로**다(`Desktop\AI투자시스템`, `06_데이터·대장`). 깨지면 되살릴 수 없는 파일을
지키는 스크립트가 엉뚱한 폴더를 보고 아무것도 담지 못한 채 조용히 끝난다.

고치고 끝내지 않는다. **한글이 든 `.ps1`은 BOM이 필수**라는 규칙을
`tests/test_ops_script_encoding.py`가 강제한다 — `**/*.ps1`을 훑으므로 앞으로
어디에 새 스크립트가 생겨도 걸린다. 한글이 없는 `.ps1` 13개에는 BOM을 요구하지 않는다
(쓰지도 않을 변경을 강요하지 않는다). `verify-tags.yml`에서 돈다 —
`paths`에 `ops/**.ps1`을 같이 넣었다. 넣지 않으면 `.ps1`만 고친 커밋에서
워크플로가 아예 뜨지 않아, 정확히 막으려던 경우를 놓친다.

`.venv`는 없어도 된다. 태그 쪽은 **stdlib만** 쓴다 (2026-09-18 확인: 서드파티 import 0건).
`requirements-dev.txt`의 pytest·ruff·mypy는 시험 도구다.

`ops/ledgers/routines.json`에 `tag-refresh`로 등록돼 있다 (주 1회 목요일, 허용 경과일 7).
파일을 더하거나 지운 날에도 돌린다 — 새 파일에 라벨이 없으면 검사 ⑤가 잡는다.

### 세션·CI에서 (bash)

래퍼 없이 직접 부른다. `.github/workflows/verify-tags.yml`이 쓰는 형태이고,
역시 **레포 뿌리에서** 돌린다는 전제다.

```bash
PYTHONPATH=src python -m multica_quant_ops.tagging.cli scan
PYTHONPATH=src python -m multica_quant_ops.tagging.cli scan --write
PYTHONPATH=src python -m multica_quant_ops.tagging.cli verify
PYTHONPATH=src python -m multica_quant_ops.tagging.cli pending
PYTHONPATH=src python -m multica_quant_ops.tagging.cli show 'repo:ops/ledgers/*'
PYTHONPATH=src python -m multica_quant_ops.tagging.cli explain 자산라벨
PYTHONPATH=src python -m multica_quant_ops.tagging.cli promote --all --yes
python tools/seed_asset_meanings.py --write
```

`ledger_backup.py`와 같은 자세다 — **CLI는 기본이 점검이고, 쓰는 것은 명시할 때만이다.**

설치했다면 `multica-quant-ops-tag`로도 부를 수 있다.

> **기기 검증 완료** (2026-09-21). `C:\Users\...\projects\multica-quant-ops`에서
> `tag-refresh.ps1 -Check`가 [1/3]~[3/3] 끝까지 돌았고, 한글 출력이 정상이며,
> `-Check`가 아무것도 쓰지 않는 것도 확인했다. 컨테이너에서 잰 값(자산 394 · 의미 132 ·
> 아직 262 · NG 0)과 기기 출력이 정확히 일치했다.
>
> 거기까지 오는 데 네 번 실패했고 전부 안내 쪽 문제였다 — 레포 폴더가 아닌 곳에서 돌림 ·
> 있지도 않은 경로를 예로 듦 · 사본 둘 중 엉뚱한 쪽을 자동으로 고름 ·
> 파일이 `main`이 아니라 작업 브랜치에만 있다는 말을 안 함. 다섯 번째에 BOM을 넣고 돌았다.
