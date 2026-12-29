import os
import sys


def _prefer_windows_system_icu() -> None:
    """Load Windows ICU before Qt, so Anaconda's versioned icuuc.dll cannot shadow it."""
    if sys.platform != "win32":
        return
    import ctypes

    system32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    for name in ("icu.dll", "icuuc.dll"):
        path = os.path.join(system32, name)
        if os.path.isfile(path):
            try:
                ctypes.WinDLL(path)
            except OSError:
                pass


_prefer_windows_system_icu()

_RX_PRO_MISSING_MSG = (
    "Rx_Pro features require a license; contact SenseGlove sales, "
    "or if you have the license, see the Troubleshooting docs."
)


class _Rx_ProMissingFinder:
    def find_spec(self, fullname, path, target=None):
        if fullname == "Rx_API.Rx_Pro" or fullname.startswith("Rx_API.Rx_Pro."):
            raise ModuleNotFoundError(_RX_PRO_MISSING_MSG, name=fullname)
        return None


if not any(type(finder).__name__ == "_Rx_ProMissingFinder" for finder in sys.meta_path):
    sys.meta_path.append(_Rx_ProMissingFinder())


_SG_FASTCOM_MISSING_MSG = (
    "SG_FastCom is missing. Clone with --recurse-submodules, "
    "or run: git submodule update --init --recursive"
)


class _SGFastComMissingFinder:
    def find_spec(self, fullname, path, target=None):
        if fullname == "SG_FastCom" or fullname.startswith("SG_FastCom."):
            raise ModuleNotFoundError(_SG_FASTCOM_MISSING_MSG, name=fullname)
        return None


if not any(type(finder).__name__ == "_SGFastComMissingFinder" for finder in sys.meta_path):
    sys.meta_path.append(_SGFastComMissingFinder())


def _legacy_real_name(name: str):
    """Map a legacy SG_* module leaf to its real leaf (SG_logger is not renamed)."""
    if name == "SG_logger":
        return "SG_logger"
    if name == "SG_Rx_buffer":
        return "Rx_buffers"
    if name.startswith("SG_Rx_"):
        return "Rx_" + name[6:]
    if name.startswith("SG_"):
        return "Rx_" + name[3:]
    return None


def __getattr__(name):
    if name == "Rx_Pro":
        import importlib
        return importlib.import_module("Rx_API.Rx_Pro")
    real = _legacy_real_name(name)
    if real is not None:
        import importlib
        module = importlib.import_module(f"Rx_API.{real}")
        sys.modules.setdefault(f"SG_API.{name}", module)
        return module
    raise AttributeError(f"module 'Rx_API' has no attribute {name!r}")


from .Rx_main import *
from .Rx_simulator import *
from .Rx_types import *
from .Rx_recorder import *

# --- Legacy SG_* aliases (SG_ names renamed to Rx_; SG_logger and SG_FastCom kept) ---
import importlib as _importlib
import importlib.machinery as _machinery

for _legacy, _real in (
    ("SG_main", "Rx_main"),
    ("SG_types", "Rx_types"),
    ("SG_simulator", "Rx_simulator"),
    ("SG_recorder", "Rx_recorder"),
):
    sys.modules.setdefault(f"SG_API.{_legacy}", sys.modules[f"Rx_API.{_real}"])
sys.modules.setdefault("SG_API", sys.modules[__name__])


class _LegacyAliasLoader:
    def __init__(self, module):
        self._module = module

    def create_module(self, spec):
        return self._module

    def exec_module(self, module):
        pass


class _LegacyAliasFinder:
    """`import SG_API.SG_<x>` -> Rx_API.Rx_<x>, returning the already-loaded module."""

    def find_spec(self, fullname, path=None, target=None):
        parts = fullname.split(".")
        if parts[0] != "SG_API" or len(parts) < 2:
            return None
        if parts[1] == "Rx_Pro" and len(parts) == 2:
            real_fullname = "Rx_API.Rx_Pro"
        elif parts[1] == "Rx_Pro" and len(parts) >= 3:
            real_leaf = _legacy_real_name(parts[2])
            if real_leaf is None:
                return None
            real_fullname = ".".join(["Rx_API", "Rx_Pro", real_leaf] + parts[3:])
        elif len(parts) == 2:
            real_leaf = _legacy_real_name(parts[1])
            if real_leaf is None:
                return None
            real_fullname = f"Rx_API.{real_leaf}"
        else:
            return None
        real_module = _importlib.import_module(real_fullname)
        sys.modules.setdefault(fullname, real_module)
        real_spec = real_module.__spec__
        is_package = real_spec is not None and real_spec.submodule_search_locations is not None
        spec = _machinery.ModuleSpec(
            fullname,
            _LegacyAliasLoader(real_module),
            origin=getattr(real_spec, "origin", None),
            is_package=is_package,
        )
        if is_package:
            spec.submodule_search_locations = real_spec.submodule_search_locations
        return spec


if not any(type(finder).__name__ == "_LegacyAliasFinder" for finder in sys.meta_path):
    sys.meta_path.append(_LegacyAliasFinder())
