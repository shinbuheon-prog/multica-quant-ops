"""야후 범위 탐침(tools/yahoo_range_probe.py) — 로그만 찍는지, 판정이 맞는지 (2026-10-09)."""

from __future__ import annotations

import importlib.util
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location("yahoo_range_probe", REPO / "tools" / "yahoo_range_probe.py")
assert _SPEC and _SPEC.loader
probe_mod = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(probe_mod)

NOW = datetime(2026, 10, 9, 1, 20, tzinfo=UTC)


def test_self_test_passes() -> None:
    assert probe_mod.self_test() == 0


def test_네_방식이고_매일_시세와_파이프라인의_범위를_포함한다() -> None:
    names = [n for n, _ in probe_mod.methods(date(2026, 10, 9))]
    assert names == ["period=5d", "period=30d", "period=150d", "start/end"]
    start_end = dict(probe_mod.methods(date(2026, 10, 9)))["start/end"]
    assert start_end == {"start": "2026-05-12", "end": "2026-10-10"}, "end는 배타적이라 내일까지 묻는다"


def test_150일만_전날_봉이_빠지면_후보_A() -> None:
    def fetch(symbol: str, kwargs: dict[str, object]) -> list[date]:
        return [date(2026, 10, 7)] if kwargs.get("period") == "150d" else [date(2026, 10, 7), date(2026, 10, 8)]

    lines = probe_mod.probe(["AAPL"], fetch, NOW)
    assert "후보 A" in lines[-1] and "AAPL" in lines[-1]


def test_모두_같으면_범위_탓이_아니다() -> None:
    lines = probe_mod.probe(["AAPL"], lambda s, k: [date(2026, 10, 7)], NOW)
    assert "방식끼리 마지막 봉이 같다" in lines[-1]


def test_실패는_날짜와_섞지_않는다() -> None:
    """한 방식만 실패해도 「다르다」가 되면 조사가 엉뚱한 쪽으로 간다 — 2026-10-09 Codex 리뷰."""
    def fetch(symbol: str, kwargs: dict[str, object]) -> list[date]:
        if kwargs.get("period") == "5d":
            raise RuntimeError("No data found")
        return [date(2026, 10, 8)]

    lines = probe_mod.probe(["AAPL"], fetch, NOW)
    assert "후보 A" not in lines[-1] and "방식끼리 마지막 봉이 같다" in lines[-1]


def test_받아_온_방식이_둘_미만이면_판정하지_않는다() -> None:
    def fetch(symbol: str, kwargs: dict[str, object]) -> list[date]:
        if symbol == "BAD" and kwargs.get("period") != "150d":
            raise RuntimeError("No data found")
        return [date(2026, 10, 7)]

    lines = probe_mod.probe(["AAPL", "BAD"], fetch, NOW)
    assert "후보 A" not in lines[-1] and lines[-1].endswith("판정 제외(받아 온 방식 2개 미만): BAD")
    assert "판정 불가" in probe_mod.probe(["BAD"], lambda s, k: [], NOW)[-1]


def test_워크플로_탐침은_로그만_찍고_job을_깨지_않는다() -> None:
    yaml = pytest.importorskip("yaml")
    wf = REPO / ".github/workflows/refresh-daily-prices.yml"
    steps = yaml.safe_load(wf.read_text(encoding="utf-8"))["jobs"]["refresh-prices"]["steps"]
    names = [s.get("name", "") for s in steps]
    i = next(k for k, n in enumerate(names) if n.startswith("Yahoo range probe"))
    assert steps[i]["continue-on-error"] is True
    assert steps[i]["run"].strip() == "python tools/yahoo_range_probe.py --symbols AAPL MSFT ARQQ"
    assert names[i - 1] == "Run daily price refresh (US, Yahoo — primary)", "yfinance를 깐 미국 단계 바로 뒤"
