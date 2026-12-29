"""
Reconnect / soft-open coverage for FastCom reader+writer lifecycle.

Mirrors perc_bents_reader + main_example: one side stays up while the other restarts.
Covers default soft-open (block_wait_for_writer=False) and blocking (True).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest

from SG_FastCom import FastComConfigGenerator, FastComDevicesReader, FastComDevicesWriter


def _unique_shm(prefix: str) -> str:
    return f"{prefix}_{os.getpid()}_{time.time_ns()}"


def _write_base_config(path: str, shm_name: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "shm_name": shm_name,
                "max_devices": 2,
                "variables": [
                    {"name": "forces_sensed", "data_size": 20, "format": "5f"},
                ],
            },
            f,
        )


def _start_writer(base_config_path: str, device_id: int) -> FastComDevicesWriter:
    writer = FastComDevicesWriter(base_config_path)
    writer.register_device(device_id)
    return writer


def _publish(writer: FastComDevicesWriter, device_id: int, marker: float) -> None:
    writer.writer.start_frame()
    writer.write("forces_sensed", [marker] * 5, device_id=device_id)


def _wait_until(predicate, timeout_s: float = 2.0, poll_s: float = 0.02) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(poll_s)
    return False


def _read_marker(reader: FastComDevicesReader, device_id: int):
    got = reader.read("forces_sensed", device_id=device_id, timeout_ms=200)
    if got is None:
        return None
    return float(got[0])


def _assert_reads_marker(test: unittest.TestCase, reader: FastComDevicesReader, device_id: int, marker: float):
    def ready():
        ids = reader.get_active_device_ids()
        if device_id not in ids:
            return False
        val = _read_marker(reader, device_id)
        return val is not None and abs(val - marker) < 1e-3

    ok = _wait_until(ready, timeout_s=2.0)
    test.assertTrue(ok, f"reader did not see marker={marker} for device_id={device_id}")
    test.assertAlmostEqual(_read_marker(reader, device_id), marker, places=3)


class _ReconnectFixture(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="fc_reconnect_")
        self.shm_name = _unique_shm("fc_reconnect")
        self.base_config_path = os.path.join(self.temp_dir, "cfg.json")
        self.full_config_path = os.path.join(self.temp_dir, "cfg_full.json")
        self.device_id = 42
        _write_base_config(self.base_config_path, self.shm_name)
        FastComConfigGenerator(self.base_config_path).export_full_config(self.full_config_path)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)


class TestFastComReconnectSoftOpen(_ReconnectFixture):
    """Default: block_wait_for_writer=False."""

    def test_reader_first_then_restart_writer(self):
        """Start reader, start writer, restart writer a couple of times (reader stays)."""
        reader = FastComDevicesReader(self.shm_name, block_wait_for_writer=False)
        try:
            self.assertFalse(reader.is_open)

            writer = _start_writer(self.base_config_path, self.device_id)
            try:
                _publish(writer, self.device_id, 1.0)
                time.sleep(0.06)  # soft-open retry throttle
                _assert_reads_marker(self, reader, self.device_id, 1.0)

                for marker in (2.0, 3.0):
                    writer.cleanup()
                    writer = _start_writer(self.base_config_path, self.device_id)
                    _publish(writer, self.device_id, marker)
                    time.sleep(0.06)
                    _assert_reads_marker(self, reader, self.device_id, marker)
            finally:
                writer.cleanup()
        finally:
            reader.cleanup()

    def test_writer_first_then_restart_reader(self):
        """Start writer, start reader, restart reader a couple of times (writer stays)."""
        writer = _start_writer(self.base_config_path, self.device_id)
        try:
            _publish(writer, self.device_id, 10.0)

            reader = FastComDevicesReader(self.shm_name, block_wait_for_writer=False)
            try:
                _assert_reads_marker(self, reader, self.device_id, 10.0)

                for _ in range(2):
                    reader.cleanup()
                    reader = FastComDevicesReader(self.shm_name, block_wait_for_writer=False)
                    _assert_reads_marker(self, reader, self.device_id, 10.0)
            finally:
                reader.cleanup()
        finally:
            writer.cleanup()

    def test_reader_first_then_restart_reader(self):
        """Start reader, start writer, restart reader a couple of times (writer stays)."""
        reader = FastComDevicesReader(self.shm_name, block_wait_for_writer=False)
        try:
            writer = _start_writer(self.base_config_path, self.device_id)
            try:
                _publish(writer, self.device_id, 20.0)
                time.sleep(0.06)
                _assert_reads_marker(self, reader, self.device_id, 20.0)

                for _ in range(2):
                    reader.cleanup()
                    reader = FastComDevicesReader(self.shm_name, block_wait_for_writer=False)
                    _assert_reads_marker(self, reader, self.device_id, 20.0)
            finally:
                writer.cleanup()
        finally:
            reader.cleanup()

    def test_writer_first_then_restart_writer(self):
        """Start writer, start reader, restart writer a couple of times (reader stays)."""
        writer = _start_writer(self.base_config_path, self.device_id)
        try:
            _publish(writer, self.device_id, 30.0)
            reader = FastComDevicesReader(self.shm_name, block_wait_for_writer=False)
            try:
                _assert_reads_marker(self, reader, self.device_id, 30.0)

                for marker in (31.0, 32.0):
                    writer.cleanup()
                    writer = _start_writer(self.base_config_path, self.device_id)
                    _publish(writer, self.device_id, marker)
                    time.sleep(0.06)
                    _assert_reads_marker(self, reader, self.device_id, marker)
            finally:
                reader.cleanup()
        finally:
            writer.cleanup()


class TestFastComReconnectBlockWait(_ReconnectFixture):
    """Non-default: block_wait_for_writer=True."""

    def test_reader_first_then_restart_writer(self):
        """Start blocking reader (thread), start writer, restart writer (reader stays)."""
        errors = []
        reader_holder = []

        def open_blocking_reader():
            try:
                rd = FastComDevicesReader(self.shm_name, block_wait_for_writer=True, wait_timeout_seconds=5.0)
                reader_holder.append(rd)
            except Exception as e:
                errors.append(e)

        t = threading.Thread(target=open_blocking_reader, daemon=True)
        t.start()
        time.sleep(0.1)  # ensure reader is waiting before writer appears

        writer = _start_writer(self.base_config_path, self.device_id)
        try:
            _publish(writer, self.device_id, 1.0)
            t.join(timeout=6.0)
            self.assertEqual(errors, [])
            self.assertEqual(len(reader_holder), 1)
            reader = reader_holder[0]
            try:
                self.assertTrue(reader.is_open)
                _assert_reads_marker(self, reader, self.device_id, 1.0)

                for marker in (2.0, 3.0):
                    writer.cleanup()
                    writer = _start_writer(self.base_config_path, self.device_id)
                    _publish(writer, self.device_id, marker)
                    time.sleep(0.06)
                    _assert_reads_marker(self, reader, self.device_id, marker)
            finally:
                reader.cleanup()
        finally:
            writer.cleanup()
            if t.is_alive():
                t.join(timeout=1.0)

    def test_writer_first_then_restart_reader(self):
        writer = _start_writer(self.base_config_path, self.device_id)
        try:
            _publish(writer, self.device_id, 10.0)

            reader = FastComDevicesReader(
                self.shm_name, block_wait_for_writer=True, wait_timeout_seconds=2.0
            )
            try:
                _assert_reads_marker(self, reader, self.device_id, 10.0)
                for _ in range(2):
                    reader.cleanup()
                    reader = FastComDevicesReader(
                        self.shm_name, block_wait_for_writer=True, wait_timeout_seconds=2.0
                    )
                    _assert_reads_marker(self, reader, self.device_id, 10.0)
            finally:
                reader.cleanup()
        finally:
            writer.cleanup()

    def test_reader_first_then_restart_reader(self):
        errors = []
        reader_holder = []

        def open_blocking_reader():
            try:
                rd = FastComDevicesReader(self.shm_name, block_wait_for_writer=True, wait_timeout_seconds=5.0)
                reader_holder.append(rd)
            except Exception as e:
                errors.append(e)

        t = threading.Thread(target=open_blocking_reader, daemon=True)
        t.start()
        time.sleep(0.1)

        writer = _start_writer(self.base_config_path, self.device_id)
        try:
            _publish(writer, self.device_id, 20.0)
            t.join(timeout=6.0)
            self.assertEqual(errors, [])
            reader = reader_holder[0]
            try:
                _assert_reads_marker(self, reader, self.device_id, 20.0)
                for _ in range(2):
                    reader.cleanup()
                    reader = FastComDevicesReader(
                        self.shm_name, block_wait_for_writer=True, wait_timeout_seconds=2.0
                    )
                    _assert_reads_marker(self, reader, self.device_id, 20.0)
            finally:
                reader.cleanup()
        finally:
            writer.cleanup()
            if t.is_alive():
                t.join(timeout=1.0)

    def test_writer_first_then_restart_writer(self):
        writer = _start_writer(self.base_config_path, self.device_id)
        try:
            _publish(writer, self.device_id, 30.0)
            reader = FastComDevicesReader(
                self.shm_name, block_wait_for_writer=True, wait_timeout_seconds=2.0
            )
            try:
                _assert_reads_marker(self, reader, self.device_id, 30.0)
                for marker in (31.0, 32.0):
                    writer.cleanup()
                    writer = _start_writer(self.base_config_path, self.device_id)
                    _publish(writer, self.device_id, marker)
                    time.sleep(0.06)
                    _assert_reads_marker(self, reader, self.device_id, marker)
            finally:
                reader.cleanup()
        finally:
            writer.cleanup()


class TestFastComReaderUnregisteredDevice(unittest.TestCase):
    """C++ force writer may register a different device_id than the connected glove."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="fc_unreg_")
        self.shm_name = _unique_shm("fc_unreg")
        self.base_config_path = os.path.join(self.temp_dir, "cfg.json")
        self.full_config_path = os.path.join(self.temp_dir, "cfg_full.json")
        _write_base_config(self.base_config_path, self.shm_name)
        FastComConfigGenerator(self.base_config_path).export_full_config(self.full_config_path)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_read_returns_none_when_device_not_in_writer_registry(self):
        """Mirrors no_GUI + haptics_writer: writer owns device 76, glove is 31."""
        writer_device_id = 76
        glove_device_id = 31
        writer = _start_writer(self.base_config_path, writer_device_id)
        try:
            _publish(writer, writer_device_id, 12.0)
            reader = FastComDevicesReader(self.shm_name, block_wait_for_writer=False)
            try:
                self.assertIsNone(reader.get_slot_index(glove_device_id))
                self.assertIsNone(reader.read("forces_sensed", glove_device_id, timeout_ms=50))
                self.assertIsNone(reader.read_bytes("forces_sensed", glove_device_id, timeout_ms=50))
                got = reader.read("forces_sensed", writer_device_id, timeout_ms=200)
                self.assertIsNotNone(got)
                self.assertAlmostEqual(float(got[0]), 12.0, places=3)
            finally:
                reader.cleanup()
        finally:
            writer.cleanup()


