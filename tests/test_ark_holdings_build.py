import importlib.util
from pathlib import Path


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