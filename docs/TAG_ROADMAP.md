# 자산 라벨 — 단계

## v1 (2026-09-18, 지금)

`repo` 로커스 완전 구현.

- `ops/ledgers/tag_vocab.json` — 어휘 26개 (이름 2 · scope 4 · locus 4 · kind 5 · class 8 · sensitivity 3)
- `ops/ledgers/assets.jsonl` — 자산 레지스트리
- `src/multica_quant_ops/tagging/` — models · vocab · registry · derive · scanners · verify · cli
- `ops/tag_floor.json` — 기준선
- 시험 7벌
- `desk`·`stream`·`biz`는 **선언된 스텁** — 입력 형태를 머리글에 적어 두고 `ScannerNotReady`를 낸다

실제로 돌려서 확인한 것:

| 확인 | 결과 |
|---|---|
| 두 번 돌리면 같은 바이트인가 | 같다 (자기참조 제외로 멎는다) |
| 날짜만 바뀌면 diff가 없는가 | 없다 (carry-forward) |
| 사람 라벨이 스캔에 살아남는가 | 15개 전부 남는다 |
| 이식한 분류가 `MANIFEST.csv`와 맞는가 | 91행 전부 맞는다 |

## v1.1 (2026-09-18) — 대체불가 91개에 의미 적기

- `ops/ledgers/asset_meanings.seed.json` — 91행 씨앗 표. **행마다 근거를 박았다**
- `tools/seed_asset_meanings.py` — 적용 도구. 기존 H는 `--force` 없이 안 덮는다
- `scanners/manifest.py` — 사라진 56개를 `locus=container`·`tracked=false`로 들인다
- `promote` 명령 — G 제안을 사람이 H로 올리는 길. 「설명없음」 표시는 거부한다
- `GuideLabels.not_` · `.html`→`doc` · `doc` 어휘 확장

근거 등급이 블록을 정한다: 내용을 말하면 H(83) · 닿는 층만 알면 G(3) · 없으면 설명없음(5).

| | v1 | v1.1 |
|---|---:|---:|
| 자산 | 329 | **391** |
| 의미 적힘 | 41 | **124** |
| 아직 | 288 | 267 |

실제로 돌려서 확인한 것: 두 번 돌려 바이트 동일 · 날짜만 바꿔도 0줄 diff ·
씨앗 두 번 돌려도 기존 H 불변 · 스캔이 새 H를 안 지움 · NG 0.

**사람이 할 일**: 검토 대기 8건 —
가이드 제안 3(`snapshot_history.csv`·`av_dividends.csv`·`panel_merged_보강본`),
설명없음 5(`sa_probe.csv`·`health5b.txt`·`health6.txt`·`review_report8.json`·`quant_extra.html`).

## v1.2 (2026-09-18 저녁) — 검토 대기 8건을 다시 열어 봤다

「무엇을 보고 승인하느냐」에 답하려고 8건을 실제로 열어 보니 **5건은 레포가 이미 답을
갖고 있었다.** 조사가 두 자리를 안 봤다 — ⑤ 데이터 파일 자체의 머리글 주석,
⑥ 읽는 층의 코드가 살아 있는지. 근거 원천 목록에 두 줄을 박고 `_규칙` ⑥⑦로 남겼다.

| 자산 | 전 | 후 | 무엇이 답했나 |
|---|---|---|---|
| `av_dividends.csv` | G | H | 파일 머리글 7줄 + `s9p_adj_verify.py` |
| `panel_merged_보강본` | G | H | 파일의 `note`·`provenance` 열 |
| `snapshot_history.csv` | G | H | `build_ops_dash.py#470-486` (열 11개) |
| `quant_extra.html` | 설명없음 | H | `build_ops_dash.py#1135-1155` |
| `sa_probe.csv` | 설명없음 | H | 실물 13바이트 + 읽는 곳 0건 → 「쓰이지 않는 잔재」 |

곁다리로 잡은 것: H를 적을 때 **이 도구가 전에 남긴 G를 안 비워** 한 자산이
「이건 이것이다」와 「레포 어디에도 설명이 없다」를 동시에 말하고 있었다. 5건 전부 그랬고,
비우도록 고친 뒤 실물 대조 시험을 붙였다.

`폴더안내.md`가 `sa_probe.csv`를 「검사가 읽는 내부 파일」로 묶어 둔 낡은 줄도 고쳤다.

