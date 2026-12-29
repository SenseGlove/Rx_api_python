"""
Assert final vibro/force payloads from RX diagnostics UI controls,
as last args to Rx_main.set_raw_vibro_data / set_force_goals (pre-glove).
"""

from __future__ import annotations

import copy

import pytest

from Rx_API import Rx_types as Rx_T
from PySide6.QtGui import QWindow
from PySide6.QtWidgets import QApplication
from Rx_API.diagnostics import rx_diagnostics_classes as mod


HAND_ID = 76
NR_FORCE_FINGERS = 5
VIBRO_MOTOR_COUNT = 8
TEST_VIBRO_PATTERN = [0b10, 127, 1, 4, 0, 127]
NO_VIBRO_PATTERN = [0, 0, 0]
VIBRO_BUTTON_NAMES = [
    "Thumb",
    "Index",
    "Middle",
    "Ring",
    "Pinky",
    "Palm 01",
    "Palm 02",
    "Palm 03",
]
FINGER_SLIDER_NAMES = ["Thumb", "Index", "Middle", "Ring", "Pinky"]


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    return app


@pytest.fixture
def diagnostics_window(qapp, monkeypatch):
    vibro_sent = []
    force_sent = []

    monkeypatch.setattr(mod.SGGUI, "UI_Exo_Display", QWindow)
    monkeypatch.setattr(
        mod.Rx_main,
        "set_raw_vibro_data",
        lambda device_id, vibro_data: vibro_sent.append(
            (device_id, copy.deepcopy(list(vibro_data)))
        ),
    )
    monkeypatch.setattr(
        mod.Rx_main,
        "set_force_goals",
        lambda device_id, force_goals: force_sent.append(
            (device_id, copy.deepcopy(list(force_goals)))
        ),
    )
    monkeypatch.setattr(
        mod.Rx_main,
        "get_forces_sensed",
        lambda device_id: [0] * NR_FORCE_FINGERS,
    )

    window = mod.Rx_Diagnostics_Window()
    window.hand_id = HAND_ID
    window.active_forces = [0.0] * NR_FORCE_FINGERS
    window.diagnostic_gui.update_for_device(
        Rx_T.Device_Info(
            HAND_ID,
            hand=Rx_T.Hand.RIGHT,
            nr_fingers_tracking=5,
            nr_fingers_force=NR_FORCE_FINGERS,
            firmware_version="0.0.0-test",
            device_type=Rx_T.DeviceType.REMBRANDT,
            communication_type=Rx_T.Mode.UNIT_TEST,
            exo_linkage_types=[Rx_T.Exo_linkage_type.REMBRANDT_PROTO_04, Rx_T.Exo_linkage_type.REMBRANDT_PROTO_04, Rx_T.Exo_linkage_type.REMBRANDT_PROTO_04, Rx_T.Exo_linkage_type.REMBRANDT_PROTO_04, Rx_T.Exo_linkage_type.REMBRANDT_PROTO_04],
            encoding_type=Rx_T.Encoding_type.REMBRANDT_v01,
            data_origin=Rx_T.Data_Origin.LIVE_TEST_SIM,
            hardware_version=Rx_T.Version_type(0, 0, 0, ["test"]),
            finger_hardware_versions=[Rx_T.Version_type(0, 0, 0, ["test"]), Rx_T.Version_type(0, 0, 0, ["test"]), Rx_T.Version_type(0, 0, 0, ["test"]), Rx_T.Version_type(0, 0, 0, ["test"]), Rx_T.Version_type(0, 0, 0, ["test"])],
            finger_qc_versions=[Rx_T.Version_type(0, 0, 0, ["test"]), Rx_T.Version_type(0, 0, 0, ["test"]), Rx_T.Version_type(0, 0, 0, ["test"]), Rx_T.Version_type(0, 0, 0, ["test"]), Rx_T.Version_type(0, 0, 0, ["test"])],
            affb_hardware_versions=[Rx_T.Version_type(0, 0, 0, ["test"]), Rx_T.Version_type(0, 0, 0, ["test"]), Rx_T.Version_type(0, 0, 0, ["test"]), Rx_T.Version_type(0, 0, 0, ["test"]), Rx_T.Version_type(0, 0, 0, ["test"])],
            exo_in_use_mask=0b00011111,
            affb_in_use_mask=0b00001111,
            rx_version=Rx_T.RXVersion_type.R1,
        )
    )

    window._vibro_sent = vibro_sent
    window._force_sent = force_sent
    return window


