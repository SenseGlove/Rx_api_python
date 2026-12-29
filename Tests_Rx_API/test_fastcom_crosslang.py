"""
Python ↔ C++ FastCom communication matrix.

Requires a built C++ ``unit_tests`` binary under ``fastcom/build/...``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

from SG_FastCom import FastComConfigGenerator, FastComDevicesReader, FastComDevicesWriter


def _unique_shm(prefix: str) -> str:
    return f"{prefix}_{os.getpid()}_{time.time_ns()}"


def _repo_root() -> str:
    return os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _unit_tests_exe() -> str | None:
    root = _repo_root()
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
        if os.path.isfile(c) and os.access(c, os.X_OK if not c.endswith(".exe") else os.F_OK):
            return c
    return None


def _config_generator_exe() -> str | None:
    root = _repo_root()
    for c in [
        os.path.join(root, "fastcom", "build", "linux", "test", "config-generator"),
        os.path.join(root, "fastcom", "build", "linux", "bin", "Release", "config-generator"),
        os.path.join(root, "fastcom", "build", "linux", "bin", "Debug", "config-generator"),
        os.path.join(root, "fastcom", "build", "linux", "config-generator"),
        os.path.join(root, "fastcom", "build", "windows", "v143", "bin", "Release", "config-generator.exe"),
        os.path.join(root, "fastcom", "build", "windows", "v143", "bin", "Debug", "config-generator.exe"),
    ]:
        if os.path.isfile(c) and os.access(c, os.X_OK if not c.endswith(".exe") else os.F_OK):
            return c
    return None


def _write_base_config(path: str, shm_name: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "shm_name": shm_name,
                "max_devices": 2,
                "variables": [
                    {"name": "forces_sensed", "data_size": 20, "format": "5f", "data_type": "float32"},
                ],
            },
            f,
        )


@unittest.skipUnless(_unit_tests_exe(), "C++ unit_tests not built under fastcom/build")
class TestFastComCrossLangFloat(unittest.TestCase):
    """Float 1D both directions (production-like force/tracking markers)."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="fc_xlang_mat_")
        self.shm_name = _unique_shm("fc_xlang_mat")
        self.base_config_path = os.path.join(self.temp_dir, "cfg.json")
        self.full_config_path = os.path.join(self.temp_dir, "cfg_full.json")
        self.device_id = 42
        _write_base_config(self.base_config_path, self.shm_name)
        FastComConfigGenerator(self.base_config_path).export_full_config(self.full_config_path)
        self.exe = _unit_tests_exe()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_python_writer_then_cpp_reader(self):
        writer = FastComDevicesWriter(self.base_config_path)
        try:
            writer.register_device(self.device_id)
            writer.start_frame()
            writer.write("forces_sensed", [66.0] * 5, device_id=self.device_id)
            env = os.environ.copy()
            env["FASTCOM_CROSSLANG_SHM"] = self.shm_name
            env["FASTCOM_CROSSLANG_MARKER"] = "66.0"
            result = subprocess.run(
                [self.exe, "--gtest_filter=SharedMemoryReconnect.CrossLang_EnvSoftAttachProbe"],
                cwd=os.path.dirname(self.exe),
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(
                result.returncode,
                0,
                f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}",
            )
        finally:
            writer.cleanup()

    def test_cpp_writer_then_python_reader(self):
        ready = os.path.join(self.temp_dir, "ready.txt")
        env = os.environ.copy()
        env["FASTCOM_CROSSLANG_FULL_CONFIG"] = self.full_config_path
        env["FASTCOM_CROSSLANG_MARKER"] = "77.5"
        env["FASTCOM_CROSSLANG_HOLD_S"] = "8"
        env["FASTCOM_CROSSLANG_READY_FILE"] = ready
        proc = subprocess.Popen(
            [self.exe, "--gtest_filter=SharedMemoryReconnect.CrossLang_EnvHoldCppWriter"],
            cwd=os.path.dirname(self.exe),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline and not os.path.isfile(ready):
                if proc.poll() is not None:
                    out = proc.communicate(timeout=1)
                    self.fail(f"C++ writer exited early:\n{out[0]}\n{out[1]}")
                time.sleep(0.05)
            self.assertTrue(os.path.isfile(ready), "C++ writer ready file missing")

            reader = FastComDevicesReader(self.shm_name, block_wait_for_writer=False)
            try:
                ok = False
                end = time.monotonic() + 5.0
                while time.monotonic() < end:
                    if self.device_id in reader.get_active_device_ids():
                        got = reader.read("forces_sensed", self.device_id, timeout_ms=100)
                        if got is not None and abs(float(got[0]) - 77.5) < 1e-3:
                            ok = True
                            break
                    time.sleep(0.02)
                self.assertTrue(ok, "Python reader did not see C++ writer marker")
            finally:
                reader.cleanup()
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()

    def test_python_soft_reader_first_then_cpp_writer(self):
        reader = FastComDevicesReader(self.shm_name, block_wait_for_writer=False)
        ready = os.path.join(self.temp_dir, "ready2.txt")
        env = os.environ.copy()
        env["FASTCOM_CROSSLANG_FULL_CONFIG"] = self.full_config_path
        env["FASTCOM_CROSSLANG_MARKER"] = "12.25"
        env["FASTCOM_CROSSLANG_HOLD_S"] = "8"
        env["FASTCOM_CROSSLANG_READY_FILE"] = ready
        proc = subprocess.Popen(
            [self.exe, "--gtest_filter=SharedMemoryReconnect.CrossLang_EnvHoldCppWriter"],
            cwd=os.path.dirname(self.exe),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline and not os.path.isfile(ready):
                time.sleep(0.05)
            self.assertTrue(os.path.isfile(ready))

            ok = False
            end = time.monotonic() + 5.0
            while time.monotonic() < end:
                got = reader.read("forces_sensed", self.device_id, timeout_ms=100)
                if got is not None and abs(float(got[0]) - 12.25) < 1e-3:
                    ok = True
                    break
                time.sleep(0.02)
            self.assertTrue(ok, "soft-open Python reader failed to attach to C++ writer")
        finally:
            reader.cleanup()
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()


@unittest.skipUnless(_unit_tests_exe(), "C++ unit_tests not built under fastcom/build")
class TestFastComCrossLangRichTypes(unittest.TestCase):
    def test_cpp_gtest_python_writer_int_and_2d(self):
        # The prebuilt C++ binary looks the helper up under the pre-rename
        # Tests_SG_API/helpers/ path (hardcoded in fastcom_tests.cpp); skip
        # until fastcom is rebuilt with the Tests_Rx_API path.
        baked_helper = os.path.join(
            _repo_root(), "Tests_SG_API", "helpers", "hold_fastcom_writer_rich.py"
        )
        if not os.path.isfile(baked_helper):
            self.skipTest(
                "C++ unit_tests binary predates Tests_SG_API->Tests_Rx_API rename; "
                "rebuild fastcom with the updated helper path"
            )
        exe = _unit_tests_exe()
        result = subprocess.run(
            [exe, "--gtest_filter=SharedMemoryReconnect.CrossLang_PythonWriter_IntAnd2D"],
            cwd=os.path.dirname(exe),
            capture_output=True,
            text=True,
            timeout=60,
            env={
                **os.environ,
                "PYTHON_EXE": os.environ.get("PYTHON_EXE") or sys.executable,
            },
        )
        self.assertEqual(
            result.returncode,
            0,
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}",
        )


@unittest.skipUnless(_config_generator_exe(), "C++ config-generator not built")
class TestFastComGeneratorParity(unittest.TestCase):
    """Python and C++ generators must emit the same offsets (ARM/layout contract)."""

    def test_offset_parity_forces_config(self):
        temp_dir = tempfile.mkdtemp(prefix="fc_gen_parity_")
        try:
            shm = _unique_shm("fc_parity")
            base = os.path.join(temp_dir, "base.json")
            py_full = os.path.join(temp_dir, "py_full.json")
            cpp_full = os.path.join(temp_dir, "cpp_full.json")
            _write_base_config(base, shm)
            FastComConfigGenerator(base).export_full_config(py_full)
            exe = _config_generator_exe()
            result = subprocess.run(
                [exe, base, cpp_full],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            with open(py_full, encoding="utf-8") as f:
                py = json.load(f)
            with open(cpp_full, encoding="utf-8") as f:
                cpp = json.load(f)
            for key in ("header_size", "total_size", "max_devices", "size_per_device", "shm_name"):
                self.assertEqual(py[key], cpp[key], key)
            self.assertEqual(py["header"], cpp["header"])
            py_vars = {v["name"]: v for v in py["variables"]}
            cpp_vars = {v["name"]: v for v in cpp["variables"]}
            self.assertEqual(set(py_vars), set(cpp_vars))
            for name, pv in py_vars.items():
                cv = cpp_vars[name]
                for field in (
                    "data_size",
                    "data_offset",
                    "version1_offset",
                    "timestamp_offset",
                    "version2_offset",
                    "format",
                ):
                    self.assertEqual(pv.get(field), cv.get(field), f"{name}.{field}")
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
