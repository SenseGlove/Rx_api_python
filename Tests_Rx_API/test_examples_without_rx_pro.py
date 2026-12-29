"""
Ensure public examples work without Rx_Pro (as filtered from GitHub releases).

Merge/release run Tests_Rx_API/ (with Rx_API/Rx_Pro/tests/, Tests_install_process/, Tests_GUI/, Tests_with_Rx_USB_plugged_in/), so these gate merges before auto-release.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLES_DIR = REPO_ROOT / "examples"
Rx_API_DIR = REPO_ROOT / "Rx_API"


def _source_has_live_rx_pro(source: str) -> bool:
    for line in source.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("#"):
            continue
        if "Rx_Pro" in line:
            return True
    return False


def example_files() -> list[Path]:
    public = []
    for path in sorted(EXAMPLES_DIR.glob("*.py")):
        if _source_has_live_rx_pro(path.read_text(encoding="utf-8")):
            continue
        public.append(path)
    return public


def test_public_examples_exist():
    assert EXAMPLES_DIR.is_dir()
    assert example_files(), "expected at least one examples/*.py file"


def test_commented_rx_pro_import_examples_are_in_examples_dir():
    names = {p.name for p in example_files()}
    for name in ("main_example.py", "main_no_gui.py"):
        source = (EXAMPLES_DIR / name).read_text(encoding="utf-8")
        assert "# from Rx_API.Rx_Pro import Rx_main" in source
        assert name in names


@pytest.mark.parametrize("example", example_files(), ids=lambda p: p.name)
def test_example_does_not_reference_rx_pro(example: Path):
    source = example.read_text(encoding="utf-8")
    assert not _source_has_live_rx_pro(source), (
        f"{example.name} references Rx_Pro; public releases exclude Rx_API/Rx_Pro/"
    )


@pytest.fixture(scope="module")
def public_release_tree(tmp_path_factory) -> Path:
    """Simulate GitHub release tree: Rx_API without Rx_Pro + examples."""
    root = tmp_path_factory.mktemp("public_release")
    shutil.copytree(
        Rx_API_DIR,
        root / "Rx_API",
        ignore=shutil.ignore_patterns("Rx_Pro", "__pycache__", "*.pyc", ".pytest_cache"),
    )
    shutil.copytree(EXAMPLES_DIR, root / "examples")
    assert not (root / "Rx_API" / "Rx_Pro").exists()
    return root


@pytest.mark.parametrize("example", example_files(), ids=lambda p: p.name)
def test_example_compiles_without_rx_pro(example: Path, public_release_tree: Path):
    public_example = public_release_tree / "examples" / example.name
    result = subprocess.run(
        [sys.executable, "-m", "py_compile", str(public_example)],
        cwd=public_release_tree,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, (
        f"py_compile failed for {example.name} without Rx_Pro:\n"
        f"{result.stdout}\n{result.stderr}"
    )


_IMPORT_CHECKER = r"""
import ast
import importlib
import sys
from pathlib import Path

root = Path(sys.argv[1])
example = Path(sys.argv[2])
sys.path.insert(0, str(root))

if (root / "Rx_API" / "Rx_Pro").exists():
    raise SystemExit("Rx_Pro must not be present in the public test tree")

tree = ast.parse(example.read_text(encoding="utf-8"), filename=str(example))
for node in tree.body:
    if isinstance(node, ast.Import):
        for alias in node.names:
            importlib.import_module(alias.name)
    elif isinstance(node, ast.ImportFrom):
        if node.module is None:
            continue
        for alias in node.names:
            if alias.name == "*":
                importlib.import_module(node.module)
                continue
            # Match `from pkg import name` (attribute or submodule).
            full_name = f"{node.module}.{alias.name}"
            try:
                importlib.import_module(full_name)
            except ImportError:
                mod = importlib.import_module(node.module)
                if not hasattr(mod, alias.name):
                    raise ImportError(
                        f"cannot import name {alias.name!r} from {node.module!r}"
                    ) from None
print("OK", example.name)
"""


@pytest.mark.parametrize("example", example_files(), ids=lambda p: p.name)
def test_example_imports_resolve_without_rx_pro(
    example: Path, public_release_tree: Path
):
    public_example = public_release_tree / "examples" / example.name
    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = "offscreen"
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            _IMPORT_CHECKER,
            str(public_release_tree),
            str(public_example),
        ],
        cwd=public_release_tree,
        capture_output=True,
        text=True,
        env=env,
    )
    assert result.returncode == 0, (
        f"Imports failed for {example.name} without Rx_Pro:\n"
        f"{result.stdout}\n{result.stderr}"
    )
