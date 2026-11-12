#!/usr/bin/env bash
# 주간 자기진단 보고 봇 — .github/workflows/self-diagnosis.yml이 부른다 (A-1 · 2026-10-08).
#
# 하는 일: tools/self_diagnosis.py → 보고 · 제안 스테이지 → 원장 재스캔(scan --write) → 씨앗 표 적용(seed --write) → verify NG 0 →
#          보고 · 결정함 제안 · 원장 세 종류 파일만 커밋해 push.
# 왜 원장도 여기서 커밋하나:
#   보고 파일은 매주 이름이 새로 생긴다. rescan-ledger 봇은 씨앗 표를 적용하지 않아서(의미를 짓지 않는다),
#   새 이름이 원장에 들어가면 의미 빈칸 → verify ⑥기준선 NG → 커밋하지 않고 실패한다.
#   그래서 세션이 PR에서 **경로 패턴 행**(ops/analysis/self_diagnosis_*.md ·
#   ops/ledgers/decision_inbox_proposed_*.csv)을 씨앗 표에 미리 적어 두고, 이 봇은 그 행을 원장에 **적용만** 한다.
#   봇은 의미를 쓰지 않는다 — 씨앗 표에 없는 새 파일이 생기면 verify가 NG를 내고 여기서 멈춘다.
# 하지 않는 일:
#   - 허용 경로 밖 파일을 커밋하지 않는다(보고 · 제안 · 원장 세 종류). 하나라도 섞이면 멈춘다.
#   - 결정함 제안 파일이 tools/decision_inbox.py --check를 못 넘으면 커밋하지 않는다.
#   - push가 거절되면 기다렸다가 main 최신으로 되돌아가 **처음부터** 다시 만든다(기본 4번까지 · SELF_DIAG_PUSH_TRIES). 그래도 안 되면 사람이 본다.
#
# 루프 가드: 커밋 메시지에 MARK와 [skip ci]를 넣는다(rescan-ledger의 [ledger-rescan]과 같은 규칙).
#   이 워크플로는 push로 뜨지 않고(workflow_run · 수동만), GITHUB_TOKEN push는 새 이벤트를 만들지 않는다.
#
# 시험: tests/test_self_diagnosis.py가 SELF_DIAG_CLI · TAG_CLI · SEED_CLI · INBOX_CLI를 가짜로 바꿔 임시 git 레포에서 돌린다.
set -euo pipefail

MARK="[self-diagnosis]"
SELF_DIAG_CLI="${SELF_DIAG_CLI:-python tools/self_diagnosis.py}"
TAG_CLI="${TAG_CLI:-python -m multica_quant_ops.tagging.cli}"
SEED_CLI="${SEED_CLI:-python tools/seed_asset_meanings.py}"
INBOX_CLI="${INBOX_CLI:-python tools/decision_inbox.py}"
BRANCH="${SELF_DIAG_BRANCH:-main}"
CONCLUSION="${PIPELINE_CONCLUSION:-}"
ALLOWED='^(ops/analysis/self_diagnosis_[0-9]{8}\.md|ops/ledgers/decision_inbox_proposed_[0-9]{8}\.csv|ops/ledgers/assets\.jsonl)$'

# 바뀐 파일이 전부 허용 경로면 스테이지한다. 하나라도 밖이면 멈춘다.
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

