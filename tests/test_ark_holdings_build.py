import importlib.util
from pathlib import Path

import pytest

# 도구가 import 시점에 pdfplumber가 없으면 sys.exit한다 — 그대로 불러오면 pytest 세션 전체가 멈춘다.
# 없으면 이 파일만 건너뛴다(CI는 requirements-dev.txt로 설치해 실제로 돈다).
pytest.importorskip("pdfplumber")

MODULE_PATH = Path(__file__).parents[1] / "tools" / "ark" / "ark_holdings_build.py"
SPEC = importlib.util.spec_from_file_location("ark_holdings_build", MODULE_PATH)
assert SPEC and SPEC.loader
ark_holdings_build = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ark_holdings_build)


def test_normalize_row_line_rejoins_wrapped_arkvx_name():
    lines = [
        "COIN TENS, LLC (INVESTED IN TENSTORRENT HOLDINGS,",
        "66 0.27%",
        "INC.)",
    ]

    assert ark_holdings_build.normalize_row_line(lines, 1) == (
        "66 COIN TENS, LLC (INVESTED IN TENSTORRENT HOLDINGS, INC.) 0.27%"
    )