"""Liveness: pure-Python helpers removed; covered by C++ SharedMemoryLiveness.*"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest

from SG_FastCom import FastComConfigGenerator, FastComDevicesReader, FastComDevicesWriter


@unittest.skip("pure-Python fastcom_liveness removed; see C++ SharedMemoryLiveness.*")
class TestFastComLivenessHelpers(unittest.TestCase):
    def test_placeholder(self):
        pass


class _CountingLivenessImpl:
    """Stand-in for native DevicesReader.writer_appears_dead call counting."""

    def __init__(self):
        self.calls = 0
        self.dead = False

    def writer_appears_dead(self):
        self.calls += 1
        return self.dead


class TestFastComWriterAppearsDeadPythonThrottle(unittest.TestCase):
    """Python facade must refresh writer_appears_dead at least every 0.2s, not every call."""

    def _reader_with_counter(self):
        shm_name = f"test_liveness_throttle_{os.getpid()}_{time.time_ns()}"
        reader = FastComDevicesReader(shm_name, block_wait_for_writer=False)
        counter = _CountingLivenessImpl()
        reader._impl = counter
        return reader, counter

    def test_repeated_reads_within_0_2s_call_native_once(self):
        reader, counter = self._reader_with_counter()
        try:
            self.assertFalse(reader.writer_appears_dead)
            self.assertFalse(reader.writer_appears_dead)
            self.assertFalse(reader.writer_appears_dead)
            self.assertEqual(counter.calls, 1)
        finally:
            reader.cleanup()

    def test_refresh_after_0_2s_sees_updated_dead_flag(self):
        reader, counter = self._reader_with_counter()
        try:
            self.assertFalse(reader.writer_appears_dead)
            self.assertEqual(counter.calls, 1)

            counter.dead = True
            self.assertFalse(
                reader.writer_appears_dead,
                "cached alive flag must hold until the 0.2s refresh",
            )
            self.assertEqual(counter.calls, 1)

            time.sleep(0.21)
            self.assertTrue(reader.writer_appears_dead)
            self.assertEqual(counter.calls, 2)
        finally:
            reader.cleanup()


class TestFastComWriterTakeoverAfterStaleVersions(unittest.TestCase):
    """Regression: reader holding SHM after writer exit must not block a new writer."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.shm_name = f"test_liveness_takeover_{os.getpid()}_{time.time_ns()}"
        self.base_config_path = os.path.join(self.temp_dir, "cfg.json")
        with open(self.base_config_path, "w") as f:
            json.dump(
                {
                    "shm_name": self.shm_name,
                    "max_devices": 1,
                    "variables": [
                        {
                            "name": "exo_angles_rad_raw",
                            "data_size": 160,
                            "format": "40f",
                            "shape": [5, 8],
                        }
                    ],
                },
                f,
            )

    def tearDown(self):
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_takeover_while_reader_holds_segment_after_writes(self):
        FastComConfigGenerator(self.base_config_path).export_full_config(
            self.base_config_path.replace(".json", "_full.json")
        )

        writer1 = FastComDevicesWriter(self.base_config_path)
        try:
            writer1.register_device(1)
            writer1.start_frame()
            writer1.write(
                "exo_angles_rad_raw",
                [[0.1 + i * 0.01 for i in range(8)] for _ in range(5)],
                device_id=1,
            )
            reader = FastComDevicesReader(self.shm_name, block_wait_for_writer=False)
            try:
                writer1.cleanup()
                writer1 = None
                writer2 = FastComDevicesWriter(self.base_config_path)
                try:
                    writer2.register_device(1)
                    writer2.start_frame()
                    writer2.write(
                        "exo_angles_rad_raw",
                        [[0.2 for _ in range(8)] for _ in range(5)],
                        device_id=1,
                    )
                finally:
                    writer2.cleanup()
            finally:
                reader.cleanup()
        finally:
            if writer1 is not None:
                writer1.cleanup()

    def test_refuse_second_live_writer_while_header_updating(self):
        writer = FastComDevicesWriter(self.base_config_path)
        keep_writing = True
        device_id = 1
        writer.register_device(device_id)
        test_data = [[0.1 for _ in range(8)] for _ in range(5)]

        def update_loop():
            while keep_writing:
                writer.start_frame()
                writer.write("exo_angles_rad_raw", test_data, device_id=device_id)
                time.sleep(0.02)

        thread = threading.Thread(target=update_loop, daemon=True)
        thread.start()
        try:
            time.sleep(0.05)
            with self.assertRaises(RuntimeError) as cm:
                FastComDevicesWriter(self.base_config_path)
            self.assertIn("already exists and is being actively used", str(cm.exception))
        finally:
            keep_writing = False
            thread.join(timeout=0.5)
            writer.cleanup()


if __name__ == "__main__":
    unittest.main()
