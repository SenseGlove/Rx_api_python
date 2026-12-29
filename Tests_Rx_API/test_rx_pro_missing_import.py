"""Missing Rx_Pro imports raise the license message from the public Rx_API package."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
Rx_API_DIR = REPO_ROOT / "Rx_API"
RX_PRO_DIR = Rx_API_DIR / "Rx_Pro"
RX_PRO_MISSING_MSG = (
    "Rx_Pro features require a license; contact SenseGlove sales, "
    "or if you have the license, see the Troubleshooting docs."
)

_MISSING_IMPORT_CHECKER = r"""
import importlib
import sys
from pathlib import Path

root = Path(sys.argv[1])
statement = sys.argv[2]
expected = sys.argv[3]

def _is_editable(obj):
    module_name = getattr(type(obj), "__module__", "") or ""
    type_name = type(obj).__name__
    text = f"{module_name} {type_name} {obj}".lower()
    return "editable" in text

sys.meta_path[:] = [finder for finder in sys.meta_path if not _is_editable(finder)]
sys.path_hooks[:] = [hook for hook in sys.path_hooks if not _is_editable(hook)]
sys.path[:] = [entry for entry in sys.path if "editable" not in str(entry).lower()]
sys.path.insert(0, str(root))

if (root / "Rx_API" / "Rx_Pro").exists():
    raise SystemExit("Rx_Pro must not be present in the public test tree")

try:
    if statement == "import Rx_API":
        importlib.import_module("Rx_API")
        print("OK", statement)
        raise SystemExit(0)
    exec(statement, {})
except ImportError as exc:
    message = str(exc)
    if expected not in message:
        raise SystemExit(f"unexpected error for {statement!r}: {message}")
    print("OK", statement)
else:
    raise SystemExit(f"{statement!r} succeeded without Rx_Pro")
"""


def _public_sg_api_tree(tmp_path: Path) -> Path:
    shutil.copytree(
        Rx_API_DIR,
        tmp_path / "Rx_API",
        ignore=shutil.ignore_patterns("Rx_Pro", "__pycache__", "*.pyc", ".pytest_cache"),
    )
    assert not (tmp_path / "Rx_API" / "Rx_Pro").exists()
    return tmp_path


def _run_missing_import(public_root: Path, statement: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = "offscreen"
    return subprocess.run(
        [
            sys.executable,
            "-c",
            _MISSING_IMPORT_CHECKER,
            str(public_root),
            statement,
            RX_PRO_MISSING_MSG,
        ],
        cwd=public_root,
        capture_output=True,
        text=True,
        env=env,
    )


def test_public_sg_api_imports_without_rx_pro(tmp_path):
    public_root = _public_sg_api_tree(tmp_path)
    result = _run_missing_import(public_root, "import Rx_API")
    assert result.returncode == 0, result.stdout + result.stderr


def test_missing_rx_pro_imports_raise_license_message(tmp_path):
    public_root = _public_sg_api_tree(tmp_path)
    statements = [
        "import Rx_API.Rx_Pro",
        "from Rx_API import Rx_Pro",
        "from Rx_API.Rx_Pro import Rx_main",
        "import Rx_API.Rx_Pro.Rx_main",
    ]
    for statement in statements:
        result = _run_missing_import(public_root, statement)
        assert result.returncode == 0, (
            f"{statement} did not raise the license message:\n"
            f"{result.stdout}\n{result.stderr}"
        )


@pytest.mark.skipif(not RX_PRO_DIR.is_dir(), reason="Rx_Pro is not installed")
def test_rx_pro_imports_when_folder_present():
    from Rx_API import Rx_Pro
    from Rx_API.Rx_Pro import Rx_main

    assert Rx_Pro.Rx_main is Rx_main
    assert hasattr(Rx_main, "init")
