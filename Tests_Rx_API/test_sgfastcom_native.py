"""Option C: native _sgfastcom + facade (must cover device_info_dataclass like R1 tracking)."""

from __future__ import annotations

import json
import os
import struct
import tempfile
import time
import unittest

try:
    from SG_FastCom._sgfastcom_cpp_libs import _sgfastcom as native

except ImportError:
    native = None

from SG_FastCom.fastcom_config_generator import FastComConfigGenerator


@unittest.skipUnless(native is not None, "_sgfastcom not built (cmake FASTCOM_BUILD_PYTHON)")
class TestSgFastComNative(unittest.TestCase):
    def test_devices_writer_reader_float_roundtrip(self):
        shm = f"fc_native_{os.getpid()}_{time.time_ns()}"
        temp_dir = tempfile.mkdtemp(prefix="fc_native_")
        base = os.path.join(temp_dir, "base.json")
        with open(base, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "shm_name": shm,
                    "max_devices": 2,
                    "variables": [
                        {
                            "name": "forces_sensed",
                            "data_size": 20,
                            "format": "5f",
                            "data_type": "float32",
                        }
                    ],
                },
                f,
            )

        writer = native.DevicesWriter(base)
        self.assertTrue(writer.is_open())
        device_id = 42
        writer.register_device(device_id)
        writer.start_frame()
        payload = struct.pack("5f", 9.0, 9.0, 9.0, 9.0, 9.0)
        writer.write_bytes("forces_sensed", payload, device_id)

        reader = native.DevicesReader(shm, False)
        self.assertTrue(reader.try_connect(False))
        self.assertIn(device_id, reader.get_active_device_ids())
        got = reader.read_bytes(device_id, "forces_sensed")
        self.assertEqual(len(got), 20)
        vals = struct.unpack("5f", got)
        self.assertAlmostEqual(vals[0], 9.0, places=3)

        if hasattr(writer, "write_ptr"):
            import numpy as np

            writer.start_frame()
            arr = np.array([1.0, 2.0, 3.0, 4.0, 5.0], dtype=np.float32)
            writer.write_ptr("forces_sensed", int(arr.ctypes.data), int(arr.nbytes), device_id)
            got_ptr = reader.read_bytes(device_id, "forces_sensed")
            ptr_vals = struct.unpack("5f", got_ptr)
            self.assertAlmostEqual(ptr_vals[0], 1.0, places=3)
            self.assertAlmostEqual(ptr_vals[4], 5.0, places=3)

        writer.close()
        try:
            from multiprocessing import shared_memory

            shared_memory.SharedMemory(name=shm).unlink()
        except Exception:
            pass

    def test_open_full_config_keeps_device_info_from_python(self):
        """C++ must not regenerate *_full.json and drop device_info_dataclass expansion."""
        shm = f"fc_di_{os.getpid()}_{time.time_ns()}"
        temp_dir = tempfile.mkdtemp(prefix="fc_di_")
        base = os.path.join(temp_dir, "tracking_like.json")
        with open(base, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "shm_name": shm,
                    "max_devices": 2,
                    "device_info_dataclass": "Rx_API.Rx_types.Device_Info",
                    "variables": [
                        {
                            "name": "forces_sensed",
                            "data_size": 20,
                            "format": "5f",
                            "data_type": "float32",
                        }
                    ],
                },
                f,
            )

        full = base.replace(".json", "_full.json")
        FastComConfigGenerator(base).export_full_config(full)
        with open(full, encoding="utf-8") as f:
            full_doc = json.load(f)
        names = [v["name"] for v in full_doc["variables"]]
        self.assertIn("device_info", names, "Python generator must expand device_info_dataclass")

        # Opening the full path must keep device_info (no C++ wipe).
        writer = native.DevicesWriter(full)
        self.assertTrue(writer.is_open())
        device_id = 7
        writer.register_device(device_id)
        writer.start_frame()
        # Minimal non-empty payload; size must match layout data_size.
        di_size = next(v["data_size"] for v in full_doc["variables"] if v["name"] == "device_info")
        writer.write_bytes("device_info", bytes(di_size), device_id)
        writer.close()
        try:
            from multiprocessing import shared_memory

            shared_memory.SharedMemory(name=shm).unlink()
        except Exception:
            pass

    def test_facade_write_device_info_dataclass(self):
        """Public facade path used by Rx_FastCom_buffer must write device_info."""
        from Rx_API.Rx_transcode import DEVICE_INFO_SIZE, device_info_to_bytes
        from SG_FastCom.fastcom_native_facade import FastComDevicesWriter, FastComDevicesReader
        import Rx_API.Rx_types as Rx_T

        shm = f"fc_facade_di_{os.getpid()}_{time.time_ns()}"
        temp_dir = tempfile.mkdtemp(prefix="fc_facade_di_")
        base = os.path.join(temp_dir, "r1_like.json")
        with open(base, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "shm_name": shm,
                    "max_devices": 2,
                    "device_info_dataclass": "Rx_API.Rx_types.Device_Info",
                    "variables": [
                        {
                            "name": "perc_bents_flexion",
                            "data_size": 20,
                            "format": "5i",
                        }
                    ],
                },
                f,
            )

        writer = FastComDevicesWriter(base)
        self.assertIn("device_info", writer.base_variables)
        device_id = 56
        writer.register_device(device_id)
        n, nf = 5, 4
        sim_v = Rx_T.Version_type(0, 0, 0)
        info = Rx_T.Device_Info(
            device_id=device_id,
            hand=Rx_T.Hand.LEFT,
            nr_fingers_tracking=n,
            nr_fingers_force=nf,
            firmware_version=Rx_T.Version_type.from_string("1.0.0"),
            device_type=Rx_T.DeviceType.REMBRANDT,
            communication_type=Rx_T.Mode.REAL_GLOVE_USB,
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
        # No explicit start_frame: facade must still produce a readable version (>0).
        writer.write_device_info(info, device_id)

        reader = FastComDevicesReader(shm, block_wait_for_writer=False)
        got = reader.read_bytes("device_info", device_id)
        self.assertIsNotNone(got)
        self.assertEqual(len(got), DEVICE_INFO_SIZE)
        self.assertEqual(got, device_info_to_bytes(info))
        roundtrip = reader.read_device_info(device_id)
        self.assertIsNotNone(roundtrip)
        self.assertEqual(roundtrip.device_id, device_id)
        writer.cleanup()
        try:
            from multiprocessing import shared_memory

            shared_memory.SharedMemory(name=shm).unlink()
        except Exception:
            pass

    def test_reader_live_example_registry_api(self):
        """Live FastCom reader examples call config_json_path and refresh_registry()."""
        from SG_FastCom.fastcom_native_facade import FastComDevicesWriter, FastComDevicesReader

        shm = f"fc_live_api_{os.getpid()}_{time.time_ns()}"
        temp_dir = tempfile.mkdtemp(prefix="fc_live_api_")
        base = os.path.join(temp_dir, "r1_like.json")
        with open(base, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "shm_name": shm,
                    "max_devices": 2,
                    "variables": [
                        {
                            "name": "forces_sensed",
                            "data_size": 20,
                            "format": "5f",
                            "data_type": "float32",
                        }
                    ],
                },
                f,
            )

        writer = FastComDevicesWriter(base)
        device_id = 77
        writer.register_device(device_id)
        writer.start_frame()
        writer.write("forces_sensed", [1.0, 2.0, 3.0, 4.0, 5.0], device_id)

        reader = FastComDevicesReader(shm, block_wait_for_writer=False)
        reader.refresh_registry()
        self.assertTrue(reader.config_json_path)
        self.assertTrue(os.path.isfile(reader.config_json_path))
        self.assertIn(device_id, reader.get_active_device_ids())
        got = reader.read("forces_sensed", device_id)
        self.assertIsNotNone(got)
        self.assertAlmostEqual(float(got[0]), 1.0, places=3)
        writer.cleanup()
        try:
            from multiprocessing import shared_memory

            shared_memory.SharedMemory(name=shm).unlink()
        except Exception:
            pass


if __name__ == "__main__":
    unittest.main()
