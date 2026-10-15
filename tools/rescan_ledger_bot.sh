#!/usr/bin/env bash
# 원장 지문 재스캔 봇 — .github/workflows/rescan-ledger.yml이 부른다 (D-3 · 로드맵 P4 A안, 2026-09-29 승인).
#
# 하는 일: tagging scan --write → 씨앗 표 적용(seed_asset_meanings.py) → scan --write → 「assets.jsonl 한 파일만」 바뀌었고 verify가 NG 0이면 그 한 파일만 커밋해 push.
# 하지 않는 일:
#   - 의미(human.meaning)를 쓰지 않는다. 새 파일이 들어와 의미 빈칸이 생기면 verify의 ⑥기준선
#     (ops/tag_floor.json max_unmeaning 0)이 NG를 내고, 여기서는 커밋하지 않고 실패로 끝낸다 —
#     의미는 사람·세션이 asset_meanings.seed.json에 근거와 함께 적는다(.claude/commands/ledger.md).
#   - 원장 밖 파일을 커밋하지 않는다. 스캔 뒤 다른 파일이 하나라도 바뀌었으면 멈춘다.
#   - push가 거절되면 pull --rebase 후 **한 번만** 다시 시도한다. 그래도 안 되면 사람이 본다.
#
# 루프 가드: 커밋 메시지에 MARK와 [skip ci]를 넣는다. 워크플로가 MARK를 보고 건너뛴다(rescan-ledger.yml 머리말).
#
# 시험: tests/test_rescan_ledger_workflow.py가 TAG_CLI를 가짜로 바꿔 임시 git 레포에서 돌린다.
set -euo pipefail

LEDGER="ops/ledgers/assets.jsonl"
MARK="[ledger-rescan]"
TAG_CLI="${TAG_CLI:-python -m multica_quant_ops.tagging.cli}"
BRANCH="${RESCAN_BRANCH:-main}"
# 새 파일의 의미는 씨앗 표(asset_meanings.seed.json)에서 원장으로 옮겨 적힌다 — 스캔은 지문만 만든다.
# PR이 원장을 커밋하지 않게 된 뒤(결정 13 · A안, docs/원장충돌구조_설계_20261015.md)에는 이 단계가 봇 몫이다.
# 씨앗 표에 없는 새 파일은 의미 빈칸으로 남아 아래 verify ⑥이 막는다 — 봇은 의미를 짓지 않는다.
SEED_CMD="${SEED_CMD:-python tools/seed_asset_meanings.py --write}"

# 스캔 → 원장 밖 변경 검사 → verify → 재현성. 하나라도 어긋나면 실패(종료코드 1).
rescan_and_check() {
  # 사람 세션의 순서와 같다: 스캔 → 씨앗 적용 → 스캔. 이미 의미가 적힌 자산은 씨앗이 덮지 않는다(--force 없음).
  $TAG_CLI scan --write
  $SEED_CMD >/dev/null
  $TAG_CLI scan --write

  local others
  others="$(git status --porcelain=v1 --untracked-files=all | awk -v l="$LEDGER" '{p=substr($0,4)} p!=l {print}')"
  if [ -n "$others" ]; then
    echo "::error::원장 밖 파일이 바뀌어 있습니다 — 봇은 ${LEDGER} 한 파일만 커밋합니다. 커밋하지 않습니다."
    echo "$others"
    exit 1
  fi

  if git diff --quiet -- "$LEDGER"; then
    return 0
  fi

  # 의미 빈칸 · 어휘 · 출처 검사. ⑥기준선이 의미 빈칸 0을 지킨다 — 새 파일은 여기서 걸린다.
  if ! $TAG_CLI verify; then
    echo "::error::verify가 NG를 냈습니다. 새 파일의 의미가 비었으면 사람·세션이 씨앗 표에 적어야 합니다 — 봇은 의미를 짓지 않습니다. 커밋하지 않습니다."
    exit 1
  fi

  # verify-tags.yml 「재현성」과 같은 조건 — 한 번 더 돌려 같은 바이트여야 한다.
  local first
  first="$(mktemp)"
  cp "$LEDGER" "$first"
  $TAG_CLI scan --write
  if ! cmp -s "$first" "$LEDGER"; then
    rm -f "$first"
    echo "::error::스캔을 두 번 돌렸더니 바이트가 다릅니다. 커밋하지 않습니다."
    exit 1
  fi
  rm -f "$first"
}

commit_if_changed() {
  if git diff --quiet -- "$LEDGER"; then
    return 1
  fi
  git add -- "$LEDGER"
  # 혹시라도 다른 것이 스테이지에 있으면 멈춘다 — 커밋은 원장 한 파일이어야 한다.
  local staged
  staged="$(git diff --cached --name-only)"
  if [ "$staged" != "$LEDGER" ]; then
    echo "::error::스테이지에 원장 밖 파일이 있습니다: $staged"
    exit 1
  fi
  git commit -q -m "ledger: assets.jsonl 지문 재스캔 ${MARK} [skip ci]" \
    -m "Actions 봇이 tagging scan --write 결과만 커밋했다 (D-3). 의미는 바꾸지 않았다 — verify NG 0."
  return 0
}

rescan_and_check
if ! commit_if_changed; then
  echo "원장이 최신입니다 — 커밋할 것이 없습니다."
  exit 0
fi

if git push origin "HEAD:${BRANCH}"; then
  echo "원장 지문을 커밋했습니다."
  exit 0
fi

echo "push 거절 — 원격이 그사이 움직였습니다. pull --rebase 후 한 번만 다시 시도합니다."
if ! git pull --rebase origin "$BRANCH"; then
  git rebase --abort || true
  echo "::error::rebase가 충돌했습니다(원격도 원장을 바꿨을 수 있습니다). 다음 실행이 새 main에서 다시 잽니다 — 계속 실패하면 사람이 봅니다."
  exit 1
fi
# 받아 온 커밋이 다른 파일을 바꿨을 수 있으니 다시 잰다. 달라졌으면 원장 한 파일 커밋을 하나 더 얹는다.
rescan_and_check
commit_if_changed || true
if ! git push origin "HEAD:${BRANCH}"; then
  echo "::error::다시 받아 얹었는데도 push가 거절됐습니다 — 사람이 봐야 합니다."
  exit 1
fi
echo "원장 지문을 커밋했습니다 (재시도 1회)."
