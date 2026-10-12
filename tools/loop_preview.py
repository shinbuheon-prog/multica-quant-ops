#!/usr/bin/env python3
"""routines 제안의 안을 **적용하면** loop_health와 관문 0→1이 어떻게 바뀌는지 미리 본다 — 아무것도 쓰지 않는다.

## 왜 필요한가 (2026-10-12)

`patch_routine.py` 미리보기는 「어느 행의 어느 키가 바뀌나」까지만 보여 준다. 대표가 안을 고를 때 알고 싶은 것은
그 다음 — **적용하면 「밀림 · 임박」이 몇이 되나**다. 전에는 세션이 임시 폴더를 손으로 만들어 재고 그 숫자를
제안 파일 설명에 글로 적었다(#148). 글로 적은 숫자는 다시 잴 수 없다. 이 도구가 그 절차를 한 명령으로 둔다.

## 하는 일 (전부 임시 폴더 안에서)

1. `--device` 폴더(기본: 레포 사본 `ops/ledgers`)를 임시 기기 폴더 `AI투자시스템/06_데이터·대장`으로 복사한다.
2. 고른 안의 `routines` 패치를 `patch_routine.run(--write)`으로 **임시 사본에** 적용한다 — 기기 원본과 같은
   안전장치(이전 값 대조 · 다른 행 불변)를 그대로 거친다. 거부되면 미리보기도 멈춘다.
3. 안에 `external_runs`(바꿀_항목 · 더할_항목)가 있으면 임시 `external_runs.json`에 반영한다.
4. 적용 전 · 후로 `loop_health.build(--asof)`를 돌리고, 그 결과로 `roadmap_gate.measure()`의 0→1 값을 낸다.

레포에 있는 증거(Actions가 커밋하는 파일)는 `QUANT_REPO`(기본: 이 레포)로 찾는다 — loop_health가 기기에서 도는 방식 그대로다.

사용: python3 tools/loop_preview.py --patch <제안.json> [--안 안_A --안 안_B] [--asof YYYY-MM-DD] [--json]
종료코드: 0 = 미리보기 끝 · 1 = 어느 안이 거부됨(patch_routine 거부 · external_runs 항목 불일치)
"""

import argparse
import contextlib
import copy
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import types
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[1]
LEDGER_DIR = "06_데이터·대장"
STATES = ("정상", "임박", "밀림", "기록없음", "수동확인")


def _load(name: str, rel: str) -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Refused(Exception):
    """안을 임시 사본에도 적용하지 못한 이유."""


def apply_external(path: Path, change: dict) -> None:
    """external_runs.json의 항목을 id로 갈아 끼우고(바꿀_항목) 새 항목을 덧붙인다(더할_항목). 임시 사본에만 쓴다."""
    d = json.loads(path.read_text(encoding="utf-8"))
    items = d.get("항목", [])
    ids = [x.get("id") for x in items]
    for new in change.get("바꿀_항목", []):
        if new.get("id") not in ids:
            raise Refused(f"external_runs에 바꿀 항목 `{new.get('id')}`가 없다")
        items[ids.index(new["id"])] = new
    for new in change.get("더할_항목", []):
        if new.get("id") in ids:
            raise Refused(f"external_runs에 더할 항목 `{new.get('id')}`가 이미 있다")
        items.append(new)
        ids.append(new["id"])
    path.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _health(lh: types.ModuleType, ledger: Path, asof: date) -> dict:
    lh.ROOT, lh.L, lh.OUT = str(ledger.parent), str(ledger), str(ledger / "loop_health.json")
    with contextlib.redirect_stdout(io.StringIO()):
        return lh.build(asof)


def _gate(gate: types.ModuleType, ledger: Path, health: dict, asof: date, work: Path) -> dict:
    root = work / "gate_root"
    led = root / "ops" / "ledgers"
    led.mkdir(parents=True, exist_ok=True)
    (led / "loop_health.json").write_text(json.dumps(health, ensure_ascii=False), encoding="utf-8")
    shutil.copy(ledger / "routines.json", led / "routines.json")
    m = gate.measure(root, asof)
    return {"밀림_임박": m["밀림_임박"], "사유_미기재": m["사유_미기재"]}


def summarize(health: dict, gate_vals: dict) -> dict:
    rows = health["루틴"]
    return {"요약": {k: health["요약"].get(k, 0) for k in STATES},
            "확인불가": [x["id"] for x in health.get("확인불가", [])],
            "성공인데_미도착": [x["id"] for x in health.get("성공인데_미도착", [])],
            "밀림_임박_루틴": sorted(x["id"] for x in rows if x["상태"] in ("밀림", "임박")),
            "관문_0to1": gate_vals,
            "루틴별": {x["id"]: x["상태"] for x in rows}}


