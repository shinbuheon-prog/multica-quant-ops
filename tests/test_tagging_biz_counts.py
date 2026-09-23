"""영업 개수 요약(`ops/ledgers/scans/biz_counts.json`)에는 **이름이 들어갈 자리가 없다** — 모양으로 막는다.

사용자가 정한 것은 「영업 자료는 개수만」이다(2026-09-23). 문서에 「이름을 쓰지 말 것」이라고
적는 것으로는 부족하다 — 다음에 세는 사람이 「참고로 고객사별로 나눠 두자」고 할 수 있다.
그래서 이 파일에 올 수 있는 문자열은 **정해진 키와 날짜뿐**이고, 나머지는 전부 정수여야 한다.

이 시험은 고객사 이름을 하나도 적지 않는다. 적으면 막으려던 것을 레포에 넣는 꼴이다.
"""

import json
import re
from pathlib import Path

import pytest

from multica_quant_ops.tagging import stats

REPO = Path(__file__).resolve().parents[1]
PATH = REPO / stats.BIZ_COUNTS
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def problems(payload: object) -> list[str]:
    """모양이 어긋난 곳. 비면 통과."""
    if not isinstance(payload, dict):
        return ["맨 위가 객체가 아닙니다"]
    out: list[str] = []
    if set(payload) != {"잰날", "개수"}:
        out.append(f"맨 위 키는 잰날·개수 둘뿐이어야 합니다 — 지금 {len(payload)}개")
    if not (isinstance(payload.get("잰날"), str) and DATE.match(payload["잰날"])):
        out.append("잰날이 YYYY-MM-DD가 아닙니다")
    counts = payload.get("개수")
    if not isinstance(counts, dict) or not counts:
        return out + ["개수가 비었거나 객체가 아닙니다"]
    for key, value in counts.items():
        if key not in stats.BIZ_KEYS:
            # 키 자체를 찍지 않는다 — 그게 이름일 수 있다
            out.append("정해진 갈래(BIZ_KEYS) 밖의 키가 있습니다")
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            out.append("개수가 0 이상의 정수가 아닌 칸이 있습니다")
    return out


def test_실물_파일의_모양이_맞다() -> None:
    assert PATH.exists(), "영업 개수 요약이 없습니다"
    assert problems(json.loads(PATH.read_text(encoding="utf-8"))) == []


def test_실물_파일이_아침_알림까지_간다() -> None:
    b = stats.biz_stats(REPO)
    assert set(b["counts"]) == set(json.loads(PATH.read_text(encoding="utf-8"))["개수"])
    assert b["total"] == sum(b["counts"].values())


@pytest.mark.parametrize("broken", [
    {"잰날": "2026-09-23", "개수": {"Drive_차단폴더": 1}, "메모": "문자열"},
    {"잰날": "2026-09-23", "개수": {"Drive_차단폴더": "1"}},
    {"잰날": "2026-09-23", "개수": {"합성고객사": 1}},
    {"잰날": "2026-09-23", "개수": {"Drive_차단폴더": {"합성": 1}}},
    {"잰날": "어제", "개수": {"Drive_차단폴더": 1}},
    {"잰날": "2026-09-23", "개수": {"Drive_차단폴더": True}},
    {"잰날": "2026-09-23", "개수": {}},
])
def test_이름이_들어올_자리가_생기면_막힌다(broken: dict[str, object]) -> None:
    assert problems(broken), broken
