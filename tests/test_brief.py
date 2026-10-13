"""세 시각 브리프(Q-1) 도구(`tools/brief.py`)를 시험한다.

★ 무엇을 지키는가 (2026-10-13)
  ① 인용 없는 반론은 버린다 — 파일이 없거나 발췌가 그 줄에 없으면 표에 올리지 않는다.
  ② 반론이 하나도 안 남으면 「반론 없음 — 확인한 원천 n개」로 끝낸다(지어내지 않는다).
  ③ sentiment는 기준일 7일 안 헤드라인이 3건 미만이면 「자료 부족」으로 끝낸다.
  ④ 시트 점수와 스킬 점수는 서로 덮지 않고 「불일치」로 둔다. 시트 행이 없으면 인용하지 않는다.
  ⑤ 매수/매도 권유 문장 · 보유/평단/NAV 열은 쓰지 않고 멈춘다(웹 대시보드의 금지 목록을 재사용).
  ⑥ 결정함 제안 행은 기존 검사(decision_inbox)를 통과하고 kind는 기존 어휘다.
  ⑦ 오늘 날짜를 코드에 박지 않는다 · 오케스트레이션 상한을 읽는다.
  ⑧ 레포에 커밋된 브리프는 머리 규칙과 금지 검사를 통과한다.
"""

import csv
import importlib.util
import json
import re
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _load(name: str, rel: str):
    import sys
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


br = _load("brief_under_test", "tools/brief.py")
di = _load("decision_inbox_for_brief_test", "tools/decision_inbox.py")

ASOF = date(2026, 10, 13)
SHEET_HEAD = ["티커", "종목명", "투자점수", "판정", "킬상태", "코어게이트", "목표주가", "현재가여력", "기준가괴리",
              "컨센서스괴리", "스킬점수", "채점일", "가격일", "건전성등급"]


def _w(p: Path, text: str) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")
    return p


def _world(tmp: Path, *, sheet_score="7.0", skill="7.0", headlines=0, with_sheet=True, with_deep=True) -> Path:
    if with_sheet:
        p = tmp / br.SHEET
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(SHEET_HEAD)
            w.writerow(["AAA", "에이", sheet_score, "중립", "정성 — K1 정성", "대기(50일선 아래)", "$10 (확률가중)",
                        "-5.0%", "", "", skill, "2026-08-28", "2026-10-08", "B"])
    if with_deep:
        _w(tmp / br.DEEP_DIR / "AAA_20260908_분석.md",
           f"# AAA 분석\n\n## 결론 요약\n\nAAA는 1분기 이익이 늘었다. 가격이 비싸다.\n\n## 1. 판정 — **스킬 점수 {skill} / 10**\n\n"
           "## 7. 시장이 틀릴 지점\n\n반대 쪽. 첫째, 가격이 요구하는 성장률이 높다.\n\n**날카로운 질문 하나.** 어떨까.\n")
    if headlines:
        p = tmp / br.HEADLINES
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["ticker", "item_date", "title", "url"])
            for i in range(headlines):
                w.writerow(["AAA", f"2026-10-{12 - i:02d}", f"제목{i}", f"https://example.com/{i}"])
    _w(tmp / br.ORCH, json.dumps({"enabled": True, "max_tickers_per_run": 25, "max_agents_per_run": 8, "no_trading": True}))
    return tmp


OBJ_OK = {"claim": "가격이 요구하는 성장률이 높다", "source_kind": "내부 분석(2차)",
          "cite_file": "ops/analysis/deep/AAA_20260908_분석.md", "cite_line": 11,
          "excerpt": "가격이 요구하는 성장률이 높다"}


def test_citation_kept_and_dropped(tmp_path):
    root = _world(tmp_path)
    bad = [
        {**OBJ_OK, "excerpt": "이 문장은 파일에 없다"},                       # 발췌 불일치
        {**OBJ_OK, "cite_file": "ops/analysis/deep/없는파일.md"},               # 파일 없음
        {**OBJ_OK, "cite_file": "../밖.md"},                                    # 레포 밖
        {**OBJ_OK, "cite_line": 1},                                             # 줄이 다름
        {**OBJ_OK, "source_kind": "소문"},                                      # 어휘 밖
        {k: v for k, v in OBJ_OK.items() if k != "excerpt"},                    # 인용 칸 비움
    ]
    text, rep = br.render("AAA", ASOF, root, [OBJ_OK, *bad])
    assert rep["kept"] == 1 and len(rep["dropped"]) == len(bad)
    assert "| 내부 분석(2차) |" in text and "AAA_20260908_분석.md:11" in text


def test_no_objection_is_stated(tmp_path):
    root = _world(tmp_path)
    text, rep = br.render("AAA", ASOF, root, [{**OBJ_OK, "excerpt": "없는 문장"}])
    assert rep["kept"] == 0
    assert re.search(r"반론 없음 — 확인한 원천 \d+개", text)
    assert "인용 검사에서 버린 반론 1건" in text


