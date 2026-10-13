"""어닝 1쪽 브리프(tools/earnings_brief.py · earnings-brief 스킬) 시험 (2026-10-13).

원문은 가짜 회사(FAKE)의 짧은 글을 gzip으로 만들어 쓴다 — 실제 공시가 아니다.
"""

from __future__ import annotations

import gzip
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


eb = _load("earnings_brief")
ce = _load("collect_earnings")

NOW = "ops/ir/FAKE/2026-10-20_8-K-ER.txt.gz"
PREV = "ops/ir/FAKE/2026-07-20_8-K-ER.txt.gz"
GUIDE_NOW = "We expect fourth quarter revenue between $1,300 million and $1,350 million."
GUIDE_PREV = "We expect third quarter revenue between $1,200 million and $1,250 million."


def make(tmp_path: Path, **over) -> tuple[Path, Path]:
    root = tmp_path
    (root / "ops/ir/FAKE").mkdir(parents=True)
    with gzip.open(root / NOW, "wt", encoding="utf-8") as f:
        f.write(f"Total revenue was $1,234 million.\n{GUIDE_NOW}\nCEO said demand remains strong.")
    with gzip.open(root / PREV, "wt", encoding="utf-8") as f:
        f.write(f"Total revenue was $1,100 million.\n{GUIDE_PREV}")
    inp = {"ticker": "FAKE", "quarter": "2026Q3", "report_date": "2026-10-20", "현재_원문": NOW, "직전_원문": PREV,
           "지표": [{"항목": "매출", "이번": "1,234", "직전": "1,100", "단위": "백만", "통화": "USD",
                     "인용": "Total revenue was $1,234 million.", "직전_인용": "Total revenue was $1,100 million."}],
           "가이던스": [{"항목": "다음 분기 매출", "이번": "$1,300 million and $1,350 million",
                       "직전": "$1,200 million and $1,250 million", "단위": "백만", "통화": "USD",
                       "인용": GUIDE_NOW, "직전_인용": GUIDE_PREV}],
           "경영진_코멘트": [{"요지": "수요가 강하다고 말함", "인용": "CEO said demand remains strong."}]}
    inp.update(over)
    p = root / "in.json"
    p.write_text(json.dumps(inp, ensure_ascii=False), encoding="utf-8")
    return root, p


def brief(root: Path, p: Path) -> str:
    assert eb.main([str(p), "--root", str(root)]) == 0
    return (root / "ops/analysis/earnings/FAKE_2026Q3.md").read_text(encoding="utf-8")


def test_가짜_가이던스는_인용이_맞아도_검증_대상으로_표시된다(tmp_path):
    text = brief(*make(tmp_path))
    guide = text[text.index("## 2."):text.index("## 3.")]
    assert "| 다음 분기 매출 | $1,300 million and $1,350 million | $1,200 million and $1,250 million | 변경 |" in guide
    assert "「검증 대상」" in guide
    mgmt = text[text.index("## 3."):text.index("## 4.")]
    assert "「경영진 코멘트 = 검증 대상」 수요가 강하다고 말함" in mgmt
    assert "변화 1건(검증 대상)" in text.splitlines()[2]                     # 결과 한 줄에도


def test_인용에_없는_수치는_버린다(tmp_path):
    root, p = make(tmp_path, 가이던스=[{"항목": "다음 분기 매출", "이번": "$9,999 million", "단위": "백만", "통화": "USD",
                                       "인용": GUIDE_NOW}])
    text = brief(root, p)
    assert "9,999" not in text.split("## 6.")[0]                                # 표에는 안 나온다
    assert "지어낸 수치일 수 있다" in text.split("## 6.")[1]
    assert "버린 항목 1건" in text


def test_원문에_없는_인용은_버린다(tmp_path):
    root, p = make(tmp_path, 경영진_코멘트=[{"요지": "x", "인용": "CEO said everything is perfect."}])
    text = brief(root, p)
    assert "인용이 원문에 그대로 없다" in text
    assert "everything is perfect" not in text.split("## 6.")[0]


def test_인용_없는_값은_버린다(tmp_path):
    root, p = make(tmp_path, 지표=[{"항목": "영업이익", "이번": "500", "단위": "백만", "통화": "USD"}])
    assert "인용이 없다" in brief(root, p)


def test_단위_통화는_그대로_두고_비면_미기재로_적는다(tmp_path):
    root, p = make(tmp_path, 지표=[{"항목": "매출", "이번": "1,234", "단위": "백만", "통화": "",
                                   "인용": "Total revenue was $1,234 million."}])
    text = brief(root, p)
    assert "| 매출 | 1,234 | — | — | 백만 · 통화 미기재(원문 확인) |" in text


def test_전분기_대비는_방향만_적고_증감률을_만들지_않는다(tmp_path):
    text = brief(*make(tmp_path))
    assert "| 매출 | 1,234 | 1,100 | 상승 | 백만 · USD |" in text
    assert "%" not in text.split("## 1.")[1].split("## 2.")[0]


def test_권유_문장이나_보유_낱말이_있으면_쓰지_않는다(tmp_path):
    root, p = make(tmp_path, 경영진_코멘트=[{"요지": "지금 매수하세요", "인용": "CEO said demand remains strong."}])
    assert eb.main([str(p), "--root", str(root)]) == 2
    assert not (root / "ops/analysis/earnings/FAKE_2026Q3.md").exists()
    root2, p2 = make(tmp_path / "b", 지표=[{"항목": "보유 수량", "이번": "1,234", "단위": "주", "통화": "",
                                          "인용": "Total revenue was $1,234 million."}])
    assert eb.main([str(p2), "--root", str(root2)]) == 2


def test_원문은_ops_아래만_읽는다(tmp_path):
    root, p = make(tmp_path, 현재_원문="../etc/passwd")
    assert "원문 파일을 못 읽었다" in brief(root, p)


def test_결과_한_줄이_조건_카드_메모로_읽힌다(tmp_path):
    root, p = make(tmp_path)
    brief(root, p)
    notes = ce.earnings_notes(root)
    assert notes["FAKE"].startswith("2026Q3 발표 2026-10-20 반영")


def test_분기_표기가_틀리면_입력_문제(tmp_path):
    root, p = make(tmp_path, quarter="FY26Q3")
    assert eb.main([str(p), "--root", str(root)]) == 1


def test_스킬_파일이_Claude_Code가_읽는_자리에_있다():
    skill = ROOT / ".claude/skills/earnings-brief/SKILL.md"
    text = skill.read_text(encoding="utf-8")
    assert text.startswith("---\nname: earnings-brief\n")
    for must in ("검증 대상", "tools/earnings_brief.py", "지어내기", "단위 · 통화", "권유"):
        assert must in text
