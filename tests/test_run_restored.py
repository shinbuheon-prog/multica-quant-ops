"""`tools/run_restored.py`의 집계와 판정을 가짜 층으로 센다.

## 왜 생겼나 (2026-09-21)

이 도구는 CI 관문 둘(`verify-pipeline`·`run-pipeline`)의 **판정자**인데 시험이 하나도
없었다. 그 사이에 두 가지가 조용히 지나갔다.

1. `| tail`이 종료코드를 삼켜 관문이 **한 번도 막은 적이 없었다**(`937f898`이 고침)
2. 바닥이 **CI가 닿을 수 없는 값**으로 적혀 있었다 — 그래서 고친 뒤에는 반대로
   무엇도 통과하지 못했다(`ops/verify_floor.json`의 `_2026-09-21_재측정`)

`937f898`은 「가짜 층 3개(정상 1 · 터지는 층 1 · 없는 층 1)」로 손 검증을 했다고 적었는데
그것이 시험으로 남지 않았다. **손으로 한 대조는 낡는다** — 그래서 여기로 옮긴다.

## 무엇을 보나

`died`의 정의와 `_floor`의 세 판정이 전부다. 실제 층의 내용은 안 본다 —
그건 층들이 자기 `chk()`로 말할 일이고, 이 도구는 그 말을 **세는** 일만 한다.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL = REPO_ROOT / "tools" / "run_restored.py"

# 가짜 층 네 벌. 실제 층이 찍는 집계선 모양(「OK n · NG m」)만 흉내 낸다.
LAYERS = {
    # 통과하는 층
    "ok_layer.py": "print('  OK 3 · NG 0')\n",
    # 검사가 깨진 층 — 종료코드 1이지만 **집계선은 찍는다**. 터진 것이 아니다
    "ng_layer.py": "print('  OK 1 · NG 2')\nraise SystemExit(1)\n",
    # 터진 층 — 집계선 없이 죽는다. 이 층의 OK는 **세어질 자리가 없다**
    "dead_layer.py": "raise SystemExit('부팅 실패')\n",
    # 0을 내는 층 — 종료코드 0이므로 터진 것이 아니다
    "zero_layer.py": "print('  OK 0 · NG 0')\n",
}


def _workspace(tmp_path: Path, scripts: dict[str, str]) -> Path:
    """가짜 층과 층 지도를 담은 작업 공간. 실제 파이프라인은 안 부른다."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    for name, body in scripts.items():
        (tmp_path / name).write_text(body, encoding="utf-8")
    graph = {
        "그래프": {
            name: {"order": i + 1, "label": f"가짜 층 {i + 1}"}
            for i, name in enumerate(scripts)
        }
    }
    (tmp_path / "layer_graph.json").write_text(
        json.dumps(graph, ensure_ascii=False), encoding="utf-8"
    )
    return tmp_path


def _run(base: Path, *extra: str) -> tuple[int, str]:
    r = subprocess.run(
        [sys.executable, str(TOOL), "--base", str(base), *extra],
        capture_output=True, text=True, timeout=120, check=False,
    )
    return r.returncode, r.stdout + r.stderr


def _summary(tmp_path: Path, scripts: dict[str, str], *extra: str) -> dict:
    base = _workspace(tmp_path, scripts)
    out = base / "summary.json"
    _run(base, "--summary", str(out), *extra)
    return json.loads(out.read_text(encoding="utf-8"))


# ── died의 정의 ─────────────────────────────────────────────────────────


def test_집계선을_찍고_죽은_층은_터진_것이_아니다(tmp_path: Path) -> None:
    """NG를 낸 층은 종료코드 1이어도 **말을 한 것**이다. 터진 층과 섞으면 둘 다 못 읽는다."""
    s = _summary(tmp_path, {"ng_layer.py": LAYERS["ng_layer.py"]})
    assert s["ng"] == 2
    assert s["died"] == 0
    assert s["died_layers"] == []


def test_집계선_없이_죽으면_터진_층으로_센다(tmp_path: Path) -> None:
    s = _summary(tmp_path, {"dead_layer.py": LAYERS["dead_layer.py"]})
    assert s["died"] == 1
    assert s["died_layers"] == ["dead_layer.py"]


