"""Missing SG_FastCom imports raise the submodule clone message."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
Rx_API_DIR = REPO_ROOT / "Rx_API"
SG_FASTCOM_MISSING_MSG = (
    "SG_FastCom is missing. Clone with --recurse-submodules, "
    "or run: git submodule update --init --recursive"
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

if (root / "SG_FastCom").exists():
    raise SystemExit("SG_FastCom must not be present in the public test tree")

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
    raise SystemExit(f"{statement!r} succeeded without SG_FastCom")
"""


def _tree_without_fastcom(tmp_path: Path) -> Path:
    shutil.copytree(
        Rx_API_DIR,
        tmp_path / "Rx_API",
        ignore=shutil.ignore_patterns("Rx_Pro", "__pycache__", "*.pyc", ".pytest_cache"),
    )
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
            SG_FASTCOM_MISSING_MSG,
        ],
        cwd=public_root,
        capture_output=True,
        text=True,
        env=env,
    )


def test_sg_api_imports_without_sg_fastcom(tmp_path):
    public_root = _tree_without_fastcom(tmp_path)
    result = _run_missing_import(public_root, "import Rx_API")
    assert result.returncode == 0, result.stdout + result.stderr


def test_missing_sg_fastcom_import_raises_clone_message(tmp_path):
    public_root = _tree_without_fastcom(tmp_path)
    result = _run_missing_import(public_root, "import Rx_API; import SG_FastCom")
    assert result.returncode == 0, result.stdout + result.stderr
