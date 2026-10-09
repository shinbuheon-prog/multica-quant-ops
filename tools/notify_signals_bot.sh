#!/usr/bin/env bash
# 신호 알림 봇 — .github/workflows/notify-signals.yml이 부른다 (B-1 · B-2 · 2026-10-09).
#
# 하는 일: tools/notify_signals.py(발송 + 상태 + 결정함 행) → 원장 재스캔(scan --write) → 씨앗 표 적용(seed --write) →
#          verify NG 0 → 상태 · 결정함 제안 · 원장 세 종류 파일만 커밋해 push.
#
# ★ self_diagnosis_bot.sh와 다른 점 — push가 거절돼도 **다시 발송하지 않는다.**
#   자기진단은 거절되면 main 최신에서 처음부터 다시 만들어도 무해하지만, 여기서는 만드는 일이 「발송」이라
#   처음부터 다시 돌리면 같은 알림이 한 번 더 나간다(상태 파일이 아직 커밋 전이므로). 그래서 이미 만든 커밋을
#   main 최신 위로 rebase 한다. 충돌은 원장(assets.jsonl)만 허용 — main 쪽을 받고 재스캔한다.
#
# 하지 않는 일:
#   - 발송이 실패하면(종료코드 1) 아무것도 커밋하지 않는다 — 상태가 안 바뀌었으니 다음 회차가 다시 시도한다.
#   - 금칙어 · 입력 오류(종료코드 2)도 커밋하지 않고 멈춘다.
#   - 허용 경로 밖 파일을 커밋하지 않는다.
#
# 루프 가드: 커밋 메시지에 MARK와 [skip ci]. 이 워크플로는 push로 뜨지 않고(workflow_run · 수동만),
#   GITHUB_TOKEN push는 새 이벤트를 만들지 않는다.
#
# 시험: tests/test_notify_signals_bot.py가 NOTIFY_CLI · TAG_CLI · SEED_CLI · INBOX_CLI를 가짜로 바꿔 임시 git 레포에서 돌린다.
set -euo pipefail

MARK="[notify-signals]"
NOTIFY_CLI="${NOTIFY_CLI:-python tools/notify_signals.py}"
TAG_CLI="${TAG_CLI:-python -m multica_quant_ops.tagging.cli}"
SEED_CLI="${SEED_CLI:-python tools/seed_asset_meanings.py}"
INBOX_CLI="${INBOX_CLI:-python tools/decision_inbox.py}"
BRANCH="${NOTIFY_SIGNALS_BRANCH:-main}"
LEDGER="ops/ledgers/assets.jsonl"
ALLOWED='^(ops/signals/notify_state\.json|ops/ledgers/decision_inbox_proposed_[0-9]{8}\.csv|ops/ledgers/assets\.jsonl)$'

stage_allowed() {
  local changed bad
  changed="$(git status --porcelain=v1 --untracked-files=all | awk '{print substr($0,4)}')"
  bad="$(printf '%s\n' "$changed" | grep -Ev "$ALLOWED" | grep -v '^$' || true)"
  if [ -n "$bad" ]; then
    echo "::error::허용 경로 밖 파일이 바뀌었습니다 — 커밋하지 않습니다."
    echo "$bad"
    exit 1
  fi
  if [ -n "$changed" ]; then
    # shellcheck disable=SC2086
    git add -- $changed
  fi
}

# 새 파일(상태 · 제안)을 먼저 스테이지한 뒤 스캔한다 — 스캔은 git ls-files로 센다(CLAUDE.md 커밋 직전 순서).
refresh_ledger() {
  $TAG_CLI scan --write
  $SEED_CLI --write
  stage_allowed
  if ! $TAG_CLI verify; then
    echo "::error::verify가 NG를 냈습니다. 새 파일의 의미는 세션이 씨앗 표에 적어야 합니다 — 봇은 의미를 짓지 않습니다. 커밋하지 않습니다."
    exit 1
  fi
}

if [ -n "$(git status --porcelain=v1 --untracked-files=all)" ]; then
  echo "::error::시작 전부터 작업 트리가 더럽습니다 — 커밋하지 않습니다."
  git status --short
  exit 1
fi

# ① 발송. 실패(1) · 금칙어(2)면 여기서 멈춘다 — set -e가 비영 종료코드를 그대로 돌려준다.
$NOTIFY_CLI

stage_allowed
refresh_ledger

changed="$(git diff --cached --name-only)"
if [ -z "$changed" ]; then
  echo "바뀐 것이 없습니다 — 커밋하지 않습니다."
  exit 0
fi

proposed="$(printf '%s\n' "$changed" | grep -E '^ops/ledgers/decision_inbox_proposed_' || true)"
if [ -n "$proposed" ] && ! $INBOX_CLI --check $proposed; then
  echo "::error::결정함 제안 파일이 규격을 어겼습니다 — 커밋하지 않습니다."
  exit 1
fi
outside="$(git diff --cached --name-only | grep -Ev "$ALLOWED" || true)"
if [ -n "$outside" ]; then
  echo "::error::스테이지에 허용 경로 밖 파일이 있습니다: $outside"
  exit 1
fi

git commit -q -m "notify-signals: 신호 알림 상태 · 결정함 제안 ${MARK} [skip ci]" \
  -m "Actions 봇이 tools/notify_signals.py 결과(상태 열쇠 · 결정함 확인요청 행)와 원장 재스캔(씨앗 표 적용만)을 커밋했다 (B-1/B-2). 해석은 하지 않았다 — verify NG 0."

if git push origin "HEAD:${BRANCH}"; then
  echo "신호 알림 상태를 커밋했습니다."
  exit 0
fi

echo "push 거절 — 원격이 그사이 움직였습니다. 발송은 이미 했으므로 다시 만들지 않고, 만든 커밋을 main 최신 위로 rebase 합니다."
git fetch -q origin "$BRANCH"
if ! git rebase "origin/${BRANCH}"; then
  conflicts="$(git diff --name-only --diff-filter=U)"
  if [ "$conflicts" != "$LEDGER" ]; then
    git rebase --abort || true
    echo "::error::원장 밖 파일이 충돌했습니다(${conflicts}) — 사람이 봐야 합니다. 이 회차의 알림은 이미 나갔습니다."
    exit 1
  fi
  # rebase 중 --ours는 main 쪽이다. 원장은 main 것을 받고 아래에서 다시 스캔한다.
  git checkout --ours -- "$LEDGER"
  git add -- "$LEDGER"
  GIT_EDITOR=true git rebase --continue
fi
refresh_ledger
if [ -n "$(git diff --cached --name-only)" ]; then
  git commit -q --amend --no-edit
fi
if ! git push origin "HEAD:${BRANCH}"; then
  echo "::error::rebase 뒤에도 push가 거절됐습니다 — 사람이 봐야 합니다. 이 회차의 알림은 이미 나갔고 상태는 커밋되지 않았습니다(다음 회차에 중복 발송될 수 있음)."
  exit 1
fi
echo "신호 알림 상태를 커밋했습니다 (rebase 후)."
