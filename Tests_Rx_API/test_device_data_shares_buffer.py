"""Device._data and buffer._data must be the same Rx_v1_data object."""

import time
import unittest

import numpy as np

import Rx_API.Rx_devices as Rx_devices
import Rx_API.Rx_types as Rx_T
from Rx_API import Rx_main
from Rx_API.Rx_buffers import clear_buffers, configure
from Rx_API.Rx_timer import get_us_since_epoch


def _device_info(nr_fingers=5, firmware="sim", offset=0):
    device_id = (int(time.time() * 1000) % 100000) + offset
    n = nr_fingers
    nf = 4
    if firmware == "1.0.0":
        fw = Rx_T.Version_type(1, 0, 0, ["factory"])
    else:
        fw = Rx_T.Version_type(0, 0, 0, ["sim"])
    return Rx_T.Device_Info(
        device_id=device_id,
        hand=Rx_T.Hand.LEFT,
        nr_fingers_tracking=n,
        nr_fingers_force=nf,
        firmware_version=fw,
        device_type=Rx_T.DeviceType.REMBRANDT,
        communication_type=Rx_T.Mode.UNIT_TEST,
        exo_linkage_types=[Rx_T.Exo_linkage_type.REMBRANDT_PROTO_05] * n,
        encoding_type=Rx_T.Encoding_type.REMBRANDT_v01,
        data_origin=Rx_T.Data_Origin.LIVE_TEST_SIM,
        hardware_version=fw,
        finger_hardware_versions=[fw] * n,
        finger_qc_versions=[fw] * n,
        affb_hardware_versions=[fw] * nf,
        exo_in_use_mask=(1 << n) - 1,
        affb_in_use_mask=(1 << nf) - 1,
        rx_version=Rx_T.RXVersion_type.R1,
    )


def _cpp_on_data_packet():
    fingers = [[100, 200, 300, 400, 500, 600, 700, 800, 10 + i] for i in range(5)]
    return fingers + [
        [1, 0, 0, 0, 0, 0],
        [365, 0, 0, 0, 0],
        [16384, 0, 0, 0],
        [0, 0, 100],
        [0, 0, 0],
        [0, 0, 0],
        [100, 90],
        [1, 2, 3, 4, 5],
        [0, 0, 0, 1],
    ]


_BUFFER_BACKED_FIELDS = (
    "exo_angles_rad_raw",
    "exo_angles_rad_filtered",
    "exo_joints_poss",
    "exo_joint_rots",
    "forces_sensed",
    "fingertips_pos",
    "fingertips_rot",
    "perc_bents_abduction",
    "perc_bents_flexion",
)


def _clear_devices():
    for device_id in list(Rx_devices.get_deviceIds()):
        Rx_devices._remove_device(device_id)
    clear_buffers()
    configure(use_fastcom=False)


class TestDeviceDataSharesBuffer(unittest.TestCase):
    def setUp(self):
        _clear_devices()
        self.device_info = _device_info()
        Rx_devices._add_device(self.device_info)
        self.device = Rx_devices.get_rx_device(self.device_info.device_id)

    def tearDown(self):
        _clear_devices()

    def test_device_and_buffer_share_same_data_object(self):
        self.assertIs(self.device._data, self.device.buffer._data)
        self.assertIs(self.device.get_all_data(), self.device.buffer._data)

    def test_init_default_exo_poses_are_shared(self):
        self.assertIs(self.device._data.exo_joints_poss, self.device.buffer.get_exo_joints_poss())
        self.assertIs(self.device._data.exo_joint_rots, self.device.buffer.get_exo_joint_rots())

    def test_four_finger_device_uses_buffer_sized_arrays(self):
        _clear_devices()
        info = _device_info(nr_fingers=4, offset=20000)
        Rx_devices._add_device(info)
        device = Rx_devices.get_rx_device(info.device_id)
        self.assertEqual(len(device._data.exo_angles_rad_raw), 4)
        self.assertEqual(len(device._data.forces_sensed), 4)
        self.assertEqual(len(device._data.exo_joints_poss), 4)

    def test_update_keeps_buffer_backed_fields_identical(self):
        angles = np.zeros((5, 8), dtype=np.float64)
        angles[:, 7] = np.pi / 2
        self.device.buffer.set_exo_angles_rad_raw(angles)
        self.device.buffer.set_forces_sensed([10, 11, 12, 13, 14])
        self.device.update_data()

        for name in _BUFFER_BACKED_FIELDS:
            self.assertIs(
                getattr(self.device._data, name),
                getattr(self.device.buffer._data, name),
                msg=name,
            )

        np.testing.assert_allclose(self.device.get_forces_sensed(), [10, 11, 12, 13, 14])

    def test_incoming_imu_and_temps_are_visible_on_device(self):
        _clear_devices()
        info = _device_info(firmware="1.0.0", offset=30000)
        Rx_devices._add_device(info)
        device = Rx_devices.get_rx_device(info.device_id)

        self.assertTrue(device.buffer.update_incoming_data_raw(_cpp_on_data_packet()))

        imu = device.get_imu_data()
        self.assertAlmostEqual(imu.quaternion[0], 1.0, places=5)
        self.assertAlmostEqual(device.get_motor_temperatures()[0], 36.5, places=5)
        self.assertIs(device._data.imu_quaternian, device.buffer._data.imu_quaternian)
        self.assertIs(device._data.motor_temperature_data, device.buffer._data.motor_temperature_data)
        self.assertEqual(device._data.fps_data, [100, 90])
        self.assertEqual(device._data.system_error_mask, Rx_T.SystemError_type(1))

    def test_timestamp_is_retrievable_through_rx_main(self):
        _clear_devices()
        info = _device_info(firmware="1.0.0", offset=40000)
        Rx_devices._add_device(info)
        device = Rx_devices.get_rx_device(info.device_id)
        self.assertEqual(Rx_main.get_timestamp_us(info.device_id), -1)

        packet = _cpp_on_data_packet()
        packet[13] = [0x0001, 0x0203, 0x0405, 0x0607]
        self.assertTrue(device.buffer.update_incoming_data_raw(packet))

        self.assertEqual(Rx_main.get_timestamp_us(info.device_id), 0x0001020304050607)

    def test_timestamp_and_latency_are_minus_one_on_old_firmware(self):
        # setUp device has firmware 0.0.0; the packet does contain a timestamp
        self.assertTrue(self.device.buffer.update_incoming_data_raw(_cpp_on_data_packet()))
        self.assertEqual(Rx_main.get_timestamp_us(self.device_info.device_id), -1)
        self.assertEqual(Rx_main.get_latency_api_roundtrip_us(self.device_info.device_id), -1)

    def test_latency_api_roundtrip_is_retrievable_through_rx_main(self):
        _clear_devices()
        info = _device_info(firmware="1.0.0", offset=50000)
        Rx_devices._add_device(info)
        device = Rx_devices.get_rx_device(info.device_id)
        self.assertEqual(Rx_main.get_latency_api_roundtrip_us(info.device_id), -1)

        # Unix timestamp from 5 ms ago
        packet = _cpp_on_data_packet()
        sent_us = get_us_since_epoch() - 5000
        packet[13] = [(sent_us >> shift) & 0xFFFF for shift in (48, 32, 16, 0)]
        self.assertTrue(device.buffer.update_incoming_data_raw(packet))
        latency_us = Rx_main.get_latency_api_roundtrip_us(info.device_id)
        self.assertGreaterEqual(latency_us, 5000)
        self.assertLess(latency_us, 1_000_000)


if __name__ == "__main__":
    unittest.main()
