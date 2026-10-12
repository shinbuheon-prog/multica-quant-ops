"""기기용 `loop_health.py`가 **증거를 어디서 찾고 어떻게 읽는지** 검사한다.

★ 왜 이 파일이 생겼나 (2026-09-29)
  `pipeline-run` 루틴이 「21일 밀림」으로 떴는데 실제로는 Actions가 9/26~9/27에 잘 돌았다. 원인은 셋이었다.

  ① 증거 파일이 **레포에 있는데 기기 폴더에는 없었다** — Actions가 커밋하는 `ops/…`를 이 층은 못 봤다
     (증거 없음 7건 중 3건이 이 경우였다)
  ② 계약이 쓰는 `jsonl_max` 방식을 이 층이 몰랐다 — Actions 쪽 9ae에는 있는데 이쪽에는 없었다
  ③ `external_runs.json`이 없는 폴더에서 `undelivered()`가 값을 둘만 돌려줘 통째로 죽었다(기존 결함)

  또 「오늘」이 기계의 시간대를 따라 UTC 컨테이너에서 하루 어긋났다(Cowork에서 TZ를 따로 줘야 했다).

★ 지키는 것 — 틀린 초록보다 정직한 「기록없음」
  · `QUANT_REPO`가 없으면 예전과 똑같이 동작한다(레포를 뒤지지 않는다)
  · 기기 파일이 있으면 기기가 이긴다
  · 같은 이름이 `ops/`에 둘 이상이면 **찾지 않는다** — 어느 것인지 모르는 채 그 날짜로 「정상」이라 말하지 않는다
"""

