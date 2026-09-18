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