def test_터진_층의_OK는_세어질_자리가_없다(tmp_path: Path) -> None:
    """★ 2026-09-21의 첫 가설이 여기서 나왔다 — 「터진 층 +1」과 「OK −n」은 이어져 있다.

    가설 자체는 틀렸지만(새로 죽은 층은 없었다) **이 성질은 참이다.**
    한 층이 터지면 그 층이 내던 OK가 통째로 사라진다.
    """
    live = _summary(tmp_path / "a", {"x.py": "print('  OK 5 · NG 0')\n"})
    dead = _summary(tmp_path / "b", {"x.py": "print('  OK 5 · NG 0')\nraise SystemExit('펑')\n"})
    assert live["ok"] == 5 and live["died"] == 0
    # 집계선을 찍고 죽었으므로 터진 것은 아니지만, 찍기 전에 죽으면 5가 사라진다
    gone = _summary(tmp_path / "c", {"x.py": "raise SystemExit('펑')\n"})
    assert gone["ok"] == 0 and gone["died"] == 1
    assert dead["ok"] == 5


def test_없는_층은_건너뛴_것으로_세고_숨기지_않는다(tmp_path: Path) -> None:
    base = _workspace(tmp_path, {"ok_layer.py": LAYERS["ok_layer.py"]})
    graph = json.loads((base / "layer_graph.json").read_text(encoding="utf-8"))
    graph["그래프"]["없는_층.py"] = {"order": 9, "label": "아직 복원 안 된 층"}
    (base / "layer_graph.json").write_text(json.dumps(graph, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "s.json"
    _run(base, "--summary", str(out))
    s = json.loads(out.read_text(encoding="utf-8"))
    assert s["skipped"] == 1
    assert s["skipped_layers"] == ["없는_층.py"]
    assert s["died"] == 0, "없는 층을 터진 층으로 세면 복원 진도와 고장이 섞인다"


# ── layer_ok ────────────────────────────────────────────────────────────


def test_층별_OK가_이름과_함께_남는다(tmp_path: Path) -> None:
    """합계만으로는 「어디서 줄었는지」를 못 짚는다. 실제로 그래서 하루를 썼다."""
    s = _summary(tmp_path, LAYERS)
    assert s["layer_ok"] == {"ok_layer.py": 3, "ng_layer.py": 1}
    assert "dead_layer.py" not in s["layer_ok"], "터진 층은 낼 숫자가 없다"
    assert "zero_layer.py" not in s["layer_ok"], "0은 안 적는다 — 기존 행을 바이트 그대로 두려는 것"


def test_합계가_층별_OK의_합과_맞는다(tmp_path: Path) -> None:
    s = _summary(tmp_path, LAYERS)
    assert s["ok"] == sum(s["layer_ok"].values())


# ── 바닥 판정 ───────────────────────────────────────────────────────────


def _floor_file(tmp_path: Path, **over: int) -> Path:
    body = {"measured_on": "시험", "min_ok": 4, "max_ng": 2, "max_died": 1}
    body.update(over)
    p = tmp_path / "floor.json"
    p.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
    return p


def test_바닥을_지키면_종료코드_0(tmp_path: Path) -> None:
    base = _workspace(tmp_path, LAYERS)          # OK 4 · NG 2 · 터짐 1
    code, out = _run(base, "--floor", str(_floor_file(tmp_path)))
    assert code == 0, out
    assert "기준선 유지" in out


@pytest.mark.parametrize(
    "over,말",
    [
        ({"min_ok": 99}, "통과 검사가"),
        ({"max_ng": 0}, "실패 검사가"),
        ({"max_died": 0}, "집계선 없이 끝난 층이"),
    ],
)
def test_바닥보다_나빠지면_종료코드_1이고_무엇이_나빠졌는지_말한다(
    tmp_path: Path, over: dict, 말: str
) -> None:
    base = _workspace(tmp_path, LAYERS)
    code, out = _run(base, "--floor", str(_floor_file(tmp_path, **over)))
    assert code == 1, out
    assert "되돌아갔습니다" in out
    assert 말 in out, out


def test_좋아지면_바닥을_올리라고_말한다(tmp_path: Path) -> None:
    """좋아진 것을 말하지 않으면 바닥은 영영 안 올라간다 — 톱니가 한쪽으로만 돈다."""
    base = _workspace(tmp_path, LAYERS)
    code, out = _run(base, "--floor", str(_floor_file(tmp_path, min_ok=1)))
    assert code == 0
    assert "기준선을 올리십시오" in out


def test_바닥_파일이_없으면_조용히_통과하지_않는다(tmp_path: Path) -> None:
    """관문이 자기 기준을 못 찾았는데 초록이면, 그게 가장 나쁜 실패 모양이다."""
    base = _workspace(tmp_path, LAYERS)
    code, out = _run(base, "--floor", str(tmp_path / "없는파일.json"))
    assert code == 2, out
    assert "기준선 파일이 없습니다" in out


# ── 레포의 실제 바닥 ────────────────────────────────────────────────────


def test_레포_바닥이_왜_움직였는지를_적어_두었다() -> None:
    """바닥을 움직인 이유가 파일에 없으면, 반년 뒤에 「셀 대상이 늘었다」와
    「진도가 되돌아갔다」를 못 가린다. 이 레포가 그것을 관례로 적어 두었다."""
    floor = json.loads((REPO_ROOT / "ops" / "verify_floor.json").read_text(encoding="utf-8"))
    for key in ("min_ok", "max_ng", "max_died", "measured_on", "_어떻게 쟀나"):
        assert key in floor, f"바닥에 {key}가 없습니다"
    내력 = floor.get("_바닥이 올라온 내력")
    assert isinstance(내력, list) and len(내력) >= 2
    assert str(floor["min_ok"]) in " ".join(내력), (
        "지금 min_ok가 내력의 어느 줄에도 안 나옵니다 — 이유 없이 움직인 값입니다"
    )


# ── .js 층 — node로 돌린다 (2026-10-12) ─────────────────────────────────
# 전에는 무엇이든 파이썬으로 돌려 gas_verify.js · gas_sim.js가 SyntaxError로 「터진 층」에 들어갔다.

JS_OK = "console.log('  OK 4 · NG 0');\n"


@pytest.mark.skipif(__import__("shutil").which("node") is None, reason="node 없음")
def test_js_층은_node로_돌린다(tmp_path: Path) -> None:
    s = _summary(tmp_path, {"a.js": JS_OK})
    assert s["died"] == 0, "파이썬으로 돌리면 SyntaxError로 터진다"
    assert s["layer_ok"] == {"a.js": 4}
    assert s["no_runtime_layers"] == {}


def test_node가_없으면_건너뜀이고_터진_층이_아니다(tmp_path: Path) -> None:
    base = _workspace(tmp_path, {"a.js": JS_OK, "ok_layer.py": LAYERS["ok_layer.py"]})
    out = base / "summary.json"
    empty = tmp_path / "empty_bin"
    empty.mkdir()
    r = subprocess.run([sys.executable, str(TOOL), "--base", str(base), "--summary", str(out)],
                       capture_output=True, text=True, timeout=120, check=False,
                       env={"PATH": str(empty)})
    s = json.loads(out.read_text(encoding="utf-8"))
    assert s["died"] == 0 and s["died_layers"] == []
    assert s["no_runtime_layers"] == {"a.js": "node 없음"}
    assert s["ok"] == 3, "py 층은 그대로 돈다"
    assert "건너뜀(node 없음)" in r.stdout
    assert r.returncode == 0


def test_node가_없으면_기준선을_올리라고_말하지_않는다(tmp_path: Path) -> None:
    """PR #162 Codex 리뷰 — 안 돈 층을 뺀 값으로 「좋아졌다」고 하면 바닥이 틀어진다."""
    base = _workspace(tmp_path, {"a.js": JS_OK, "ok_layer.py": LAYERS["ok_layer.py"]})
    floor = base / "floor.json"
    floor.write_text(json.dumps({"measured_on": "시험", "min_ok": 1, "max_ng": 5, "max_died": 3}),
                     encoding="utf-8")
    empty = tmp_path / "empty_bin"
    empty.mkdir()
    r = subprocess.run([sys.executable, str(TOOL), "--base", str(base), "--floor", str(floor)],
                       capture_output=True, text=True, timeout=120, check=False,
                       env={"PATH": str(empty)})
    assert r.returncode == 0, "돌려 보지 못한 층으로 관문을 막지는 않는다"
    assert "기준선을 올리십시오" not in r.stdout, r.stdout
    assert "이 회차 값으로 기준선을 올리지 마십시오" in r.stdout
