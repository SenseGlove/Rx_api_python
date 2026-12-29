"""Rx_T.Config is the init config object; wait stays a separate init argument."""

import inspect
from dataclasses import fields

import pytest

from Rx_API import Rx_callback_manager as Rx_cb
from Rx_API import Rx_devices
from Rx_API import Rx_main
from Rx_API import Rx_buffers
from Rx_API import Rx_simulator as Rx_sim
from Rx_API import Rx_timer
from Rx_API import Rx_types as Rx_T


def _device_info(device_id, rx_version):
    fw = Rx_T.Version_type(0, 0, 0, ["sim"])
    return Rx_T.Device_Info(
        device_id=device_id,
        hand=Rx_T.Hand.RIGHT,
        nr_fingers_tracking=5,
        nr_fingers_force=4,
        firmware_version=fw,
        device_type=Rx_T.DeviceType.REMBRANDT,
        communication_type=Rx_T.Mode.SIMULATED_GLOVE,
        exo_linkage_types=[Rx_T.Exo_linkage_type.REMBRANDT_PROTO_04] * 5,
        encoding_type=Rx_T.Encoding_type.REMBRANDT_v01,
        data_origin=Rx_T.Data_Origin.LIVE_TEST_SIM,
        hardware_version=fw,
        finger_hardware_versions=[fw] * 5,
        finger_qc_versions=[fw] * 5,
        affb_hardware_versions=[fw] * 4,
        exo_in_use_mask=0b00011111,
        affb_in_use_mask=0b00001111,
        rx_version=rx_version,
    )


def _sim_config(**kwargs):
    kwargs.setdefault("mode", Rx_T.Mode.SIMULATED_GLOVE)
    kwargs.setdefault("use_fastcom", False)
    return Rx_T.Config(**kwargs)


def _init(settings):
    Rx_main.init(0, settings)
    Rx_timer.stop_timer(Rx_cb._high_freq_timer_id)


@pytest.fixture(autouse=True)
def _cleanup():
    yield
    Rx_timer.stop_timer(Rx_cb._high_freq_timer_id)
    Rx_main.exit()


def test_init_takes_wait_and_settings():
    params = list(inspect.signature(Rx_main.init).parameters)
    assert params == ["wait_for_x_gloves", "settings"]


def test_config_defaults():
    settings = Rx_T.Config()
    assert not hasattr(settings, "wait_for_x_gloves")
    assert not hasattr(Rx_T, "Init_settings")
    assert settings.mode is Rx_T.Mode.REAL_GLOVE_USB
    assert settings.simulation_mode is Rx_T.Simulation_Mode.FINGERS_OPEN_CLOSE
    assert settings.use_fastcom is False
    assert settings.filter_type == Rx_T.Filter_type.AUTO
    assert settings.smoothing_EWMA == 0.25
    assert settings.rx_pro_hand_skeleton is False


def test_config_docstring_lists_params_and_init_examples():
    doc = Rx_T.Config.__doc__
    assert doc is not None
    assert "**Params:**" in doc
    assert "**Examples:**" in doc
    for field in fields(Rx_T.Config):
        assert field.name in doc
    assert "Rx_main.init(" in doc
    assert "Rx_T.Config(" in doc


def test_simulation_mode_lives_on_sg_types():
    settings = Rx_T.Config(simulation_mode=Rx_T.Simulation_Mode.STEADY_MODE)
    assert settings.simulation_mode is Rx_T.Simulation_Mode.STEADY_MODE
    assert not hasattr(Rx_sim, "Simulation_Mode")


def test_init_applies_simulation_mode_from_settings():
    device_ids = Rx_main.init(
        1,
        _sim_config(simulation_mode=Rx_T.Simulation_Mode.STEADY_MODE),
    )
    Rx_timer.stop_timer(Rx_cb._high_freq_timer_id)
    assert Rx_sim.get_sim(device_ids[0]).mode is Rx_T.Simulation_Mode.STEADY_MODE


def test_init_default_simulation_mode_is_fingers_open_close():
    device_ids = Rx_main.init(1, _sim_config())
    Rx_timer.stop_timer(Rx_cb._high_freq_timer_id)
    assert Rx_sim.get_sim(device_ids[0]).mode is Rx_T.Simulation_Mode.FINGERS_OPEN_CLOSE


def test_omitted_settings_fastcom_on_and_r1_filter_auto():
    device_ids = Rx_main.init(1, _sim_config())
    Rx_timer.stop_timer(Rx_cb._high_freq_timer_id)
    assert Rx_buffers.is_fastcom_enabled() is False
    device = Rx_devices.get_rx_device(device_ids[0])
    assert device.filter_type == Rx_T.Filter_type.SUSPICION
    assert device.exo_angles_filter.final_smoothing_EWMA == 0.25


def test_auto_filter_chooses_off_for_r2():
    _init(_sim_config())
    info = _device_info(42, Rx_T.RXVersion_type.R2)
    Rx_sim.create_glove_sim_device(info, Rx_T.Simulation_Mode.STEADY_MODE)
    device = Rx_devices.get_rx_device(42)
    assert device.filter_type == Rx_T.Filter_type.OFF


def test_explicit_filter_overrides_r1_and_r2():
    _init(
        _sim_config(
            filter_type=Rx_T.Filter_type.OFF,
            smoothing_EWMA=0.0,
        )
    )
    r1 = _device_info(41, Rx_T.RXVersion_type.R1)
    r2 = _device_info(42, Rx_T.RXVersion_type.R2)
    Rx_sim.create_glove_sim_device(r1, Rx_T.Simulation_Mode.STEADY_MODE)
    Rx_sim.create_glove_sim_device(r2, Rx_T.Simulation_Mode.STEADY_MODE)
    assert Rx_devices.get_rx_device(41).filter_type == Rx_T.Filter_type.OFF
    assert Rx_devices.get_rx_device(42).filter_type == Rx_T.Filter_type.OFF
    assert Rx_devices.get_rx_device(41).exo_angles_filter.final_smoothing_EWMA == 0.0


def test_explicit_suspicion_overrides_r2():
    _init(_sim_config(filter_type=Rx_T.Filter_type.SUSPICION))
    info = _device_info(42, Rx_T.RXVersion_type.R2)
    Rx_sim.create_glove_sim_device(info, Rx_T.Simulation_Mode.STEADY_MODE)
    assert Rx_devices.get_rx_device(42).filter_type == Rx_T.Filter_type.SUSPICION


def test_init_uses_com_type_from_config():
    device_ids = Rx_main.init(1, _sim_config())
    Rx_timer.stop_timer(Rx_cb._high_freq_timer_id)
    assert Rx_main.get_COM_type(device_ids[0]) == Rx_T.Mode.SIMULATED_GLOVE
