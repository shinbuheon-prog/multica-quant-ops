"""루틴 리마인드 — 본문이 사실을 말하는지, 실패가 사람에게 읽히는지.

## 왜 이 시험이 있나

알림은 **틀린 말을 하면 안 된다.** 처음 만들었을 때 「할 일 있음」(대기열에 열린 건이 있다)을
「밀렸습니다」로 묶어 냈는데, 다음 예정이 미래인 루틴을 밀렸다고 적는 꼴이었다.
알림이 한 번 거짓말하면 사람은 그다음부터 알림을 안 믿는다. 그 값을 고정물로 박았다.

네트워크는 타지 않는다 — `urlopen`을 갈아 끼워 HTTP 코드별 메시지만 본다.
"""

import io
import json
import urllib.error
from pathlib import Path
from typing import Any, Self

import pytest

from multica_quant_ops.slack_notify import (
    SlackConfig,
    SlackDeliveryError,
    build_routine_digest,
    load_calendar,
    main,
    send_slack_message,
)


def _r(rid: str, 이름: str, 상태: str, **kw: Any) -> dict[str, Any]:
    row = {
        "id": rid, "이름": 이름, "주기": "weekly", "누가": "사람", "시간_분": 5,
        "상태": 상태, "다음_예정": "2026-11-15",
    }
    row.update(kw)
    return row


def _cal(rows: list[dict[str, Any]], 요일: str = "목", 표: dict[str, list[str]] | None = None) -> dict[str, Any]:
    return {
        "생성일": "2026-09-21",
        "요일": 요일,
        "루틴": rows,
        "이번주": {"월요일": "2026-09-21", "표": 표 or {}},
        "집계": {"정상": len(rows)},
    }


def test_할_일_있음을_밀렸다고_적지_않는다() -> None:
    """실제로 냈던 거짓말. 대기열에 건이 열린 것과 기한을 넘긴 것은 다르다."""
    text = build_routine_digest(_cal([_r("q", "대기열 처리", "할 일 있음")]))
    assert "대기열에 열린 건이 있습니다" in text
    assert "밀렸습니다" not in text


def test_상태마다_제목이_다르다() -> None:
    rows = [
        _r("a", "밀린 것", "밀림"),
        _r("b", "지금 할 것", "지금"),
        _r("c", "열린 건", "할 일 있음"),
        _r("d", "곧 할 것", "임박"),
    ]
    text = build_routine_digest(_cal(rows))
    for title in ("밀렸습니다", "지금 할 때입니다", "대기열에 열린 건이 있습니다", "곧 합니다"):
        assert title in text, f"{title} 가 없습니다"


def test_정상과_기록없음은_안_보낸다() -> None:
    """매일 「정상」이라고 알리면 사람이 알림을 끈다. 기록 없음은 지금 19개라 소음이 된다."""
    text = build_routine_digest(_cal([_r("a", "정상인 것", "정상"), _r("b", "모르는 것", "기록 없음")]))
    assert "정상인 것" not in text
    assert "모르는 것" not in text
    assert "오늘 잡힌 루틴이 없습니다." in text


def test_오늘_요일에_잡힌_것이_먼저_나온다() -> None:
    rows = [_r("x", "오늘 것", "정상"), _r("y", "밀린 것", "밀림")]
    text = build_routine_digest(_cal(rows, 요일="목", 표={"목": ["x"]}))
    assert text.index("오늘 것") < text.index("밀린 것")


def test_오늘_것은_상태_블록에서_중복되지_않는다() -> None:
    """같은 루틴이 두 번 나오면 사람이 두 건으로 센다."""
    rows = [_r("x", "오늘이자 밀림", "밀림")]
    text = build_routine_digest(_cal(rows, 요일="목", 표={"목": ["x"]}))
    assert text.count("오늘이자 밀림") == 1


def test_사람이_손대는_daily는_표에_없어도_넣는다() -> None:
    """9ae의 「이번주 표」는 daily를 일부러 뺀다(표가 어지러워져서)."""
    rows = [_r("d", "日報 초안", "기록 없음", 주기="daily", 누가="사람+세션")]
    assert "日報 초안" in build_routine_digest(_cal(rows, 표={}))


def test_기계만_도는_daily는_안_넣는다() -> None:
    """GAS가 저 혼자 도는 것을 매일 알리면 소음이다."""
    rows = [_r("g", "GAS 스냅샷", "기록 없음", 주기="daily", 누가="GAS")]
    assert "GAS 스냅샷" not in build_routine_digest(_cal(rows, 표={}))


