"""GUI visual tests live in Tests_GUI and run after the fast suites."""

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_dual_hand_gui_visual_lives_in_tests_gui():
    assert (REPO_ROOT / "Tests_GUI" / "test_dual_hand_gui_visual.py").is_file()
    assert not (REPO_ROOT / "Tests_Rx_API" / "test_dual_hand_gui_visual.py").exists()


def test_gui_suites_are_collected_last():
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "Tests_GUI",
            "Tests_with_Rx_USB_plugged_in",
            "Tests_Rx_API",
            "Rx_API/Rx_Pro/tests",
            "Tests_install_process",
            "--collect-only",
            "-q",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    nodeids = [
        line.strip()
        for line in result.stdout.splitlines()
        if "::" in line
    ]
    assert nodeids, "expected collected tests"

    def suite_of(nodeid: str) -> str:
        return nodeid.split("/", 1)[0]

    last_fast = max(
        i
        for i, nodeid in enumerate(nodeids)
        if suite_of(nodeid) not in ("Tests_GUI", "Tests_with_Rx_USB_plugged_in")
    )
    first_gui = min(
        i for i, nodeid in enumerate(nodeids) if suite_of(nodeid) == "Tests_GUI"
    )
    first_usb = min(
        i
        for i, nodeid in enumerate(nodeids)
        if suite_of(nodeid) == "Tests_with_Rx_USB_plugged_in"
    )
    assert first_gui > last_fast
    assert first_usb > first_gui
    assert all(
        suite_of(nodeid) in ("Tests_GUI", "Tests_with_Rx_USB_plugged_in")
        for nodeid in nodeids[first_gui:]
    )
