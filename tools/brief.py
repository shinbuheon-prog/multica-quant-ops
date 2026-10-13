#!/usr/bin/env python3
"""세 시각 브리프(Q-1) — 한 종목의 세 시각과 red-team 반론을 한 장으로 묶는다.

규칙 계산이며 결정은 대표다. 이 도구는 **판단하지 않고 모아 놓기만** 한다.
  - 시트 사본(ops/quant/sheet_export_generated.csv)의 값은 진실값으로 **인용만** 한다(재계산 안 함).
  - fundamental: ops/analysis/deep/<티커>_*_분석.md 의 스킬 점수 · 결론 요약(줄 번호 인용).
  - valuation  : 시트 목표주가 · 여력 · 컨센서스 괴리 + ops/analysis/street/<티커>_*.csv 대조.
  - sentiment  : ops/news/headlines_latest.csv 링크만. 기준일 7일 안 3건 미만이면 「자료 부족」으로 끝낸다.
  - 1단계 거시 : ops/macro/regime_<YYYY-MM>.json(tools/collect_macro.py 산출) 중 기준일 이전 수집분의 최신 카드 3칸을
                 고정 문구로 인용만 한다(방향 · 기준일 — 해석하지 않는다). 파일이 없으면 「자료 부족」으로 끝낸다.
  - red-team 반론(--objections json): 반론마다 인용(파일 · 줄 · 발췌)이 있어야 하고, 발췌가 그 파일에
    실제로 있어야 한다. 인용이 없거나 안 맞는 반론은 **버린다**. 남은 게 없으면 「반론 없음 — 확인한 원천 n개」.
  - 합의를 강제하지 않는다. 일치 · 불일치 · 사람이 정할 것 세 칸으로 그대로 적는다.
  - 매수/매도 권유 문장, 보유 · 평단 · NAV · 금액 열이 출력에 있으면 쓰지 않고 멈춘다(종료코드 2).
  - 오늘 날짜를 코드에 박지 않는다 — --asof 가 없으면 Asia/Seoul 오늘.

사용:
  python3 tools/brief.py MUFG --objections ops/analysis/brief/objections_20261013.json
  python3 tools/brief.py MUFG --asof 2026-10-13 --stdout        # 파일을 쓰지 않고 본다
  python3 tools/brief.py MUFG PLTR --propose                    # 결정함 제안 행(확인요청)도 덧붙인다

종료코드: 0 = 썼다 · 1 = 입력 문제(티커 · 날짜 · 자료 없음) · 2 = 금지 검사에 걸려 쓰지 않았다.
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[1]
SHEET = "ops/quant/sheet_export_generated.csv"
DEEP_DIR = "ops/analysis/deep"
STREET_DIR = "ops/analysis/street"
HEADLINES = "ops/news/headlines_latest.csv"
MACRO_DIR = "ops/macro"
BRIEF_DIR = "ops/analysis/brief"
ORCH = "ops/ledgers/orchestration.json"

SENTIMENT_DAYS = 7
SENTIMENT_MIN = 3
SCORE_GAP_FLAG = 1.0          # 시트 점수와 스킬 점수가 이만큼 벌어지면 「사람이 정할 것」으로 올린다

# 원천 우선순위 — 앞이 높다. 반론 표는 이 순서로 정렬한다.
SOURCE_PRIORITY = ("공시", "재무 수치", "애널리스트", "뉴스", "내부 분석(2차)")

SHEET_FIELDS = ("투자점수", "판정", "건전성등급", "킬상태", "코어게이트", "목표주가", "현재가여력",
                "기준가괴리", "컨센서스괴리", "스킬점수", "채점일", "가격일")

# 권유 문장(상태 어휘만 쓴다). 따옴표 안 발췌도 걸러낸다 — 걸리면 그 발췌를 쓰지 않는다.
RECOMMEND_RE = re.compile(
    r"(매수|매도|비중\s*(?:확대|축소)|사|팔|담)\s*(?:하세요|하십시오|하라|해라|세요|권유|추천|적기|타이밍)"
    r"|(?:사세요|파세요|담으세요|팔아라|사라\b)")


def _load_dash():
    """보유 · 평단 · NAV 금지 검사는 웹 대시보드 빌더의 목록을 그대로 쓴다(재사용 — 따로 만들지 않는다)."""
    spec = importlib.util.spec_from_file_location("build_web_dash_for_brief", REPO / "tools/build_web_dash.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def today_kst() -> date:
    return datetime.now(ZoneInfo("Asia/Seoul")).date()


def _read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def orchestration_limits(root: Path) -> dict:
    p = root / ORCH
    d = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    return {"enabled": d.get("enabled", True), "max_tickers": int(d.get("max_tickers_per_run", 25)),
            "max_agents": int(d.get("max_agents_per_run", 8)), "no_trading": d.get("no_trading", True)}


def find_deep(ticker: str, root: Path) -> Path | None:
    cands = sorted((root / DEEP_DIR).glob(f"{ticker}_*_분석.md"))
    return cands[-1] if cands else None


def sheet_row(ticker: str, root: Path) -> dict | None:
    p = root / SHEET
    if not p.is_file():
        return None
    for r in _read_csv(p):
        if r.get("티커", "").strip().upper() == ticker.upper():
            return r
    return None


SKILL_RE = re.compile(r"스킬 점수[^0-9\n]{0,12}([0-9]+(?:\.[0-9]+)?)\s*/\s*10")


def deep_facts(path: Path, root: Path) -> dict:
    lines = path.read_text(encoding="utf-8").splitlines()
    rel = path.relative_to(root).as_posix()
    out: dict = {"file": rel, "skill": None, "skill_line": None, "summary": None, "summary_line": None,
                 "question_line": None}
    for i, ln in enumerate(lines, start=1):
        if out["skill"] is None:
            m = SKILL_RE.search(ln)
            if m:
                out["skill"], out["skill_line"] = float(m.group(1)), i
        if out["question_line"] is None and "날카로운 질문" in ln:
            out["question_line"] = i
    for i, ln in enumerate(lines, start=1):
        t = ln.strip()
        if t.startswith("## 결론 요약") or t.startswith("**결론 요약"):
            # 같은 줄에 본문이 있으면 그 줄, 아니면 다음 비지 않은 줄
            body, at = (t, i) if len(t) > 40 else next(((x.strip(), j) for j, x in enumerate(lines[i:], start=i + 1)
                                                         if x.strip()), ("", i))
            body = _norm(body.replace("「", "‘").replace("」", "’").replace("**", "").replace("결론 요약.", "").replace("## 결론 요약", ""))
            cut = body[:260]
            end = max(cut.rfind(". "), cut.rfind("다."))
            out["summary"], out["summary_line"] = (cut[:end + 1] if end > 60 else cut.rstrip() + "…"), at
            break
    return out


def street_rows(ticker: str, root: Path) -> list[tuple[str, dict]]:
    rows: list[tuple[str, dict]] = []
    for p in sorted((root / STREET_DIR).glob(f"{ticker}_*.csv")):
        rel = p.relative_to(root).as_posix()
        for r in _read_csv(p):
            if r.get("ticker", "").upper() == ticker.upper():
                rows.append((rel, r))
    return rows


def sentiment(ticker: str, asof: date, root: Path) -> dict:
    p = root / HEADLINES
    if not p.is_file():
        return {"status": "자료 부족", "why": f"{HEADLINES} 없음", "items": [], "source": None}
    since = asof - timedelta(days=SENTIMENT_DAYS)
    items = []
    for r in _read_csv(p):
        if r.get("ticker", r.get("티커", "")).strip().upper() != ticker.upper():
            continue
        raw = (r.get("item_date") or r.get("date") or r.get("날짜") or "").strip()[:10]
        try:
            d = date.fromisoformat(raw)
        except ValueError:
            continue
        if since <= d <= asof:
            items.append({"date": d.isoformat(), "title": _norm(r.get("title") or r.get("제목") or r.get("item") or ""),
                          "url": (r.get("url") or r.get("source_url") or r.get("링크") or "").strip()})
    items.sort(key=lambda x: x["date"], reverse=True)
    if len(items) < SENTIMENT_MIN:
        return {"status": "자료 부족", "why": f"{SENTIMENT_DAYS}일 안 헤드라인 {len(items)}건(<{SENTIMENT_MIN})",
                "items": items, "source": HEADLINES}
    return {"status": "있음", "why": "", "items": items[:8], "source": HEADLINES}


def macro_stage(asof: date, root: Path) -> dict:
    """1단계 거시 — 기준일(포함) 이전에 수집된 가장 최근 regime 카드를 그대로 인용한다. 없으면 「자료 부족」."""
    d = root / MACRO_DIR
    files = [p for p in sorted(d.glob("regime_????-??.json")) if p.stem[len("regime_"):] <= asof.strftime("%Y-%m")] \
        if d.is_dir() else []
    for p in reversed(files):
        doc = json.loads(p.read_text(encoding="utf-8"))
        if str(doc.get("수집일", "")) <= asof.isoformat():
            spec = importlib.util.spec_from_file_location("collect_macro_for_brief", REPO / "tools/collect_macro.py")
            assert spec and spec.loader
            cm = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = cm
            spec.loader.exec_module(cm)
            return {"status": "있음", "source": p.relative_to(root).as_posix(), "collected_on": doc.get("수집일", ""),
                    "lines": cm.card_lines(doc)}
    return {"status": "자료 부족", "source": None, "why": f"{MACRO_DIR}/regime_*.json 없음(기준일 {asof.isoformat()} 이전)",
            "lines": []}


def check_objection(o: dict, root: Path) -> tuple[bool, str]:
    """인용 검사. (통과 여부, 버린 이유)."""
    for k in ("claim", "source_kind", "cite_file", "excerpt"):
        if not str(o.get(k, "")).strip():
            return False, f"{k} 빈칸"
    if o["source_kind"] not in SOURCE_PRIORITY:
        return False, f"source_kind 어휘 밖 — {o['source_kind']}"
    rel = str(o["cite_file"]).strip()
    if rel.startswith("/") or ".." in Path(rel).parts:
        return False, "레포 밖 경로"
    f = root / rel
    if not f.is_file():
        return False, f"인용 파일 없음 — {rel}"
    text = f.read_text(encoding="utf-8-sig", errors="replace")
    ex = _norm(str(o["excerpt"]))
    line = o.get("cite_line")
    if line:
        ls = text.splitlines()
        try:
            hay = _norm(ls[int(line) - 1])
        except (ValueError, IndexError):
            return False, f"줄 번호가 파일 밖 — {line}"
        if ex not in hay:
            return False, f"{rel}:{line}에 발췌가 없다"
    elif ex not in _norm(text):
        return False, f"{rel}에 발췌가 없다"
    return True, ""


def render(ticker: str, asof: date, root: Path, objections: list[dict] | None) -> tuple[str, dict]:
    """브리프 마크다운과 보고(dict)를 돌려준다. 파일은 쓰지 않는다."""
    row = sheet_row(ticker, root)
    deep_path = find_deep(ticker, root)
    deep = deep_facts(deep_path, root) if deep_path else None
    street = street_rows(ticker, root)
    senti = sentiment(ticker, asof, root)
    macro = macro_stage(asof, root)

    kept: list[dict] = []
    dropped: list[str] = []
    for o in objections or []:
        ok, why = check_objection(o, root)
        (kept.append(o) if ok else dropped.append(f"{str(o.get('claim', ''))[:30]} — {why}"))
    kept.sort(key=lambda o: SOURCE_PRIORITY.index(o["source_kind"]))

    sheet_score = float(row["투자점수"]) if row and row.get("투자점수", "").strip() else None
    skill = deep["skill"] if deep else None
    gap = abs(sheet_score - skill) if sheet_score is not None and skill is not None else None

    agree, differ, ask = [], [], []
    if row is None:
        differ.append("시트에 이 종목 행이 없다 — 시트 값(투자점수 · 건전성 · 킬상태 · 코어게이트)을 인용할 수 없다")
        ask.append("시트에 이 종목을 들일지, 아니면 시트 밖 분석으로만 둘지")
    if deep is None:
        differ.append("심층분석 본문이 없다 — fundamental 시각을 만들 수 없다")
    if gap is not None:
        if gap <= 0.5:
            agree.append(f"시트 투자점수 {sheet_score:g}와 스킬 점수 {skill:g}가 {gap:g}점 안에서 같은 쪽이다")
        else:
            differ.append(f"시트 투자점수 {sheet_score:g} vs 스킬 점수 {skill:g} — {gap:.1f}점 차(산식이 다르다: 시트=5항목 사람 루브릭, "
                          "스킬=본문 표). 어느 쪽도 덮지 않는다")
        if gap >= SCORE_GAP_FLAG:
            ask.append(f"점수 차 {gap:.1f}점이 벌어진 이유(밸류에이션 가중 등)를 받아들일지")
    if row and "정성" in row.get("킬상태", ""):
        ask.append("킬 기준 중 정성으로 남은 항목을 정량으로 바꿀지(문턱 숫자는 원문에 있는 것만)")
    if row and row.get("코어게이트", "").startswith("대기"):
        ask.append(f"코어 게이트가 「{row['코어게이트'].split(' — ')[0]}」 상태인 채로 두고 볼지")
    if senti["status"] == "자료 부족":
        differ.append(f"sentiment 시각은 만들지 않았다 — {senti['why']}")
    if not street:
        differ.append("애널리스트 컨센서스 대조 자료(ops/analysis/street)가 이 종목에는 없다")
    if not agree:
        agree.append("자동으로 맞춰 본 일치 항목 없음")
    if not ask:
        ask.append("(이 장에서 자동으로 올릴 항목 없음 — 대표가 직접 정할 것이 있으면 결정함에 적는다)")

    L: list[str] = []
    L.append(f"# {ticker} 세 시각 브리프 — 기준일 {asof.isoformat()}")
    L.append(f"기준일 {asof.isoformat()} (Asia/Seoul) · 규칙 계산이며 결정은 대표다 · "
             f"시트 점수 {('%g' % sheet_score) if sheet_score is not None else '없음'} vs 스킬 점수 "
             f"{('%g' % skill) if skill is not None else '없음'}"
             + (f" ({gap:.1f}점 차)" if gap is not None else ""))
    L.append("")
    L.append("## 1단계 · 거시")
    if macro["status"] == "있음":
        L += [f"- {x}" for x in macro["lines"]]
        L.append(f"  (방향만 인용 · 해석 없음 — {macro['source']} · 수집일 {macro['collected_on']})")
    else:
        L.append(f"- 자료 부족 — {macro['why']}")
    L.append("")
    L.append("## 일치")
    L += [f"- {x}" for x in agree] or ["- 없음"]
    L.append("")
    L.append("## 불일치")
    L += [f"- {x}" for x in differ] or ["- 없음"]
    L.append("")
    L.append("## 사람이 정할 것")
    L += [f"- {x}" for x in ask]
    L.append("")
    L.append("## 세 시각")
    L.append("### fundamental")
    if deep:
        L.append(f"- 스킬 점수 {deep['skill']:g}/10 — {deep['file']}:{deep['skill_line']}" if deep["skill"] is not None
                 else f"- 스킬 점수를 본문에서 찾지 못했다 — {deep['file']}")
        if deep["summary"]:
            L.append(f"- 결론 요약(발췌) — {deep['file']}:{deep['summary_line']}: 「{deep['summary']}」")
        if deep["question_line"]:
            L.append(f"- 본문에 「날카로운 질문」이 있다 — {deep['file']}:{deep['question_line']} (여기엔 옮기지 않는다)")
    else:
        L.append("- 자료 없음")
    L.append("### valuation")
    if row:
        L.append("- 시트 값(진실값 · 재계산 없음): " + " · ".join(
            f"{k} {row[k].strip()}" for k in ("목표주가", "현재가여력", "기준가괴리", "컨센서스괴리", "가격일")
            if row.get(k, "").strip()) + f" — {SHEET}")
    else:
        L.append("- 시트 값 없음")
    if street:
        for rel, r in street[:6]:
            L.append(f"- 컨센서스: {r.get('kind', '')} · {r.get('source_name', '')} · {r.get('item_date', '')} · "
                     f"{r.get('value', '')}{r.get('unit', '')} (등급 {r.get('source_grade', '')}) — {rel}")
    else:
        L.append("- 컨센서스 대조 자료 없음 — 대조하지 않았다")
    L.append("### sentiment")
    if senti["status"] == "자료 부족":
        L.append(f"- 자료 부족 — {senti['why']}")
    else:
        for it in senti["items"]:
            L.append(f"- {it['date']} · {it['title']} · {it['url']}")
        L.append(f"  (링크만 · 본문 없음 — {senti['source']})")
    L.append("")
    L.append("## 반론 (red-team 규격 v2)")
    if kept:
        L.append("| 원천 | 반론 | 인용 | 발췌 |")
        L.append("|---|---|---|---|")
        for o in kept:
            at = o["cite_file"] + (f":{o['cite_line']}" if o.get("cite_line") else "")
            L.append(f"| {o['source_kind']} | {_norm(o['claim'])} | {at} | 「{_norm(o['excerpt'])[:140]}」 |")
    else:
        n = sum(bool(x) for x in (row, deep, street, senti["source"] and senti["status"] == "있음"))
        L.append(f"반론 없음 — 확인한 원천 {n}개" + (f" (인용 검사에서 버린 반론 {len(dropped)}건)" if dropped else ""))
    L.append("")
    L.append("## 출처")
    srcs = [SHEET if row else None, deep["file"] if deep else None,
            *sorted({r for r, _ in street}), senti["source"] if senti["status"] == "있음" else None,
            macro["source"], *sorted({o["cite_file"] for o in kept})]
    L += [f"- {s}" for s in dict.fromkeys(s for s in srcs if s)] or ["- 없음"]
    text = "\n".join(L) + "\n"
    report = {"ticker": ticker, "asof": asof.isoformat(), "kept": len(kept), "dropped": dropped,
              "agree": len(agree), "differ": len(differ), "ask": len(ask), "gap": gap,
              "sentiment": senti["status"], "macro": macro["status"], "has_sheet": row is not None, "has_deep": deep is not None,
              "evidence": f"{BRIEF_DIR}/{ticker}_{asof.strftime('%Y%m%d')}.md"}
    return text, report


def forbidden_problems(text: str) -> list[str]:
    """권유 문장 · 금지 열 · 금지 문자열. 빈 목록 = 통과."""
    dash = _load_dash()
    probs: list[str] = []
    if RECOMMEND_RE.search(text):
        probs.append("매수/매도 권유 문장이 있다(상태 어휘만 쓴다)")
    bad = {c.lower() for c in dash.FORBIDDEN_COLUMNS}
    for ln in text.splitlines():
        if ln.startswith("|"):
            for cell in (c.strip().lower() for c in ln.strip("|").split("|")):
                if cell in bad:
                    probs.append(f"표 머리글에 금지 열 이름 — {cell}")
    for pat, why in dash.FORBIDDEN_TEXT:
        if pat.search(text):
            probs.append(f"금지 문자열 — {why}")
    return probs


def proposal_row(rep: dict) -> dict:
    gap = f"{rep['gap']:.1f}점 차 · " if rep["gap"] is not None else ""
    msg = (f"{rep['ticker']} 세 시각 브리프 검토 — {gap}불일치 {rep['differ']} · 사람이 정할 것 {rep['ask']} · "
           f"인용 통과 반론 {rep['kept']}건 · sentiment {rep['sentiment']}")
    return {"proposed_on": rep["asof"], "source": "session", "ticker": rep["ticker"], "kind": "확인요청",
            "proposal": msg[:300], "evidence_path": rep["evidence"]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("tickers", nargs="+")
    ap.add_argument("--asof", help="YYYY-MM-DD (기본: Asia/Seoul 오늘)")
    ap.add_argument("--objections", help="red-team 반론 json({티커: [ {claim, source_kind, cite_file, cite_line, excerpt} ]})")
    ap.add_argument("--stdout", action="store_true", help="파일을 쓰지 않고 본문만 출력")
    ap.add_argument("--propose", action="store_true", help="decision_inbox_proposed_<날짜>.csv에 확인요청 행을 덧붙인다")
    ap.add_argument("--root", default=str(REPO))
    a = ap.parse_args(argv)
    root = Path(a.root)
    try:
        asof = date.fromisoformat(a.asof) if a.asof else today_kst()
    except ValueError:
        print(f"--asof가 날짜가 아니다 — {a.asof}", file=sys.stderr)
        return 1
    lim = orchestration_limits(root)
    if not lim["enabled"] or len(a.tickers) > lim["max_tickers"]:
        print(f"오케스트레이션 정책에 막혔다(enabled={lim['enabled']}, 상한 {lim['max_tickers']}종목)", file=sys.stderr)
        return 1
    objs: dict = {}
    if a.objections:
        objs = json.loads((root / a.objections).read_text(encoding="utf-8"))
    rc, rows = 0, []
    for t in a.tickers:
        t = t.upper()
        text, rep = render(t, asof, root, objs.get(t))
        if not rep["has_sheet"] and not rep["has_deep"]:
            print(f"{t}: 시트 행도 심층분석도 없다 — 만들지 않는다", file=sys.stderr)
            rc = max(rc, 1)
            continue
        probs = forbidden_problems(text)
        if probs:
            print(f"{t}: 금지 검사에 걸려 쓰지 않았다 — " + " / ".join(probs), file=sys.stderr)
            rc = 2
            continue
        for d in rep["dropped"]:
            print(f"{t}: 반론 버림 — {d}", file=sys.stderr)
        if a.stdout:
            print(text)
        else:
            out = root / rep["evidence"]
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8", newline="\n")
            print(f"{t}: {rep['evidence']} (반론 {rep['kept']} · 버림 {len(rep['dropped'])} · sentiment {rep['sentiment']})")
        rows.append(proposal_row(rep))
    if a.propose and rows and not a.stdout:
        spec = importlib.util.spec_from_file_location("decision_inbox_for_brief", root / "tools/decision_inbox.py")
        assert spec and spec.loader
        di = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = di
        spec.loader.exec_module(di)
        n = di.merge_proposed(root / "ops/ledgers" / f"decision_inbox_proposed_{asof.strftime('%Y%m%d')}.csv", rows)
        print(f"결정함 제안 {n}행 덧붙임")
    return rc


if __name__ == "__main__":
    sys.exit(main())
