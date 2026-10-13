import importlib.util
from pathlib import Path

import pytest

# 도구가 import 시점에 pdfplumber가 없으면 sys.exit한다 — 그대로 불러오면 pytest 세션 전체가 멈춘다.
# 없으면 이 파일만 건너뛴다(CI는 requirements-dev.txt로 설치해 실제로 돈다).
pytest.importorskip("pdfplumber")

ROOT = Path(__file__).parents[1]
# 같은 빌더가 두 곳에 있다 — 한쪽만 고쳐 어긋나지 않게 둘 다 같은 시험을 통과해야 한다.
MODULE_PATHS = {
    "tools/ark": ROOT / "tools" / "ark" / "ark_holdings_build.py",
    "fundamentals_pipeline": ROOT / "fundamentals_pipeline" / "ark_holdings_build.py",
}


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULES = {key: _load("ark_holdings_build_" + key.replace("/", "_"), path) for key, path in MODULE_PATHS.items()}


@pytest.fixture(params=sorted(MODULES))
def builder(request):
    return MODULES[request.param]


def test_normalize_row_line_rejoins_wrapped_arkvx_name(builder):
    lines = [
        "COIN TENS, LLC (INVESTED IN TENSTORRENT HOLDINGS,",
        "66 0.27%",
        "INC.)",
    ]

    assert builder.normalize_row_line(lines, 1) == (
        "66 COIN TENS, LLC (INVESTED IN TENSTORRENT HOLDINGS, INC.) 0.27%"
    )


def test_wrapped_row_is_counted_in_weight_sum(builder):
    # 꺾인 행을 버리면 비중 합계가 모자라 검증이 막힌다(2026-10-12 ARKVX: 99.38% → 보정 후 99.99%).
    lines = [
        "1 ALPHA INC. 60.00%",
        "BETA FUND LLC (INVESTED IN",
        "2 39.60%",
        "GAMMA CORP.)",
        "3 DELTA INC. 0.40%",
    ]
    weights = []
    for index in range(len(lines)):
        match = builder.ROW_RE.match(builder.normalize_row_line(lines, index).strip())
        if match:
            weights.append(float(match.group(3)))

    assert len(weights) == 3
    assert round(sum(weights), 2) == 100.00


def test_plain_row_line_is_unchanged(builder):
    lines = ["1 ALPHA INC. 60.00%"]

    assert builder.normalize_row_line(lines, 0) == "1 ALPHA INC. 60.00%"
