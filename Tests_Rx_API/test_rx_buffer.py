"""
Unit tests for Rx_buffer (in-memory) and Rx_FastCom_buffer (write-through SHM).
"""

import unittest
import sys
import time
import numpy as np

import Rx_API.Rx_types as Rx_T
from Rx_API import Rx_buffers
from Rx_API.Rx_buffers import Rx_buffer, create_buffer, configure, clear_buffers


SAMPLE_ROWS_5F = np.array(
    [
        [100, 200, 300, 400, 500, 600, 700, 800, 10],
        [110, 210, 310, 410, 510, 610, 710, 810, 11],
        [120, 220, 320, 420, 520, 620, 720, 820, 12],
        [130, 230, 330, 430, 530, 630, 730, 830, 13],
        [140, 240, 340, 440, 540, 640, 740, 840, 14],
    ],
    dtype=np.float64,
)


def _has_sgfastcom_native() -> bool:
    try:
        from SG_FastCom._sgfastcom_cpp_libs import _sgfastcom  # noqa: F401
        return True
    except ImportError:
        return False


def _unique_device_info(hand=Rx_T.Hand.LEFT, nr_fingers=5, offset=0):
    """Local Device_Info factory — avoids importing FastCom via test_shared_memory."""
    device_id = (int(time.time() * 1000) % 100000) + offset
    n = nr_fingers
    nf = 4
    sim_v = Rx_T.Version_type(0, 0, 0, ["sim"])
    return Rx_T.Device_Info(
        device_id=device_id,
        hand=hand,
        nr_fingers_tracking=n,
        nr_fingers_force=nf,
        firmware_version=sim_v,
        device_type=Rx_T.DeviceType.REMBRANDT,
        communication_type=Rx_T.Mode.UNIT_TEST,
        exo_linkage_types=[Rx_T.Exo_linkage_type.REMBRANDT_PROTO_05] * n,
        encoding_type=Rx_T.Encoding_type.REMBRANDT_v01,
        data_origin=Rx_T.Data_Origin.CPP_SDK,
        hardware_version=sim_v,
        finger_hardware_versions=[sim_v] * n,
        finger_qc_versions=[sim_v] * n,
        affb_hardware_versions=[sim_v] * nf,
        exo_in_use_mask=(1 << n) - 1,
        affb_in_use_mask=(1 << nf) - 1,
        rx_version=Rx_T.RXVersion_type.R1,
    )


def _cpp_on_data_packet(finger_rows):
    """Live C++ OnDataReceived layout (firmware >= 1.0.0): 5 finger rows of 9, then jagged diagnostics.

    np.asarray on the whole packet raises ValueError (inhomogeneous). Callers must slice the
    finger block before converting to an array.
    """
    fingers = [list(map(int, row)) for row in finger_rows]
    while len(fingers) < 5:
        fingers.append([0, 0, 0, 0, 0, 0, 0, 0, 0])
    return fingers + [
        [1, 0, 0, 0, 0, 0],  # system + finger error masks
        [365, 0, 0, 0, 0],  # motor temps, raw (36.5 C on finger 0)
        [16384, 0, 0, 0],  # imu quaternion
        [0, 0, 100],  # gravity
        [0, 0, 0],  # linear acceleration
        [0, 0, 0],  # euler
        [100, 90],  # fps
        [1, 2, 3, 4, 5],  # internal timestamps
        [0, 0, 0, 1],  # realtime u64 parts
    ]


def _assert_nested_almost_equal(test, got, expected, places=5):
    test.assertEqual(len(got), len(expected))
    for i in range(len(expected)):
        if hasattr(expected[i], "__len__") and not isinstance(expected[i], (str, bytes)):
            _assert_nested_almost_equal(test, got[i], expected[i], places)
        else:
            if isinstance(expected[i], float) or isinstance(got[i], float):
                test.assertAlmostEqual(float(got[i]), float(expected[i]), places=places)
            else:
                test.assertEqual(got[i], expected[i])


