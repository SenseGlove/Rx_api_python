"""
Robot pinch mapper window: the right-side panel must be wide enough to show
Abd/Flex columns without clipping.
"""

import os
import sys
import unittest

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class TestRobotPinchMapperSidePanelWidth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from Rx_API import Rx_GUI as GUI

        cls.GUI = GUI
        cls.app = GUI.QApplication.instance() or GUI.QApplication([])

    def test_side_panel_is_wide_enough_for_pinch_gui_content(self):
        from Rx_API.Rx_robot_pinch_mapper import Robot_Pinch_Mapper

        gui = self.GUI.UI_Robot_Pinch_Mapper_Display()
        try:
            gui.show()
            gui.attach_mapper(Robot_Pinch_Mapper())
            self.app.processEvents()

            panel = gui.pinch_gui
            content_min_w = panel._content.minimumSizeHint().width()
            self.assertGreaterEqual(
                panel.width(),
                content_min_w,
                "pinch mapper side panel is narrower than its content "
                f"({panel.width()} < {content_min_w}); right-side controls clip",
            )
            self.assertEqual(
                panel._scroll.horizontalScrollBar().maximum(),
                0,
                "pinch mapper side panel content is wider than the viewport; right-side controls clip",
            )
        finally:
            gui.close()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
