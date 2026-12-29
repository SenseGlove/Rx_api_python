"""
Needs real Rx glove(s) plugged in.

Visual check matching examples/two_gloves_gui.py:
DualHandGUI shows the connected USB hand(s). A missing hand is filled with a sim.
Each test skips when its required USB glove is not connected.
"""

import sys
import unittest

from Tests_GUI.test_dual_hand_gui_visual import _assert_usb_visual, _run


@unittest.skipUnless(sys.platform == "win32", "embedded Qt3D capture needs Windows desktop")
class TestWithRxUsbPluggedIn(unittest.TestCase):
    def _run_usb(self, init_mode):
        result = _run(init_mode)
        if result.get("skipped"):
            self.skipTest(result.get("reason"))
        _assert_usb_visual(self, result)

    def test_with_left_Rx_USB_plugged_in(self):
        self._run_usb("usb_left")

    def test_with_right_Rx_USB_plugged_in(self):
        self._run_usb("usb_right")

    def test_with_both_Rx_USB_plugged_in(self):
        self._run_usb("usb_both")


if __name__ == "__main__":
    unittest.main()
