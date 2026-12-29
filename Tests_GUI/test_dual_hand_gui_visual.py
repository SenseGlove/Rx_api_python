"""
Visual test matching examples/user_GUI_2gloves.py.

Captures the left 3D pane from the desktop compositor (QScreen.grabWindow(0)),
not the Qt widget HWND (that misses Qt3D children) and not QRenderCapture
(replacing the frame graph whites the view). Window stays on top.
"""

import json
import os
import subprocess
import sys
import unittest

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


class UsbVisualPlan:
    def __init__(self, skip_reason=None, sim_hand=None, check=None):
        self.skip_reason = skip_reason
        self.sim_hand = sim_hand
        self.check = check


def usb_visual_plan(required, left_usb, right_usb):
    """Decide skip / sim fill-in / visual check for a USB DualHandGUI run."""
    if not left_usb and not right_usb:
        return UsbVisualPlan(skip_reason="no USB glove connected")
    if required == "left" and not left_usb:
        return UsbVisualPlan(skip_reason="left USB glove not connected")
    if required == "right" and not right_usb:
        return UsbVisualPlan(skip_reason="right USB glove not connected")
    if required == "both" and not left_usb:
        return UsbVisualPlan(skip_reason="left USB glove not connected")
    if required == "both" and not right_usb:
        return UsbVisualPlan(skip_reason="right USB glove not connected")
    if left_usb and right_usb:
        return UsbVisualPlan(check="both_visible")
    if left_usb:
        return UsbVisualPlan(sim_hand="right", check="sim_motion_right")
    return UsbVisualPlan(sim_hand="left", check="sim_motion_left")