def test_빈_날에도_한_줄은_낸다() -> None:
    """침묵과 고장을 가를 수 있어야 한다."""
    text = build_routine_digest(_cal([]))
    assert "오늘 잡힌 루틴이 없습니다." in text
    assert "전체 0개" in text


@pytest.mark.parametrize(
    ("code", "expect"),
    [
        (401, "거부했습니다"),
        (403, "거부했습니다"),
        (404, "찾지 못했습니다"),
        (400, "본문을 거부했습니다"),
        (500, "HTTP 500"),
    ],
)
def test_HTTP_오류마다_사람이_읽을_말을_낸다(monkeypatch: pytest.MonkeyPatch, code: int, expect: str) -> None:
    def boom(*_a: Any, **_k: Any) -> Any:
        raise urllib.error.HTTPError("https://x", code, "err", {}, io.BytesIO(b"no_service"))  # type: ignore[arg-type]

    monkeypatch.setattr("urllib.request.urlopen", boom)
    with pytest.raises(SlackDeliveryError) as got:
        send_slack_message(SlackConfig(webhook_url="https://hooks.slack.test/x"), "hi")
    assert expect in str(got.value)


def test_네트워크가_안_되면_그렇게_말한다(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_a: Any, **_k: Any) -> Any:
        raise urllib.error.URLError("이름을 못 찾음")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    with pytest.raises(SlackDeliveryError, match="닿지 못했습니다"):
        send_slack_message(SlackConfig(webhook_url="https://hooks.slack.test/x"), "hi")


def test_200이_아니면_실패로_본다(monkeypatch: pytest.MonkeyPatch) -> None:
    class Resp:
        def read(self) -> bytes:
            return b"not_ok"

        def getcode(self) -> int:
            return 200

        def __enter__(self) -> "Self":
            return self

        def __exit__(self, *_a: object) -> None:
            return None

    monkeypatch.setattr("urllib.request.urlopen", lambda *_a, **_k: Resp())
    with pytest.raises(SlackDeliveryError, match="실패했습니다"):
        send_slack_message(SlackConfig(webhook_url="https://hooks.slack.test/x"), "hi")


def test_달력이_없으면_무엇을_해야_하는지_말한다(tmp_path: Path) -> None:
    with pytest.raises(SlackDeliveryError, match="9ae층"):
        load_calendar(tmp_path / "없음.json")


def test_Secret이_없으면_터뜨리지_않고_본문만_찍는다(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """알림이 없는 것과 파이프라인이 깨진 것은 다르다 — CI를 빨갛게 만들지 않는다."""
    cal = tmp_path / "cal.json"
    cal.write_text(json.dumps(_cal([_r("a", "밀린 것", "밀림")]), ensure_ascii=False), encoding="utf-8")
    monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)
    assert main(["--calendar", str(cal)]) == 0
    assert "밀린 것" in capsys.readouterr().out


