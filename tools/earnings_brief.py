#!/usr/bin/env python3
"""어닝 1쪽 브리프 — 세션이 원문에서 옮긴 입력을 **검사한 뒤** 한 장으로 묶는다 (2026-10-13 신설 · earnings-brief 스킬).

이 도구는 판단하지 않는다. 수치를 만들지도 않는다. 하는 일은 셋이다.
  ① 입력(ops/analysis/earnings/inputs/<티커>_<YYYYQn>.json — 세션이 ops/ir 원문을 읽고 적는다)의 항목마다
     인용(발췌)이 그 원문 파일에 **그대로** 있는지, 적힌 수치(이번 · 직전)가 그 발췌 안에 **그대로** 있는지 본다.
     하나라도 어긋나면 그 항목을 **버리고** 버린 이유를 브리프에 적는다(지어낸 수치가 섞일 길을 막는다).
  ② 가이던스 · 경영진 코멘트는 인용이 맞아도 사실이 아니라 **회사의 주장**이다 — 줄마다 「검증 대상」을 붙인다.
  ③ 단위 · 통화는 입력이 적은 그대로 쓴다(환산 · 반올림 안 함). 통화가 비면 「통화 미기재(원문 확인)」.

전분기 대비는 이번 · 직전 값을 나란히 놓고 방향(상승 · 하락 · 같음)만 적는다 — 증감률을 계산해 새 숫자를 만들지 않는다.
Alpha Vantage EARNINGS(ops/earnings/av_earnings.json)는 2차 원천이라 「AV(2차) — 원문 대조 전」으로 따로 둔다.
일본 · 한국 종목은 ops/earnings/filings.csv의 결산 공시 링크를 「확인할 원문」에 싣는다.

출력 ops/analysis/earnings/<티커>_<YYYYQn>.md — 「**결과 한 줄**:」이 조건 카드 earnings_note 열로 간다
(tools/collect_earnings.earnings_notes). 매수/매도 권유 문장 · 보유 · 평단 · NAV · 금액 열이 있으면 쓰지 않고 멈춘다.
<YYYYQn>은 결산 기준일(fiscal period end)의 달력 분기다(회사 회계연도 표기가 아니다 — 회사마다 달라 섞이면 정렬이 깨진다).

사용:
  python3 tools/earnings_brief.py ops/analysis/earnings/inputs/AAPL_2026Q2.json
  python3 tools/earnings_brief.py <입력.json> --stdout          # 파일을 쓰지 않고 본다

종료코드: 0 = 썼다 · 1 = 입력 문제 · 2 = 금지 검사에 걸려 쓰지 않았다
"""

from __future__ import annotations

import argparse
import gzip
import importlib.util
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT_DIR = "ops/analysis/earnings"
AV_EARN_REL = "ops/earnings/av_earnings.json"
CAL_REL = "ops/earnings/calendar.csv"
FILINGS_REL = "ops/earnings/filings.csv"
VERIFY = "검증 대상"
MGMT = "경영진 코멘트 = 검증 대상"
QUARTER_RE = re.compile(r"^\d{4}Q[1-4]$")
NUM_RE = re.compile(r"-?\d[\d,]*(?:\.\d+)?")

# 생성 문장(인용 밖)에 있으면 안 되는 낱말 — 보유 · 금액 · 지시형. 인용(원문 발췌)에는 권유 문장 검사만 한다.
OWN_WORDS = ("보유", "평단", "평가금액", "비중", "NAV", "목표가", "목표주가")


class InputProblem(RuntimeError):
    pass


def _load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / file)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, mod)
    spec.loader.exec_module(mod)
    return mod


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def read_source(root: Path, rel: str) -> str | None:
    """원문 — ops/ 아래만. .gz면 메모리에서 푼다(쓰지 않는다)."""
    if not rel or not rel.startswith("ops/") or ".." in Path(rel).parts:
        return None
    p = root / rel
    if not p.is_file():
        return None
    raw = p.read_bytes()
    if p.suffix == ".gz":
        raw = gzip.decompress(raw)
    return norm(raw.decode("utf-8", errors="replace"))


