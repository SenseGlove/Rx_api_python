"""Unit tests for FastCom pack helpers (format cache / Struct cache)."""

import struct
import unittest

import numpy as np

from SG_FastCom.fastcom_config_generator import VariableInfo
from SG_FastCom.fastcom_devices_common import (
    STRUCT_U32,
    STRUCT_U64,
    get_cached_struct,
    homogeneous_shm_array,
    pack_variable_payload,
    parse_homogeneous_format,
    try_pack_homogeneous,
)


class TestHomogeneousFormatCache(unittest.TestCase):
    def test_parse_homogeneous_format(self):
        self.assertEqual(parse_homogeneous_format("40f"), (40, "float32"))
        self.assertEqual(parse_homogeneous_format("5I"), (5, "uint32"))
        self.assertIsNone(parse_homogeneous_format("I I"))
        self.assertIsNone(parse_homogeneous_format("f"))

    def test_variable_info_precomputes_homogeneous_and_struct(self):
        var = VariableInfo(
            name="exo",
            data_size=160,
            version1_offset=0,
            timestamp_offset=8,
            data_offset=16,
            version2_offset=176,
            format="40f",
            shape=[5, 8],
        )
        self.assertEqual(var.homogeneous_count, 40)
        self.assertEqual(var.homogeneous_dtype, "float32")
        self.assertIs(var.pack_struct, get_cached_struct("40f"))

    def test_variable_info_non_homogeneous(self):
        var = VariableInfo(
            name="device_info",
            data_size=68,
            version1_offset=0,
            timestamp_offset=8,
            data_offset=16,
            version2_offset=84,
            format="I I I I 32s I I I I I",
        )
        self.assertIsNone(var.homogeneous_count)
        self.assertIsNone(var.homogeneous_dtype)
        self.assertIsNotNone(var.pack_struct)

    def test_try_pack_ndarray_only(self):
        data = np.arange(4, dtype=np.float32)
        packed = try_pack_homogeneous(data, "4f", count=4, dtype_name="float32")
        self.assertEqual(packed, data.tobytes())
        # Lists skip numpy path (would be slower).
        self.assertIsNone(try_pack_homogeneous([1.0, 2.0, 3.0, 4.0], "4f", count=4, dtype_name="float32"))

    def test_pack_variable_payload_uses_cached_struct_for_lists(self):
        var = VariableInfo(
            name="forces",
            data_size=16,
            version1_offset=0,
            timestamp_offset=8,
            data_offset=16,
            version2_offset=32,
            format="4f",
        )
        values = [1.0, 2.0, 3.0, 4.0]
        packed = pack_variable_payload(var, values)
        self.assertEqual(packed, var.pack_struct.pack(*values))

    def test_homogeneous_shm_array_converts_float64_to_float32(self):
        var = VariableInfo(
            name="exo",
            data_size=32,
            version1_offset=0,
            timestamp_offset=8,
            data_offset=16,
            version2_offset=48,
            format="8f",
            shape=[2, 4],
        )
        nested = np.arange(8, dtype=np.float64).reshape(2, 4)
        arr = homogeneous_shm_array(var, nested)
        self.assertEqual(arr.dtype, np.float32)
        self.assertTrue(arr.flags["C_CONTIGUOUS"])
        self.assertEqual(arr.nbytes, 32)
        np.testing.assert_array_equal(arr, nested.astype(np.float32))

    def test_pack_variable_payload_nested_shape(self):
        var = VariableInfo(
            name="exo",
            data_size=32,
            version1_offset=0,
            timestamp_offset=8,
            data_offset=16,
            version2_offset=48,
            format="8f",
            shape=[2, 4],
        )
        nested = [[1.0, 2.0, 3.0, 4.0], [5.0, 6.0, 7.0, 8.0]]
        packed = pack_variable_payload(var, nested)
        self.assertEqual(len(packed), 32)
        self.assertEqual(packed, var.pack_struct.pack(*[1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0]))

    def test_cached_structs(self):
        self.assertIs(get_cached_struct("I"), STRUCT_U32)
        self.assertIs(get_cached_struct("Q"), STRUCT_U64)
        self.assertIs(get_cached_struct("40f"), get_cached_struct("40f"))
        buf = bytearray(12)
        STRUCT_U32.pack_into(buf, 0, 7)
        STRUCT_U64.pack_into(buf, 4, 99)
        self.assertEqual(struct.unpack_from("I", buf, 0)[0], 7)
        self.assertEqual(struct.unpack_from("Q", buf, 4)[0], 99)


if __name__ == "__main__":
    unittest.main()