build_and_commit() {
  if [ -n "$(git status --porcelain=v1 --untracked-files=all)" ]; then
    echo "::error::시작 전부터 작업 트리가 더럽습니다 — 커밋하지 않습니다."
    git status --short
    exit 1
  fi

  $SELF_DIAG_CLI --pipeline-conclusion "$CONCLUSION"
  # 스캔은 git ls-files로 파일을 센다 — 새 보고를 **먼저 스테이지**해야 원장에 들어간다(CLAUDE.md 커밋 직전 순서).
  stage_allowed
  $TAG_CLI scan --write
  $SEED_CLI --write
  stage_allowed

  local changed
  changed="$(git diff --cached --name-only)"

  if ! $TAG_CLI verify; then
    echo "::error::verify가 NG를 냈습니다. 새 파일의 의미는 세션이 씨앗 표(경로 패턴 행)에 적어야 합니다 — 봇은 의미를 짓지 않습니다. 커밋하지 않습니다."
    exit 1
  fi

  local proposed
  proposed="$(printf '%s\n' "$changed" | grep -E '^ops/ledgers/decision_inbox_proposed_' || true)"
  if [ -n "$proposed" ] && ! $INBOX_CLI --check $proposed; then
    echo "::error::결정함 제안 파일이 규격을 어겼습니다 — 커밋하지 않습니다."
    exit 1
  fi

  if [ -z "$changed" ]; then
    return 1
  fi
  local staged
  staged="$(git diff --cached --name-only | grep -Ev "$ALLOWED" || true)"
  if [ -n "$staged" ]; then
    echo "::error::스테이지에 허용 경로 밖 파일이 있습니다: $staged"
    exit 1
  fi
  local report
  report="$(printf '%s\n' "$changed" | grep -E '^ops/analysis/self_diagnosis_' | head -1 || true)"
  git commit -q -m "self-diagnosis: 주간 자기진단 보고 ${report##*/} ${MARK} [skip ci]" \
    -m "Actions 봇이 tools/self_diagnosis.py 결과와 원장 재스캔(씨앗 표 적용만)을 커밋했다 (A-1). 해석은 하지 않았다 — verify NG 0."
  return 0
}

# ★ 2026-11-12 push 경합 — 11-06 실행은 보고서와 제안을 만들고도 끝에서 push가 두 번 거절돼 실패했다(보고서가 레포에
#   안 남아 결정함에 새 제안이 없었다). Run pipeline이 끝나면 workflow_run 봇(자기진단 · 신호 알림 · 원장 재스캔 · 웹 배포)이
#   같은 몇 초에 몰려 main에 push하므로 「한 번만 다시」로는 모자란다. 거절되면 기다렸다가(시도 × 간격 + 흔들림) main 최신에서
#   처음부터 다시 만드는 것을 SELF_DIAG_PUSH_TRIES번(기본 4)까지 한다. 그래도 안 되면 지금처럼 사람이 본다.
#   다시 만들 때마다 처음부터라서 허용 경로 검사 · verify · 결정함 검사를 매번 다시 거친다.
TRIES="${SELF_DIAG_PUSH_TRIES:-4}"
RETRY_SLEEP="${SELF_DIAG_RETRY_SLEEP:-6}"
attempt=1
while true; do
  if ! build_and_commit; then
    if [ "$attempt" -eq 1 ]; then
      echo "바뀐 것이 없습니다 — 커밋하지 않습니다."
    else
      echo "다시 만들어 보니 바뀐 것이 없습니다 — 커밋하지 않습니다."
    fi
    exit 0
  fi
  if git push origin "HEAD:${BRANCH}"; then
    if [ "$attempt" -eq 1 ]; then
      echo "자기진단 보고를 커밋했습니다."
    else
      echo "자기진단 보고를 커밋했습니다 (재시도 $((attempt - 1))회)."
    fi
    exit 0
  fi
  if [ "$attempt" -ge "$TRIES" ]; then
    echo "::error::다시 만들었는데도 push가 ${TRIES}번 거절됐습니다 — 사람이 봐야 합니다."
    exit 1
  fi
  wait_s=$((RETRY_SLEEP * attempt))
  if [ "$RETRY_SLEEP" -gt 0 ]; then
    wait_s=$((wait_s + RANDOM % 5))
  fi
  echo "push 거절 ($attempt/$TRIES) — 원격이 그사이 움직였습니다. ${wait_s}초 뒤 main 최신에서 처음부터 다시 만듭니다."
  sleep "$wait_s"
  git fetch -q origin "$BRANCH"
  git reset -q --hard "origin/${BRANCH}"
  git clean -qfd
  attempt=$((attempt + 1))
done
