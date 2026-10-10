#!/usr/bin/env bash
# 조건 카드 매일 회차 봇 — .github/workflows/condition-cards-daily.yml이 부른다 (2026-10-10).
#
# 하는 일: tools/condition_cards.py --prices-only(가격 · 날짜 계열만 새로 · 재무 계열은 직전 카드 값) →
#          조건 카드 세 파일만 커밋해 main에 push. 알림은 이 봇이 보내지 않는다 — 이 워크플로가 끝나면
#          notify-signals.yml(workflow_run)이 today_signals · 신호 로그를 읽어 보낸다(같은 날 두 번은 notify_state가 막는다).
#
# ★ push가 거절되면 main 최신으로 되돌려 처음부터 다시 잰다(최대 3회). 이 봇은 발송하지 않으므로 다시 돌려도 무해하다
#   (notify_signals_bot.sh와 다른 점). 목요일 파이프라인이 그사이 카드를 새로 썼으면 그것을 직전 카드로 삼는다.
#
# 하지 않는 일:
#   - 허용 경로 밖 파일을 커밋하지 않는다. 원장(assets.jsonl) 지문은 rescan-ledger.yml이 이 워크플로 뒤에 다시 잰다.
#   - condition_cards.py가 실패(입력 오류 1 · 금칙어 2)하면 커밋하지 않고 그 종료코드로 멈춘다.
#
# 루프 가드: 커밋 메시지에 MARK와 [skip ci]. 이 워크플로는 push로 뜨지 않고(workflow_run · 수동만),
#   GITHUB_TOKEN push는 새 이벤트를 만들지 않는다.
#
# 시험: tests/test_condition_cards_daily.py가 CARDS_CLI를 가짜로 바꿔 임시 git 레포에서 돌린다.
set -euo pipefail

MARK="[condition-cards-daily]"
CARDS_CLI="${CARDS_CLI:-python3 tools/condition_cards.py --prices-only}"
BRANCH="${CONDITION_CARDS_BRANCH:-main}"
ALLOWED='^ops/quant/(condition_cards|today_signals|condition_signal_log)\.csv$'
TRIES="${CONDITION_CARDS_TRIES:-3}"

if [ -n "$(git status --porcelain=v1 --untracked-files=all)" ]; then
  echo "::error::시작 전부터 작업 트리가 더럽습니다 — 커밋하지 않습니다."
  git status --short
  exit 1
fi

for attempt in $(seq 1 "$TRIES"); do
  $CARDS_CLI

  changed="$(git status --porcelain=v1 --untracked-files=all | awk '{print substr($0,4)}')"
  bad="$(printf '%s\n' "$changed" | grep -Ev "$ALLOWED" | grep -v '^$' || true)"
  if [ -n "$bad" ]; then
    echo "::error::허용 경로 밖 파일이 바뀌었습니다 — 커밋하지 않습니다."
    echo "$bad"
    exit 1
  fi
  if [ -z "$changed" ]; then
    echo "바뀐 것이 없습니다 — 커밋하지 않습니다."
    exit 0
  fi
  # shellcheck disable=SC2086
  git add -- $changed
  git commit -q -m "condition-cards: 매일 가격 계열 재계산 ${MARK} [skip ci]" \
    -m "Actions 봇이 tools/condition_cards.py --prices-only 결과(조건 카드 · 오늘 신호 · 신호 로그)를 커밋했다. 재무 계열은 직전 카드 값 그대로."

  if git push origin "HEAD:${BRANCH}"; then
    echo "조건 카드를 커밋했습니다 (${attempt}회차)."
    exit 0
  fi
  echo "push 거절 — 원격이 그사이 움직였습니다. main 최신으로 되돌려 다시 잽니다 (${attempt}/${TRIES})."
  git fetch -q origin "$BRANCH"
  git reset -q --hard "origin/${BRANCH}"
done

echo "::error::${TRIES}회 모두 push가 거절됐습니다 — 다음 매일 회차가 다시 잽니다."
exit 1
