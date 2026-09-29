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