def test_objection_priority_order(tmp_path):
    root = _world(tmp_path)
    _w(root / "ops/x.txt", "공시 원문 문장\n")
    low = OBJ_OK
    high = {"claim": "공시 쪽 반론", "source_kind": "공시", "cite_file": "ops/x.txt", "cite_line": 1, "excerpt": "공시 원문 문장"}
    text, _ = br.render("AAA", ASOF, root, [low, high])
    assert text.index("| 공시 |") < text.index("| 내부 분석(2차) |")


def test_sentiment_thin_is_insufficient(tmp_path):
    for n, status in ((0, "자료 부족"), (2, "자료 부족"), (3, "있음")):
        root = _world(tmp_path / f"s{n}", headlines=n)
        text, rep = br.render("AAA", ASOF, root, None)
        assert rep["sentiment"] == status
        # 2026-10-13 S3 — 1단계 거시도 「자료 부족」을 쓰므로 sentiment 칸만 본다
        senti = text.split("### sentiment", 1)[1].split("\n## ", 1)[0]
        assert ("자료 부족" in senti) == (status == "자료 부족")


def test_sentiment_window_is_seven_days(tmp_path):
    root = _world(tmp_path, headlines=3)
    p = root / br.HEADLINES
    rows = list(csv.reader(p.open(encoding="utf-8-sig")))
    rows[1][1] = "2026-09-01"                                 # 7일 밖 → 2건만 남는다
    with p.open("w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(rows)
    assert br.sentiment("AAA", ASOF, root)["status"] == "자료 부족"


def test_scores_disagree_without_overwrite(tmp_path):
    root = _world(tmp_path, sheet_score="7.6", skill="4.5")
    text, rep = br.render("AAA", ASOF, root, None)
    assert abs(rep["gap"] - 3.1) < 1e-9
    head = text.splitlines()[1]
    assert "규칙 계산이며 결정은 대표다" in head and "시트 점수 7.6 vs 스킬 점수 4.5" in head
    assert "어느 쪽도 덮지 않는다" in text and "점수 차 3.1점" in text


def test_scores_agree(tmp_path):
    text, rep = br.render("AAA", ASOF, _world(tmp_path, sheet_score="7.5", skill="7.5"), None)
    assert "같은 쪽이다" in text and rep["gap"] == 0


def test_missing_sheet_row_is_not_cited(tmp_path):
    root = _world(tmp_path, with_sheet=False)
    text, rep = br.render("AAA", ASOF, root, None)
    assert not rep["has_sheet"] and "시트에 이 종목 행이 없다" in text
    assert "시트 점수 없음" in text


def test_nothing_to_brief_exits_1(tmp_path, capsys):
    root = _world(tmp_path, with_sheet=False, with_deep=False)
    assert br.main(["AAA", "--root", str(root), "--asof", "2026-10-13"]) == 1


def test_forbidden_recommendation_blocks_write(tmp_path):
    assert br.forbidden_problems("이 종목은 매수하세요")
    assert br.forbidden_problems("지금이 매도 적기다")
    assert not br.forbidden_problems("상태: 중립 상단 · 코어 게이트 대기")
    root = _world(tmp_path)
    obj = [{**OBJ_OK, "excerpt": "가격이 요구하는 성장률이 높다"}]
    (root / "ops/analysis/deep/AAA_20260908_분석.md").write_text(
        (root / "ops/analysis/deep/AAA_20260908_분석.md").read_text(encoding="utf-8").replace("어떨까.", "지금 사세요."),
        encoding="utf-8")
    _w(root / "o.json", json.dumps({"AAA": obj}, ensure_ascii=False))
    # 본문 발췌에 권유 문장이 있어도 도구가 옮기는 것은 결론 요약뿐이다 — 요약에 넣으면 막힌다
    (root / "ops/analysis/deep/AAA_20260908_분석.md").write_text(
        "# x\n\n## 결론 요약\n\n지금 사세요.\n\n스킬 점수 7.0 / 10\n", encoding="utf-8")
    rc = br.main(["AAA", "--root", str(root), "--asof", "2026-10-13"])
    assert rc == 2 and not (root / "ops/analysis/brief").exists()


def test_forbidden_columns_reuse_dashboard_list():
    dash = br._load_dash()
    for col in dash.FORBIDDEN_COLUMNS:
        assert br.forbidden_problems(f"| {col} | 값 |\n|---|---|\n| 1 | 2 |\n"), col
    assert not br.forbidden_problems("| 원천 | 반론 |\n|---|---|\n| 공시 | 가격 |\n")


def test_proposal_row_passes_inbox_check(tmp_path):
    root = _world(tmp_path)
    text, rep = br.render("AAA", ASOF, root, [OBJ_OK])
    row = br.proposal_row(rep)
    assert row["kind"] in di.KINDS and row["source"] in di.SOURCES and len(row["proposal"]) <= di.PROPOSAL_MAX
    out = root / br.BRIEF_DIR / "AAA_20261013.md"
    _w(out, text)
    f = root / "ops/ledgers/decision_inbox_proposed_20261013.csv"
    assert di.merge_proposed(f, [row]) == 1
    assert di.check_file(f, root) == []
    assert di.merge_proposed(f, [row]) == 0               # 같은 제안은 두 번 덧붙지 않는다


def test_orchestration_limit_blocks(tmp_path):
    root = _world(tmp_path)
    _w(root / br.ORCH, json.dumps({"enabled": True, "max_tickers_per_run": 1}))
    assert br.main(["AAA", "BBB", "--root", str(root), "--asof", "2026-10-13"]) == 1
    _w(root / br.ORCH, json.dumps({"enabled": False}))
    assert br.main(["AAA", "--root", str(root), "--asof", "2026-10-13"]) == 1


def test_no_hardcoded_today():
    src = (REPO / "tools/brief.py").read_text(encoding="utf-8")
    code = re.sub(r'"""[\s\S]*?"""', "", src, count=1)
    assert not re.search(r"20\d\d-\d\d-\d\d", code), "코드에 날짜를 박지 않는다"
    assert "Asia/Seoul" in src


def test_committed_briefs_hold_shape():
    files = sorted((REPO / br.BRIEF_DIR).glob("*_*.md"))
    assert files, "커밋된 브리프가 있어야 한다(MUFG · 2802 · PLTR)"
    for f in files:
        t = f.read_text(encoding="utf-8")
        lines = t.splitlines()
        assert lines[0].startswith("# ") and "세 시각 브리프" in lines[0]
        assert "규칙 계산이며 결정은 대표다" in lines[1] and "시트 점수" in lines[1] and "스킬 점수" in lines[1]
        order = [t.index(h) for h in ("## 일치", "## 불일치", "## 사람이 정할 것", "## 세 시각", "## 반론", "## 출처")]
        assert order == sorted(order), f.name
        assert not br.forbidden_problems(t), (f.name, br.forbidden_problems(t))
        for m in re.finditer(r"^- (ops/\S+)$", t, re.M):   # 출처 칸
            assert (REPO / m.group(1)).exists(), (f.name, m.group(1))


def test_committed_objections_are_all_citable():
    for f in (REPO / br.BRIEF_DIR).glob("objections_*.json"):
        data = json.loads(f.read_text(encoding="utf-8"))
        for t, items in data.items():
            for o in items:
                ok, why = br.check_objection(o, REPO)
                assert ok, (f.name, t, o["claim"], why)


def test_red_team_spec_v2_mentions_citation_rules():
    raw = (REPO / ".claude/agents/red-team.md").read_text(encoding="utf-8")
    assert "출력 규격 v2" in raw and "인용 없는 반론은 버린다" in raw and "반론 없음 — 확인한 원천 n개" in raw
    assert "disallowedTools: Write" in raw           # 여전히 아무 파일도 쓰지 않는다


# ── 1단계 거시 (2026-10-13 S3) ─────────────────────────────────────────────────
def _regime(root: Path, month: str, collected_on: str) -> None:
    doc = {"수집월": month, "수집일": collected_on, "지표": {},
           "카드": {"금리 방향": [{"지표": "10년물", "id": "t10y", "방향": "상승", "기준일": "2026-09-01"},
                                {"지표": "정책금리", "id": "fedfunds", "방향": "보합", "기준일": "2026-09-01"}],
                  "인플레 방향": [{"지표": "CPI", "id": "cpi", "방향": "상승", "기준일": "2026-08-01"}],
                  "고용 방향": [{"지표": "실업률", "id": "unemp", "방향": "하락", "기준일": "2026-09-01"}]}}
    _w(root / f"ops/macro/regime_{month}.json", json.dumps(doc, ensure_ascii=False))


def _macro_section(text: str) -> str:
    return text.split("## 1단계 · 거시", 1)[1].split("\n## ", 1)[0]


def test_거시_regime이_없으면_자료_부족으로_끝낸다(tmp_path):
    root = _world(tmp_path)
    text, rep = br.render("AAA", ASOF, root, None)
    assert rep["macro"] == "자료 부족"
    assert "자료 부족" in _macro_section(text)
    assert "ops/macro" not in text.split("## 출처", 1)[1]
    assert br.forbidden_problems(text) == []


def test_거시_regime이_있으면_최신_카드를_고정_인용한다(tmp_path):
    root = _world(tmp_path)
    _regime(root, "2026-09", "2026-09-05")
    _regime(root, "2026-10", "2026-10-03")
    _regime(root, "2026-11", "2026-11-07")          # 기준일 뒤 — 인용하지 않는다
    text, rep = br.render("AAA", ASOF, root, None)
    sec = _macro_section(text)
    assert rep["macro"] == "있음"
    assert "- 금리 방향: 10년물 상승(2026-09-01) · 정책금리 보합(2026-09-01)" in sec
    assert "- 인플레 방향: CPI 상승(2026-08-01)" in sec
    assert "- 고용 방향: 실업률 하락(2026-09-01)" in sec
    assert "regime_2026-10.json" in sec and "regime_2026-11" not in text
    assert "- ops/macro/regime_2026-10.json" in text.split("## 출처", 1)[1]
    assert br.forbidden_problems(text) == []