class TestR1BufferLocal(unittest.TestCase):
    """In-memory buffer: no FastCom import / SHM."""

    def setUp(self):
        clear_buffers()
        configure(use_fastcom=False)
        self.device_info = _unique_device_info()
        self.buffer = create_buffer(self.device_info)

    def tearDown(self):
        clear_buffers()
        configure(use_fastcom=False)

    def test_factory_returns_base_buffer(self):
        self.assertIsInstance(self.buffer, Rx_buffer)
        self.assertFalse(Rx_buffers.is_fastcom_enabled())
        self.assertIsNone(self.buffer.get_force_goals())

    def test_no_fastcom_buffer_module_loaded_on_create(self):
        clear_buffers()
        sys.modules.pop("Rx_API.Rx_fastcom_buffer", None)
        configure(use_fastcom=False)
        create_buffer(_unique_device_info(offset=50000))
        self.assertNotIn("Rx_API.Rx_fastcom_buffer", sys.modules)

    def test_initialization(self):
        self.assertEqual(self.buffer.device_id, self.device_info.device_id)
        self.assertEqual(self.buffer.device_info.hand, Rx_T.Hand.LEFT)
        self.assertEqual(self.buffer.device_info.nr_fingers_tracking, 5)
        self.assertIsNotNone(self.buffer._data)

    def test_update_incoming_data_raw_5_fingers(self):
        # Finger block alone is rectangular (N, 9). Live USB packets are not — see cpp packet test.
        self.assertEqual(SAMPLE_ROWS_5F.shape, (5, 9))
        self.assertTrue(self.buffer.update_incoming_data_raw(SAMPLE_ROWS_5F))

        exo_angles = self.buffer.get_exo_angles_rad_raw()
        self.assertEqual(len(exo_angles), 5)
        self.assertEqual(len(exo_angles[0]), 8)

        forces = self.buffer.get_forces_sensed()
        self.assertEqual(len(forces), 5)
        self.assertAlmostEqual(forces[0], 10.0, places=5)
        self.assertAlmostEqual(forces[4], 14.0, places=5)

    def test_update_incoming_data_raw_nested_list_5_fingers(self):
        # Live C++ packets are nested Python lists; halls/forces must parse without a NumPy copy.
        rows = [list(map(int, row)) for row in SAMPLE_ROWS_5F]
        self.assertTrue(self.buffer.update_incoming_data_raw(rows))
        forces = self.buffer.get_forces_sensed()
        self.assertEqual(forces, [10, 11, 12, 13, 14])
        self.assertEqual(len(self.buffer.get_exo_angles_rad_raw()), 5)

    def test_update_incoming_data_raw_4_fingers(self):
        clear_buffers()
        device_info_4 = _unique_device_info(hand=Rx_T.Hand.RIGHT, nr_fingers=4, offset=10000)
        buffer_4 = create_buffer(device_info_4)
        raw_data = SAMPLE_ROWS_5F[:4]
        self.assertEqual(raw_data.shape, (4, 9))
        self.assertTrue(buffer_4.update_incoming_data_raw(raw_data))
        self.assertEqual(len(buffer_4.get_exo_angles_rad_raw()), 4)
        self.assertEqual(len(buffer_4.get_forces_sensed()), 4)

        # 4-finger devices may still send 5 finger slots; keep the first 4.
        five_slots = [list(map(int, row)) for row in SAMPLE_ROWS_5F]
        self.assertTrue(buffer_4.update_incoming_data_raw(five_slots))
        self.assertEqual(list(buffer_4.get_forces_sensed()), [10, 11, 12, 13])

    def test_update_incoming_data_raw_cpp_jagged_packet(self):
        """Firmware >= 1.0.0 sends a 14-row jagged list. np.asarray(packet) must fail; parse must succeed."""
        packet = _cpp_on_data_packet(SAMPLE_ROWS_5F)
        self.assertEqual(len(packet), 14)
        with self.assertRaises(ValueError):
            np.asarray(packet)

        clear_buffers()
        info = _unique_device_info(offset=11000)
        info.firmware_version = Rx_T.Version_type(1, 0, 0, ["factory"])
        buf = create_buffer(info)

        self.assertTrue(buf.update_incoming_data_raw(packet))
        forces = buf.get_forces_sensed()
        self.assertAlmostEqual(forces[0], 10.0, places=5)
        self.assertAlmostEqual(forces[4], 14.0, places=5)
        self.assertAlmostEqual(buf._data.motor_temperature_data[0], 36.5, places=5)
        self.assertEqual(buf._data.system_error_mask, Rx_T.SystemError_type(1))
        self.assertEqual(buf._data.fps_data, [100, 90])
        self.assertEqual(buf._data.timestamp_tracking, 1)
        self.assertAlmostEqual(buf._data.imu_quaternian[0], 1.0, places=5)

    def test_update_incoming_data_raw_rejects_packed_1x45(self):
        # Old FastCom packed layout must not be accepted (main C++ sends (N, 9)).
        packed = np.concatenate(
            [SAMPLE_ROWS_5F[:, :8].ravel(), SAMPLE_ROWS_5F[:, 8]]
        ).reshape(1, 45)
        self.assertFalse(self.buffer.update_incoming_data_raw(packed))

    def test_update_incoming_data_raw_invalid_shape(self):
        self.assertFalse(self.buffer.update_incoming_data_raw(np.ones((1, 40), dtype=np.float64)))
        self.assertFalse(self.buffer.update_incoming_data_raw(np.ones((5, 8), dtype=np.float64)))

    def test_all_tracking_fields_roundtrip(self):
        angles = [[0.1 * i + 0.01 * j for j in range(8)] for i in range(5)]
        filtered = [[0.2 * i + 0.02 * j for j in range(8)] for i in range(5)]
        joints_poss = [
            [[0.1 * i + 0.01 * j + 0.001 * k for k in range(3)] for j in range(9)]
            for i in range(5)
        ]
        joint_rots = [
            [[1.0, 0.1 * i + 0.01 * j, 0.2 * i + 0.02 * j, 0.3 * i + 0.03 * j] for j in range(9)]
            for i in range(5)
        ]
        forces = [1.5, 2.5, 3.5, 4.5, 5.5]
        fingertips_pos = [[0.1 * i, 0.2 * i, 0.3 * i] for i in range(5)]
        fingertips_rot = [[1.0, 0.1 * i, 0.2 * i, 0.3 * i] for i in range(5)]
        abd = [10, 20, 30, 40, 50]
        flex = [15, 25, 35, 45, 55]

        self.buffer.set_exo_angles_rad_raw(angles)
        self.buffer.set_exo_angles_rad_filtered(filtered)
        self.buffer.set_exo_joints_poss(joints_poss)
        self.buffer.set_exo_joint_rots(joint_rots)
        self.buffer.set_forces_sensed(forces)
        self.buffer.set_fingertips_pos(fingertips_pos)
        self.buffer.set_fingertips_rot(fingertips_rot)
        self.buffer.set_perc_bents_abduction(abd)
        self.buffer.set_perc_bents_flexion(flex)

        _assert_nested_almost_equal(self, self.buffer.get_exo_angles_rad_raw(), angles)
        _assert_nested_almost_equal(self, self.buffer.get_exo_angles_rad_filtered(), filtered)
        _assert_nested_almost_equal(self, self.buffer.get_exo_joints_poss(), joints_poss)
        _assert_nested_almost_equal(self, self.buffer.get_exo_joint_rots(), joint_rots)
        _assert_nested_almost_equal(self, self.buffer.get_forces_sensed(), forces)
        _assert_nested_almost_equal(self, self.buffer.get_fingertips_pos(), fingertips_pos)
        _assert_nested_almost_equal(self, self.buffer.get_fingertips_rot(), fingertips_rot)
        self.assertEqual(list(self.buffer.get_perc_bents_abduction()), abd)
        self.assertEqual(list(self.buffer.get_perc_bents_flexion()), flex)

        # Also stored on _data
        _assert_nested_almost_equal(self, self.buffer._data.exo_angles_rad_raw, angles)
        self.assertEqual(list(self.buffer._data.forces_sensed), forces)

    def test_tracking_store_is_contiguous_ndarray_and_indexable(self):
        angles = [[0.1 * i + 0.01 * j for j in range(8)] for i in range(5)]
        joints_poss = [
            [[0.1 * i + 0.01 * j + 0.001 * k for k in range(3)] for j in range(9)]
            for i in range(5)
        ]
        self.buffer.set_exo_angles_rad_raw(angles)
        self.buffer.set_exo_joints_poss(joints_poss)

        stored_angles = self.buffer.get_exo_angles_rad_raw()
        stored_joints = self.buffer.get_exo_joints_poss()
        self.assertIsInstance(stored_angles, np.ndarray)
        self.assertIsInstance(stored_joints, np.ndarray)
        self.assertTrue(stored_angles.flags["C_CONTIGUOUS"])
        self.assertTrue(stored_joints.flags["C_CONTIGUOUS"])
        self.assertEqual(stored_angles.shape, (5, 8))
        self.assertEqual(stored_joints.shape, (5, 9, 3))
        self.assertAlmostEqual(stored_angles[2][3], angles[2][3], places=5)
        self.assertAlmostEqual(stored_joints[1][4][2], joints_poss[1][4][2], places=5)