def check_item(root: Path, it: dict, src_now: str, src_prev: str, cache: dict) -> str:
    """빈 문자열 = 통과. 아니면 버리는 이유."""
    def text(rel: str) -> str | None:
        if rel not in cache:
            cache[rel] = read_source(root, rel)
        return cache[rel]

    for vkey, qkey, src in (("이번", "인용", it.get("원문") or src_now), ("직전", "직전_인용", it.get("직전_원문") or src_prev)):
        val, quote = norm(it.get(vkey, "")), norm(it.get(qkey, ""))
        if not val and not quote:
            continue
        if not quote:
            return f"{vkey} 값 「{val}」에 인용이 없다 — 원문에서 옮긴 값만 쓴다"
        body = text(src)
        if body is None:
            return f"{vkey} 원문 파일을 못 읽었다 — {src or '(경로 없음)'}"
        if quote not in body:
            return f"{vkey} 인용이 원문에 그대로 없다 — {src}: 「{quote[:60]}」"
        if val and val not in quote:
            return f"{vkey} 값 「{val}」이 인용 안에 없다 — 지어낸 수치일 수 있다"
    return ""


def direction(now: str, prev: str) -> str:
    a, b = NUM_RE.fullmatch(norm(now).replace(" ", "")), NUM_RE.fullmatch(norm(prev).replace(" ", ""))
    if not (a and b):
        return "—" if not prev else "비교 불가(숫자 아님)"
    x, y = float(a.group(0).replace(",", "")), float(b.group(0).replace(",", ""))
    return "상승" if x > y else "하락" if x < y else "같음"


def unit_cell(it: dict) -> str:
    cur = norm(it.get("통화", "")) or "통화 미기재(원문 확인)"
    return f"{norm(it.get('단위', '')) or '단위 미기재'} · {cur}"


def esc_cell(s: str) -> str:
    return norm(s).replace("|", "／")


def build(root: Path, inp: dict) -> tuple[str, dict]:
    t, q = norm(inp.get("ticker", "")).upper(), norm(inp.get("quarter", ""))
    if not t or not QUARTER_RE.match(q):
        raise InputProblem(f"ticker · quarter(YYYYQn)가 필요하다 — {t!r} {q!r}")
    src_now, src_prev = norm(inp.get("현재_원문", "")), norm(inp.get("직전_원문", ""))
    cache: dict = {}
    kept: dict[str, list[dict]] = {"지표": [], "가이던스": [], "경영진_코멘트": []}
    dropped: list[str] = []
    for sec, bucket in kept.items():
        for it in inp.get(sec) or []:
            name = norm(it.get("항목") or it.get("요지") or "(이름 없음)")
            if sec == "경영진_코멘트":
                it = {**it, "이번": "", "직전": ""}
                if not norm(it.get("인용", "")):
                    dropped.append(f"{sec} 「{name}」 — 인용이 없다")
                    continue
            why = check_item(root, it, src_now, src_prev, cache)
            if why:
                dropped.append(f"{sec} 「{name}」 — {why}")
            else:
                bucket.append(it)

    changed = [g for g in kept["가이던스"] if norm(g.get("이번", "")) != norm(g.get("직전", ""))]
    rd = norm(inp.get("report_date", "")) or "미기재"
    note = (f"발표 {rd} 반영 — 지표 {len(kept['지표'])}개(원문 인용) · 가이던스 {len(kept['가이던스'])}건 중 "
            f"변화 {len(changed)}건({VERIFY}) · 버린 항목 {len(dropped)}건")

    L = [f"# {t} {q} 어닝 브리프", "",
         f"**결과 한 줄**: {note}", "",
         f"- 발표일 {rd} · 현재 원문 `{src_now or '없음'}` · 직전 원문 `{src_prev or '없음'}`",
         "- 이 문서는 상태를 적는다. 판단은 사람이 한다. 수치는 원문 인용 안에 있는 것만 옮겼다.", "",
         "## 1. 전분기 대비 (원문 인용)", ""]
    if kept["지표"]:
        L += ["| 항목 | 이번 | 직전 | 방향 | 단위 · 통화 |", "|---|---|---|---|---|"]
        L += [f"| {esc_cell(i['항목'])} | {esc_cell(i.get('이번', ''))} | {esc_cell(i.get('직전', '')) or '—'} | "
              f"{direction(i.get('이번', ''), i.get('직전', ''))} | {esc_cell(unit_cell(i))} |" for i in kept["지표"]]
    else:
        L.append("- 원문 인용을 통과한 지표가 없다.")
    L += ["", f"## 2. 가이던스 변화 — 회사 전망 = {VERIFY}", ""]
    if kept["가이던스"]:
        L += ["| 항목 | 이번 | 직전 | 변화 | 단위 · 통화 | 표시 |", "|---|---|---|---|---|---|"]
        for g in kept["가이던스"]:
            ch = "새로 제시" if not norm(g.get("직전", "")) else ("변경" if g in changed else "유지")
            L.append(f"| {esc_cell(g['항목'])} | {esc_cell(g.get('이번', ''))} | {esc_cell(g.get('직전', '')) or '—'} | {ch} | "
                     f"{esc_cell(unit_cell(g))} | 「{VERIFY}」 |")
    else:
        L.append("- 원문 인용을 통과한 가이던스가 없다(회사가 제시하지 않았거나 원문 미확보).")
    L += ["", f"## 3. 경영진 코멘트 — 「{MGMT}」", ""]
    if kept["경영진_코멘트"]:
        for c in kept["경영진_코멘트"]:
            L.append(f"- 「{MGMT}」 {esc_cell(c.get('요지', ''))}")
            L.append(f"  > {esc_cell(c['인용'])} — `{c.get('원문') or src_now}`")
    else:
        L.append("- 인용을 통과한 코멘트가 없다.")

    L += ["", "## 4. AV(2차) — 원문 대조 전", ""]
    av = {}
    if (root / AV_EARN_REL).is_file():
        av = json.loads((root / AV_EARN_REL).read_text(encoding="utf-8")).get(t) or {}
    if av.get("quarterly"):
        L += ["| 결산일 | 발표일 | 보고 EPS | 통화 |", "|---|---|---|---|"]
        L += [f"| {x['fiscal_date_ending']} | {x.get('reported_date') or '—'} | {x.get('reported_eps') or '—'} | "
              f"{av.get('currency_note', '원천 미표기')} |" for x in av["quarterly"][:2]]
        L.append(f"- 원천: {av.get('source', 'Alpha Vantage')} · 수집 {av.get('collected_on', '')}")
    else:
        L.append("- AV 저장본 없음(미국 코어가 아니거나 아직 수집 전).")

    L += ["", "## 5. 확인할 원문", ""]
    links = [f"- `{s}`" for s in dict.fromkeys(x for x in [src_now, src_prev] if x)]
    fl = root / FILINGS_REL
    if fl.is_file():
        import csv
        with open(fl, encoding="utf-8-sig", newline="") as f:
            links += [f"- {r['date']} {r['source']} {esc_cell(r['title'])} — {r['url']}"
                      for r in csv.DictReader(f) if r.get("ticker", "").upper() == t][:5]
    L += links or ["- 없음"]
    L += ["", "## 6. 버린 항목", ""]
    L += [f"- {d}" for d in dropped] or ["- 없음"]
    L += ["", "## 7. 사람이 정할 것", "",
          f"- 가이던스 · 경영진 코멘트({VERIFY})가 다음 분기 원문에서 맞았는지 — 이 브리프는 맞다고 보지 않는다",
          "- 버린 항목이 있으면 원문에서 다시 옮길지"]
    text = "\n".join(L) + "\n"
    rep = {"ticker": t, "quarter": q, "note": note, "dropped": dropped, "kept": {k: len(v) for k, v in kept.items()},
           "changed": len(changed), "out": f"{OUT_DIR}/{t}_{q}.md"}
    return text, rep


