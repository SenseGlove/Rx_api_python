"""Lock _perc_bent_calc flexion/abduction extraction and mapping."""

import math
import time
import unittest

import numpy as np

import Rx_API.Rx_devices as Rx_devices
import Rx_API.Rx_types as Rx_T
from Rx_API.Rx_buffers import clear_buffers, configure


def _device_info(hand, offset=0):
    device_id = (int(time.time() * 1000) % 100000) + offset
    fw = Rx_T.Version_type(0, 0, 0, ["sim"])
    n = 5
    nf = 4
    return Rx_T.Device_Info(
        device_id=device_id,
        hand=hand,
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
        rx_version=Rx_T.RXVersion_type.R2,
    )


def _clear_devices():
    for device_id in list(Rx_devices.get_deviceIds()):
        Rx_devices._remove_device(device_id)
    clear_buffers()
    configure(use_fastcom=False)


def _expected_flex(angles):
    out = []
    for row in angles:
        flexion_sum = float(np.sum(row[1:])) - math.pi / 2
        flexion_sum = Rx_devices.wrap_angle_to_perc_range(flexion_sum)
        out.append(0.0 if abs(flexion_sum) < 1e-7 else flexion_sum)
    return out


class TestPercBentCalc(unittest.TestCase):
    def setUp(self):
        _clear_devices()

    def tearDown(self):
        _clear_devices()

    def _device(self, hand, offset=0):
        info = _device_info(hand, offset=offset)
        Rx_devices._add_device(info)
        return Rx_devices.get_rx_device(info.device_id)

    def _calc(self, device, angles):
        device.buffer.set_exo_angles_rad_filtered(angles)
        device._perc_bent_calc()
        return device.get_fingertip_angles_local(), device.get_percentage_bents()

    def test_right_hand_keeps_splay_sign(self):
        device = self._device(Rx_T.Hand.RIGHT)
        angles = np.zeros((5, 8), dtype=np.float64)
        angles[:, 0] = [0.12, -0.05, 0.04, -0.02, 0.01]
        angles[:, 7] = math.pi / 2

        (flex, abd), (perc_flex, perc_abd) = self._calc(device, angles)

        np.testing.assert_allclose(abd, angles[:, 0])
        np.testing.assert_allclose(flex, _expected_flex(angles))
        self.assertEqual(len(perc_flex), 5)
        self.assertEqual(len(perc_abd), 5)
        self.assertTrue(all(isinstance(v, int) for v in perc_flex))
        self.assertTrue(all(isinstance(v, int) for v in perc_abd))

    def test_left_hand_negates_splay(self):
        device = self._device(Rx_T.Hand.LEFT, offset=11)
        angles = np.zeros((5, 8), dtype=np.float64)
        angles[:, 0] = [0.12, -0.05, 0.04, -0.02, 0.01]
        angles[:, 7] = math.pi / 2

        (_flex, abd), _perc = self._calc(device, angles)

        np.testing.assert_allclose(abd, -angles[:, 0])

    def test_tiny_angles_clamp_to_zero(self):
        device = self._device(Rx_T.Hand.RIGHT, offset=22)
        angles = np.zeros((5, 8), dtype=np.float64)
        angles[:, 0] = 1e-8
        angles[:, 7] = math.pi / 2 + 1e-8

        (flex, abd), _perc = self._calc(device, angles)

        np.testing.assert_array_equal(flex, [0.0, 0.0, 0.0, 0.0, 0.0])
        np.testing.assert_array_equal(abd, [0.0, 0.0, 0.0, 0.0, 0.0])

    def test_flexion_sums_joints_after_splay_and_wraps(self):
        device = self._device(Rx_T.Hand.RIGHT, offset=33)
        angles = np.array(
            [
                [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
                [0.0, 0.1, 0.2, 0.0, 0.0, 0.0, 0.0, math.pi / 2],
                [0.0, 2.0, 2.0, 2.0, 0.0, 0.0, 0.0, 0.0],
                [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
                [-0.2, -0.1, 0.0, 0.1, 0.2, 0.3, 0.4, 0.5],
            ],
            dtype=np.float64,
        )

        (flex, abd), (perc_flex, perc_abd) = self._calc(device, angles)

        np.testing.assert_allclose(flex, _expected_flex(angles))
        np.testing.assert_allclose(abd, angles[:, 0])
        self.assertTrue(all(0 <= v <= 10000 for v in perc_flex))
        self.assertTrue(all(0 <= v <= 10000 for v in perc_abd))


if __name__ == "__main__":
    unittest.main()
