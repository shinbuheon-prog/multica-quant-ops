"""AI 에이전트 성과표 — GitHub에 남은 흔적(PR · 커밋 수 · 리뷰 댓글 · 머지)만으로 AI가 낸 일의 품질을 센다 (2026-10-14, 피드백 루프 설계 ①).

★ 왜
  AI 세션 · 야간 작업자 · Claude Code가 낸 PR이 60건이 넘는데 「몇 개가 한 번에 CI를 통과했나 · 리뷰 지적을 몇 번 받았나 ·
  머지까지 얼마나 걸렸나 · 되돌려진 게 있나」를 아무도 세지 않았다. 세지 않으면 「잘 돌고 있다」는 느낌만 남는다.
  이 도구는 **해석하지 않는다** — 숫자만 적고, 해석은 주간 자기진단 · 부대표 보고가 한다.

★ 무엇을 세나 (주 단위 · claude/ 브랜치 PR만)
  열린 PR · 머지 · 닫힘(미머지) · 머지율 · 재작업률(커밋 2개 이상 = push 뒤 다시 고침) ·
  댓글률(사람 · 봇 댓글이 1개 이상인 PR 비율 — 코드 리뷰 봇이 거의 모든 PR에 달아 2026-10-14 실측 1.00. 사람 · 봇을 가르는 것은 후속) · 머지까지 중앙값(시간) · 야간 작업자 몫(claude/night-*)
  입력은 GitHub REST(gh api)뿐이다(목록 1 + PR당 상세 1회). 레포 파일은 읽지 않는다.

★ 한계
  · 「첫 push에서 CI 통과」는 GitHub가 과거 head의 check-run을 주지 않아 못 센다 → 커밋 수로 대신한다(한계를 열 이름에 적는다).
  · 리뷰 댓글 수는 품질의 대리 지표다 — 댓글이 많다고 나쁜 PR은 아니다. 「지적을 반영했는가」는 세지 않는다.
  · 머지는 사람이 하므로 머지율은 AI 품질과 사람의 시간이 섞인 값이다.

★ 산출 ops/quant/agent_scorecard.csv (주마다 한 줄 append · 같은 주를 다시 돌리면 그 줄을 덮는다)
  week · from · to · prs · merged · closed · merge_rate · rework_rate · comment_rate · median_hours_to_merge · night_prs · night_merged · measured_on ·
  rework_none · rework_ci · rework_review · rework_ledger · rework_conflict · rework_other · rework_unstated

★ 재작업 사유 코드 (2026-10-15, 피드백 루프 ④)
  PR 본문에 「재작업: 없음|CI빨강|리뷰반영|원장재스캔|충돌|기타」 한 줄을 적는다(야간 작업자 · 세션). 본문에서 그 줄을 찾아(여러 줄이면 **마지막** 것 —
  끝에 「🤖 …」 줄이 더 붙는 PR이 있어 「본문의 마지막 줄」이 아니라 「마지막 재작업 줄」로 읽는다) 사유별로 더한다. 쉼표 · 가운뎃점 · 슬래시로 둘 이상 적으면 각각 센다.
  줄이 없으면 rework_unstated(「미기재」) — 사유를 지어내지 않는다. 모르는 낱말은 rework_other. 이 열들은 PR 수의 합이 아니라 **사유 표 수**다(한 PR이 둘 이상일 수 있다).
  옛 주(이 열이 생기기 전 줄)는 빈칸으로 둔다 — 다시 세지 않았다.

★ 쓰는 법
  python3 tools/agent_scorecard.py --days 7 --out ops/quant/agent_scorecard.csv
  python3 tools/agent_scorecard.py --self-test
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import re
import statistics
import subprocess
import sys

REPO = "shinbuheon-prog/multica-quant-ops"
REWORK_COLS = ["rework_none", "rework_ci", "rework_review", "rework_ledger", "rework_conflict", "rework_other",
               "rework_unstated"]
COLS = ["week", "from", "to", "prs", "merged", "closed", "merge_rate", "rework_rate", "comment_rate",
        "median_hours_to_merge", "night_prs", "night_merged", "measured_on", *REWORK_COLS]
# PR 본문 「재작업: …」 낱말 → 열. 표에 없는 낱말은 rework_other(지어내서 다른 열에 넣지 않는다).
REWORK_WORDS = {"없음": "rework_none", "CI빨강": "rework_ci", "리뷰반영": "rework_review",
                "원장재스캔": "rework_ledger", "충돌": "rework_conflict", "기타": "rework_other"}
OK = NG = 0


def chk(name, a, b):
    global OK, NG
    good = a == b
    print(("  OK " if good else "  NG ") + name + ("" if good else f"  ({a!r} vs {b!r})"))
    OK += good
    NG += (not good)


def gh(path: str, tries: int = 3):
    """gh api 한 번. 프록시 · 속도 제한으로 가끔 1회 실패한다(2026-10-14 실측) — 짧게 쉬고 다시 부른다."""
    import time
    for i in range(tries):
        r = subprocess.run(["gh", "api", path], capture_output=True, text=True)
        if r.returncode == 0:
            return json.loads(r.stdout)
        time.sleep(2 * (i + 1))
    raise RuntimeError(f"gh api {path} 실패 {tries}회: {r.stderr.strip()[:200]}")


def fetch(days: int, today: dt.date):
    """최근 days일에 만들어진 claude/ PR과 그 커밋 수 · 댓글 수."""
    since = today - dt.timedelta(days=days)
    prs = []
    page = 1
    while True:
        batch = gh(f"repos/{REPO}/pulls?state=all&per_page=100&page={page}&sort=created&direction=desc")
        if not batch:
            break
        stop = False
        for p in batch:
            created = dt.date.fromisoformat(p["created_at"][:10])
            if created < since:
                stop = True
                break
            if not p["head"]["ref"].startswith("claude/"):
                continue
            d = gh(f"repos/{REPO}/pulls/{p['number']}")      # 상세 한 번에 commits · comments · review_comments가 있다(PR당 호출 1회)
            prs.append({"number": p["number"], "branch": p["head"]["ref"], "created_at": p["created_at"],
                        "merged_at": p.get("merged_at"), "state": p["state"],
                        "body": p.get("body") or "", "commits": int(d.get("commits", 0)),
                        "comments": int(d.get("comments", 0)) + int(d.get("review_comments", 0))})
        if stop or len(batch) < 100:
            break
        page += 1
    return prs, since


def rework_reasons(body: str | None) -> list[str]:
    """PR 본문의 마지막 「재작업: …」 줄을 열 이름 목록으로. 줄이 없으면 [rework_unstated]."""
    found = None
    for line in (body or "").splitlines():
        t = line.strip().lstrip("-*> ").strip()
        if t.startswith(("재작업:", "재작업：")):
            found = t.split(":", 1)[-1].split("：", 1)[-1] if (":" in t or "：" in t) else ""
    if found is None:
        return ["rework_unstated"]
    words = [w for w in re.split(r"[,，·/|\s]+", found) if w]
    if not words:
        return ["rework_unstated"]
    cols = []
    for w in words:
        c = REWORK_WORDS.get(w, "rework_other")
        if c not in cols:
            cols.append(c)
    return cols


def score(prs: list[dict], since: dt.date, today: dt.date) -> dict:
    """순수 계산. prs 각 항목: number · branch · created_at · merged_at · state · commits · comments."""
    n = len(prs)
    merged = [p for p in prs if p.get("merged_at")]
    closed = [p for p in prs if p["state"] == "closed" and not p.get("merged_at")]
    rework = [p for p in prs if p["commits"] >= 2]
    reviewed = [p for p in prs if p["comments"] >= 1]
    hours = []
    for p in merged:
        a = dt.datetime.fromisoformat(p["created_at"].replace("Z", "+00:00"))
        b = dt.datetime.fromisoformat(p["merged_at"].replace("Z", "+00:00"))
        hours.append((b - a).total_seconds() / 3600)
    night = [p for p in prs if p["branch"].startswith("claude/night-")]
    r = lambda x, d: f"{x / d:.2f}" if d else ""
    reasons = {c: 0 for c in REWORK_COLS}
    for p in prs:
        for c in rework_reasons(p.get("body")):
            reasons[c] += 1
    return {**reasons, "week": today.strftime("%G-W%V"), "from": since.isoformat(), "to": today.isoformat(), "prs": n,
            "merged": len(merged), "closed": len(closed), "merge_rate": r(len(merged), n), "rework_rate": r(len(rework), n),
            "comment_rate": r(len(reviewed), n),
            "median_hours_to_merge": f"{statistics.median(hours):.1f}" if hours else "",
            "night_prs": len(night), "night_merged": sum(1 for p in night if p.get("merged_at")),
            "measured_on": today.isoformat()}


def upsert(row: dict, path: str):
    rows = []
    if os.path.exists(path):
        with open(path, encoding="utf-8", newline="") as f:
            rows = [r for r in csv.DictReader(f) if r["week"] != row["week"]]
    rows.append(row)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def self_test():
    today = dt.date(2026, 10, 14)
    prs = [
        {"number": 1, "branch": "claude/a", "created_at": "2026-10-10T00:00:00Z", "merged_at": "2026-10-10T02:00:00Z", "state": "closed", "commits": 1, "comments": 0},
        {"number": 2, "branch": "claude/b", "created_at": "2026-10-11T00:00:00Z", "merged_at": "2026-10-11T12:00:00Z", "state": "closed", "commits": 3, "comments": 2},
        {"number": 3, "branch": "claude/night-20261013-n1", "created_at": "2026-10-13T14:00:00Z", "merged_at": None, "state": "closed", "commits": 1, "comments": 1},
        {"number": 4, "branch": "claude/night-20261013-n2", "created_at": "2026-10-13T15:00:00Z", "merged_at": "2026-10-14T00:00:00Z", "state": "closed", "commits": 2, "comments": 0},
    ]
    s = score(prs, today - dt.timedelta(days=7), today)
    chk("PR 4 · 머지 3 · 닫힘 1 · 머지율 0.75", (s["prs"], s["merged"], s["closed"], s["merge_rate"]), (4, 3, 1, "0.75"))
    chk("재작업률 = 커밋 2개 이상 2/4", s["rework_rate"], "0.50")
    chk("댓글률 = 댓글 1개 이상 2/4", s["comment_rate"], "0.50")
    chk("머지까지 중앙값 = median(2, 12, 9) = 9.0h", s["median_hours_to_merge"], "9.0")
    chk("야간 작업자 PR 2 · 머지 1", (s["night_prs"], s["night_merged"]), (2, 1))
    chk("본문이 없는 PR 4개는 모두 미기재", (s["rework_unstated"], s["rework_none"]), (4, 0))
    chk("사유 줄이 없으면 미기재", rework_reasons("본문\n끝"), ["rework_unstated"])
    chk("마지막 줄 읽기(뒤에 🤖 줄이 있어도)", rework_reasons("재작업: CI빨강\n\n🤖 야간 작업자"), ["rework_ci"])
    chk("여러 줄이면 마지막 것", rework_reasons("재작업: 충돌\n재작업: 없음"), ["rework_none"])
    chk("둘 이상은 각각", rework_reasons("재작업: CI빨강, 리뷰반영"), ["rework_ci", "rework_review"])
    chk("모르는 낱말은 기타 열", rework_reasons("재작업: 몰라요"), ["rework_other"])
    chk("빈 값은 미기재", rework_reasons("재작업:"), ["rework_unstated"])
    withbody = [dict(prs[0], body="x\n재작업: 없음"), dict(prs[1], body="재작업: 원장재스캔 / CI빨강"), dict(prs[2], body="")]
    sb = score(withbody, today - dt.timedelta(days=7), today)
    chk("사유별 합계", [sb[c] for c in REWORK_COLS], [1, 1, 0, 1, 0, 0, 1])
    e = score([], today - dt.timedelta(days=7), today)
    chk("PR이 없으면 비율은 빈칸(0으로 지어내지 않는다)", (e["prs"], e["merge_rate"], e["median_hours_to_merge"]), (0, "", ""))
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "s.csv")
        upsert(s, p); upsert(dict(s, prs=9), p)
        with open(p, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        chk("같은 주를 다시 돌리면 덮어쓴다(줄 1개 · prs 9)", (len(rows), rows[0]["prs"]), (1, "9"))
    print(f"  자체검사 OK {OK} · NG {NG}")
    return NG == 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7); ap.add_argument("--out", default="ops/quant/agent_scorecard.csv")
    ap.add_argument("--today"); ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return 0 if self_test() else 1
    today = dt.date.fromisoformat(a.today) if a.today else dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()
    prs, since = fetch(a.days, today)
    row = score(prs, since, today)
    upsert(row, a.out)
    print(f"{a.out}: {row['week']} {row['from']}~{row['to']} PR {row['prs']} · 머지 {row['merged']} · 닫힘 {row['closed']} · "
          f"재작업률 {row['rework_rate'] or '—'} · 댓글률 {row['comment_rate'] or '—'} · 머지중앙값 {row['median_hours_to_merge'] or '—'}h · 야간 {row['night_prs']}/{row['night_merged']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