def forbidden_problems(text: str) -> list[str]:
    """권유 문장(인용 포함 전체) · 보유 · 금액 낱말(인용 밖) · 금지 열 · 금지 문자열 · 결과 한 줄의 알림 금칙어."""
    brief = _load("brief_for_earnings", "brief.py")
    ns = _load("notify_signals", "notify_signals.py")
    probs = list(brief.forbidden_problems(text))
    own = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith(">"))
    probs += [f"인용 밖에 금지 낱말 — {w}" for w in OWN_WORDS if w in own]
    m = re.search(r"^\*\*결과 한 줄\*\*\s*[:：]\s*(.+)$", text, re.MULTILINE)
    try:
        ns.check_forbidden(m.group(1) if m else "", ns.STATE_PHRASES)
    except ns.ForbiddenWordError as e:
        probs.append(f"결과 한 줄 금칙어 — {str(e).splitlines()[0]}")
    return probs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("input", type=Path)
    ap.add_argument("--root", type=Path, default=REPO)
    ap.add_argument("--stdout", action="store_true", help="파일을 쓰지 않고 출력만")
    a = ap.parse_args(argv)
    root = a.root.resolve()
    try:
        inp = json.loads(a.input.read_text(encoding="utf-8"))
        text, rep = build(root, inp)
    except (OSError, ValueError, InputProblem) as e:
        print(f"::error::입력 문제 — {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    probs = forbidden_problems(text)
    if probs:
        print("::error::금지 검사에 걸려 쓰지 않았다:\n  " + "\n  ".join(probs), file=sys.stderr)
        return 2
    if a.stdout:
        print(text)
    else:
        out = root / rep["out"]
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"썼다: {rep['out']}")
    print(f"결과 한 줄: {rep['note']}")
    for d in rep["dropped"]:
        print(f"  버림: {d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