def _unit_tests_exe() -> str | None:
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    candidates = [
        os.path.join(root, "fastcom", "build", "linux", "test", "unit_tests"),
        os.path.join(root, "fastcom", "build", "linux", "bin", "Release", "unit_tests"),
        os.path.join(root, "fastcom", "build", "linux", "bin", "Debug", "unit_tests"),
        os.path.join(root, "fastcom", "build", "linux", "unit_tests"),
        os.path.join(root, "fastcom", "build", "windows", "v143", "bin", "Release", "unit_tests.exe"),
        os.path.join(root, "fastcom", "build", "windows", "v143", "bin", "Debug", "unit_tests.exe"),
        os.path.join(root, "fastcom_cpp", "build", "windows", "v143", "bin", "Release", "unit_tests.exe"),
        os.path.join(root, "fastcom_cpp", "build", "windows", "v143", "bin", "Debug", "unit_tests.exe"),
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


@unittest.skipUnless(_unit_tests_exe(), "C++ unit_tests.exe not built")
class TestFastComReconnectCrossLangCppReader(unittest.TestCase):
    """Python writer + C++ soft-open reader (perc_bents_reader + main_example)."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="fc_xlang_")
        self.shm_name = _unique_shm("fc_xlang_py")
        self.base_config_path = os.path.join(self.temp_dir, "cfg.json")
        self.full_config_path = os.path.join(self.temp_dir, "cfg_full.json")
        self.device_id = 42
        _write_base_config(self.base_config_path, self.shm_name)
        FastComConfigGenerator(self.base_config_path).export_full_config(self.full_config_path)
        self.exe = _unit_tests_exe()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _run_cpp_probe(self, marker: float) -> subprocess.CompletedProcess:
        env = os.environ.copy()
        env["FASTCOM_CROSSLANG_SHM"] = self.shm_name
        env["FASTCOM_CROSSLANG_MARKER"] = str(marker)
        return subprocess.run(
            [self.exe, "--gtest_filter=SharedMemoryReconnect.CrossLang_EnvSoftAttachProbe"],
            cwd=os.path.dirname(self.exe),
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_soft_open_cpp_reader_first_then_python_writer(self):
        # Start C++ probe in background (soft-open, waits for writer).
        env = os.environ.copy()
        env["FASTCOM_CROSSLANG_SHM"] = self.shm_name
        env["FASTCOM_CROSSLANG_MARKER"] = "55.0"
        proc = subprocess.Popen(
            [self.exe, "--gtest_filter=SharedMemoryReconnect.CrossLang_EnvSoftAttachProbe"],
            cwd=os.path.dirname(self.exe),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        time.sleep(0.2)
        writer = _start_writer(self.base_config_path, self.device_id)
        try:
            _publish(writer, self.device_id, 55.0)
            out = proc.communicate(timeout=15)
            self.assertEqual(
                proc.returncode,
                0,
                f"C++ soft-open reader failed against Python writer.\nstdout:\n{out[0]}\nstderr:\n{out[1]}",
            )
        finally:
            writer.cleanup()
            if proc.poll() is None:
                proc.kill()

    def test_soft_open_python_writer_first_then_cpp_reader(self):
        writer = _start_writer(self.base_config_path, self.device_id)
        try:
            _publish(writer, self.device_id, 66.0)
            result = self._run_cpp_probe(66.0)
            self.assertEqual(
                result.returncode,
                0,
                f"C++ reader failed against live Python writer.\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}",
            )
        finally:
            writer.cleanup()


if __name__ == "__main__":
    unittest.main()
