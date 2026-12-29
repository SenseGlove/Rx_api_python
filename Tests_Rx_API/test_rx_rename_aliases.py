"""Recording metadata still uses the original linkage string values.

Also covers the legacy SG_* import aliases kept for existing developers.
There is no SG_API package on disk: importing Rx_API registers SG_API/SG_*
aliases (SG_main/SG_sim/SG_cb and friends) in sys.modules, and the logger
module keeps its SG_logger name (it is not Rx-specific).
"""

import subprocess
import sys

from Rx_API import Rx_types as Rx_T


def test_recording_linkage_value_unchanged():
    assert Rx_T.Exo_linkage_type.REMBRANDT_PROTO_05.value == "rembrandt_linkage_v05"
    assert Rx_T.DeviceType.REMBRANDT.value == "rembrandt"


def test_legacy_sg_imports_alias_rx_modules():
    from Rx_API import Rx_main, Rx_simulator, Rx_callback_manager

    from SG_API import SG_main, SG_types as SG_T

    assert SG_main is Rx_main
    assert SG_T is Rx_T
    assert SG_main.SG_sim is Rx_simulator
    assert SG_main.SG_cb is Rx_callback_manager


def test_legacy_sg_import_in_fresh_interpreter_after_rx_import():
    # No SG_API package on disk: Rx_API must be imported first in the process,
    # after which the legacy SG_* names resolve to the Rx modules.
    code = (
        "import Rx_API\n"
        "from SG_API import SG_main, SG_types as SG_T\n"
        "import SG_API.SG_Rx_buffer\n"
        "from SG_API.SG_logger import sg_logger\n"
        "assert SG_main.SG_sim is not None and SG_T.Hand.LEFT is not None\n"
        "print('legacy-ok')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr
    assert "legacy-ok" in result.stdout
