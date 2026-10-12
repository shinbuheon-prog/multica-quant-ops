"""로드맵 관문 도구(`tools/roadmap_gate.py`)가 정직한지 검사한다.

★ 무엇을 지키는가 (2026-09-29)
  ① **재지 않은 것을 통과로 치지 않는다** — 파일이 없거나 재는 자료가 없으면 「미측정」이고 `--strict`가 막는다.
     이 도구가 「문제없음」이라고 거짓말하는 순간 관문이 의미를 잃는다.
  ② 「증거 없음」과 「사유 미기재」를 갈라 센다 — 설계상 비어 있는 루틴은 사유만 있으면 통과다.
  ③ 「지금 없음」 자산은 뜻만 있으면 통과다(되살릴 수 없는 산출물의 기록을 지우게 만들지 않는다).
  ④ 판단 적중률은 「측정불가」다 — 2027-01 전에 통과·미달로 말하지 않는다.
  ⑤ 아무것도 쓰지 않는다.
"""

import importlib.util
import json
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

_spec = importlib.util.spec_from_file_location("roadmap_gate", REPO / "tools" / "roadmap_gate.py")
assert _spec and _spec.loader
rg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rg)


def _w(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _asset(name: str, *, meaning: str, tracked: bool = True) -> str:
    return json.dumps(
        {"asset_id": name, "rule": {"tracked": tracked}, "human": {"meaning": meaning}},
        ensure_ascii=False,
    )


def _build(tmp: Path, *, states: dict[str, str], reasons: dict[str, str], assets: list[str]) -> Path:
    led = tmp / "ops" / "ledgers"
    _w(led / "loop_health.json",
       {"checked_on": "2026-09-28", "루틴": [{"id": k, "상태": v} for k, v in states.items()]})
    _w(led / "routines.json",
       {"루틴": [{"id": k, "기록_없는_이유": v} for k, v in reasons.items()]})
    (led / "assets.jsonl").write_text("\n".join(assets) + "\n", encoding="utf-8")
    return tmp


def _by_key(gates: list) -> dict:
    return {g.key: g for g in gates}


def test_모두_괜찮으면_0단계_관문은_통과하되_손작업은_미측정이다(tmp_path: Path) -> None:
    root = _build(tmp_path,
                  states={"a": "정상", "b": "기록없음"},
                  reasons={"a": "", "b": "사람이 보는 행동이라 기록이 안 남는다"},
                  assets=[_asset("x", meaning="뜻"), _asset("y", meaning="뜻", tracked=False)])
    g = _by_key(rg.judge(rg.measure(root)))
    assert g["lag"].verdict == rg.PASS
    assert g["reason"].verdict == rg.PASS
    assert g["gone"].verdict == rg.PASS
    assert g["blank"].verdict == rg.PASS
    # 재는 자료가 없는 것은 통과가 아니다
    assert g["manual"].verdict == rg.UNMEASURED


def test_밀림과_임박을_센다(tmp_path: Path) -> None:
    root = _build(tmp_path, states={"a": "밀림", "b": "임박", "c": "정상"},
                  reasons={}, assets=[_asset("x", meaning="뜻")])
    g = _by_key(rg.judge(rg.measure(root)))
    assert g["lag"].verdict == rg.FAIL and g["lag"].value == "2"


def test_증거없음이라도_사유가_있으면_통과이고_없으면_이름을_낸다(tmp_path: Path) -> None:
    root = _build(tmp_path,
                  states={"ok": "기록없음", "bad": "기록없음"},
                  reasons={"ok": "설계상 비어 있다", "bad": "   "},
                  assets=[_asset("x", meaning="뜻")])
    g = _by_key(rg.judge(rg.measure(root)))
    assert g["reason"].verdict == rg.FAIL
    assert "bad" in g["reason"].value and "ok" not in g["reason"].value


def test_지금없음_자산이라도_뜻이_없으면_미달이다(tmp_path: Path) -> None:
    root = _build(tmp_path, states={}, reasons={},
                  assets=[_asset("gone", meaning="", tracked=False), _asset("x", meaning="뜻")])
    g = _by_key(rg.judge(rg.measure(root)))
    assert g["gone"].verdict == rg.FAIL and g["blank"].verdict == rg.FAIL


def test_파일이_없으면_0이_아니라_미측정이다(tmp_path: Path) -> None:
    g = _by_key(rg.judge(rg.measure(tmp_path)))
    for key in ("lag", "reason", "gone", "blank"):
        assert g[key].verdict == rg.UNMEASURED, key


def test_판단_적중률은_측정불가다() -> None:
    g = _by_key(rg.judge(rg.measure(REPO)))
    assert g["hit"].verdict == rg.UNMEASURABLE


def test_strict는_미측정도_막는다(tmp_path: Path) -> None:
    root = _build(tmp_path, states={"a": "정상"}, reasons={}, assets=[_asset("x", meaning="뜻")])
    # 0→1 관문 중 손작업이 미측정이라 통과가 아니다
    assert rg.main(["--root", str(root), "--stage", "1", "--strict"]) == 1
    # strict가 아니면 막지 않는다
    assert rg.main(["--root", str(root), "--stage", "1"]) == 0


def test_연속_주_수는_간격이_8일을_넘으면_끊긴다() -> None:
    ds = [date(2026, 9, 1), date(2026, 9, 8), date(2026, 9, 15), date(2026, 9, 22)]
    assert rg.consecutive_weeks(ds) == 4
    assert rg.consecutive_weeks([date(2026, 8, 1)] + ds) == 4  # 8/1과 9/1 사이가 끊김
    assert rg.consecutive_weeks([]) == 0


def test_한_주에_보고가_여러_개여도_한_주로_센다() -> None:
    # 재실행 · 수동 실행으로 월~목 네 개 — 4주가 아니라 1주
    same_week = [date(2026, 10, 5), date(2026, 10, 6), date(2026, 10, 7), date(2026, 10, 8)]
    assert rg.consecutive_weeks(same_week) == 1
    # 요일이 바뀌어도 이어진 주면 이어진다(금 → 다음 주 월) · 빈 주가 끼면 끊긴다
    assert rg.consecutive_weeks([date(2026, 10, 9), date(2026, 10, 12)]) == 2
    assert rg.consecutive_weeks([date(2026, 10, 9), date(2026, 10, 19)]) == 1


def test_진단_보고_파일이_있으면_연속_주를_잰다(tmp_path: Path) -> None:
    root = _build(tmp_path, states={}, reasons={}, assets=[_asset("x", meaning="뜻")])
    d = root / "ops" / "analysis"
    d.mkdir(parents=True)
    for name in ("20260901", "20260908", "20260915", "20260922", "not-a-date"):
        (d / f"self_diagnosis_{name}.md").write_text("x", encoding="utf-8")
    g = _by_key(rg.judge(rg.measure(root)))
    assert g["report"].verdict == rg.PASS and g["report"].value.startswith("4주")


def test_도구는_아무것도_쓰지_않는다(tmp_path: Path) -> None:
    root = _build(tmp_path, states={"a": "정상"}, reasons={}, assets=[_asset("x", meaning="뜻")])
    before = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
    rg.main(["--root", str(root), "--json"])
    after = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
    assert before == after


def test_실제_레포에서_돌아간다(capsys) -> None:  # type: ignore[no-untyped-def]
    assert rg.main([]) == 0
    assert "로드맵 관문" in capsys.readouterr().out


# ── 주간 손작업 시간(P5) ─────────────────────────────────────────────────────────
# ⑥ 기록 파일이 있어야 재고, 있어도 기계적 분만 센다. 판단 시간은 줄이려는 값이 아니다.

def _log(root: Path, rows: list[list[str]], header: list[str] | None = None) -> None:
    led = root / "ops" / "ledgers"
    led.mkdir(parents=True, exist_ok=True)
    lines = [",".join(header or rg.MANUAL_HEADER)] + [",".join(r) for r in rows]
    (led / rg.MANUAL_LOG).write_text("﻿" + "\n".join(lines) + "\n", encoding="utf-8")


def _ok_root(tmp: Path) -> Path:
    return _build(tmp, states={"a": "정상"}, reasons={}, assets=[_asset("x", meaning="뜻")])


def test_손작업_기록이_없으면_미측정이고_헤더만_있어도_미측정이다(tmp_path: Path) -> None:
    root = _ok_root(tmp_path)
    assert _by_key(rg.judge(rg.measure(root)))["manual"].verdict == rg.UNMEASURED
    _log(root, [])  # 레포의 양식 파일과 같은 상태 — 헤더뿐
    assert _by_key(rg.judge(rg.measure(root)))["manual"].verdict == rg.UNMEASURED


def test_손작업_기계적_합계가_30분_이하면_통과_넘으면_미달이다(tmp_path: Path) -> None:
    root = _ok_root(tmp_path)
    _log(root, [["2026-10-02", "2026-09-29", "tag-refresh", "12", "기계적", ""],
                ["2026-10-02", "2026-10-01", "push_results", "18", "기계적", ""]])
    g = _by_key(rg.judge(rg.measure(root)))["manual"]
    assert g.verdict == rg.PASS and g.value == "30분"
    _log(root, [["2026-10-02", "2026-09-29", "tag-refresh", "31", "기계적", ""]])
    assert _by_key(rg.judge(rg.measure(root)))["manual"].verdict == rg.FAIL


def test_판단_시간은_합계에서_빼고_따로_보인다(tmp_path: Path) -> None:
    root = _ok_root(tmp_path)
    _log(root, [["2026-10-02", "2026-09-29", "보고서 읽고 승인", "90", "판단", ""],
                ["2026-10-02", "2026-09-29", "backup-ledgers", "5", "기계적", ""]])
    g = _by_key(rg.judge(rg.measure(root)))["manual"]
    assert g.verdict == rg.PASS and g.value == "5분" and "판단 90분" in g.note


def test_여러_주가_있으면_가장_최근_주만_센다(tmp_path: Path) -> None:
    root = _ok_root(tmp_path)
    _log(root, [["2026-09-25", "2026-09-22", "옛 주", "200", "기계적", ""],
                ["2026-10-02", "2026-09-30", "이번 주", "10", "기계적", ""]])
    m = rg.measure(root)
    assert m["손작업"]["week_end"] == "2026-10-02" and m["손작업"]["기계적"] == 10 and m["손작업"]["주_수"] == 2


def test_헤더가_다르면_미측정이고_깨진_행은_세지_않고_개수만_남긴다(tmp_path: Path) -> None:
    root = _ok_root(tmp_path)
    _log(root, [["2026-10-02", "x", "y", "5", "기계적", ""]], header=["week", "task", "min", "kind"])
    assert _by_key(rg.judge(rg.measure(root)))["manual"].verdict == rg.UNMEASURED
    _log(root, [["2026-10-02", "2026-09-29", "정상", "5", "기계적", ""],
                ["2026-10-02", "2026-09-29", "분이 글자", "많이", "기계적", ""],
                ["2026-10-02", "2026-09-29", "kind 어휘 밖", "5", "자동", ""],
                ["날짜아님", "2026-09-29", "주 마감 깨짐", "5", "기계적", ""]])
    m = rg.measure(root)
    assert m["손작업"]["기계적"] == 5 and m["손작업"]["건너뜀"] == 3
    assert "못 읽은 행 3" in _by_key(rg.judge(m))["manual"].note


def test_레포의_양식_파일은_헤더가_도구와_같고_BOM_LF다() -> None:
    raw = (REPO / "ops" / "ledgers" / rg.MANUAL_LOG).read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
    assert raw.decode("utf-8-sig").splitlines()[0].split(",") == rg.MANUAL_HEADER


# ── 결정함 관문 (W2-2 · 2026-10-08) ─────────────────────────────────────────
def _inbox(root: Path, rows: list[list[str]], header: list[str] | None = None) -> None:
    lines = [",".join(header or rg.INBOX_HEADER_V1)] + [",".join(r) for r in rows]
    (root / "ops" / "ledgers" / rg.INBOX_LOG).write_text("\ufeff" + "\n".join(lines) + "\n", encoding="utf-8")


_P = ["2026-10-01", "session", "AAA", "확인요청", "제안", "ops/ledgers/x.csv"]
_TODAY = date(2026, 10, 8)


def test_결정함_사본이_없거나_헤더만_있거나_헤더가_다르면_미측정이다(tmp_path: Path) -> None:
    root = _ok_root(tmp_path)
    assert _by_key(rg.judge(rg.measure(root, _TODAY)))["inbox"].verdict == rg.UNMEASURED
    _inbox(root, [])
    assert _by_key(rg.judge(rg.measure(root, _TODAY)))["inbox"].verdict == rg.UNMEASURED
    _inbox(root, [_P + ["승인", "2026-10-08", ""]], header=rg.INBOX_HEADER_V1[:-1] + ["메모"])
    assert _by_key(rg.judge(rg.measure(root, _TODAY)))["inbox"].verdict == rg.UNMEASURED


def test_결정함_v2_열이_있어도_같은_수를_센다(tmp_path: Path) -> None:
    root = _ok_root(tmp_path)
    _inbox(root, [_P + ["승인", "2026-10-08", "", "4", "마진 개선"], _P + ["", "", "", "", ""]], header=rg.INBOX_HEADER)
    g = _by_key(rg.judge(rg.measure(root, _TODAY)))["inbox"]
    assert g.verdict == rg.PASS and g.value == "1행" and "대기 1" in g.note


def test_결정함_최근_7일에_처리한_행이_있으면_통과_없으면_미달이다(tmp_path: Path) -> None:
    root = _ok_root(tmp_path)
    _inbox(root, [_P + ["승인", "2026-10-02", ""],      # 7일 구간 첫날(10-02~10-08)
                  _P + ["기각", "2026-10-08", ""],
                  _P + ["", "", ""]])                  # 대기
    g = _by_key(rg.judge(rg.measure(root, _TODAY)))["inbox"]
    assert g.verdict == rg.PASS and g.value == "2행" and "대기 1" in g.note
    _inbox(root, [_P + ["승인", "2026-10-01", ""], _P + ["", "", ""]])   # 구간 밖
    g = _by_key(rg.judge(rg.measure(root, _TODAY)))["inbox"]
    assert g.verdict == rg.FAIL and g.value == "0행" and "마지막 처리 2026-10-01" in g.note


def test_결정함_어휘_밖이나_날짜_없는_처리는_세지_않고_개수만_남긴다(tmp_path: Path) -> None:
    root = _ok_root(tmp_path)
    _inbox(root, [_P + ["승인", "2026-10-08", ""], _P + ["좋음", "2026-10-08", ""], _P + ["보류", "", ""]])
    m = rg.measure(root, _TODAY)
    assert m["결정함"]["이번주"] == 1 and m["결정함"]["건너뜀"] == 2
    assert "못 읽은 행 2" in _by_key(rg.judge(m))["inbox"].note


def test_수동확인도_사유가_없으면_이름을_내고_기록없음과_따로_센다(tmp_path: Path) -> None:
    """2026-10-12 — 수동확인은 기록없음에서 갈라낸 상태다. 사유 검사에서 빠져나가는 길이 되면 안 된다."""
    root = _build(tmp_path,
                  states={"m": "수동확인", "n": "기록없음", "q": "수동확인"},
                  reasons={"m": "", "n": "설계상 비어 있다", "q": "시트에서 사람이 한다"},
                  assets=[_asset("x", meaning="뜻")])
    m = rg.measure(root)
    assert m["기록없음"] == 1 and m["수동확인"] == 2
    g = _by_key(rg.judge(m))
    assert g["reason"].verdict == rg.FAIL
    assert "m" in g["reason"].value and "q" not in g["reason"].value
