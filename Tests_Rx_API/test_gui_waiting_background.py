"""
Waiting-for-glove GUI must show opaque white (Windows), not transparent (Linux).
"""

import os
import sys
import unittest

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

# Headless-safe; skip Qt3D flush paint but clear-color / container setup still apply.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class TestGuiWaitingBackground(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from Rx_API import Rx_GUI as GUI

        cls.GUI = GUI
        cls.app = GUI.QApplication.instance() or GUI.QApplication([])

    def test_default_surface_format_has_no_alpha(self):
        from PySide6.QtGui import QSurfaceFormat

        # 0 = no alpha. Windows Qt often reports -1 ("default") for that same request.
        self.assertLessEqual(QSurfaceFormat.defaultFormat().alphaBufferSize(), 0)

    def test_side_panel_container_is_opaque_white(self):
        gui = self.GUI.UI_Exo_Display_With_SidePanel(embedded=True)
        try:
            self.assertTrue(gui.exo_container.autoFillBackground())
            bg = gui.exo_container.palette().color(gui.exo_container.backgroundRole())
            self.assertEqual((bg.red(), bg.green(), bg.blue(), bg.alpha()), (255, 255, 255, 255))
        finally:
            gui.close()
            self.app.processEvents()

    def test_show_waiting_background_sets_white_clear(self):
        display = self.GUI.UI_Exo_Display(create_steady_placeholder=False)
        try:
            display.show_waiting_background()
            c = display.defaultFrameGraph().clearColor()
            self.assertEqual((c.red(), c.green(), c.blue(), c.alpha()), (255, 255, 255, 255))
        finally:
            display.close()
            self.app.processEvents()

    def test_create_hand_exo_sets_dark_scene_clear(self):
        from Rx_API import Rx_exo_dimensions, Rx_types as Rx_T

        display = self.GUI.UI_Exo_Display(create_steady_placeholder=False)
        try:
            display.show_waiting_background()
            display.create_hand_exo(
                Rx_exo_dimensions.get_default_exo_poss_for_hand(
                    Rx_T.Hand.RIGHT, 5, [Rx_T.Exo_linkage_type.REMBRANDT_PROTO_05] * 5
                )
            )
            c = display.defaultFrameGraph().clearColor()
            self.assertEqual((c.red(), c.green(), c.blue()), (10, 10, 30))
            self.assertEqual(c.alpha(), 255)
        finally:
            display.close()
            self.app.processEvents()

    def test_update_display_accepts_ndarray_tracking_poses(self):
        import numpy as np
        from Rx_API import Rx_exo_dimensions, Rx_types as Rx_T

        display = self.GUI.UI_Exo_Display(create_steady_placeholder=False)
        try:
            exo_poss = np.ascontiguousarray(
                Rx_exo_dimensions.get_default_exo_poss_for_hand(
                    Rx_T.Hand.RIGHT, 5, [Rx_T.Exo_linkage_type.REMBRANDT_PROTO_05] * 5
                ),
                dtype=np.float64,
            )
            fingertips = np.ascontiguousarray(exo_poss[:, -1, :], dtype=np.float64)
            fingertip_rots = np.tile(np.array([1.0, 0.0, 0.0, 0.0]), (5, 1))
            display.create_hand_exo(exo_poss)
            display.update_hand_exo(exo_poss)
            display.set_fingertip_points(fingertips, fingertip_rots)
            errors = []
            from unittest.mock import patch

            with patch.object(
                self.GUI,
                "log_gui_exception",
                side_effect=lambda op, exc: errors.append((op, exc)),
            ):
                display._update_display()
            self.assertEqual(errors, [])
        finally:
            display.close()
            self.app.processEvents()

    def test_paint_all_waiting_backgrounds_finds_side_panel(self):
        gui = self.GUI.UI_Exo_Display_With_PercentageBent()
        try:
            gui.exo_display.defaultFrameGraph().setClearColor(self.GUI._SCENE_CLEAR_COLOR)
            self.GUI.paint_all_waiting_backgrounds()
            c = gui.exo_display.defaultFrameGraph().clearColor()
            self.assertEqual((c.red(), c.green(), c.blue(), c.alpha()), (255, 255, 255, 255))
        finally:
            gui.close()
            self.app.processEvents()


class TestInitWaitPumpsQtEvents(unittest.TestCase):
    def test_wait_loop_paints_waiting_background_when_gui_imported(self):
        """Rx_main.init wait must call paint_all_waiting_backgrounds when a GUI exists."""
        import Rx_API.Rx_GUI  # noqa: F401 — marks GUI as in use
        from unittest.mock import patch
        from Rx_API import Rx_main, Rx_callback_manager as Rx_cb

        calls = []

        def _fake_paint():
            calls.append(True)

        # One timed wait then a device appears.
        n = {"ids": []}

        def _ids():
            return n["ids"]

        def _wait(timeout=None):
            n["ids"] = [1]
            return True

        with patch.object(Rx_main, "get_device_ids", side_effect=_ids), patch.object(
            Rx_cb.device_connected_event, "wait", side_effect=_wait
        ), patch.object(Rx_cb.device_connected_event, "clear"), patch(
            "Rx_API.Rx_GUI.paint_all_waiting_backgrounds", _fake_paint
        ), patch.object(Rx_main, "Rx_buffers") as buf, patch.object(
            Rx_main.Rx_devices, "initiate_add_device_on_connection"
        ), patch.object(Rx_cb.on_high_freq_loop_callback_manager, "add"), patch.object(
            Rx_cb, "init_high_freq_timer"
        ):
            buf.configure = lambda **kwargs: None
            buf.setup_shared_memory = lambda: None
            # Avoid real USB / logging side effects beyond what we patched.
            with patch.object(Rx_main.sg_logger, "enable_file_logging"), patch.object(
                Rx_main.sg_logger, "set_console_level"
            ), patch.object(Rx_main.sg_logger, "log"), patch.object(
                Rx_main.sg_logger, "info"
            ):
                from Rx_API import Rx_types as Rx_T

                # Enter wait once (ids empty), then ids become [1].
                n["ids"] = []
                result = Rx_main.init(
                    1,
                    Rx_T.Config(mode=Rx_T.Mode.REAL_GLOVE_USB, use_fastcom=False))

        self.assertTrue(calls, "waiting-for-glove must paint opaque white backgrounds")
        self.assertEqual(result, [1])


class TestFastComImportAfterQt(unittest.TestCase):
    def test_fastcom_import_after_gui_does_not_access_violate(self):
        """Importing _sgfastcom after QApplication used to access-violate (Windows)."""
        try:
            from SG_FastCom._sgfastcom_cpp_libs import _sgfastcom  # noqa: F401
        except ImportError:
            self.skipTest("_sgfastcom not built")

        import subprocess

        code = (
            "import sys\n"
            "sys.path.insert(0, %r)\n"
            "import Rx_API\n"
            "from PySide6.QtWidgets import QApplication\n"
            "app = QApplication([])\n"
            "import SG_FastCom\n"
            "print('FASTCOM_AFTER_QT_OK')\n" % _REPO_ROOT
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=_REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(
            proc.returncode,
            0,
            "stdout:\n%s\nstderr:\n%s" % (proc.stdout, proc.stderr),
        )
        self.assertIn("FASTCOM_AFTER_QT_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