**남은 3건**(`health5b.txt`·`health6.txt`·`review_report8.json`)은 읽던 층이 전부 유실이라
역산할 코드가 없다. `docs/TAG_QUESTIONS.md`에 단서·추정·질문을 정리해 두었다.

자산 391 → 392 · 의미 124 → **129** · 검토 대기 8 → **3**.

## v1.3 (2026-09-18 밤) — 기기에서 돌게 만든다

「파워셸에 돌릴 프롬프트야?」라는 물음이 맞았다. **아니었다.** 지금까지 보여 준 명령은 전부
bash라 기기(Windows)에서 그대로 안 돌았다. 운영 작업 14건에는 전부 `ops/*.ps1` 래퍼가
있는데 태그만 없었고, 문서도 bash로만 적혀 있었고, 운영 루틴 대장에도 없었다.

- `ops/tag-refresh.ps1` — 훑기·씨앗·검사를 한 번에. 기본이 **반영**(래퍼는 루틴,
  CLI는 도구), `-Check`면 점검만. **커밋은 하지 않는다**
- `ops/tag-show.ps1` — 조회. 인자 없으면 「지금 답해야 할 것」
- `pending` 명령 신설 — 올릴 수 있는 제안과 사람만 아는 것을 **갈라서** 낸다
- `routines.json`에 `tag-refresh` 등록 (목요일, 허용 경과일 7, 방식 `mtime`)
- 문서를 PowerShell 우선으로. bash는 CI 워크플로 안에만 남겼다
- 덤: `ops/README.md`에 `backup-ledgers.ps1`이 빠져 있어 같이 넣었다

**기기 검증 완료 (2026-09-21).** `tag-refresh.ps1 -Check`가 끝까지 돌았고 한글도 정상이다.
다만 거기까지 네 번 실패했고 전부 안내 문제였다. 마지막 고비는 **인코딩**이었다 —
Windows PowerShell 5.1은 BOM 없는 UTF-8을 ANSI로 읽어 한글이 깨지고, 깨진 바이트가
파서까지 망가뜨린다. 한글이 든 `.ps1`은 **BOM이 필수**다.

그 과정에서 `scan`이 「달라집니다」라고만 하고 **무엇이 달라지는지 말하지 않는** 것도
드러나, 자산 id와 사유(지문·크기·분류·계보)를 같이 내도록 고쳤다. 점검 명령이
「뭔가 다르다」로 끝나면 사람은 `--write`를 믿고 누를 수밖에 없고, 그건 점검이 아니다.

자산 392 → 394 · 의미 129 → **132**.

## v2

- **`scanners/desk.py`** — 기기에서 도는 스크립트가 `desk_scan.json`을 내보내고 여기서 읽는다.
  `폴더안내.md`의 7개 폴더가 하위 구분이 되고, 밸류에이션 워크북 83개가 첫 대상이다.
- **`classify()`를 한 벌로 합친다** — `tools/ledger_backup.py`가 `tagging/derive.py`를 import
  하도록 뒤집는다. 그러면 `test_tagging_derive.py`의 대조는 동어반복이 되고 지울 수 있다.
- **Issue 트리거 워크플로** — 라벨 `tag-request`가 붙은 이슈에서 스캔을 돌리고 체크리스트
  코멘트 하나를 계속 고쳐 쓴다.
- **Telegram·Discord 알림** — `verify` 실패를 기존 송신 경로로 보낸다 (송신만, 수신은 아님).
- **`sla.json` 연결** — 신선도 정책을 R 라벨로 끌어온다.
- **사람 라벨 채우기** — 대체불가 91개에 의미를 적는다. 이 계획에서 사람 시간당 값이 가장 큰 일이다.

## v3

- `scanners/stream.py` · `scanners/biz.py` — 드롭 폴더로 먼저, 그다음 MCP 커넥터
- `guide` 블록을 LLM이 채운다. 검사 ④가 매 실행 그것이 H·R로 못 흐르는지 확인한다
- 스코프별 권한 선언 (`biz`는 민감도 필수 — 검사 ⑦)
- `온톨로지.md` 산문 151KB를 레지스트리 근거 링크로 점진 이관
- Slack 수신 — 별도 결정 문서가 필요하다. 상시 엔드포인트가 필요해서 「컨테이너는 보관하는
  자리가 아니다」와 충돌한다

## 하지 않기로 한 것

`onto`/`ambient` 상시 에이전트. v1 비목표에 적은 이유 그대로이고, 되살릴 조건은
`온톨로지.md`가 적어 둔 신호(같은 충돌이 또 생긴다)가 실제로 관측될 때다.
