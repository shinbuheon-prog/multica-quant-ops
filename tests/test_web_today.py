"""웹 「오늘」 탭(tools/build_web_dash.py render_today) 시험 — 2026-10-10 PR 2.

첫 탭 · 머리 문구 · 숫자가 condition_cards.summarize 재계산과 같음 · SEC/가격전용 두 표와 정렬 · 바뀐 신호 상단 ·
입력 낡음 표시 · 카드 없으면 「입력 없음」(빌드 성공) · 사람 덮어쓰기 표시 · 금칙어면 빌드 실패.
"""

from __future__ import annotations

import csv
import importlib.util
import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


bw = _load("build_web_dash")
cc = _load("condition_cards")
DAY = date(2026, 10, 10)
NOW = datetime(2026, 10, 10, 1, 0, 0, tzinfo=UTC)


def panel(html: str, key: str) -> str:
    m = re.search(rf'<section role="tabpanel" id="panel-{key}"[^>]*>(.*?)</section>', html, re.DOTALL)
    assert m, key
    return m.group(1)


def write_csv(path: Path, cols: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def card(t, kind, cid, st, name="", src="세션 제안", asof="2026-10-09", ev="근거"):
    grp, cond = cc.CONDITIONS[cid]
    return {"asof": asof, "티커": t, "종목명": name or t, "분류": kind, "묶음": grp, "조건ID": cid, "조건": cond,
            "상태": st, "근거값": ev, "기준": "기준", "기준출처": src, "근거asof": asof}


def fixture(tmp_path: Path, cards: list[dict] | None, signals: list[dict] | None = None,
            consensus_on: str = "2026-10-08") -> Path:
    root = tmp_path / "repo"
    bw.make_fixture(root, DAY)
    if cards is not None:
        write_csv(root / bw.TODAY_FILES["cards"], cc.CARD_COLS, cards)
        write_csv(root / bw.TODAY_FILES["signals"], cc.SIGNAL_COLS, signals or [])
    write_csv(root / bw.TODAY_FILES["consensus"], ["ticker", "consensus_mean", "collected_on"],
              [{"ticker": "X", "consensus_mean": "1", "collected_on": consensus_on}])
    return root


def full(t, kind, sts: dict[str, str], **kw) -> list[dict]:
    """13개 조건 — 주어진 것 말고는 미충족(가격전용의 재무 조건은 해당 없음)."""
    out = []
    for cid in cc.CONDITIONS:
        default = cc.NA if kind == cc.PRICE_ONLY and cid in ("A1", "A4", "B2", "C2") else cc.NOT
        out.append(card(t, kind, cid, sts.get(cid, default), **kw))
    return out


SAMPLE = (full("AAA", cc.SEC, {"A1": cc.MET, "A2": cc.MET, "A5": cc.UNK})          # 2/5 · 확인 불가 1
          + full("BBB", cc.SEC, {"A1": cc.MET, "A2": cc.MET, "B1": cc.MET})       # 2/5 · 확인 불가 0 → AAA보다 위
          + full("CCC", cc.SEC, {"A3": cc.MET, "A4": cc.MET, "A5": cc.MET, "C5": cc.MET})   # 3/5
          + full("JP1", cc.PRICE_ONLY, {"A2": cc.UNK, "A3": cc.MET, "A5": cc.NA, "B3": cc.MET}))


def build(root: Path, tmp_path: Path) -> str:
    out = tmp_path / "dist"
    bw.build(root, out, DAY, NOW)
    return (out / "index.html").read_text(encoding="utf-8")


# ── 구조 ──────────────────────────────────────────────────────────────────────
def test_today_is_first_and_selected(tmp_path):
    html = build(fixture(tmp_path, SAMPLE), tmp_path)
    assert bw.TABS[0] == ("today", "오늘")
    assert 'id="tab-today" aria-controls="panel-today" aria-selected="true"' in html
    assert re.search(r'id="panel-today" aria-labelledby="tab-today">', html)            # 숨김 아님
    assert re.search(r'id="panel-overview" aria-labelledby="tab-overview" hidden>', html)
    p = panel(html, "today")
    assert bw.TODAY_NOTE in p
    assert p.index('id="today-signals"') < p.index("진입 조건 — SEC") < p.index("진입 조건 — 가격전용") \
        < p.index("이익실현 구간 도달") < p.index("논지 점검 필요")


def test_counts_and_sort_order(tmp_path):
    p = panel(build(fixture(tmp_path, SAMPLE), tmp_path), "today")
    def meas(k):
        return int(re.search(rf'data-measure="{re.escape(k)}">(\d+)<', p).group(1))
    assert (meas("today.sec.n"), meas("today.po.n"), meas("today.zone"), meas("today.check")) == (3, 1, 2, 1)
    assert (meas("today.unk.sec"), meas("today.unk.po")) == (1, 1)
    sec = p[p.index("진입 조건 — SEC"):p.index("진입 조건 — 가격전용")]
    assert re.findall(r'<tr data-t="([^"]+)"', sec) == ["CCC", "BBB", "AAA"]   # 충족 수 → 확인 불가 적은 순
    assert "<b>3/5</b>" in sec and "<b>2/5</b>" in sec
    po = p[p.index("진입 조건 — 가격전용"):p.index("이익실현 구간 도달")]
    assert re.findall(r'<tr data-t="([^"]+)"', po) == ["JP1"]
    assert "<b>1/2</b>" in po                                                   # A1·A4·A5 해당 없음은 분모 밖
    assert 'class="st st-na"' in po and 'class="st st-unk"' in po


def test_signals_block_lists_changes(tmp_path):
    sig = [{"asof": "2026-10-09", "직전asof": "2026-10-02", "티커": "BBB", "종목명": "BBB", "분류": cc.SEC, "묶음": cc.ENTRY,
            "변화": "새로 충족", "조건ID": "A2", "조건": "밸류(컨센서스) 현재가 위치", "직전상태": cc.NOT, "상태": cc.MET,
            "요약": "진입 조건 충족 2/5", "근거값": "x"},
           {"asof": "2026-10-09", "직전asof": "2026-10-02", "티커": "JP1", "종목명": "JP1", "분류": cc.PRICE_ONLY,
            "묶음": cc.PROFIT, "변화": "이익실현 구간 도달", "조건ID": "B3", "조건": "이익실현 구간", "직전상태": "구간 밖",
            "상태": "구간 안", "요약": "진입 조건 충족 1/2", "근거값": "y"}]
    p = panel(build(fixture(tmp_path, SAMPLE, sig), tmp_path), "today")
    blk = p[p.index('id="today-signals"'):p.index("진입 조건 — SEC")]
    assert 'data-measure="today.signals">2<' in blk
    assert 'sg-met">새로 충족' in blk and 'sg-zone">이익실현 구간 도달' in blk and "직전 2026-10-02" in blk


def test_empty_signals_says_so(tmp_path):
    p = panel(build(fixture(tmp_path, SAMPLE, []), tmp_path), "today")
    assert 'data-measure="today.signals">0<' in p and "바뀐 것 없음" in p


# ── 낡음 · 빈 입력 · 덮어쓰기 ──────────────────────────────────────────────────
def test_stale_input_marks_block_titles(tmp_path):
    fresh = panel(build(fixture(tmp_path / "a", SAMPLE), tmp_path / "a"), "today")
    assert "입력 낡음" not in fresh
    old = panel(build(fixture(tmp_path / "b", SAMPLE, consensus_on="2026-09-01"), tmp_path / "b"), "today")
    sec_head = re.search(r"<h3>진입 조건 — SEC.*?</h3>", old).group(0)
    assert "입력 낡음" in sec_head and "consensus" in sec_head
    check_head = re.search(r"<h3>논지 점검 필요.*?</h3>", old).group(0)
    assert "입력 낡음" not in check_head                                        # 컨센서스에 기대지 않는 블록


def test_missing_cards_is_soft(tmp_path):
    p = panel(build(fixture(tmp_path, None), tmp_path), "today")
    assert "입력 없음" in p and "condition_cards.py" in p


def test_override_and_human_defaults_note(tmp_path):
    rows = full("AAA", cc.SEC, {}, src="사람 확정") + full("BBB", cc.SEC, {}, src="사람 덮어쓰기")
    p = panel(build(fixture(tmp_path, rows), tmp_path), "today")
    note = re.search(r'data-note="today.defaults">(.*?)</p>', p).group(1)
    assert "사람 확정" in note and "사람 덮어쓰기 1종목" in note


def test_forbidden_word_fails_build(tmp_path):
    rows = full("AAA", cc.SEC, {}, ev="지금 매수 구간")
    with pytest.raises(bw.BuildError, match="금칙어"):
        build(fixture(tmp_path, rows), tmp_path)


def test_inbox_pending_shown(tmp_path):
    root = fixture(tmp_path, SAMPLE)
    write_csv(root / bw.INBOX_PATH, bw.INBOX_HEADER,
              [dict.fromkeys(bw.INBOX_HEADER, "") | {"proposed_on": "2026-10-09", "source": "session", "kind": "확인요청",
                                                     "proposal": "p", "evidence_path": "ops/x"}])
    p = panel(build(root, tmp_path), "today")
    assert 'data-measure="today.inbox.pending">1<' in p


# ── 실제 레포 ─────────────────────────────────────────────────────────────────
def test_real_repo_today_numbers_match_cards(tmp_path):
    html = build(ROOT, tmp_path)
    p = panel(html, "today")
    cards = cc.read_csv(ROOT / bw.TODAY_FILES["cards"])
    S = cc.summarize(cards)
    assert f'data-measure="today.sec.n">{sum(1 for s in S.values() if s["kind"] == cc.SEC)}<' in p
    assert f'data-measure="today.po.n">{sum(1 for s in S.values() if s["kind"] != cc.SEC)}<' in p
    assert f'data-measure="today.zone">{sum(1 for s in S.values() if s["zone"])}<' in p
    assert len(re.findall(r'<tr data-t="', p)) == len(S)
    assert bw.today_forbidden(p) == []
    assert (tmp_path / "dist/data/today.json").is_file()