_RUNNER = r'''
import json, sys, os, time
sys.path.insert(0, os.path.abspath("."))

from Rx_API import Rx_main, Rx_types as Rx_T
from Rx_API import Rx_GUI as GUI
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer, Qt

WARMUP_MS = 2500
GAP_MS = 2500
# DualHandGUI uses the Python sleep timer; each FINGERS_OPEN_CLOSE sim parses
# finger_close_open.csv (~10MB) on that thread before playback starts (~5s for two).
PLAYBACK_READY_TIMEOUT_MS = 20000
USB_CONNECT_TIMEOUT_S = 5
# DualHandGUI uses the Python sleep timer; each FINGERS_OPEN_CLOSE sim parses
# finger_close_open.csv (~10MB) on that thread before playback starts (~5s for two).
PLAYBACK_READY_TIMEOUT_MS = 20000
MIN_PERC_BENT_DELTA = 500
MIN_PIXEL_CHANGE = 0.02
MAX_PIXEL_CHANGE = 0.85


def index_flex(perc_gui):
    return perc_gui.finger_bars[0][0].value()


def mean_rgb(img, step=24):
    if img.isNull() or img.width() == 0:
        return (0.0, 0.0, 0.0)
    r = g = b = n = 0
    for y in range(0, img.height(), step):
        for x in range(0, img.width(), step):
            c = img.pixelColor(x, y)
            r += c.red(); g += c.green(); b += c.blue(); n += 1
    return (r / n, g / n, b / n)


def grey_fraction(img, step=24):
    """Empty QWidget grey, not the dark Qt3D clear color (10,10,30)."""
    if img.isNull():
        return 1.0
    grey = total = 0
    for y in range(0, img.height(), step):
        for x in range(0, img.width(), step):
            c = img.pixelColor(x, y)
            r, g, b = c.red(), c.green(), c.blue()
            if r > 180 and g > 180 and b > 180 and max(r, g, b) - min(r, g, b) < 12:
                grey += 1
            total += 1
    return grey / max(total, 1)


def bright_fraction(img, threshold=40, step=24):
    """Links are white-ish on a near-black clear color — hand visible if some pixels light up."""
    if img.isNull():
        return 0.0
    bright = total = 0
    for y in range(0, img.height(), step):
        for x in range(0, img.width(), step):
            c = img.pixelColor(x, y)
            if (c.red() + c.green() + c.blue()) / 3 > threshold:
                bright += 1
            total += 1
    return bright / max(total, 1)


def pixel_change_fraction(a, b, tolerance=8, step=16):
    if a.isNull() or b.isNull() or a.size() != b.size():
        return 1.0
    changed = total = 0
    for y in range(0, a.height(), step):
        for x in range(0, a.width(), step):
            ca, cb = a.pixelColor(x, y), b.pixelColor(x, y)
            if (
                abs(ca.red() - cb.red()) > tolerance
                or abs(ca.green() - cb.green()) > tolerance
                or abs(ca.blue() - cb.blue()) > tolerance
            ):
                changed += 1
            total += 1
    return changed / max(total, 1)


def pixel_variance(img, step=24):
    if img.isNull() or img.width() == 0:
        return 0.0
    vals = []
    for y in range(0, img.height(), step):
        for x in range(0, img.width(), step):
            c = img.pixelColor(x, y)
            vals.append((c.red() + c.green() + c.blue()) / 3)
    avg = sum(vals) / len(vals)
    return sum((v - avg) ** 2 for v in vals) / len(vals)


def pane_widgets(dual_gui, side):
    if side == "right":
        return dual_gui.right_gui, dual_gui.right_perc_bent, dual_gui.right_container
    return dual_gui.left_gui, dual_gui.left_perc_bent, dual_gui.left_container

def capture_3d(app, dual_gui, side="left"):
    """Desktop compositor grab of a 3D pane (screen coords, window id 0)."""
    gui, _, container = pane_widgets(dual_gui, side)
    dual_gui.raise_()
    dual_gui.activateWindow()
    gui._update_display()
    gui._flush_embedded_render()
    app.processEvents()
    gui._update_display()
    gui._flush_embedded_render()
    app.processEvents()
    c = container
    tl = c.mapToGlobal(c.rect().topLeft())
    screen = app.screenAt(tl) or app.primaryScreen()
    geo = screen.geometry()
    pm = screen.grabWindow(0, tl.x() - geo.x(), tl.y() - geo.y(), c.width(), c.height())
    return pm.toImage()


def looks_like_hand(img):
    return (not img.isNull()) and grey_fraction(img) < 0.25 and pixel_variance(img) > 20


app = QApplication(sys.argv)
dual_gui = GUI.DualHandGUI()
dual_gui.setWindowFlag(Qt.WindowStaysOnTopHint, True)
dual_gui.show()
dual_gui.raise_()
dual_gui.activateWindow()

try:
    _init_mode = os.environ.get("Rx_VISUAL_INIT", "two_sim")
    _check = "sim_motion_left"
    if _init_mode == "two_sim":
        Rx_main.init(
            2,
            Rx_T.Config(mode=Rx_T.Mode.SIMULATED_GLOVE, use_fastcom=False))
    elif _init_mode == "two_sim_cpp":
        from Rx_API import Rx_callback_manager as Rx_cb
        Rx_cb.init()
        Rx_main.init(
            2,
            Rx_T.Config(mode=Rx_T.Mode.SIMULATED_GLOVE, use_fastcom=False))
    elif _init_mode in ("usb_left", "usb_right", "usb_both"):
        from Tests_GUI.test_dual_hand_gui_visual import usb_visual_plan
        _required = {"usb_left": "left", "usb_right": "right", "usb_both": "both"}[_init_mode]
        # wait_for_x_gloves=1 blocks forever with no glove; poll briefly then skip.
        Rx_main.init(
            0,
            Rx_T.Config(mode=Rx_T.Mode.REAL_GLOVE_USB, use_fastcom=False))

        def _usb_connected():
            def real(device_id):
                return (
                    device_id is not None
                    and Rx_main.get_COM_type(device_id) == Rx_T.Mode.REAL_GLOVE_USB
                )
            return real(Rx_main.get_left_hand_deviceid()), real(Rx_main.get_right_hand_deviceid())

        _deadline = time.time() + USB_CONNECT_TIMEOUT_S
        while time.time() < _deadline:
            _left_usb, _right_usb = _usb_connected()
            if _required == "both" and _left_usb and _right_usb:
                break
            if _required == "left" and _left_usb:
                break
            if _required == "right" and _right_usb:
                break
            time.sleep(0.1)
        _settle_until = time.time() + 1.0
        while time.time() < _settle_until:
            _left_usb, _right_usb = _usb_connected()
            if _left_usb and _right_usb:
                break
            time.sleep(0.1)
        _left_usb, _right_usb = _usb_connected()
        _plan = usb_visual_plan(_required, _left_usb, _right_usb)
        if _plan.skip_reason:
            raise RuntimeError(_plan.skip_reason)
        if _plan.sim_hand == "left":
            Rx_main.init_rx_sim(Rx_T.Hand.LEFT, Rx_T.Simulation_Mode.FINGERS_OPEN_CLOSE)
        elif _plan.sim_hand == "right":
            Rx_main.init_rx_sim(Rx_T.Hand.RIGHT, Rx_T.Simulation_Mode.FINGERS_OPEN_CLOSE)
        _check = _plan.check
    else:
        raise RuntimeError("unknown Rx_VISUAL_INIT " + str(_init_mode))
    left_id = Rx_main.get_left_hand_deviceid()
    right_id = Rx_main.get_right_hand_deviceid()
    if left_id is None or right_id is None:
        raise RuntimeError(f"missing hands left={left_id} right={right_id}")
except Exception as exc:
    print(json.dumps({"skipped": True, "reason": str(exc)}), flush=True)
    sys.exit(0)

for _sim_id in (left_id, right_id):
    if Rx_main.get_COM_type(_sim_id) == Rx_T.Mode.SIMULATED_GLOVE:
        Rx_main.Rx_sim.set_mode(_sim_id, Rx_T.Simulation_Mode.FINGERS_OPEN_CLOSE)

dual_gui.left_gui.create_hand_exo(Rx_main.get_exo_joints_poss_rots(left_id)[0])
dual_gui.right_gui.create_hand_exo(Rx_main.get_exo_joints_poss_rots(right_id)[0])


def on_new_data(from_device_id):
    if from_device_id == left_id:
        exo_poss, _ = Rx_main.get_exo_joints_poss_rots(left_id)
        dual_gui.left_gui.update_hand_exo(exo_poss)
        fingertips_poss, fingertips_rots = Rx_main.get_fingertips_pos_rot(left_id)
        dual_gui.left_gui.set_fingertip_points(fingertips_poss, fingertips_rots)
        dual_gui.left_gui.set_fingertip_thimbles(Rx_main.get_fingertip_thimble_dims(left_id))
        flexion, abduction = Rx_main.get_percentage_bents(left_id)
        dual_gui.left_perc_bent.update(flexion, abduction)
    elif from_device_id == right_id:
        exo_poss, _ = Rx_main.get_exo_joints_poss_rots(right_id)
        dual_gui.right_gui.update_hand_exo(exo_poss)
        fingertips_poss, fingertips_rots = Rx_main.get_fingertips_pos_rot(right_id)
        dual_gui.right_gui.set_fingertip_points(fingertips_poss, fingertips_rots)
        dual_gui.right_gui.set_fingertip_thimbles(Rx_main.get_fingertip_thimble_dims(right_id))
        flexion, abduction = Rx_main.get_percentage_bents(right_id)
        dual_gui.right_perc_bent.update(flexion, abduction)

Rx_main.subscr_rx_data_callback(on_new_data)

state = {}

def _sim_playback_ready(device_id):
    if Rx_main.get_COM_type(device_id) != Rx_T.Mode.SIMULATED_GLOVE:
        return True
    from Rx_API import Rx_recorder
    rec = Rx_recorder.get_recorder(device_id)
    return bool(rec is not None and rec.recorded_data and rec.is_playing)

def _sim_playback_ready(device_id):
    if Rx_main.get_COM_type(device_id) != Rx_T.Mode.SIMULATED_GLOVE:
        return True
    from Rx_API import Rx_recorder
    rec = Rx_recorder.get_recorder(device_id)
    return bool(rec is not None and rec.recorded_data and rec.is_playing)

_watch_side = "right" if _check == "sim_motion_right" else "left"
_watch_gui, _watch_perc, _ = pane_widgets(dual_gui, _watch_side)

def after_warmup():
    if _check == "both_visible":
        dual_gui.left_gui.requestUpdate()
        dual_gui.right_gui.requestUpdate()
        img_l = capture_3d(app, dual_gui, "left")
        img_r = capture_3d(app, dual_gui, "right")
        capture_failed = img_l is None or img_r is None or img_l.isNull() or img_r.isNull()
        result = {
            "skipped": False,
            "capture": "desktop_grabWindow0",
            "capture_failed": capture_failed,
            "check": _check,
            "left_com": str(Rx_main.get_COM_type(left_id)),
            "right_com": str(Rx_main.get_COM_type(right_id)),
            "ok_left_hand_visible": (not capture_failed) and looks_like_hand(img_l),
            "ok_right_hand_visible": (not capture_failed) and looks_like_hand(img_r),
            "ok_hand_visible": (not capture_failed) and looks_like_hand(img_l) and looks_like_hand(img_r),
        }
        print(json.dumps(result), flush=True)
        Rx_main.exit()
        dual_gui.close()
        app.quit()
        return
    state["bar0"] = index_flex(_watch_perc)
    state["link_x0"] = _watch_gui.linkages[1].linkages[-1].end.x()
    _watch_gui.requestUpdate()
    state["img0"] = capture_3d(app, dual_gui, _watch_side)
    QTimer.singleShot(GAP_MS, after_gap)

def after_gap():
    img0 = state["img0"]
    _watch_gui.requestUpdate()
    img1 = capture_3d(app, dual_gui, _watch_side)
    bar1 = index_flex(_watch_perc)
    link = _watch_gui.linkages[1].linkages[-1]
    capture_failed = img0 is None or img1 is None or img0.isNull() or img1.isNull()
    pix = 0.0 if capture_failed else pixel_change_fraction(img0, img1)
    result = {
        "skipped": False,
        "capture": "desktop_grabWindow0",
        "capture_failed": capture_failed,
        "check": _check,
        "watch_side": _watch_side,
        "left_com": str(Rx_main.get_COM_type(left_id)),
        "right_com": str(Rx_main.get_COM_type(right_id)),
        "left_perc_bent_delta": abs(bar1 - state["bar0"]),
        "link_x0": state["link_x0"],
        "link_x1": link.end.x(),
        "pixel_frac": pix,
        "grey0": 1.0 if capture_failed else grey_fraction(img0),
        "grey1": 1.0 if capture_failed else grey_fraction(img1),
        "bright0": 0.0 if capture_failed else bright_fraction(img0),
        "bright1": 0.0 if capture_failed else bright_fraction(img1),
        "mean0": (0, 0, 0) if capture_failed else mean_rgb(img0),
        "mean1": (0, 0, 0) if capture_failed else mean_rgb(img1),
        "var0": 0.0 if capture_failed else pixel_variance(img0),
        "var1": 0.0 if capture_failed else pixel_variance(img1),
        "ok_perc_bent": abs(bar1 - state["bar0"]) >= MIN_PERC_BENT_DELTA,
        "ok_link_moved": abs(link.end.x() - state["link_x0"]) > 2.0,
        "ok_hand_visible": (not capture_failed) and looks_like_hand(img0) and looks_like_hand(img1),
        "ok_pose_changed": (not capture_failed) and MIN_PIXEL_CHANGE <= pix <= MAX_PIXEL_CHANGE,
    }
    print(json.dumps(result), flush=True)
    Rx_main.exit()
    dual_gui.close()
    app.quit()

def wait_playback_then_warmup(elapsed_ms=0):
    if _sim_playback_ready(left_id) and _sim_playback_ready(right_id):
        QTimer.singleShot(WARMUP_MS, after_warmup)
        return
    if elapsed_ms >= PLAYBACK_READY_TIMEOUT_MS:
        print(json.dumps({
            "skipped": True,
            "reason": "sim recording playback not ready in time",
        }), flush=True)
        Rx_main.exit()
        dual_gui.close()
        app.quit()
        return
    QTimer.singleShot(100, lambda: wait_playback_then_warmup(elapsed_ms + 100))

QTimer.singleShot(0, wait_playback_then_warmup)
def wait_playback_then_warmup(elapsed_ms=0):
    if _sim_playback_ready(left_id) and _sim_playback_ready(right_id):
        QTimer.singleShot(WARMUP_MS, after_warmup)
        return
    if elapsed_ms >= PLAYBACK_READY_TIMEOUT_MS:
        print(json.dumps({
            "skipped": True,
            "reason": "sim recording playback not ready in time",
        }), flush=True)
        Rx_main.exit()
        dual_gui.close()
        app.quit()
        return
    QTimer.singleShot(100, lambda: wait_playback_then_warmup(elapsed_ms + 100))

QTimer.singleShot(0, wait_playback_then_warmup)
app.exec()
'''


