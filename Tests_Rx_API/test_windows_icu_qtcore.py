"""Windows QtCore import must survive Anaconda's versioned ICU on PATH."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


def _system32_icuuc() -> Path:
    return Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "icuuc.dll"


def _icuuc_exports_ucnv_open(path: Path) -> bool:
    import pefile

    pe = pefile.PE(str(path))
    if not hasattr(pe, "DIRECTORY_ENTRY_EXPORT"):
        return False
    for symbol in pe.DIRECTORY_ENTRY_EXPORT.symbols:
        if symbol.name and symbol.name.decode(errors="ignore") == "ucnv_open":
            return True
    return False


def _conflicting_icuuc_dirs() -> list[str]:
    found: list[str] = []
    system32 = _system32_icuuc().resolve()
    for raw in os.environ.get("PATH", "").split(os.pathsep):
        if not raw:
            continue
        candidate = Path(raw) / "icuuc.dll"
        if not candidate.is_file():
            continue
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved == system32:
            continue
        if not _icuuc_exports_ucnv_open(resolved):
            found.append(str(Path(raw)))
    return found


@pytest.mark.skipif(sys.platform != "win32", reason="Windows ICU/Qt DLL search only")
def test_sg_api_import_loads_system32_icu_when_present():
    icuuc = _system32_icuuc()
    if not icuuc.is_file():
        pytest.skip("Windows System32 icuuc.dll is not present")

    code = (
        "import ctypes, os, Rx_API\n"
        "from ctypes import wintypes\n"
        "k32 = ctypes.WinDLL('kernel32', use_last_error=True)\n"
        "k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]\n"
        "k32.GetModuleHandleW.restype = wintypes.HMODULE\n"
        "k32.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]\n"
        "k32.GetModuleFileNameW.restype = wintypes.DWORD\n"
        "handle = k32.GetModuleHandleW('icuuc.dll')\n"
        "assert handle, 'Rx_API import should load System32 icuuc.dll'\n"
        "buf = ctypes.create_unicode_buffer(32768)\n"
        "assert k32.GetModuleFileNameW(handle, buf, 32768), 'GetModuleFileNameW failed'\n"
        "loaded = os.path.normcase(os.path.abspath(buf.value))\n"
        "expected = os.path.normcase(os.path.abspath(r'%s'))\n"
        "assert loaded == expected, loaded\n"
    ) % str(icuuc)

    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(sys.platform != "win32", reason="Windows ICU/Qt DLL search only")
def test_qtcore_imports_when_versioned_icu_is_on_path():
    conflict_dirs = _conflicting_icuuc_dirs()
    if not conflict_dirs:
        pytest.skip("No versioned ICU DLL is on PATH")

    env = os.environ.copy()
    env["PATH"] = os.pathsep.join(conflict_dirs + [env.get("PATH", "")])
    env.pop("PYTHONPATH", None)
    code = (
        "import Rx_API\n"
        "from PySide6.QtCore import qVersion\n"
        "print(qVersion())\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip()
