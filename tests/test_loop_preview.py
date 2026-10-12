"""`tools/loop_preview.py` · `patch_routine.py --안` — 안을 고르기 전에 관문 0→1이 어떻게 바뀌는지 미리 본다(2026-10-12).

★ 지키는 것
  ① 미리보기는 기기 폴더를 한 바이트도 안 바꾼다  ② 안 적용은 patch_routine의 안전장치를 그대로 거친다
     (이전 값이 다르면 거부)  ③ external_runs 항목이 안 맞으면 거부  ④ 실제 제안 파일
     (routines.external-jobs제안_20261012.json)이 자기 「이전」 값 위에서 깨끗이 적용되고, 두 안 모두
     관문 「사유 미기재」를 늘리지 않는다 — #148 판의 안 A는 이것을 1 늘렸다(기록_없는_이유가 없었다).
"""

import importlib.util
import json
import types
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PROPOSAL = REPO / "ops" / "ledgers" / "routines.external-jobs제안_20261012.json"


def _load(name: str, rel: str) -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


lp = _load("loop_preview_t", "tools/loop_preview.py")
pr = _load("patch_routine_t", "tools/patch_routine.py")


def _device(tmp: Path, ext_row: dict, ext_items: list[dict]) -> Path:
    """루틴 2개(ark-refresh · external-jobs)와 그 증거만 둔 기기 06 폴더."""
    dev = tmp / "device"
    dev.mkdir()
    ark = {"id": "ark-refresh", "이름": "ARK", "주기": "monthly", "허용_경과일": 30,
           "마지막_실행_출처": {"파일": "ark_holdings_latest", "방식": "ark_asof"}}
    ext = {"id": "external-jobs", "주기": "weekly", "허용_경과일": 8, **ext_row}
    (dev / "routines.json").write_bytes(pr.dumps({"루틴": [ark, ext]}).encode("utf-8"))
    (dev / "ark_holdings_20260904.json").write_text("{}", encoding="utf-8")
    (dev / "external_runs.json").write_text(
        json.dumps({"조회일": "2026-10-09", "항목": ext_items}, ensure_ascii=False), encoding="utf-8")
    return dev


def _snapshot(dev: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(dev.iterdir())}


def _old_items() -> list[dict]:
    return [
        {"id": "weekly-snapshot", "마지막_보고": {"날짜": "2026-10-04", "상태": "SUCCEEDED"},
         "채워야_하는_것": ["ticker_status.csv"]},
        {"id": "filing-detect", "마지막_보고": {"날짜": "2026-09-27", "상태": "SUCCEEDED"},
         "채워야_하는_것": ["filing_alerts.csv"]},
    ]


def test_select_plan은_고른_안의_routines를_돌려준다() -> None:
    patch = {"안_A": {"routines": {"id": "x"}}, "안_B": {"routines": {"id": "y"}}}
    assert pr.select_plan(patch, "안_B") == {"id": "y"}
    assert pr.select_plan(patch, None) is patch
    with pytest.raises(pr.Refusal, match="안_C"):
        pr.select_plan(patch, "안_C")
    with pytest.raises(pr.Refusal, match="routines"):
        pr.select_plan({"안_A": {"external_runs": {}}}, "안_A")


def test_실제_제안은_자기_이전_값_위에서_적용되고_사유_미기재를_늘리지_않는다(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    proposal = json.loads(PROPOSAL.read_text(encoding="utf-8"))
    # 안 A의 「이전」이 안 B의 「이전」을 포함하도록 둘의 이전을 합친다 — 같은 행의 같은 현재값이어야 한다
    a_before = proposal["안_A"]["routines"]["이전"]
    b_before = proposal["안_B"]["routines"]["이전"]
    shared = set(a_before) & set(b_before)
    assert all(a_before[k] == b_before[k] for k in shared), "두 안이 서로 다른 현재값을 가정한다"
    row = {k: v for k, v in {**a_before, **b_before}.items() if v is not None}
    dev = _device(tmp_path, row, _old_items())
    before = _snapshot(dev)
    monkeypatch.setenv("QUANT_REPO", str(tmp_path / "no-repo"))

    res = lp.preview(proposal, ["안_A", "안_B"], dev, lp.date(2026, 10, 12), tmp_path / "no-repo")

    assert _snapshot(dev) == before, "미리보기가 기기 폴더를 바꿨다"
    assert res["전"]["루틴별"]["external-jobs"] == "임박"          # 10-04 + 7 = 10-11 예정 · 유예 안
    assert sorted(res["전"]["확인불가"]) == ["filing-detect", "weekly-snapshot"]
    for key in ("안_A", "안_B"):
        s = res["안"][key]
        assert s["루틴별"]["external-jobs"] == "기록없음", key      # 새 예약의 날짜를 지어내지 않는다
        assert s["관문_0to1"]["밀림_임박"] == res["전"]["관문_0to1"]["밀림_임박"] - 1, key
        assert s["관문_0to1"]["사유_미기재"] == [], key
        assert s["확인불가"] == [], key
    added = [x["id"] for x in proposal["안_A"]["external_runs"]["더할_항목"]]
    assert added == ["vp-weekly", "vp-daily"]
    assert all(x["마지막_보고"]["날짜"] is None for x in proposal["안_A"]["external_runs"]["더할_항목"])
    assert proposal["안_B"]["external_runs"]["더할_항목"] == []


def test_이전_값이_다르면_미리보기도_거부한다(tmp_path: Path) -> None:
    patch = {"안_A": {"routines": {"id": "external-jobs", "이전": {"이름": "다른 이름"}, "이후": {"이름": "새 이름"}}}}
    dev = _device(tmp_path, {"이름": "지금 이름"}, _old_items())
    assert lp.main(["--patch", str(_write(tmp_path, patch)), "--device", str(dev),
                    "--repo", str(tmp_path), "--asof", "2026-10-12"]) == 1


def test_external_runs에_없는_항목을_바꾸려_하면_거부한다(tmp_path: Path) -> None:
    patch = {"안_B": {"routines": {"id": "external-jobs", "이전": {"이름": "지금"}, "이후": {"이름": "새"}},
                     "external_runs": {"바꿀_항목": [{"id": "없는-항목"}], "더할_항목": []}}}
    dev = _device(tmp_path, {"이름": "지금"}, _old_items())
    assert lp.main(["--patch", str(_write(tmp_path, patch)), "--device", str(dev),
                    "--repo", str(tmp_path), "--asof", "2026-10-12"]) == 1


def test_patch_routine_안_옵션은_미리보기에서_쓰지_않는다(tmp_path: Path) -> None:
    dev = _device(tmp_path, {"이름": "지금"}, _old_items())
    patch = {"안_A": {"routines": {"id": "external-jobs", "이전": {"이름": "지금"}, "이후": {"이름": "새"}}}}
    before = (dev / "routines.json").read_bytes()
    assert pr.main(["--file", str(dev / "routines.json"), "--patch", str(_write(tmp_path, patch)),
                    "--안", "안_A"]) == 0
    assert (dev / "routines.json").read_bytes() == before
    assert pr.main(["--file", str(dev / "routines.json"), "--patch", str(_write(tmp_path, patch)),
                    "--안", "안_Z"]) == 1


def _write(tmp: Path, patch: dict) -> Path:
    p = tmp / "proposal.json"
    p.write_text(json.dumps(patch, ensure_ascii=False), encoding="utf-8")
    return p