def preview(patch: dict, plans: list[str], device: Path, asof: date, repo: Path) -> dict:
    pr = _load("patch_routine_preview", "tools/patch_routine.py")
    lh = _load("loop_health_preview", "fundamentals_pipeline/loop_health.py")
    gate = _load("roadmap_gate_preview", "tools/roadmap_gate.py")
    out: dict = {"기준일": asof.isoformat(), "기기_폴더": str(device), "안": {}}
    old_repo = os.environ.get("QUANT_REPO")
    os.environ["QUANT_REPO"] = str(repo)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "base" / "AI투자시스템" / LEDGER_DIR
            shutil.copytree(device, base)
            before = _health(lh, base, asof)
            out["전"] = summarize(before, _gate(gate, base, before, asof, Path(tmp) / "base"))
            for key in plans:
                work = Path(tmp) / key
                ledger = work / "AI투자시스템" / LEDGER_DIR
                shutil.copytree(device, ledger)
                try:
                    rp = pr.select_plan(patch, key)
                except pr.Refusal as why:
                    raise Refused(f"{key}: {why}") from why
                log = io.StringIO()
                with contextlib.redirect_stdout(log):
                    code = pr.run(ledger / "routines.json", rp, True, backup_dir=work / "bak")
                if code != 0:
                    raise Refused(f"{key}: patch_routine 거부 — {log.getvalue().strip()}")
                ext = patch[key].get("external_runs")
                if ext:
                    try:
                        apply_external(ledger / "external_runs.json", ext)
                    except Refused as why:
                        raise Refused(f"{key}: {why}") from why
                after = _health(lh, ledger, asof)
                s = summarize(after, _gate(gate, ledger, after, asof, work))
                s["바뀐_루틴"] = {i: f"{out['전']['루틴별'].get(i)} → {st}"
                                for i, st in s["루틴별"].items() if out["전"]["루틴별"].get(i) != st}
                out["안"][key] = s
    finally:
        if old_repo is None:
            os.environ.pop("QUANT_REPO", None)
        else:
            os.environ["QUANT_REPO"] = old_repo
    return out


def _line(s: dict) -> str:
    c = s["요약"]
    g = s["관문_0to1"]
    miss = g["사유_미기재"]
    return (f"정상 {c['정상']} · 임박 {c['임박']} · 밀림 {c['밀림']} · 기록없음 {c['기록없음']} · 수동확인 {c['수동확인']}"
            f" · 확인불가 {len(s['확인불가'])} · 미도착 {len(s['성공인데_미도착'])}"
            f"\n      관문 0→1 「밀림 · 임박」 = {g['밀림_임박']} {s['밀림_임박_루틴']}"
            f" · 「사유 미기재」 = {'—' if miss is None else len(miss)} {miss or ''}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--patch", required=True, type=Path, help="안이 든 제안 파일(routines.*제안_*.json)")
    ap.add_argument("--안", dest="plans", action="append", help="미리 볼 안(여러 번). 생략하면 파일의 안_* 전부")
    ap.add_argument("--device", type=Path, default=REPO / "ops" / "ledgers",
                    help="기기 06 폴더(기본: 레포 사본 ops/ledgers — 기기 원본과 다를 수 있다)")
    ap.add_argument("--repo", type=Path, default=REPO, help="레포 증거를 찾을 클론(QUANT_REPO)")
    ap.add_argument("--asof", default=datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat())
    ap.add_argument("--json", action="store_true", help="결과를 JSON으로")
    a = ap.parse_args(argv)
    patch = json.loads(a.patch.read_text(encoding="utf-8"))
    plans = a.plans or sorted(k for k, v in patch.items() if k.startswith("안_") and isinstance(v, dict))
    try:
        res = preview(copy.deepcopy(patch), plans, a.device, date.fromisoformat(a.asof), a.repo)
    except Refused as why:
        print(f"거부 — {why}")
        return 1
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0
    print(f"기준일 {res['기준일']} · 기기 폴더 {res['기기_폴더']} (임시 사본에서만 적용 — 아무것도 쓰지 않았다)")
    print(f"  적용 전   {_line(res['전'])}")
    for key, s in res["안"].items():
        print(f"  {key:<8}  {_line(s)}")
        for rid, ch in s["바뀐_루틴"].items():
            print(f"      · {rid}: {ch}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