class TestFastComNativeRequiredWhenEnabled(unittest.TestCase):
    """use_fastcom=True must raise if the FastCom native module cannot be imported."""

    def setUp(self):
        clear_buffers()
        configure(use_fastcom=False)
        self._prev_fc = sys.modules.get("Rx_API.Rx_fastcom_buffer")

    def tearDown(self):
        clear_buffers()
        configure(use_fastcom=False)
        if self._prev_fc is None:
            sys.modules.pop("Rx_API.Rx_fastcom_buffer", None)
        else:
            sys.modules["Rx_API.Rx_fastcom_buffer"] = self._prev_fc

    def test_setup_shared_memory_raises_when_fastcom_import_fails(self):
        sys.modules.pop("Rx_API.Rx_fastcom_buffer", None)
        # Python raises ModuleNotFoundError (ImportError) when sys.modules[name] is None.
        sys.modules["Rx_API.Rx_fastcom_buffer"] = None

        configure(use_fastcom=True)
        with self.assertRaises(ImportError):
            Rx_buffers.setup_shared_memory()
        self.assertTrue(Rx_buffers.is_fastcom_enabled())

    def test_setup_shared_memory_raises_when_native_missing(self):
        if _has_sgfastcom_native():
            self.skipTest("_sgfastcom is built; cannot assert missing-native error")
        configure(use_fastcom=True)
        with self.assertRaises(ImportError):
            Rx_buffers.setup_shared_memory()


