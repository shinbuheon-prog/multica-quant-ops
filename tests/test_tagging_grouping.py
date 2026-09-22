"""묶기 규칙 — 2026-09-21 Drive 실측에서 나온 제목이 그대로 고정물이다.

제목만 쓰고 파일 id는 쓰지 않는다. `scans/drive.json`은 다시 내보내면 통째로 바뀌는
입력이라, 거기 있는 값을 시험에 박으면 **재생성이 시험을 깬다.** 규칙이 답해야 할 것은
제목의 생김새이지 그날의 목록이 아니다.
"""

import pytest

from multica_quant_ops.tagging.grouping import normalize_title

# (제목, 기대하는 묶음 열쇠) — 왼쪽은 전부 실제로 Drive에 있던 이름이다.
MEASURED = [
    # 날짜 꼬리
    ("집중모니터링_구현태스크_20260907.md", "집중모니터링_구현태스크"),
    ("고도화제안_ClaudeFS_20260918.md", "고도화제안_ClaudeFS"),
    ("주간_파이프라인_정리_2026-08-07.md", "주간_파이프라인_정리"),
    # 버전 꼬리 — 끝에도, 가운데에도
    ("전략_목표비중_재배분_20260907_v5", "전략_목표비중_재배분"),
    ("Plaud_0827_외부세션_인사이트_통합보고서_v4", "Plaud_0827_외부세션_인사이트_통합보고서"),
    ("Code_v5_2_전체교체용_gs.txt", "Code_전체교체용_gs"),
    ("Code_v4_전체교체용_gs.txt", "Code_전체교체용_gs"),
    # _OLD_ — 접두사도, 접미사도, 뒤에 글자나 설명이 붙어도
    ("sheet_export_OLD_2026-09-02.csv", "sheet_export"),
    ("sheet_export_OLD_2026-09-02d.csv", "sheet_export"),
    ("watchlist_priceonly_OLD_2026-09-01_5종목.csv", "watchlist_priceonly"),
    ("_OLD_20260912_포트폴리오 브리프 (주간·월간)", "포트폴리오 브리프 (주간·월간)"),
    # 확장자만 다른 같은 것
    ("sheet_export.csv", "sheet_export"),
    ("sheet_export", "sheet_export"),
    ("職務経歴書_申扶憲_20260911.pdf", "職務経歴書_申扶憲"),
    ("職務経歴書_申扶憲_20260911", "職務経歴書_申扶憲"),
    # 복사본 꼬리
    ("어떤파일.pdf のコピー", "어떤파일"),
]


@pytest.mark.parametrize(("title", "expected"), MEASURED)
def test_실측_제목이_기대한_열쇠로_정규화된다(title: str, expected: str) -> None:
    assert normalize_title(title) == expected


def test_part_꼬리는_버전이_아니라_조각이라_묶지_않는다() -> None:
    """이 반례가 없었으면 규칙을 틀리게 만들 뻔했다.

    `prices_av_backup_2026-09-16_part1/2/3`은 서로 다른 조각이다. 하나로 묶으면
    「3벌 중 최신 하나만 살리면 된다」는 거짓말이 된다.
    """
    keys = {
        normalize_title(f"prices_av_backup_2026-09-16_part{n}.csv") for n in (1, 2, 3)
    }
    assert len(keys) == 3, f"part끼리 묶여 버렸습니다: {keys}"


def test_날짜가_가운데_있으면_안_뗀다() -> None:
    """끝에 붙은 날짜만 떼는 것이 part 반례를 자동으로 살린다."""
    assert normalize_title("prices_av_backup_2026-09-16_part1.csv").endswith("_part1")
    assert normalize_title("prices_av_backup_2026-09-11.csv") == "prices_av_backup"


def test_여섯자리는_날짜로_보지_않는다() -> None:
    """`CMKR_Activity_Report_202608_20` — `202608`은 6자리라 날짜 규칙에 안 걸린다.

    걸리면 서로 다른 달의 보고서가 한 묶음이 된다.
    """
    assert (
        normalize_title("CMKR_Activity_Report_202608_20.pdf")
        == "CMKR_Activity_Report_202608_20"
    )


def test_다_떼어_비면_원래_제목으로_돌아간다() -> None:
    """규칙이 제목을 통째로 먹어 빈 열쇠를 만들면 서로 다른 것이 전부 한 묶음이 된다."""
    assert normalize_title("_v1") == "_v1"
    assert normalize_title("_OLD_20260912_") == "_OLD_20260912_"
    # 반대로, 떼고도 남는 것이 있으면 그대로 쓴다 — 이름이 날짜뿐인 파일도 열쇠가 생긴다.
    assert normalize_title("20260907.md") == "20260907"


def test_같은_입력은_같은_열쇠를_낸다() -> None:
    for title, _ in MEASURED:
        assert normalize_title(title) == normalize_title(title)