def test_조용히_옵션은_빈_날에_안_보낸다(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cal = tmp_path / "cal.json"
    cal.write_text(json.dumps(_cal([]), ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.test/x")

    def boom(*_a: Any, **_k: Any) -> Any:  # 불리면 시험 실패
        raise AssertionError("빈 날인데 보냈습니다")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    assert main(["--calendar", str(cal), "--quiet-when-empty"]) == 0


def test_오늘_칸에_든_밀린_것은_밀렸다고_적는다() -> None:
    """★ 2026-09-21 — 밀린 것이 「오늘」로 숨었다.

    같은 루틴을 두 번 내지 않으려고 「오늘」에 든 id를 뒤 블록에서 뺀다. 옳은 처리인데,
    그 바람에 14일 밀린 건이 「오늘 할 것」과 똑같이 보였다. 알림이 **덜 급한 것으로
    보이게 만드는 것**은 안 오는 것 다음으로 나쁘다.
    """
    calendar = {
        "생성일": "2026-09-21",
        "요일": "월",
        "이번주": {"월요일": "2026-09-21", "표": {"월": ["밀린것"], "화": []}},
        "집계": {"밀림": 1},
        "루틴": [
            {
                "id": "밀린것",
                "이름": "예약 작업 결과 확인",
                "주기": "weekly",
                "누가": "사람",
                "시간_분": 5,
                "상태": "밀림",
                "다음_예정": "2026-09-07",
            }
        ],
    }

    body = build_routine_digest(calendar)

    # 2026-09-23부터 밀린 것은 「먼저 이것부터」로 올라간다. 지키는 것은 그대로다 —
    # **밀렸다는 사실이 사라지지 않고, 같은 루틴이 두 번 나오지 않는다.**
    assert "밀렸다" in body or "지남" in body, "밀렸다는 사실이 사라지면 안 된다"
    assert "14일 지남" in body, "며칠 밀렸는지를 사람이 빼서 계산하게 두지 않는다"
    assert body.count("예약 작업 결과 확인") == 1, "같은 루틴을 두 번 내지 않는다"


def test_밀렸습니다_블록에는_군더더기를_안_붙인다() -> None:
    """제목이 이미 「밀렸습니다」라고 말한다 — 줄마다 또 적으면 읽기만 나빠진다."""
    calendar = {
        "생성일": "2026-09-21",
        "요일": "월",
        "이번주": {"월요일": "2026-09-21", "표": {"월": [], "화": []}},
        "집계": {"밀림": 1},
        "루틴": [
            {
                "id": "밀린것",
                "이름": "시세 수집",
                "주기": "weekly",
                "누가": "GitHub",
                "시간_분": 0,
                "상태": "밀림",
                "다음_예정": "2026-09-10",
            }
        ],
    }

    body = build_routine_digest(calendar)

    assert "2026-09-10" in body
    assert "← 밀림" not in body
    assert body.count("시세 수집") == 1, "먼저 블록에 올린 것을 아래에서 또 내지 않는다"


def test_리마인드_워크플로가_작업_공간을_먼저_세운다() -> None:
    """★ 2026-09-21 — 이걸 빼면 「밀림」이 조용히 사라진다.

    9ae는 각 루틴의 마지막 실행일을 **실물 파일**에서 읽는다. 그 파일이 없으면 전부
    「기록 없음」이 되고, 알림은 밀린 것을 하나도 못 말한다. 실제로 20개 중 19개가
    그랬다(밀림 4건이 전부 묻혔다). 조용히 쓸모없어지는 종류의 회귀라 여기서 고정한다.
    """
    repo = Path(__file__).resolve().parents[1]
    raw = (repo / ".github/workflows/remind-routines.yml").read_text(encoding="utf-8")
    # 주석은 걷어낸다 — 주석에 적힌 도구 이름을 실행 단계로 잘못 읽으면 순서가 뒤집혀 보인다.
    text = "\n".join(ln for ln in raw.splitlines() if not ln.lstrip().startswith("#"))

    자리 = text.index("mkdir -p /home/claude")
    세움 = text.index("bootstrap_workspace.py")
    계산 = text.index("s9ae_routine_calendar.py")

    assert 자리 < 세움 < 계산, "자리 → 작업공간 → 9ae 순서여야 한다"
    assert "/home/claude/pipeline/out/routine_calendar.json" in text, "계산한 자리에서 읽어야 한다"
    assert "fundamentals_pipeline/routines.json" not in text, "옛 경로가 남아 있으면 둘로 갈린다"


def _달력(*루틴: dict[str, object], 생성일: str = "2026-09-23") -> dict[str, object]:
    """상태 블록만 보는 시험용 달력 — 「이번주 표」는 비워 둔다."""
    return {
        "생성일": 생성일,
        "요일": "수",
        "이번주": {"표": {"수": []}},
        "집계": {},
        "루틴": list(루틴),
    }


def _줄(id: str, 이름: str, 상태: str, 예정: str, 분: int = 10, **더) -> dict[str, object]:
    row: dict[str, object] = {
        "id": id, "이름": 이름, "주기": "weekly", "누가": "사람",
        "시간_분": 분, "상태": 상태, "다음_예정": 예정,
    }
    row.update(더)
    return row


def test_먼저_블록은_오래_밀린_것부터_고른다() -> None:
    """정렬 규칙은 결정적이어야 한다 — 밀린 일수 내림차순, 같으면 짧은 것 먼저.

    기계가 확실히 아는 것은 「얼마나 밀렸나」와 「얼마나 걸리나」뿐이다. 중요도를
    지어내면 그 순간 R이 H를 흉내 내는 것이 된다.
    """
    body = build_routine_digest(_달력(
        _줄("a", "사흘치", "밀림", "2026-09-20", 분=5),
        _줄("b", "보름치", "밀림", "2026-09-08", 분=90),
        _줄("c", "같은날_긴것", "밀림", "2026-09-13", 분=120),
        _줄("d", "같은날_짧은것", "밀림", "2026-09-13", 분=5),
    ))
    고른것 = [ln for ln in body.splitlines() if ln.startswith(" 1.") or ln.startswith(" 2.")
              or ln.startswith(" 3.")]
    assert len(고른것) == 3, "세 건만 자세히 낸다"
    assert "보름치" in 고른것[0]
    assert "같은날_짧은것" in 고른것[1], "같은 날이면 빨리 끝나는 것이 먼저다"
    assert "같은날_긴것" in 고른것[2]
    assert "사흘치" not in " ".join(고른것), "덜 밀린 것은 아래 목록으로 간다"
    assert "사흘치" in body, "빠지지는 않는다"


def test_먼저_블록은_모르는_것을_시키지_않는다() -> None:
    """「기록 없음」은 안 한 것인지 기록만 없는 것인지 **모른다.**

    모르는 것을 「먼저 이것부터」라고 적으면 그건 기계가 사람에게 근거 없는 일을
    시키는 것이다. 따로 「기록이 없어 모릅니다」로 낸다.
    """
    body = build_routine_digest(_달력(
        _줄("모름", "월별 활동보고", "기록 없음", "2026-09-03"),
        _줄("밀림", "예약 작업 확인", "밀림", "2026-09-20"),
    ))
    먼저 = body.split("*먼저 이것부터*")[1].split("\n\n")[0]
    assert "예약 작업 확인" in 먼저
    assert "월별 활동보고" not in 먼저, "모르는 것을 먼저 하라고 시키지 않는다"
    assert "기록이 없어 모릅니다" in body, "그렇다고 숨기지도 않는다"
    assert "20일 지남" in body


def test_기한_안_지난_기록없음은_여전히_안_보낸다() -> None:
    """기록 없음 12건을 매일 다 보내면 그게 소음이다 — 기한 지난 것만 낸다."""
    body = build_routine_digest(_달력(
        _줄("아직", "골든 질문 추가·삭제", "기록 없음", "2026-11-15"),
    ))
    assert "골든 질문" not in body
    assert "오늘 잡힌 루틴이 없습니다." in body


def test_대기열_날짜에는_지남을_안_붙인다() -> None:
    """「할 일 있음」의 다음_예정은 미래의 정기 기한이지 밀린 날이 아니다.

    2026-09-23 알림이 `· 2026-11-15`만 찍어서 11월 날짜가 밀린 것처럼 보였다.
    """
    body = build_routine_digest(_달력(
        _줄("큐", "워크북 재빌드 대기열", "할 일 있음", "2026-11-15", 분=90),
    ))
    assert "다음 기한 2026-11-15" in body or "2026-11-15 다음 기한" in body
    assert "지남" not in body, "미래 기한에 「지남」을 붙이면 거짓말이다"


def test_먼저_블록이_어디서_무엇으로_시작할지_말한다() -> None:
    """「밀렸다」까지만 말하고 「그래서 뭘 열면 되나」를 안 말하면 사람은 안 움직인다."""
    스킬있음 = build_routine_digest(_달력(
        _줄("s", "데일리 활동 기록", "밀림", "2026-09-10", 자리="Cowork",
            스킬=["cmkr-quick-log"], 무엇="캘린더에 남긴다. 그다음 日報를 뽑는다."),
    ))
    assert "Cowork" in 스킬있음, "어디서 하는지"
    assert "스킬 cmkr-quick-log" in 스킬있음, "스킬이 있으면 스킬 이름이 첫 동작이다"

    스킬없음 = build_routine_digest(_달력(
        _줄("n", "예약 작업 확인", "밀림", "2026-09-10", 자리="시트",
            무엇="인덱스 탭 표를 본다. 실패면 세션에 알린다."),
    ))
    assert "시트" in 스킬없음
    assert "인덱스 탭 표를 본다" in 스킬없음, "스킬이 없으면 무엇의 첫 문장을 쓴다"
    assert "실패면 세션에 알린다" not in 스킬없음, "한 줄만 — 본문을 통째로 싣지 않는다"


def test_오늘_칸에_든_할_일_있음은_열린_건수를_붙인다() -> None:
    """★ 2026-09-24 예약 실행 실측 — 「열린 건 1」이 본문에서 사라졌다.

    「제약 대장의 낡은 숫자 맞추기」가 오늘 요일에 잡혀 「오늘」 칸에 들었고, 중복을 막으려
    「대기열에 열린 건이 있습니다」 블록에서는 빠졌다. 그 바람에 **왜 오늘 해야 하는지**
    (열린 건이 있다)가 사라지고 이름과 분만 남았다. 밀림과 같은 자리라 같은 방식으로 붙인다.
    """
    row = _r("q", "제약 대장의 낡은 숫자 맞추기", "할 일 있음", 근거_문구="열린 건 1")
    body = build_routine_digest(_cal([row], 표={"목": ["q"]}))
    line = next(x for x in body.splitlines() if "제약 대장의 낡은 숫자 맞추기" in x)
    assert "열린 건 1" in line, line
    assert body.count("제약 대장의 낡은 숫자 맞추기") == 1, "같은 루틴을 두 번 내지 않는다"