@unittest.skipUnless(_has_sgfastcom_native(), "_sgfastcom not built (compile FastCom pybind)")
class TestR1BufferFastCom(unittest.TestCase):
    """FastCom buffer: _data is source of truth; setters also write SHM."""

    def setUp(self):
        clear_buffers()
        configure(use_fastcom=True)
        Rx_buffers.setup_shared_memory()
        self.device_info = _unique_device_info(offset=20000)
        self.buffer = create_buffer(self.device_info)

    def tearDown(self):
        clear_buffers()
        configure(use_fastcom=False)

    def test_factory_returns_fastcom_buffer(self):
        from Rx_API.Rx_fastcom_buffer import Rx_FastCom_buffer
        self.assertIsInstance(self.buffer, Rx_FastCom_buffer)
        self.assertIsInstance(self.buffer, Rx_buffer)
        self.assertTrue(Rx_buffers.is_fastcom_enabled())
        self.assertIsNotNone(self.buffer.tracking_writer)
        self.assertIsNotNone(self.buffer.slot_index)

    def test_all_tracking_fields_roundtrip_data_and_shm(self):
        angles = [[0.1 * i + 0.01 * j for j in range(8)] for i in range(5)]
        filtered = [[0.2 * i + 0.02 * j for j in range(8)] for i in range(5)]
        joints_poss = [
            [[0.1 * i + 0.01 * j + 0.001 * k for k in range(3)] for j in range(9)]
            for i in range(5)
        ]
        joint_rots = [
            [[1.0, 0.1 * i + 0.01 * j, 0.2 * i + 0.02 * j, 0.3 * i + 0.03 * j] for j in range(9)]
            for i in range(5)
        ]
        forces = [1.5, 2.5, 3.5, 4.5, 5.5]
        fingertips_pos = [[0.1 * i, 0.2 * i, 0.3 * i] for i in range(5)]
        fingertips_rot = [[1.0, 0.1 * i, 0.2 * i, 0.3 * i] for i in range(5)]
        abd = [10, 20, 30, 40, 50]
        flex = [15, 25, 35, 45, 55]

        self.buffer.set_exo_angles_rad_raw(angles)
        self.buffer.set_exo_angles_rad_filtered(filtered)
        self.buffer.set_exo_joints_poss(joints_poss)
        self.buffer.set_exo_joint_rots(joint_rots)
        self.buffer.set_forces_sensed(forces)
        self.buffer.set_fingertips_pos(fingertips_pos)
        self.buffer.set_fingertips_rot(fingertips_rot)
        self.buffer.set_perc_bents_abduction(abd)
        self.buffer.set_perc_bents_flexion(flex)

        # Getters read _data
        _assert_nested_almost_equal(self, self.buffer.get_exo_angles_rad_raw(), angles)
        _assert_nested_almost_equal(self, self.buffer.get_exo_angles_rad_filtered(), filtered)
        _assert_nested_almost_equal(self, self.buffer.get_exo_joints_poss(), joints_poss)
        _assert_nested_almost_equal(self, self.buffer.get_exo_joint_rots(), joint_rots)
        _assert_nested_almost_equal(self, self.buffer.get_forces_sensed(), forces)
        _assert_nested_almost_equal(self, self.buffer.get_fingertips_pos(), fingertips_pos)
        _assert_nested_almost_equal(self, self.buffer.get_fingertips_rot(), fingertips_rot)
        self.assertEqual(list(self.buffer.get_perc_bents_abduction()), abd)
        self.assertEqual(list(self.buffer.get_perc_bents_flexion()), flex)

        # SHM matches what was written
        w = self.buffer.tracking_writer
        did = self.buffer.device_id
        _assert_nested_almost_equal(self, w.read("exo_angles_rad_raw", did, timeout_ms=50), angles)
        _assert_nested_almost_equal(self, w.read("exo_angles_rad_filtered", did, timeout_ms=50), filtered)
        _assert_nested_almost_equal(self, w.read("exo_joints_poss", did, timeout_ms=50), joints_poss)
        _assert_nested_almost_equal(self, w.read("exo_joint_rots", did, timeout_ms=50), joint_rots)
        _assert_nested_almost_equal(self, w.read("forces_sensed", did, timeout_ms=50), forces)
        _assert_nested_almost_equal(self, w.read("fingertips_pos", did, timeout_ms=50), fingertips_pos)
        _assert_nested_almost_equal(self, w.read("fingertips_rot", did, timeout_ms=50), fingertips_rot)
        self.assertEqual(list(w.read("perc_bents_abduction", did, timeout_ms=50)), abd)
        self.assertEqual(list(w.read("perc_bents_flexion", did, timeout_ms=50)), flex)

    def test_update_incoming_data_raw_writes_data_and_shm(self):
        self.assertTrue(self.buffer.update_incoming_data_raw(SAMPLE_ROWS_5F))

        forces = self.buffer.get_forces_sensed()
        self.assertAlmostEqual(forces[0], 10.0, places=5)

        shm_forces = self.buffer.tracking_writer.read(
            "forces_sensed", self.buffer.device_id, timeout_ms=50
        )
        self.assertAlmostEqual(shm_forces[0], 10.0, places=5)

        angles = self.buffer.get_exo_angles_rad_raw()
        shm_angles = self.buffer.tracking_writer.read(
            "exo_angles_rad_raw", self.buffer.device_id, timeout_ms=50
        )
        _assert_nested_almost_equal(self, shm_angles, angles)

    def test_four_finger_pads_shm_to_five(self):
        clear_buffers()
        configure(use_fastcom=True)
        Rx_buffers.setup_shared_memory()
        device_info_4 = _unique_device_info(hand=Rx_T.Hand.RIGHT, nr_fingers=4, offset=30000)
        buffer_4 = create_buffer(device_info_4)

        forces = [1.0, 2.0, 3.0, 4.0]
        buffer_4.set_forces_sensed(forces)
        self.assertEqual(list(buffer_4.get_forces_sensed()), forces)

        shm_forces = buffer_4.tracking_writer.read(
            "forces_sensed", buffer_4.device_id, timeout_ms=50
        )
        self.assertEqual(len(shm_forces), 5)
        self.assertAlmostEqual(shm_forces[0], 1.0, places=5)
        self.assertAlmostEqual(shm_forces[3], 4.0, places=5)
        self.assertAlmostEqual(shm_forces[4], 0.0, places=5)

        angles_4 = [[0.1 * i + 0.01 * j for j in range(8)] for i in range(4)]
        buffer_4.set_exo_angles_rad_raw(angles_4)
        from SG_FastCom import FastComDevicesReader

        reader_4 = FastComDevicesReader(
            buffer_4.tracking_writer.shm_name, block_wait_for_writer=False
        )
        try:
            received_angles = reader_4.read(
                "exo_angles_rad_raw", buffer_4.device_id, timeout_ms=50
            )
            self.assertEqual(len(received_angles), 5)
            _assert_nested_almost_equal(self, received_angles[:4], angles_4)
            _assert_nested_almost_equal(self, received_angles[4], [0.0] * 8)
        finally:
            reader_4.close()

    def test_fastcom_reader_receives_nested_tracking_writes(self):
        from SG_FastCom import FastComDevicesReader

        angles = [[0.1 * i + 0.01 * j for j in range(8)] for i in range(5)]
        joints_poss = [
            [[0.1 * i + 0.01 * j + 0.001 * k for k in range(3)] for j in range(9)]
            for i in range(5)
        ]
        fingertips_pos = [[0.1 * i, 0.2 * i, 0.3 * i] for i in range(5)]
        self.buffer.set_exo_angles_rad_raw(angles)
        self.buffer.set_exo_joints_poss(joints_poss)
        self.buffer.set_fingertips_pos(fingertips_pos)

        reader = FastComDevicesReader(
            self.buffer.tracking_writer.shm_name, block_wait_for_writer=False
        )
        try:
            did = self.buffer.device_id
            _assert_nested_almost_equal(
                self, reader.read("exo_angles_rad_raw", did, timeout_ms=50), angles
            )
            _assert_nested_almost_equal(
                self, reader.read("exo_joints_poss", did, timeout_ms=50), joints_poss
            )
            _assert_nested_almost_equal(
                self, reader.read("fingertips_pos", did, timeout_ms=50), fingertips_pos
            )
        finally:
            reader.close()

    def test_float64_tracking_write_is_received_as_floats(self):
        from SG_FastCom import FastComDevicesReader

        joints = np.arange(5 * 9 * 3, dtype=np.float64).reshape(5, 9, 3) * 0.01
        self.buffer.set_exo_joints_poss(joints)
        reader = FastComDevicesReader(
            self.buffer.tracking_writer.shm_name, block_wait_for_writer=False
        )
        try:
            got = reader.read("exo_joints_poss", self.buffer.device_id, timeout_ms=50)
            _assert_nested_almost_equal(self, got, joints)
        finally:
            reader.close()

    def test_get_force_goals_none_when_force_writer_uses_other_device_id(self):
        """No ID mismatch fallback: writer device 76, glove another id → None (not raise)."""
        import json
        import os
        import tempfile

        from SG_FastCom import FastComDevicesReader, FastComDevicesWriter

        temp_dir = tempfile.mkdtemp(prefix="fc_force_goals_")
        shm_name = f"fc_force_goals_{os.getpid()}_{time.time_ns()}"
        cfg_path = os.path.join(temp_dir, "force.json")
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "shm_name": shm_name,
                    "max_devices": 4,
                    "variables": [{"name": "force_goals", "data_size": 20, "format": "5i"}],
                },
                f,
            )

        force_writer_device = 76
        force_writer = FastComDevicesWriter(cfg_path)
        try:
            force_writer.register_device(force_writer_device)
            force_writer.writer.start_frame()
            force_writer.write(
                "force_goals", [1000, 2000, 3000, 4000, 0], device_id=force_writer_device
            )

            self.buffer.force_reader = FastComDevicesReader(shm_name)
            self.assertNotEqual(self.buffer.device_id, force_writer_device)
            self.assertIsNone(self.buffer.get_force_goals())

            force_writer.register_device(self.buffer.device_id)
            force_writer.writer.start_frame()
            force_writer.write(
                "force_goals", [1, 2, 3, 4, 5], device_id=self.buffer.device_id
            )
            got = self.buffer.get_force_goals()
            self.assertIsNotNone(got)
            self.assertEqual(list(got), [1, 2, 3, 4, 5])
        finally:
            force_writer.cleanup()

    def test_get_force_goals_zero_after_haptics_writer_disconnect(self):
        """After force writer stops updating, get_force_goals must return zeros (not sticky last values)."""
        import json
        import os
        import tempfile

        from SG_FastCom import FastComDevicesReader, FastComDevicesWriter

        temp_dir = tempfile.mkdtemp(prefix="fc_force_dead_")
        shm_name = f"fc_force_dead_{os.getpid()}_{time.time_ns()}"
        cfg_path = os.path.join(temp_dir, "force.json")
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "shm_name": shm_name,
                    "max_devices": 4,
                    "variables": [{"name": "force_goals", "data_size": 20, "format": "5i"}],
                },
                f,
            )

        force_writer = FastComDevicesWriter(cfg_path)
        try:
            force_writer.register_device(self.buffer.device_id)
            force_writer.writer.start_frame()
            force_writer.write(
                "force_goals", [4000, 4000, 4000, 4000, 0], device_id=self.buffer.device_id
            )

            self.buffer.force_reader = FastComDevicesReader(shm_name)

            got = self.buffer.get_force_goals()
            self.assertIsNotNone(got)
            self.assertEqual(list(got), [4000, 4000, 4000, 4000, 0])

            force_writer.cleanup()
            force_writer = None

            # C++ soft-dead default ~1s; wait a bit longer for zeros.
            expected_zeros = [0] * int(self.device_info.nr_fingers_force)
            got_after = None
            deadline = time.monotonic() + 2.5
            while time.monotonic() < deadline:
                got_after = self.buffer.get_force_goals()
                if got_after is not None and list(got_after) == expected_zeros:
                    break
                time.sleep(0.05)
            self.assertEqual(
                list(got_after) if got_after is not None else None,
                expected_zeros,
                "force goals must clear to 0 after haptics writer disconnect",
            )
        finally:
            if force_writer is not None:
                force_writer.cleanup()


if __name__ == "__main__":
    unittest.main()