import datetime as dt
import importlib.util
import json
import types
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture()
def lh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> types.ModuleType:
    """기기 폴더 구조(AI투자시스템/06_데이터·대장)를 흉내 낸 작업 폴더에 물린 loop_health."""
    spec = importlib.util.spec_from_file_location(
        "loop_health_under_test", REPO / "fundamentals_pipeline" / "loop_health.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    root = tmp_path / "AI투자시스템"
    ledger = root / "06_데이터·대장"
    ledger.mkdir(parents=True)
    monkeypatch.setattr(mod, "ROOT", str(root))
    monkeypatch.setattr(mod, "L", str(ledger))
    monkeypatch.setattr(mod, "OUT", str(ledger / "loop_health.json"))
    monkeypatch.delenv("QUANT_REPO", raising=False)
    return mod


def _repo(tmp: Path, files: dict[str, str]) -> Path:
    repo = tmp / "repo"
    for rel, text in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return repo


def test_QUANT_REPO가_없으면_레포를_뒤지지_않는다(lh: types.ModuleType, tmp_path: Path) -> None:
    _repo(tmp_path, {"ops/quant/run_summary.json": "{}"})
    assert lh.find("run_summary.json") is None


def test_QUANT_REPO가_있으면_계약_경로_그대로도_평평한_이름으로도_찾는다(
    lh: types.ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path, {"ops/quant/run_summary.json": "{}"})
    monkeypatch.setenv("QUANT_REPO", str(repo))
    assert lh.find("ops/quant/run_summary.json") == str(repo / "ops/quant/run_summary.json")
    assert lh.find("run_summary.json") == str(repo / "ops/quant/run_summary.json")


def test_기기_파일이_있으면_기기가_이긴다(
    lh: types.ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path, {"ops/quant/run_summary.json": '{"measured_on":"2000-01-01"}'})
    monkeypatch.setenv("QUANT_REPO", str(repo))
    device = Path(lh.L) / "run_summary.json"
    device.write_text("{}", encoding="utf-8")
    assert lh.find("run_summary.json") == str(device)


def test_같은_이름이_둘_이상이면_찾지_않는다(
    lh: types.ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path, {"ops/a/x.csv": "", "ops/b/x.csv": ""})
    monkeypatch.setenv("QUANT_REPO", str(repo))
    assert lh.find("x.csv") is None, "어느 파일인지 모르는데 그 날짜로 정상이라 말하면 안 된다"


def test_QUANT_REPO가_없는_폴더를_가리키면_조용히_무시한다(
    lh: types.ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("QUANT_REPO", str(tmp_path / "없는폴더"))
    assert lh.find("run_summary.json") is None


def test_jsonl_max가_점_표기_키의_가장_늦은_날짜를_읽는다(lh: types.ModuleType, tmp_path: Path) -> None:
    p = tmp_path / "assets.jsonl"
    p.write_text(
        "\n".join([
            json.dumps({"rule": {"measured_on": "2026-09-18"}}),
            "",
            json.dumps({"rule": {"measured_on": "2026-09-29T01:00:00"}}),
            json.dumps({"rule": {}}),
            json.dumps({"rule": {"measured_on": "not-a-date"}}),
        ]) + "\n",
        encoding="utf-8",
    )
    (Path(lh.L) / "assets.jsonl").write_bytes(p.read_bytes())
    last, how = lh.evidence({"파일": "assets.jsonl", "방식": "jsonl_max", "키": "rule.measured_on"})
    assert last == "2026-09-29" and "rule.measured_on" in how


def test_jsonl_max는_날짜가_하나도_없으면_날짜를_지어내지_않는다(lh: types.ModuleType) -> None:
    (Path(lh.L) / "empty.jsonl").write_text(json.dumps({"rule": {}}) + "\n", encoding="utf-8")
    last, _how = lh.evidence({"파일": "empty.jsonl", "방식": "jsonl_max", "키": "rule.measured_on"})
    assert last is None


def test_external_runs가_없는_폴더에서도_죽지_않는다(lh: types.ModuleType) -> None:
    """예전에는 (빈 목록, None) 둘만 돌려줘 build()의 세 값 풀기가 ValueError로 죽었다."""
    assert lh.undelivered(dt.date(2026, 9, 29)) == ([], None, [])


def _계약(tmp: Path, lh: types.ModuleType, source: dict) -> None:
    row = {"id": "pipeline-run", "이름": "파이프라인 실행", "주기": "weekly", "허용_경과일": 2,
           "마지막_실행_출처": source}
    (Path(lh.L) / "routines.json").write_text(
        json.dumps({"루틴": [row]}, ensure_ascii=False), encoding="utf-8")


def test_패치_뒤_pipeline_run은_Actions_요약으로_정상이_되고_QUANT_REPO가_없으면_기록없음이다(
    lh: types.ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """이 사건의 재현: 계약이 run_summary.json(measured_on)을 보면 밀림이 사라진다. 단 레포를 볼 수 있어야 한다."""
    _계약(tmp_path, lh, {"파일": "run_summary.json", "방식": "json", "키": "measured_on"})
    repo = _repo(tmp_path, {"ops/quant/run_summary.json": json.dumps({"measured_on": "2026-09-26"})})
    오늘 = dt.date(2026, 9, 29)

    # 레포를 못 보면 정직하게 「기록없음」 — 밀림이라고 거짓말하지도 정상이라고 거짓말하지도 않는다
    d = lh.build(오늘)
    assert d["루틴"][0]["상태"] == "기록없음"

    monkeypatch.setenv("QUANT_REPO", str(repo))
    d = lh.build(오늘)
    assert d["루틴"][0]["상태"] == "정상"
    assert d["루틴"][0]["마지막_실행"] == "2026-09-26" and d["루틴"][0]["경과일"] == 3


def test_옛_증거는_여전히_밀림으로_뜬다(
    lh: types.ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """고친 것이 진짜 밀림까지 지우면 안 된다 — 증거가 오래되면 밀림은 그대로 뜬다."""
    _계약(tmp_path, lh, {"파일": "run_summary.json", "방식": "json", "키": "measured_on"})
    repo = _repo(tmp_path, {"ops/quant/run_summary.json": json.dumps({"measured_on": "2026-08-01"})})
    monkeypatch.setenv("QUANT_REPO", str(repo))
    assert lh.build(dt.date(2026, 9, 29))["루틴"][0]["상태"] == "밀림"


def test_오늘은_서울_날짜다(lh: types.ModuleType) -> None:
    today = lh.today_kst()
    assert isinstance(today, dt.date)
    # 서울(UTC+9)은 UTC보다 하루 앞서 있거나 같다 — 어느 기계에서도 UTC 오늘보다 이르지 않다
    assert today >= dt.datetime.now(dt.timezone.utc).date()


def test_모든_루틴의_증거_방식을_이_층이_안다() -> None:
    """계약이 쓰는 방식을 이 층이 모르면 「모르는 방식」으로 떨어져 조용히 기록없음이 된다(jsonl_max가 그랬다)."""
    known = {"ark_asof", "max_col", "jsonl_max", "json", "mtime", "external_runs", "drive_sync", "gas_log", "queue_open"}
    rows = json.loads((REPO / "ops/ledgers/routines.json").read_text(encoding="utf-8"))["루틴"]
    used = {(r.get("마지막_실행_출처") or {}).get("방식") for r in rows} - {None}
    assert used <= known, f"이 층이 모르는 증거 방식: {sorted(used - known)}"


# ── 수동확인 · 대기열 (2026-10-12 기록없음 15건 분류) ─────────────────────────────────

def _계약들(lh: types.ModuleType, rows: list[dict]) -> None:
    base = {"이름": "루틴", "주기": "weekly", "허용_경과일": 0}
    (Path(lh.L) / "routines.json").write_text(
        json.dumps({"루틴": [{**base, **r} for r in rows]}, ensure_ascii=False), encoding="utf-8")


def test_수동확인은_출처가_없고_확인_방식이_적힌_행만이고_날짜를_지어내지_않는다(lh: types.ModuleType) -> None:
    _계약들(lh, [
        {"id": "m", "마지막_실행_출처": None, "확인_방식": "수동확인", "기록_없는_이유": "시트에서 사람이 한다"},
        {"id": "n", "마지막_실행_출처": None, "기록_없는_이유": "아직 모른다"},
        # 출처가 있으면 증거가 이긴다 — 파일을 못 찾았으면 수동확인으로 숨지 않고 기록없음이다
        {"id": "s", "마지막_실행_출처": {"파일": "없는.json", "방식": "json", "키": "d"}, "확인_방식": "수동확인"},
    ])
    d = lh.build(dt.date(2026, 10, 12))
    st = {r["id"]: r for r in d["루틴"]}
    assert [st[k]["상태"] for k in "mns"] == ["수동확인", "기록없음", "기록없음"]
    assert st["m"]["마지막_실행"] is None and st["m"]["경과일"] is None
    assert "시트에서 사람이 한다" in st["m"]["증거"]
    assert d["요약"] == {"정상": 0, "임박": 0, "밀림": 0, "기록없음": 2, "수동확인": 1}
    assert "수동확인 <b>1</b>" in lh.card(d)


def test_대기열은_잔량이_있으면_임박이고_비면_만든_날로_정상이다(lh: types.ModuleType) -> None:
    """9ae의 「할 일 있음」과 같은 뜻. 잔량이 남았을 때 목록을 다시 만든 날을 마지막 실행으로 쓰지 않는다."""
    (Path(lh.L) / "open.json").write_text(json.dumps({"generated": "2026-10-06", "낡은_항목수": 6}), encoding="utf-8")
    (Path(lh.L) / "empty.json").write_text(json.dumps({"generated": "2026-10-10", "낡은_항목수": 0}), encoding="utf-8")
    _계약들(lh, [
        {"id": "open", "마지막_실행_출처": {"파일": "open.json", "방식": "queue_open", "키": "낡은_항목수"}},
        {"id": "empty", "마지막_실행_출처": {"파일": "empty.json", "방식": "queue_open", "키": "낡은_항목수"}},
        {"id": "gone", "마지막_실행_출처": {"파일": "없음.json", "방식": "queue_open", "키": "n_open"}},
    ])
    st = {r["id"]: r for r in lh.build(dt.date(2026, 10, 12))["루틴"]}
    assert (st["open"]["상태"], st["open"]["마지막_실행"]) == ("임박", None)
    assert "대기열 6건" in st["open"]["증거"]
    assert (st["empty"]["상태"], st["empty"]["마지막_실행"]) == ("정상", "2026-10-10")
    assert st["gone"]["상태"] == "기록없음", "파일이 없으면 모른다 — 할 일이 있다고 단언하지 않는다"


def test_실제_분류_패치를_적용하면_15건이_세_갈래로_나뉜다(lh: types.ModuleType, tmp_path: Path) -> None:
    """레포 사본(ops/ledgers)을 기기 폴더처럼 깔고, 실제 제안 파일을 사본 routines.json에 적용해 돌린다.

    ①은 증거를 읽어 정상·임박·밀림 중 하나가 되고(값은 날마다 다르니 갈래만 본다), ②는 수동확인, ③만 기록없음이다.
    """
    spec = importlib.util.spec_from_file_location("patch_routine_for_lh", REPO / "tools" / "patch_routine.py")
    assert spec and spec.loader
    pr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pr)
    for name in ("macro_series.csv", "rebuild_queue_state.csv", "constraints_staleness.json"):
        (Path(lh.L) / name).write_bytes((REPO / "ops/ledgers" / name).read_bytes())
    target = Path(lh.L) / "routines.json"
    target.write_bytes((REPO / "ops/ledgers/routines.json").read_bytes())
    patch = json.loads((REPO / "ops/ledgers/routines.기록없음제안_20261012.json").read_text(encoding="utf-8"))
    assert pr.run(target, patch, True, backup_dir=tmp_path / "bak") == 0

    st = {r["id"]: r["상태"] for r in lh.build(dt.date(2026, 10, 12))["루틴"]}
    manual = {r["id"] for r in patch["행들"] if r["이후"].get("확인_방식") == "수동확인"}
    assert {k for k, v in st.items() if v == "수동확인"} == manual
    for rid in ("macro-refresh", "workbook-rebuild", "constraints-refresh"):
        assert st[rid] in ("정상", "임박", "밀림"), (rid, st[rid])
    assert st["golden-questions"] == "기록없음"