def _last_vibro(window):
    assert window._vibro_sent, "expected set_raw_vibro_data to be called"
    return window._vibro_sent[-1]


def _last_force(window):
    assert window._force_sent, "expected set_force_goals to be called"
    return window._force_sent[-1]


def _flush_forces(window):
    """Same path as the diagnostics QTimer: slider values → set_force_goals."""
    window.on_gui_update(HAND_ID, 0.04)


def _expected_vibro(active_index):
    payload = [list(NO_VIBRO_PATTERN) for _ in range(VIBRO_MOTOR_COUNT)]
    payload[active_index] = list(TEST_VIBRO_PATTERN)
    return payload


@pytest.mark.parametrize("motor_index", range(VIBRO_MOTOR_COUNT), ids=VIBRO_BUTTON_NAMES)
def test_each_vibro_button_sends_only_that_motor(diagnostics_window, motor_index):
    window = diagnostics_window
    window.diagnostic_gui.get_vibro_button_click(motor_index).emit()

    device_id, vibro = _last_vibro(window)
    assert device_id == HAND_ID
    assert vibro == _expected_vibro(motor_index), (
        f"{VIBRO_BUTTON_NAMES[motor_index]} vibro payload mismatch:\n"
        f"  got={vibro}\n"
        f"  expected={_expected_vibro(motor_index)}"
    )


@pytest.mark.parametrize("finger_index", range(NR_FORCE_FINGERS), ids=FINGER_SLIDER_NAMES)
def test_each_finger_slider_sends_that_finger_force(diagnostics_window, finger_index):
    window = diagnostics_window
    force_mn = 2500 * (finger_index + 1)
    window.diagnostic_gui.affb_sliders[finger_index].setValue(force_mn)
    _flush_forces(window)

    expected = [0] * NR_FORCE_FINGERS
    expected[finger_index] = force_mn

    device_id, forces = _last_force(window)
    assert device_id == HAND_ID
    assert forces == expected, (
        f"{FINGER_SLIDER_NAMES[finger_index]} slider payload mismatch:\n"
        f"  got={forces}\n"
        f"  expected={expected}"
    )


def test_global_affb_slider_sends_all_fingers(diagnostics_window):
    window = diagnostics_window
    window.diagnostic_gui.affb_global_slider.setValue(12345)
    _flush_forces(window)

    device_id, forces = _last_force(window)
    assert device_id == HAND_ID
    assert forces == [12345] * NR_FORCE_FINGERS


def test_affb_toggle_sends_max_then_min(diagnostics_window):
    window = diagnostics_window

    window.diagnostic_gui.affb_toggle_button.click()
    _flush_forces(window)
    device_id, forces = _last_force(window)
    assert device_id == HAND_ID
    assert forces == [mod.Diagnostics_Side_GUI.AFFB_MAX_FORCE_MN] * NR_FORCE_FINGERS

    window.diagnostic_gui.affb_toggle_button.click()
    _flush_forces(window)
    device_id, forces = _last_force(window)
    assert device_id == HAND_ID
    assert forces == [mod.Diagnostics_Side_GUI.AFFB_MIN_FORCE_MN] * NR_FORCE_FINGERS


def test_sine_wave_toggle_sends_zero_forces(diagnostics_window):
    window = diagnostics_window
    window.diagnostic_gui.affb_sliders[0].setValue(9000)

    window.diagnostic_gui.sine_wave_button.click()
    device_id, forces = _last_force(window)
    assert device_id == HAND_ID
    assert forces == [0] * NR_FORCE_FINGERS
    assert window.sine_wave_active is True
    assert window.diagnostic_gui.affb_sliders[0].isEnabled() is False

    window.diagnostic_gui.sine_wave_button.click()
    device_id, forces = _last_force(window)
    assert device_id == HAND_ID
    assert forces == [0] * NR_FORCE_FINGERS
    assert window.sine_wave_active is False
    assert window.diagnostic_gui.affb_sliders[0].isEnabled() is True


def test_vibro_button_clicked_accepts_zero_args(diagnostics_window):
    """Regression: non-checkable QPushButton.clicked can emit with 0 args."""
    window = diagnostics_window
    window.diagnostic_gui.get_vibro_button_click(0).emit()
    _, vibro = _last_vibro(window)
    assert vibro == _expected_vibro(0)
