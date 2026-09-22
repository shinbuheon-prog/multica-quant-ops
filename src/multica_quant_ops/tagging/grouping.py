"""같은 것의 여러 벌을 하나로 묶는다 — 제목 정규화 규칙.

## 왜 레포에는 없던 축인가

레포는 git이 **경로로** 중복을 없애 준다. 한 경로에 한 파일이고, 고치면 이력이 남는다.
Drive·기기는 그렇지 않다. 2026-09-21에 Drive를 실제로 재 보니 이랬다:

| 무엇 | 몇 벌 |
|---|---:|
| `_watchlist.md` | 11 |
| `sheet_export` 계열 | 9 |
| `metrics` | 7 |
| `README.md` (구글 Docs) | 7 |
| `전략_목표비중_재배분` | 6 |
| `Plaud_0827_…_통합보고서` | 5 |
| `집중모니터링_구현태스크_20260907.md` | 4 (**90초 안에**) |

그래서 Drive에서 물어야 할 첫 질문은 「이게 무엇인가」가 아니라 **「어느 것이 지금
것인가」**이다. 그 질문에 답하려면 먼저 같은 것끼리 묶어야 한다.

## 묶지 **않아야** 하는 것 — `_partN`

`prices_av_backup_2026-09-16_part1` · `_part2` · `_part3`은 **서로 다른 조각**이다.
하나로 묶으면 「3벌 중 최신 하나만 살리면 된다」는 거짓말이 된다. 버전 꼬리처럼 생겼지만
버전이 아니다. 이 반례가 없었으면 규칙을 틀리게 만들 뻔했다 — 그래서 여기 적어 둔다.

날짜 꼬리를 **끝에 붙은 것만** 떼는 것이 이 반례를 자동으로 살린다:
`…_2026-09-16_part1`은 날짜가 끝이 아니라 안 뗀다. 덕분에 part끼리도, 날짜끼리도 안 섞인다.

## 규칙은 결정적이다

전부 R(규칙)이다. 사람 판단이 들어가는 자리는 하나도 없다 — 「어느 벌이 지금 것인가」는
H가 답하고, 이 모듈은 **묶어서 물어볼 수 있게** 만드는 데까지만 한다.
"""

import re
import unicodedata

# 복사본 꼬리. 구글 드라이브가 붙이는 말이라 로캘마다 다르다.
_COPY_TAILS = (
    " のコピー",
    " のコピー のコピー",
    " - 사본",
    " (사본)",
    " - Copy",
    " (Copy)",
)

# 확장자로 볼 꼬리. 길이를 제한해 「…_v5_2」 같은 것을 확장자로 오인하지 않게 한다.
_EXT = re.compile(r"\.[A-Za-z0-9]{1,5}$")

# `_OLD_2026-09-02` · `_OLD_20260912` — 뒤에 글자 하나(b·c·d)나 설명 꼬리가 붙을 수 있다.
_OLD_INFIX = re.compile(r"_OLD_\d{4}-?\d{2}-?\d{2}[A-Za-z]?(_.*)?$")
_OLD_PREFIX = re.compile(r"^_OLD_\d{4}-?\d{2}-?\d{2}_")

# `_v5` · `_v5_2` — 가운데에 와도 뗀다 (`Code_v5_2_전체교체용`).
_VERSION = re.compile(r"_v\d+(_\d+)?(?=_|$)")

# 끝에 붙은 날짜만. **가운데 날짜는 안 뗀다** — `_part1` 반례를 살리는 자리다.
_TRAILING_DATE = re.compile(r"_\d{4}-?\d{2}-?\d{2}$")


def normalize_title(title: str) -> str:
    """제목에서 「벌을 가르는 꼬리」를 떼고 묶음 열쇠를 낸다.

    순서가 규칙의 일부다 — 확장자를 먼저 떼야 `…_20260907.md`의 날짜가 끝에 온다.
    """
    name = unicodedata.normalize("NFC", title).strip()

    for tail in sorted(_COPY_TAILS, key=len, reverse=True):
        if name.endswith(tail):
            name = name[: -len(tail)].strip()
            break

    name = _EXT.sub("", name)
    name = _OLD_PREFIX.sub("", name)
    name = _OLD_INFIX.sub("", name)
    name = _VERSION.sub("", name)
    name = _TRAILING_DATE.sub("", name)

    return name.strip("_ ").strip() or title.strip()
