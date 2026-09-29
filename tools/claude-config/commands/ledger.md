---
description: 커밋 직전 원장 순서(add → 스캔 → 의미 → 숫자 → 재스캔 → 검증)를 정해진 순서로 돌리고, 사람 판단이 필요한 곳에서 멈춘다
---
CLAUDE.md 「커밋 직전」 순서를 그대로 밟는다. **순서가 곧 규칙이다** — 스캔은 `git ls-files`로 세므로 add 전에 돌리면 새 파일이 안 보이고, 스캔 뒤에 한 글자라도 고치면 지문이 낡는다(2026-09-21에 세 번 걸렸다).

1. `git add -A`
2. `PYTHONPATH=src python3 -m multica_quant_ops.tagging.cli scan --write` — 「새로 N」이 나오면 그 N개가 의미 없는 새 파일이다.
3. **새 파일이 있으면 여기서 멈추고** 각 파일의 머리글·docstring·열 이름을 읽어 `ops/ledgers/asset_meanings.seed.json`에 행을 적는다(`적은이` "세션" · `근거` 필수 · 지어내지 않는다 — 모르면 「설명없음」). 그다음 `python3 tools/seed_asset_meanings.py --write`.
4. `python3 tools/check_share_numbers.py --write` — 자산 수가 바뀌면 공유 페이지 숫자를 맞춘다.
5. `git add -A` → `scan --write` 한 번 더(재스캔).
6. 검증: `tagging.cli verify`가 **NG 0** · `python3 tools/check_share_numbers.py --strict` OK · `git status --short`에 워크트리 변경(두 번째 열)이 없을 것.
7. `pytest -q`(전체) · 바뀐 파일의 `ruff check`. 종료코드는 파이프로 삼키지 말고 직접 본다.

지키는 것:
- `tag confirm`은 부르지 않는다 — 적은이를 「사람」으로 바꾸는 명령이라 세션이 부르면 기계가 사람 판단을 자칭하게 된다.
- 사람 소유 파일 · 기기 원본의 사본(MANIFEST에 행이 있는 대장)은 고치지 않는다.
- 의미 빈칸 바닥은 0이다. 하나라도 비면 CI가 막으니 올리지 말고 적는다.
- 이 명령은 **커밋·push를 하지 않는다.** 검증까지가 끝이고, 커밋은 사용자 지시로 한다.