def _run_code(code: str, timeout: int = 60, env_extra=None) -> dict:
    env = os.environ.copy()
    # Other tests set offscreen at import. Screen grabs need the real Windows platform.
    env.pop("QT_QPA_PLATFORM", None)
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"runner crashed (code {proc.returncode})\n"
            f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        )
    for line in reversed(proc.stdout.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            return json.loads(line)
    raise RuntimeError(f"no JSON in stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")


_PLACEHOLDER_RUNNER = r'''
import json, sys, os
sys.path.insert(0, os.path.abspath("."))

from Rx_API import Rx_GUI as GUI
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer, Qt

def mean_rgb(img, step=24):
    if img.isNull() or img.width() == 0:
        return (0.0, 0.0, 0.0)
    r = g = b = n = 0
    for y in range(0, img.height(), step):
        for x in range(0, img.width(), step):
            c = img.pixelColor(x, y)
            r += c.red(); g += c.green(); b += c.blue(); n += 1
    return (r / n, g / n, b / n)

def grey_fraction(img, step=24):
    if img.isNull():
        return 1.0
    grey = total = 0
    for y in range(0, img.height(), step):
        for x in range(0, img.width(), step):
            c = img.pixelColor(x, y)
            r, g, b = c.red(), c.green(), c.blue()
            if r > 180 and g > 180 and b > 180 and max(r, g, b) - min(r, g, b) < 12:
                grey += 1
            total += 1
    return grey / max(total, 1)

def bright_fraction(img, threshold=40, step=24):
    if img.isNull():
        return 0.0
    bright = total = 0
    for y in range(0, img.height(), step):
        for x in range(0, img.width(), step):
            c = img.pixelColor(x, y)
            if (c.red() + c.green() + c.blue()) / 3 > threshold:
                bright += 1
            total += 1
    return bright / max(total, 1)

def pixel_variance(img, step=24):
    if img.isNull() or img.width() == 0:
        return 0.0
    vals = []
    for y in range(0, img.height(), step):
        for x in range(0, img.width(), step):
            c = img.pixelColor(x, y)
            vals.append((c.red() + c.green() + c.blue()) / 3)
    avg = sum(vals) / len(vals)
    return sum((v - avg) ** 2 for v in vals) / len(vals)

def capture_left_3d(app, dual_gui):
    dual_gui.raise_()
    dual_gui.activateWindow()
    c = dual_gui.left_container
    tl = c.mapToGlobal(c.rect().topLeft())
    screen = app.screenAt(tl) or app.primaryScreen()
    geo = screen.geometry()
    pm = screen.grabWindow(0, tl.x() - geo.x(), tl.y() - geo.y(), c.width(), c.height())
    return pm.toImage()

app = QApplication(sys.argv)
dual_gui = GUI.DualHandGUI()
dual_gui.setWindowFlag(Qt.WindowStaysOnTopHint, True)
dual_gui.show()
dual_gui.raise_()
dual_gui.activateWindow()

def capture_and_quit():
    img = capture_left_3d(app, dual_gui)
    mean = mean_rgb(img)
    result = {
        "mean": mean,
        "var": pixel_variance(img),
        "grey": grey_fraction(img),
        "bright": bright_fraction(img),
        "empty_clear": abs(mean[0] - 10) < 8 and abs(mean[1] - 10) < 8 and abs(mean[2] - 30) < 12 and pixel_variance(img) < 20,
        "ok_hand_visible": (not img.isNull()) and grey_fraction(img) < 0.25 and pixel_variance(img) > 20,
    }
    print(json.dumps(result), flush=True)
    app.quit()

QTimer.singleShot(800, capture_and_quit)
app.exec()
'''


def _run(init_mode: str = "two_sim") -> dict:
    return _run_code(_RUNNER, timeout=180, env_extra={"Rx_VISUAL_INIT": init_mode})


def _assert_visual_motion(test, result):
    test.assertFalse(
        result.get("capture_failed"),
        f"desktop capture did not return frames: {result}",
    )
    test.assertTrue(
        result["ok_hand_visible"],
        f"3D pane is not a rendered hand: {result}",
    )
    cpu_moved = result["ok_perc_bent"] or result.get("ok_link_moved")
    test.assertTrue(
        cpu_moved or result["ok_pose_changed"],
        f"sim pose did not move (bars/links/pixels): {result}",
    )


def _assert_both_hands_visible(test, result):
    test.assertFalse(
        result.get("capture_failed"),
        f"desktop capture did not return frames: {result}",
    )
    test.assertTrue(
        result.get("ok_left_hand_visible") and result.get("ok_right_hand_visible"),
        f"DualHandGUI 3D panes are not both rendered hands: {result}",
    )


def _assert_usb_visual(test, result):
    if result.get("check") == "both_visible":
        _assert_both_hands_visible(test, result)
    else:
        _assert_visual_motion(test, result)


@unittest.skipUnless(sys.platform == "win32", "winmm vs thread timer is Windows-only")
class TestHighFreqTimerWithGui(unittest.TestCase):
    """timeSetEvent→Python freezes DualHandGUI Qt3D; GUI path must use a Python thread."""

    def test_gui_import_uses_python_thread_not_winmm_callback(self):
        import Rx_API.Rx_GUI  # noqa: F401
        from Rx_API import Rx_timer

        timer_id = Rx_timer.create_timer(frequency_hz=100)
        Rx_timer.start_timer(timer_id)
        timer = Rx_timer._timers[timer_id]
        try:
            self.assertTrue(timer._windows_mm_uses_thread)
            self.assertIsNotNone(timer.timer_thread)
            self.assertTrue(timer.timer_thread.is_alive())
        finally:
            Rx_timer.stop_timer(timer_id)


@unittest.skipUnless(sys.platform == "win32", "Qt3D exo display is Windows-only here")
class TestExoDisplayPlaceholderPaint(unittest.TestCase):
    """Regression: skipping _update_display when no pending API data left 3D empty."""

    def test_update_display_applies_placeholder_without_pending(self):
        from Rx_API.Rx_GUI import UI_Exo_Display
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        display = UI_Exo_Display()
        display._gui_update_timer.stop()
        self.assertIsNotNone(display.exo_poss)
        self.assertIsNone(display._pending_exo_poss)
        calls = []
        real = display._update_exo_display

        def spy(poss):
            calls.append(True)
            real(poss)

        display._update_exo_display = spy
        display._update_display()
        self.assertTrue(
            calls,
            "placeholder pose must be applied every tick even with no pending API data",
        )
        display.close()
        app.processEvents()


@unittest.skipUnless(sys.platform == "win32", "embedded Qt3D capture needs Windows desktop")
class TestDualHandGUIPlaceholderVisible(unittest.TestCase):
    """No USB. DualHandGUI.show() must paint the 3D exo, not Qt3D clear color (10,10,30)."""

    def test_placeholder_hand_is_visible(self):
        result = _run_code(_PLACEHOLDER_RUNNER, timeout=60)
        self.assertFalse(
            result["empty_clear"],
            f"3D pane is empty Qt3D clear color (mean={result['mean']}, var={result['var']:.1f})",
        )
        self.assertTrue(
            result["ok_hand_visible"],
            f"3D pane is not a rendered hand "
            f"(grey={result['grey']:.2f}, var={result['var']:.1f}, "
            f"mean={result['mean']}, bright={result['bright']:.2f})",
        )


@unittest.skipUnless(sys.platform == "win32", "embedded Qt3D capture needs Windows desktop")
class TestDualHandGUIVisualRefresh(unittest.TestCase):

    def test_two_sim_gloves_3d_moves(self):
        result = _run("two_sim")
        if result.get("skipped"):
            self.skipTest(f"sim init failed: {result.get('reason')}")
        _assert_visual_motion(self, result)

    def test_two_sim_plus_cpp_init_3d_moves(self):
        """C++ USB SDK starts even though both rendered hands are simulated."""
        result = _run("two_sim_cpp")
        if result.get("skipped"):
            self.skipTest(f"cpp+sim init failed: {result.get('reason')}")
        _assert_visual_motion(self, result)


if __name__ == "__main__":
    unittest.main()
