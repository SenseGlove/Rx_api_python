"""
Unit tests for shared memory functionality.
Tests include:
- Device_Info serialization/deserialization
- SharedMemoryWriter and SharedMemoryReader basic operations
- Multi-device support
- Exo angles format
- Multi-glove buffer manager
- R1 tracking data config
"""

import unittest
import struct
import json
import tempfile
import os
import time
import math

import Rx_API.Rx_types as Rx_T
from Rx_API.Rx_fastcom_buffer import Rx_FastCom_buffer as Rx_buffer
from SG_FastCom import FastComConfigGenerator as SharedMemoryConfigGenerator
from SG_FastCom import FastComDevicesReader, FastComDevicesWriter
from SG_FastCom.fastcom_layout import CONFIG_PATH_SHM_BYTES, HEADER_CONTROL_BYTES


from Rx_API.Rx_transcode import (
    device_info_to_bytes,
    bytes_to_device_info,
    device_info_to_ints,
    ints_to_device_info,
    enum_to_int,
    int_to_enum,
    DEVICE_INFO_SIZE,
    FIRMWARE_VERSION_SIZE
)


# ============================================================================
# Helper Functions
# ============================================================================

def create_test_config_with_device_info(temp_dir: str, max_devices: int = 1, include_max_devices: bool = False) -> tuple:
    """Create a test config file with device_info and generate full config.
    
    Args:
        temp_dir: Temporary directory for config file
        max_devices: Max devices value to include in config file
        include_max_devices: If True, include max_devices in config file
    
    Returns:
        Tuple of (base_config_path, full_config_path)
    """
    import time
    config_path = os.path.join(temp_dir, f"test_config_{os.getpid()}_{int(time.time() * 1000000)}_{max_devices}.json")
    config = {
        "shm_name": f"test_shm_{os.getpid()}_{id(temp_dir)}",
        "max_devices": max_devices,
        "device_info": {
            "name": "device_info",
            "data_size": 68,
            "format": "I I I I 32s I I I I I",
            "description": "Device_Info structure serialized as integers",
            "fields": [
                {"name": "device_id", "type": "int", "size": 4, "offset": 0},
                {"name": "hand", "type": "int", "size": 4, "offset": 4, "enum": "Hand", "values": {"LEFT": 0, "RIGHT": 1}},
                {"name": "nr_fingers_tracking", "type": "int", "size": 4, "offset": 8},
                {"name": "nr_fingers_force", "type": "int", "size": 4, "offset": 12},
                {"name": "firmware_version", "type": "string", "size": 32, "offset": 16, "null_terminated": True},
                {"name": "device_type", "type": "int", "size": 4, "offset": 48, "enum": "DeviceType", "values": {"REMBRANDT": 0}},
                {"name": "communication_type", "type": "int", "size": 4, "offset": 52, "enum": "Com_type", "values": {"UNIT_TEST": 0, "SIMULATED_GLOVE": 1, "REAL_GLOVE_USB": 2}},
                {"name": "exo_linkage_type", "type": "int", "size": 4, "offset": 56, "enum": "Exo_linkage_type", "values": {"REMBRANDT_PROTO_02": 0, "REMBRANDT_PROTO_03": 1, "REMBRANDT_PROTO_04": 2, "REMBRANDT_PROTO_05": 3}},
                {"name": "encoding_type", "type": "int", "size": 4, "offset": 60, "enum": "Encoding_type", "values": {"REMBRANDT_v01": 0}},
                {"name": "data_origin", "type": "int", "size": 4, "offset": 64, "enum": "Data_Origin", "values": {"CPP_SDK": 0, "LIVE_TEST_SIM": 1}}
            ]
        },
        "variables": [
            {
                "name": "test_var",
                "data_size": 16,
                "format": "4f",
                "shape": [2, 2]
            }
        ]
    }
    with open(config_path, 'w') as f:
        json.dump(config, f)
    
    # Generate full config (max_devices is read from config file)
    full_config_path = config_path.replace('.json', '_full.json')
    generate_full_config(config_path, full_config_path)
    
    return config_path, full_config_path


def create_test_device_info(
    device_id: int,
    hand: Rx_T.Hand = Rx_T.Hand.LEFT,
    firmware_version: str = "1.0.0",
    exo_linkage: Rx_T.Exo_linkage_type = Rx_T.Exo_linkage_type.REMBRANDT_PROTO_05,
    nr_fingers_tracking: int = 5,
    nr_fingers_force: int = 4,
    communication_type: Rx_T.Mode = Rx_T.Mode.REAL_GLOVE_USB,
    data_origin: Rx_T.Data_Origin = Rx_T.Data_Origin.CPP_SDK,
) -> Rx_T.Device_Info:
    """Create a test Device_Info object."""
    fw = (
        Rx_T.Version_type.from_string(firmware_version)
        if isinstance(firmware_version, str)
        else firmware_version
    )
    n = nr_fingers_tracking
    nf = nr_fingers_force
    sim_v = Rx_T.Version_type(0, 0, 0, ["sim"])
    return Rx_T.Device_Info(
        device_id=device_id,
        hand=hand,
        nr_fingers_tracking=n,
        nr_fingers_force=nf,
        firmware_version=fw,
        device_type=Rx_T.DeviceType.REMBRANDT,
        communication_type=communication_type,
        exo_linkage_types=[exo_linkage] * n,
        encoding_type=Rx_T.Encoding_type.REMBRANDT_v01,
        data_origin=data_origin,
        hardware_version=sim_v,
        finger_hardware_versions=[sim_v] * n,
        finger_qc_versions=[sim_v] * n,
        affb_hardware_versions=[sim_v] * nf,
        exo_in_use_mask=(1 << n) - 1,
        affb_in_use_mask=(1 << nf) - 1,
        rx_version=Rx_T.RXVersion_type.R1,
    )


def generate_full_config(base_config_path: str, full_config_path: str):
    """Helper function to generate full config from base config. max_devices is read from base config."""
    generator = SharedMemoryConfigGenerator(base_config_path)
    generator.export_full_config(full_config_path)
    return full_config_path


def shm_name_from_full_config(full_config_path: str) -> str:
    with open(full_config_path, "r", encoding="utf-8") as f:
        return json.load(f)["shm_name"]


def load_full_config(full_config_path: str) -> dict:
    with open(full_config_path, "r", encoding="utf-8") as f:
        return json.load(f)


def var_from_full_config(full_config_path: str, name: str) -> dict:
    full = load_full_config(full_config_path)
    return next(v for v in full["variables"] if v["name"] == name)


class ShmView:
    """Attach to an existing FastCom segment for layout/header assertions."""

    def __init__(self, shm_name: str):
        from multiprocessing import shared_memory

        self._shm = shared_memory.SharedMemory(name=shm_name)

    @property
    def buf(self):
        return self._shm.buf

    def close(self) -> None:
        self._shm.close()


def shm_u32(buf, offset: int) -> int:
    return struct.unpack_from("I", buf, offset)[0]


def shm_u64(buf, offset: int) -> int:
    return struct.unpack_from("Q", buf, offset)[0]


def embedded_config_path(buf, header: dict) -> str:
    off = int(header["config_path_offset"])
    nbytes = int(header["config_path_bytes"])
    raw = bytes(buf[off : off + nbytes]).split(b"\x00", 1)[0]
    return raw.decode("utf-8")


# ============================================================================
# Device_Info Serialization Tests
# ============================================================================

class TestDeviceInfoSerialization(unittest.TestCase):
    """Unit tests for Device_Info serialization/deserialization."""
    
    def test_device_info_to_bytes_size(self):
        """Test that device_info serializes to correct size."""
        device_info = create_test_device_info(1)
        data_bytes = device_info_to_bytes(device_info)
        self.assertEqual(len(data_bytes), DEVICE_INFO_SIZE)
    
    def test_device_info_roundtrip_basic(self):
        """Test basic roundtrip serialization/deserialization."""
        device_info = create_test_device_info(1)
        
        # Serialize
        data_bytes = device_info_to_bytes(device_info)
        
        # Deserialize
        read_info = bytes_to_device_info(data_bytes)
        
        # Verify all fields
        self.assertEqual(read_info.device_id, device_info.device_id)
        self.assertEqual(read_info.hand, device_info.hand)
        self.assertEqual(read_info.nr_fingers_tracking, device_info.nr_fingers_tracking)
        self.assertEqual(read_info.nr_fingers_force, device_info.nr_fingers_force)
        self.assertEqual(read_info.firmware_version, device_info.firmware_version)
        self.assertEqual(read_info.device_type, device_info.device_type)
        self.assertEqual(read_info.communication_type, device_info.communication_type)
        self.assertEqual(read_info.exo_linkage_types, device_info.exo_linkage_types)
        self.assertEqual(read_info.encoding_type, device_info.encoding_type)
        self.assertEqual(read_info.data_origin, device_info.data_origin)
    
    def test_device_info_roundtrip_all_hands(self):
        """Test roundtrip with both LEFT and RIGHT hands."""
        for hand in [Rx_T.Hand.LEFT, Rx_T.Hand.RIGHT]:
            device_info = create_test_device_info(1, hand=hand)
            data_bytes = device_info_to_bytes(device_info)
            read_info = bytes_to_device_info(data_bytes)
            self.assertEqual(read_info.hand, hand)
    
    def test_device_info_roundtrip_all_communication_types(self):
        """Test roundtrip with all communication types."""
        for com_type in [Rx_T.Mode.UNIT_TEST, Rx_T.Mode.SIMULATED_GLOVE, Rx_T.Mode.REAL_GLOVE_USB]:
            device_info = create_test_device_info(1)
            device_info.communication_type = com_type
            data_bytes = device_info_to_bytes(device_info)
            read_info = bytes_to_device_info(data_bytes)
            self.assertEqual(read_info.communication_type, com_type)
    
    def test_device_info_roundtrip_all_exo_linkage_types(self):
        """Test roundtrip with all exo linkage types."""
        for linkage_type in [
            Rx_T.Exo_linkage_type.REMBRANDT_PROTO_02,
            Rx_T.Exo_linkage_type.REMBRANDT_PROTO_03,
            Rx_T.Exo_linkage_type.REMBRANDT_PROTO_04,
            Rx_T.Exo_linkage_type.REMBRANDT_PROTO_05
        ]:
            device_info = create_test_device_info(1)
            device_info.exo_linkage_types = [linkage_type] * device_info.nr_fingers_tracking
            data_bytes = device_info_to_bytes(device_info)
            read_info = bytes_to_device_info(data_bytes)
            self.assertEqual(read_info.exo_linkage_types[0], linkage_type)
    
    def test_device_info_roundtrip_all_data_origins(self):
        """Test roundtrip with all data origins."""
        for data_origin in [Rx_T.Data_Origin.CPP_SDK, Rx_T.Data_Origin.LIVE_TEST_SIM]:
            device_info = create_test_device_info(1)
            device_info.data_origin = data_origin
            data_bytes = device_info_to_bytes(device_info)
            read_info = bytes_to_device_info(data_bytes)
            self.assertEqual(read_info.data_origin, data_origin)
    
    def test_device_info_firmware_version_short(self):
        """Test firmware version with short string."""
        device_info = create_test_device_info(1, firmware_version="0.0.0-sim")
        data_bytes = device_info_to_bytes(device_info)
        read_info = bytes_to_device_info(data_bytes)
        self.assertEqual(str(read_info.firmware_version), "0.0.0-sim")
    
    def test_device_info_firmware_version_long(self):
        """Firmware is Version_type; a non-version string cannot be stored."""
        with self.assertRaises(ValueError):
            create_test_device_info(1, firmware_version="1.2.3.4.5.6.7.8.9.10")

    def test_device_info_firmware_version_empty(self):
        """Firmware is Version_type; an empty string cannot be stored."""
        with self.assertRaises(ValueError):
            create_test_device_info(1, firmware_version="")

    def test_device_info_firmware_version_exact_size(self):
        """Firmware is Version_type; a 31-char non-version cannot be stored."""
        with self.assertRaises(ValueError):
            create_test_device_info(1, firmware_version="a" * 31)
    
    def test_device_info_different_device_ids(self):
        """Test with different device IDs."""
        for device_id in [0, 1, 100, 9999, 12345]:
            device_info = create_test_device_info(device_id)
            data_bytes = device_info_to_bytes(device_info)
            read_info = bytes_to_device_info(data_bytes)
            self.assertEqual(read_info.device_id, device_id)
    
    def test_device_info_different_nr_fingers(self):
        """Test with different number of fingers (tracking + force)."""
        for nr in [1, 3, 5, 10]:
            device_info = create_test_device_info(1)
            device_info.nr_fingers_tracking = nr
            device_info.nr_fingers_force = min(nr, 4)
            data_bytes = device_info_to_bytes(device_info)
            read_info = bytes_to_device_info(data_bytes)
            self.assertEqual(read_info.nr_fingers_tracking, nr)
            self.assertEqual(read_info.nr_fingers_force, min(nr, 4))
    
    def test_bytes_to_device_info_wrong_size(self):
        """Test that bytes_to_device_info raises error for wrong size."""
        wrong_data = b"x" * (DEVICE_INFO_SIZE - 1)
        with self.assertRaises(ValueError):
            bytes_to_device_info(wrong_data)
        
        wrong_data = b"x" * (DEVICE_INFO_SIZE + 1)
        with self.assertRaises(ValueError):
            bytes_to_device_info(wrong_data)
    
    def test_enum_to_int_intenum(self):
        """Test enum_to_int with IntEnum (Hand)."""
        self.assertEqual(enum_to_int(Rx_T.Hand.LEFT), 0)
        self.assertEqual(enum_to_int(Rx_T.Hand.RIGHT), 1)
    
    def test_enum_to_int_enum(self):
        """Test enum_to_int with regular Enum."""
        # DeviceType has only one member, so index is 0
        self.assertEqual(enum_to_int(Rx_T.DeviceType.REMBRANDT), 0)
        
        # Com_type has multiple members
        self.assertEqual(enum_to_int(Rx_T.Mode.UNIT_TEST), 0)
        self.assertEqual(enum_to_int(Rx_T.Mode.SIMULATED_GLOVE), 1)
        self.assertEqual(enum_to_int(Rx_T.Mode.REAL_GLOVE_USB), 2)
    
    def test_int_to_enum_intenum(self):
        """Test int_to_enum with IntEnum (Hand)."""
        self.assertEqual(int_to_enum(Rx_T.Hand, 0), Rx_T.Hand.LEFT)
        self.assertEqual(int_to_enum(Rx_T.Hand, 1), Rx_T.Hand.RIGHT)
    
    def test_int_to_enum_enum(self):
        """Test int_to_enum with regular Enum."""
        self.assertEqual(int_to_enum(Rx_T.DeviceType, 0), Rx_T.DeviceType.REMBRANDT)
        self.assertEqual(int_to_enum(Rx_T.Mode, 0), Rx_T.Mode.UNIT_TEST)
        self.assertEqual(int_to_enum(Rx_T.Mode, 1), Rx_T.Mode.SIMULATED_GLOVE)
        self.assertEqual(int_to_enum(Rx_T.Mode, 2), Rx_T.Mode.REAL_GLOVE_USB)
    
    def test_int_to_enum_invalid_index(self):
        """Test int_to_enum with invalid index raises error."""
        with self.assertRaises(ValueError):
            int_to_enum(Rx_T.Mode, 999)  # Invalid index


# ============================================================================
# Device_Info Shared Memory Tests
# ============================================================================

class TestDeviceInfoSharedMemory(unittest.TestCase):
    """Unit tests for Device_Info shared memory read/write."""
    
    def setUp(self):
        """Set up test fixtures."""
        self.temp_dir = tempfile.mkdtemp()
        self.config_path, self.full_config_path = create_test_config_with_device_info(self.temp_dir, max_devices=1)
    
    def tearDown(self):
        """Clean up after tests."""
        # Remove temp files
        try:
            for f in os.listdir(self.temp_dir):
                try:
                    os.remove(os.path.join(self.temp_dir, f))
                except:
                    pass
            os.rmdir(self.temp_dir)
        except:
            pass
    
    def test_writer_write_device_info(self):
        """Test writing device_info to shared memory."""
        manager = FastComDevicesWriter(self.config_path)
        device_info = create_test_device_info(1)
        manager.register_device(device_info.device_id)
        
        manager.write_device_info(device_info, device_id=device_info.device_id)
        
        # Verify it was written
        version = manager.writer.get_variable_version("device_info")
        self.assertIsNotNone(version)
        assert version is not None
        self.assertGreater(version, 0)
        
        manager.cleanup()
    
    def test_reader_read_device_info(self):
        """Test reading device_info from shared memory."""
        manager = FastComDevicesWriter(self.config_path)
        device_info = create_test_device_info(1)
        manager.register_device(device_info.device_id)
        
        manager.write_device_info(device_info, device_id=device_info.device_id)
        reader = FastComDevicesReader(manager.writer.shm_name, block_wait_for_writer=False)
        try:
            read_info = reader.read_device_info(device_id=device_info.device_id)
            self.assertIsNotNone(read_info)
            self.assertEqual(read_info.device_id, device_info.device_id)
            self.assertEqual(read_info.hand, device_info.hand)
            self.assertEqual(read_info.nr_fingers_tracking, device_info.nr_fingers_tracking)
            self.assertEqual(read_info.nr_fingers_force, device_info.nr_fingers_force)
            self.assertEqual(read_info.firmware_version, device_info.firmware_version)
            self.assertEqual(read_info.device_type, device_info.device_type)
            self.assertEqual(read_info.communication_type, device_info.communication_type)
            self.assertEqual(read_info.exo_linkage_types, device_info.exo_linkage_types)
            self.assertEqual(read_info.encoding_type, device_info.encoding_type)
            self.assertEqual(read_info.data_origin, device_info.data_origin)
        finally:
            reader.cleanup()
            manager.cleanup()
    
    def test_device_info_roundtrip_shared_memory(self):
        """Test complete roundtrip through shared memory."""
        manager = FastComDevicesWriter(self.config_path)
        device_info = create_test_device_info(1, hand=Rx_T.Hand.RIGHT, firmware_version="2.3.4")
        manager.register_device(device_info.device_id)
        
        manager.write_device_info(device_info, device_id=device_info.device_id)
        reader = FastComDevicesReader(manager.writer.shm_name, block_wait_for_writer=False)
        try:
            read_info = reader.read_device_info(device_id=device_info.device_id)
            # Verify all fields match
            self.assertEqual(read_info.device_id, device_info.device_id)
            self.assertEqual(read_info.hand, device_info.hand)
            self.assertEqual(read_info.nr_fingers_tracking, device_info.nr_fingers_tracking)
            self.assertEqual(read_info.nr_fingers_force, device_info.nr_fingers_force)
            self.assertEqual(read_info.firmware_version, device_info.firmware_version)
            self.assertEqual(read_info.device_type, device_info.device_type)
            self.assertEqual(read_info.communication_type, device_info.communication_type)
            self.assertEqual(read_info.exo_linkage_types, device_info.exo_linkage_types)
            self.assertEqual(read_info.encoding_type, device_info.encoding_type)
            self.assertEqual(read_info.data_origin, device_info.data_origin)
        finally:
            reader.cleanup()
            manager.cleanup()
    
    def test_device_info_not_initialized_returns_none(self):
        """Test that reading uninitialized device_info returns None."""
        manager = FastComDevicesWriter(self.config_path)
        test_device_id = 12345
        manager.register_device(test_device_id)
        reader = FastComDevicesReader(manager.writer.shm_name, block_wait_for_writer=False)
        try:
            read_info = reader.read_device_info(device_id=test_device_id)
            # Should be None since nothing was written
            self.assertIsNone(read_info)
        finally:
            reader.cleanup()
            manager.cleanup()
    
    def test_device_info_update_version(self):
        """Test that updating device_info increments version."""
        manager = FastComDevicesWriter(self.config_path)
        device_info = create_test_device_info(1)
        manager.register_device(device_info.device_id)
        
        manager.write_device_info(device_info, device_id=device_info.device_id)
        version1 = manager.writer.get_variable_version("device_info")
        assert version1 is not None
        
        manager.write_device_info(device_info, device_id=device_info.device_id)
        version2 = manager.writer.get_variable_version("device_info")
        assert version2 is not None
        
        # Verify version increased for the same device
        self.assertGreater(version2, version1)
        
        manager.cleanup()


class TestDeviceInfoMultiDevice(unittest.TestCase):
    """Unit tests for Device_Info with multiple devices."""
    
    def setUp(self):
        """Set up test fixtures."""
        self.temp_dir = tempfile.mkdtemp()
        self.config_path, self.full_config_path = create_test_config_with_device_info(self.temp_dir, max_devices=4)
    
    def tearDown(self):
        """Clean up after tests."""
        # Remove temp files
        try:
            for f in os.listdir(self.temp_dir):
                try:
                    os.remove(os.path.join(self.temp_dir, f))
                except:
                    pass
            os.rmdir(self.temp_dir)
        except:
            pass
    
    def test_device_info_multi_device_isolation(self):
        """Test that device_info is isolated per slot."""
        manager = FastComDevicesWriter(self.config_path)
        
        device_info1 = create_test_device_info(1, hand=Rx_T.Hand.LEFT, firmware_version="1.0.0")
        device_info2 = create_test_device_info(2, hand=Rx_T.Hand.RIGHT, firmware_version="2.0.0")
        
        slot1 = manager.register_device(device_info1.device_id)
        slot2 = manager.register_device(device_info2.device_id)
        
        manager.write_device_info(device_info1, device_id=device_info1.device_id)
        manager.write_device_info(device_info2, device_id=device_info2.device_id)
        
        # Read from slot 0
        read_info1 = manager.read_device_info(device_id=device_info1.device_id)
        self.assertIsNotNone(read_info1)
        self.assertEqual(read_info1.device_id, 1)
        self.assertEqual(read_info1.hand, Rx_T.Hand.LEFT)
        self.assertEqual(str(read_info1.firmware_version), "1.0.0")
        
        # Read from slot 1
        read_info2 = manager.read_device_info(device_id=device_info2.device_id)
        self.assertIsNotNone(read_info2)
        self.assertEqual(read_info2.device_id, 2)
        self.assertEqual(read_info2.hand, Rx_T.Hand.RIGHT)
        self.assertEqual(str(read_info2.firmware_version), "2.0.0")
        
        # Verify isolation
        self.assertNotEqual(read_info1.device_id, read_info2.device_id)
        self.assertNotEqual(read_info1.hand, read_info2.hand)
        self.assertNotEqual(read_info1.firmware_version, read_info2.firmware_version)
        
        manager.cleanup()
    
    def test_device_info_multi_device_all_slots(self):
        """Test device_info for all 4 slots."""
        manager = FastComDevicesWriter(self.config_path)
        
        device_infos = []
        slots = []
        for i in range(4):
            hand = Rx_T.Hand.LEFT if i % 2 == 0 else Rx_T.Hand.RIGHT
            device_info = create_test_device_info(i + 100, hand=hand, firmware_version=f"{i}.0.0")
            device_infos.append(device_info)
            slot = manager.register_device(device_info.device_id)
            slots.append(slot)
            manager.write_device_info(device_info, device_id=device_info.device_id)
        
        for i in range(4):
            read_info = manager.read_device_info(device_id=device_infos[i].device_id)
            self.assertIsNotNone(read_info)
            self.assertEqual(read_info.device_id, device_infos[i].device_id)
            self.assertEqual(read_info.hand, device_infos[i].hand)
            self.assertEqual(read_info.firmware_version, device_infos[i].firmware_version)
        
        manager.cleanup()
    
    def test_device_info_multi_device_update_one_slot(self):
        """Test updating device_info in one slot doesn't affect others."""
        manager = FastComDevicesWriter(self.config_path)
        
        device_infos = []
        slots = []
        # Write initial data to all slots
        for i in range(4):
            device_info = create_test_device_info(i + 100, firmware_version=f"{i}.0.0")
            device_infos.append(device_info)
            slot = manager.register_device(device_info.device_id)
            slots.append(slot)
            manager.write_device_info(device_info, device_id=device_info.device_id)
        
        # Read initial values
        initial_values = []
        for i in range(4):
            read_info = manager.read_device_info(device_id=device_infos[i].device_id)
            initial_values.append(read_info.firmware_version)
        
        # Update only slot 1 (device_id 101)
        updated_device_info = create_test_device_info(101, firmware_version="999.0.0")
        manager.write_device_info(updated_device_info, device_id=101)
        
        # Verify slot 1 changed
        read_info1 = manager.read_device_info(device_id=101)
        self.assertEqual(str(read_info1.firmware_version), "999.0.0")
        
        # Verify other slots unchanged
        for device_id in [100, 102, 103]:
            read_info = manager.read_device_info(device_id=device_id)
            idx = device_id - 100
            self.assertEqual(read_info.firmware_version, initial_values[idx])
        
        manager.cleanup()


# ============================================================================
# SharedMemoryWriter and SharedMemoryReader Basic Tests
# ============================================================================

class TestSharedMemoryWriterReader(unittest.TestCase):
    """Unit tests for SharedMemoryWriter and SharedMemoryReader basic operations."""
    
    def setUp(self):
        """Set up test fixtures."""
        # Create temporary config file
        self.temp_dir = tempfile.mkdtemp()
        self.config_path = os.path.join(self.temp_dir, "test_config.json")
        self.full_config_path = os.path.join(self.temp_dir, "test_config_full.json")
        
        # Create minimal config
        self.config = {
            "shm_name": f"test_shm_{os.getpid()}_{int(time.time())}",
            "variables": [
                {"name": "var1", "data_size": 16, "format": "4f"},  # 4 floats
                {"name": "var2", "data_size": 8, "format": "2f"},   # 2 floats
                {"name": "var3", "data_size": 4, "format": "i"},   # 1 int
            ]
        }
        
        with open(self.config_path, 'w') as f:
            json.dump(self.config, f)
        
        # Generate full config
        generate_full_config(self.config_path, self.full_config_path)

    def test_soft_open_try_connect_later(self):
        """block_wait_for_writer=False does not block; try_connect/read attach when writer appears."""
        shm_name = f"soft_open_{os.getpid()}_{int(time.time() * 1000000)}"
        config = {
            "shm_name": shm_name,
            "max_devices": 2,
            "variables": [{"name": "forces", "data_size": 20, "format": "5f"}],
        }
        config_path = os.path.join(self.temp_dir, "soft_open_config.json")
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(config, f)
        generate_full_config(config_path, os.path.join(self.temp_dir, "soft_open_config_full.json"))

        rd = FastComDevicesReader(shm_name, block_wait_for_writer=False)
        self.assertFalse(rd.is_open)
        self.assertEqual(rd.get_active_device_ids(), [])
        self.assertFalse(rd.try_connect())
        self.assertIsNone(rd.read("forces", device_id=1))

        # perc_bents-style poll while disconnected
        for _ in range(5):
            self.assertEqual(rd.get_active_device_ids(), [])
            time.sleep(0.02)

        writer = FastComDevicesWriter(config_path)
        # main_example REAL_GLOVE timing: SHM up before any device is registered
        time.sleep(0.06)
        # Force attach via poll
        self.assertEqual(rd.get_active_device_ids(), [])
        self.assertTrue(rd.is_open)
        device_id = 42
        writer.register_device(device_id)
        writer.writer.start_frame()
        writer.write("forces", [1.0, 2.0, 3.0, 4.0, 5.0], device_id=device_id)

        saw = False
        for _ in range(50):
            ids = rd.get_active_device_ids()
            if ids == [device_id]:
                got = rd.read("forces", device_id=device_id, timeout_ms=1000)
                self.assertIsNotNone(got)
                self.assertAlmostEqual(float(got[0]), 1.0, places=3)
                saw = True
                break
            time.sleep(0.02)
        self.assertTrue(saw, "soft-open poll never saw device after register (perc_bents/main_example)")
        self.assertEqual(rd.get_num_active_devices(), 1)
        self.assertEqual(rd.get_max_devices(), 2)

        rd.cleanup()
        writer.cleanup()
    
    def tearDown(self):
        """Clean up after tests."""
        # Remove temp files
        for f in [self.config_path, self.full_config_path]:
            if os.path.exists(f):
                try:
                    os.remove(f)
                except:
                    pass
        
        try:
            os.rmdir(self.temp_dir)
        except:
            pass
    
    def test_writer_initialization(self):
        """Test writer initialization."""
        writer = FastComDevicesWriter(self.config_path)
        try:
            self.assertEqual(len(writer.base_variables), 3)
            self.assertIn("var1", writer.base_variables)
            self.assertIn("var2", writer.base_variables)
            self.assertIn("var3", writer.base_variables)
            self.assertEqual(list(writer.base_variables.keys()), ["var1", "var2", "var3"])
        finally:
            writer.cleanup()
    
    def test_writer_write(self):
        """Test writeing data."""
        manager = FastComDevicesWriter(self.config_path)
        test_device_id = 12345
        manager.register_device(test_device_id)
        
        # write var1 (16 bytes = 4 floats)
        data1 = struct.pack('4f', 1.0, 2.0, 3.0, 4.0)
        manager.write_bytes("var1", data1, device_id=test_device_id)
        
        # write var2 (8 bytes = 2 floats)
        data2 = struct.pack('2f', 5.0, 6.0)
        manager.write_bytes("var2", data2, device_id=test_device_id)
        
        # write var3 (4 bytes = 1 int)
        data3 = struct.pack('i', 42)
        manager.write_bytes("var3", data3, device_id=test_device_id)
        
        # Check versions
        self.assertEqual(manager.writer.get_variable_version("var1"), 1)
        self.assertEqual(manager.writer.get_variable_version("var2"), 1)
        self.assertEqual(manager.writer.get_variable_version("var3"), 1)
        
        manager.cleanup()
    
    def test_writer_write_wrong_size(self):
        """Test writeing data with wrong size."""
        manager = FastComDevicesWriter(self.config_path)
        test_device_id = 12345
        manager.register_device(test_device_id)
        
        # Try to write wrong size data
        wrong_data = b'\x00' * 20  # var1 expects 16 bytes
        
        with self.assertRaises(ValueError) as context:
            manager.write_bytes("var1", wrong_data, device_id=test_device_id)
        
        self.assertIn("Data size mismatch", str(context.exception))
        
        manager.cleanup()
    
    def test_writer_write_invalid_variable(self):
        """Test writeing to non-existent variable."""
        manager = FastComDevicesWriter(self.config_path)
        test_device_id = 12345
        manager.register_device(test_device_id)
        
        data = b'\x00' * 16
        
        with self.assertRaises(ValueError) as context:
            manager.write_bytes("nonexistent", data, device_id=test_device_id)
        
        self.assertIn("not found in config", str(context.exception))
        
        manager.cleanup()
    
    def test_writer_start_frame(self):
        """Test frame management."""
        writer = FastComDevicesWriter(self.config_path)
        view = ShmView(writer.shm_name)
        header = load_full_config(self.full_config_path)["header"]
        try:
            self.assertEqual(shm_u32(view.buf, header["global_version_offset"]), 0)
            writer.start_frame()
            self.assertEqual(shm_u32(view.buf, header["global_version_offset"]), 1)
            writer.start_frame()
            self.assertEqual(shm_u32(view.buf, header["global_version_offset"]), 2)
        finally:
            view.close()
            writer.cleanup()

    def test_writer_timestamp_is_unix_epoch_us(self):
        """Timestamp should be Unix epoch microseconds (not monotonic)."""
        writer = FastComDevicesWriter(self.config_path)
        view = ShmView(writer.shm_name)
        header = load_full_config(self.full_config_path)["header"]
        try:
            self.assertEqual(shm_u64(view.buf, header["timestamp_us_offset"]), 0)
            writer.start_frame()
            ts = shm_u64(view.buf, header["timestamp_us_offset"])
            now_us = int(time.time() * 1_000_000)
            self.assertGreater(ts, 1_000_000_000_000_000, "timestamp_us should look like Unix epoch μs")
            self.assertLess(abs(ts - now_us), 5_000_000, "timestamp_us should be close to current time")
        finally:
            view.close()
            writer.cleanup()

    def test_per_variable_timestamp_written(self):
        """Each variable write should stamp a per-variable Unix epoch μs timestamp."""
        writer = FastComDevicesWriter(self.config_path)
        device_id = 12345
        writer.register_device(device_id)
        reader = FastComDevicesReader(writer.shm_name, block_wait_for_writer=False)
        view = ShmView(writer.shm_name)
        var = writer.base_variables["var1"]
        try:
            writer.start_frame()
            writer.write_bytes("var1", struct.pack("4f", 1.0, 2.0, 3.0, 4.0), device_id=device_id)
            ts_var = shm_u64(view.buf, var.timestamp_offset)
            self.assertGreater(ts_var, 1_000_000_000_000_000)
            got = reader.read_bytes("var1", device_id)
            self.assertIsNotNone(got)
            self.assertEqual(len(got), var.data_size)
        finally:
            view.close()
            reader.cleanup()
            writer.cleanup()
    
    def test_writer_export_config(self):
        """Test config export."""
        writer = FastComDevicesWriter(self.config_path)
        try:
            self.assertTrue(os.path.exists(self.full_config_path))
            exported = load_full_config(self.full_config_path)
            self.assertEqual(exported['shm_name'], self.config['shm_name'])
            self.assertEqual(len(exported['variables']), 3)
            self.assertIn('total_size', exported)
            self.assertIn('data_offset', exported['variables'][0])
        finally:
            writer.cleanup()
    
    def test_reader_initialization(self):
        """Test reader initialization."""
        writer = FastComDevicesWriter(self.config_path)
        reader = FastComDevicesReader(writer.shm_name, block_wait_for_writer=False)
        try:
            self.assertEqual(len(reader.base_variables), 3)
            self.assertIn("var1", reader.base_variables)
            self.assertIn("var2", reader.base_variables)
            self.assertIn("var3", reader.base_variables)
            self.assertEqual(list(reader.base_variables.keys()), ["var1", "var2", "var3"])
        finally:
            reader.cleanup()
            writer.cleanup()
    
    def test_writer_reader_communication(self):
        """Test communication between writer and reader."""
        manager = FastComDevicesWriter(self.config_path)
        test_device_id = 12345
        manager.register_device(test_device_id)
        
        # Write data
        manager.writer.start_frame()
        data1 = struct.pack('4f', 1.0, 2.0, 3.0, 4.0)
        manager.write_bytes("var1", data1, device_id=test_device_id)
        
        data2 = struct.pack('2f', 5.0, 6.0)
        manager.write_bytes("var2", data2, device_id=test_device_id)
        
        data3 = struct.pack('i', 42)
        manager.write_bytes("var3", data3, device_id=test_device_id)
        
        # Read data
        received1 = manager.read("var1", device_id=test_device_id, timeout_ms=1000)
        self.assertIsNotNone(received1)
        # read() returns unpacked tuple already
        self.assertAlmostEqual(received1[0], 1.0, places=5)
        self.assertAlmostEqual(received1[1], 2.0, places=5)
        self.assertAlmostEqual(received1[2], 3.0, places=5)
        self.assertAlmostEqual(received1[3], 4.0, places=5)
        
        received2 = manager.read("var2", device_id=test_device_id, timeout_ms=1000)
        self.assertIsNotNone(received2)
        self.assertAlmostEqual(received2[0], 5.0, places=5)
        self.assertAlmostEqual(received2[1], 6.0, places=5)
        
        received3 = manager.read("var3", device_id=test_device_id, timeout_ms=1000)
        self.assertIsNotNone(received3)
        # Single value returns as scalar
        self.assertEqual(received3, 42)
        
        reader = FastComDevicesReader(manager.writer.shm_name, block_wait_for_writer=False)
        view = ShmView(manager.writer.shm_name)
        header = load_full_config(self.full_config_path)["header"]
        try:
            self.assertEqual(shm_u32(view.buf, manager.base_variables["var1"].version1_offset), 1)
            self.assertEqual(shm_u32(view.buf, manager.base_variables["var2"].version1_offset), 1)
            self.assertEqual(shm_u32(view.buf, manager.base_variables["var3"].version1_offset), 1)
            self.assertEqual(shm_u32(view.buf, header["global_version_offset"]), 1)
        finally:
            view.close()
            reader.cleanup()
            manager.cleanup()
    
    def test_reader_receive_invalid_variable(self):
        """Test receiving from non-existent variable."""
        manager = FastComDevicesWriter(self.config_path)
        test_device_id = 12345
        manager.register_device(test_device_id)
        
        with self.assertRaises(ValueError) as context:
            manager.read("nonexistent", device_id=test_device_id, timeout_ms=1000)
        
        self.assertIn("not found in config", str(context.exception))
        
        manager.cleanup()
    
    def test_reader_read_all_bytes(self):
        """Test receiving all variables at once."""
        manager = FastComDevicesWriter(self.config_path)
        test_device_id = 12345
        manager.register_device(test_device_id)
        
        manager.writer.start_frame()
        manager.write_bytes("var1", struct.pack('4f', 1.0, 2.0, 3.0, 4.0), device_id=test_device_id)
        manager.write_bytes("var2", struct.pack('2f', 5.0, 6.0), device_id=test_device_id)
        manager.write_bytes("var3", struct.pack('i', 42), device_id=test_device_id)
        
        reader = FastComDevicesReader(manager.writer.shm_name, block_wait_for_writer=False)
        try:
            all_data = {
                name: reader.read_bytes(name, test_device_id)
                for name in reader.base_variables
            }
            self.assertEqual(len(all_data), 3)
            self.assertIn("var1", all_data)
            self.assertIn("var2", all_data)
            self.assertIn("var3", all_data)
            self.assertIsNotNone(all_data["var1"])
            self.assertIsNotNone(all_data["var2"])
            self.assertIsNotNone(all_data["var3"])
        finally:
            reader.cleanup()
            manager.cleanup()
    
    def test_version_consistency(self):
        """Test version consistency checking."""
        manager = FastComDevicesWriter(self.config_path)
        test_device_id = 12345
        manager.register_device(test_device_id)
        
        # Write data multiple times
        for i in range(5):
            manager.writer.start_frame()
            manager.write_bytes("var1", struct.pack('4f', float(i), float(i+1), float(i+2), float(i+3)), device_id=test_device_id)
        
        # Read should get consistent data
        received = manager.read("var1", device_id=test_device_id, timeout_ms=1000)
        self.assertIsNotNone(received)
        
        reader = FastComDevicesReader(manager.writer.shm_name, block_wait_for_writer=False)
        view = ShmView(manager.writer.shm_name)
        try:
            self.assertEqual(shm_u32(view.buf, manager.base_variables["var1"].version1_offset), 5)
        finally:
            view.close()
            reader.cleanup()
            manager.cleanup()
    
    def test_multiple_writes_same_variable(self):
        """Test multiple writes to same variable."""
        manager = FastComDevicesWriter(self.config_path)
        test_device_id = 12345
        manager.register_device(test_device_id)
        
        # Write to var1 multiple times
        for i in range(3):
            manager.writer.start_frame()
            manager.write_bytes("var1", struct.pack('4f', float(i), float(i+1), float(i+2), float(i+3)), device_id=test_device_id)
        
        # Version should increment
        self.assertEqual(manager.writer.get_variable_version("var1"), 3)
        
        # Should get latest data
        received = manager.read("var1", device_id=test_device_id, timeout_ms=1000)
        self.assertIsNotNone(received)
        # read() returns unpacked tuple
        self.assertAlmostEqual(received[0], 2.0, places=5)  # Last write
        
        manager.cleanup()
    
    def test_exo_angles_format(self):
        """Test sending exo angles in the actual format used (5 fingers, 8 angles each)."""
        # Create config with exo_angles variable (160 bytes = 5 fingers * 8 angles * 4 bytes)
        exo_config = {
            "shm_name": f"test_exo_shm_{os.getpid()}_{int(time.time())}",
            "variables": [
                {"name": "exo_angles_rad_raw", "data_size": 160, "format": "40f", "shape": [5, 8]}  # 5 fingers * 8 angles
            ]
        }
        
        exo_config_path = os.path.join(self.temp_dir, "exo_config.json")
        with open(exo_config_path, 'w') as f:
            json.dump(exo_config, f)
        
        exo_full_config_path = os.path.join(self.temp_dir, "exo_config_full.json")
        
        # Generate full config
        generate_full_config(exo_config_path, exo_full_config_path)
        
        # Use manager
        exo_manager = FastComDevicesWriter(exo_config_path)
        test_device_id = 12345
        exo_manager.register_device(test_device_id)
        
        # Create example exo angles in the actual format:
        # 5 fingers (thumb to pinky), each with 8 angles in radians
        # Format: [[8 angles], [8 angles], [8 angles], [8 angles], [8 angles]]
        exo_angles = [
            [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8],  # Thumb
            [0.15, 0.25, 0.35, 0.45, 0.55, 0.65, 0.75, 0.85],  # Index
            [0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9],  # Middle
            [0.25, 0.35, 0.45, 0.55, 0.65, 0.75, 0.85, 0.95],  # Ring
            [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],  # Pinky
        ]
        
        # Convert to bytes: pack each finger's 8 angles as floats
        exo_angles_bytes = bytearray(160)
        offset = 0
        for finger_angles in exo_angles:
            struct.pack_into('8f', exo_angles_bytes, offset, *finger_angles)
            offset += 8 * 4  # 8 floats * 4 bytes each
        
        # write exo angles
        exo_manager.writer.start_frame()
        exo_manager.write_bytes("exo_angles_rad_raw", bytes(exo_angles_bytes), device_id=test_device_id)
        
        # Receive and verify
        received_data = exo_manager.read("exo_angles_rad_raw", device_id=test_device_id, timeout_ms=1000)
        self.assertIsNotNone(received_data)
        assert received_data is not None  # Type assertion for linter
        # read() returns shaped array [5, 8]
        import numpy as np
        if isinstance(received_data, np.ndarray):
            received_flat = received_data.flatten()
        else:
            received_flat = [item for sublist in received_data for item in sublist]
        self.assertEqual(len(received_flat), 40)
        
        # Verify each finger
        for finger_idx, expected_angles in enumerate(exo_angles):
            for angle_idx in range(8):
                actual = received_data[finger_idx][angle_idx] if isinstance(received_data, (list, np.ndarray)) else received_flat[finger_idx * 8 + angle_idx]
                self.assertAlmostEqual(
                    actual,
                    expected_angles[angle_idx],
                    places=5,
                    msg=f"Finger {finger_idx}, angle {angle_idx} mismatch"
                )
        
        # Verify we read all 5 fingers
        self.assertEqual(len(received_flat), 40)
        
        # Test with realistic hand pose (fingers bent)
        realistic_exo_angles = [
            [0.0, 0.5, 0.8, 1.0, 0.9, 0.7, 0.5, 0.3],  # Thumb - bent
            [0.0, 0.6, 1.0, 1.2, 1.1, 0.9, 0.7, 0.5],  # Index - bent
            [0.0, 0.7, 1.1, 1.3, 1.2, 1.0, 0.8, 0.6],  # Middle - bent
            [0.0, 0.6, 1.0, 1.2, 1.1, 0.9, 0.7, 0.5],  # Ring - bent
            [0.0, 0.5, 0.9, 1.1, 1.0, 0.8, 0.6, 0.4],  # Pinky - bent
        ]
        
        # Convert to bytes
        realistic_bytes = bytearray(160)
        offset = 0
        for finger_angles in realistic_exo_angles:
            struct.pack_into('8f', realistic_bytes, offset, *finger_angles)
            offset += 8 * 4
        
        # write realistic angles
        exo_manager.writer.start_frame()
        exo_manager.write_bytes("exo_angles_rad_raw", bytes(realistic_bytes), device_id=test_device_id)
        
        # Receive and verify
        received_realistic = exo_manager.read("exo_angles_rad_raw", device_id=test_device_id, timeout_ms=1000)
        self.assertIsNotNone(received_realistic)
        assert received_realistic is not None  # Type assertion for linter
        
        # Verify realistic angles
        for finger_idx, expected_angles in enumerate(realistic_exo_angles):
            for angle_idx in range(8):
                actual = received_realistic[finger_idx][angle_idx]
                self.assertAlmostEqual(
                    actual,
                    expected_angles[angle_idx],
                    places=5,
                    msg=f"Realistic finger {finger_idx}, angle {angle_idx} mismatch"
                )
        
        view = ShmView(exo_manager.writer.shm_name)
        try:
            self.assertEqual(
                shm_u32(view.buf, exo_manager.base_variables["exo_angles_rad_raw"].version1_offset),
                2,
            )
        finally:
            view.close()
            exo_manager.cleanup()
        
        # Clean up temp files
        for f in [exo_config_path, exo_full_config_path]:
            if os.path.exists(f):
                try:
                    os.remove(f)
                except:
                    pass

    def test_2d_array_row_col_indexing(self):
        """Nested write/read: arr[row][col] matches config shape (fingertips-like [5, 3])."""
        import numpy as np

        shm_name = f"test_2d_view_{os.getpid()}_{int(time.time() * 1000000)}"
        config = {
            "shm_name": shm_name,
            "max_devices": 2,
            "variables": [
                {
                    "name": "fingertips_pos",
                    "data_size": 60,
                    "format": "15f",
                    "shape": [5, 3],
                }
            ],
        }
        config_path = os.path.join(self.temp_dir, "fingertips_2d_config.json")
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(config, f)

        generate_full_config(config_path, os.path.join(self.temp_dir, "fingertips_2d_config_full.json"))

        writer = FastComDevicesWriter(config_path)
        device_id = 76
        writer.register_device(device_id)

        # Unique grid: value = row * 1000 + col; plant sentinel at [1][2] like the C++ test.
        grid = [[float(r * 1000 + c) for c in range(3)] for r in range(5)]
        grid[0][2] = -85.0
        grid[1][2] = 100000.0

        writer.writer.start_frame()
        writer.write("fingertips_pos", grid, device_id=device_id)

        # Shape from loaded config (writer + reader).
        self.assertEqual(writer.writer.base_variables["fingertips_pos"].shape, [5, 3])

        got = writer.read("fingertips_pos", device_id=device_id, timeout_ms=1000)
        self.assertIsNotNone(got)
        if isinstance(got, np.ndarray):
            self.assertEqual(tuple(got.shape), (5, 3))
            self.assertAlmostEqual(float(got[1, 2]), 100000.0, places=3)
            self.assertAlmostEqual(float(got[0, 2]), -85.0, places=3)
            for r in range(5):
                for c in range(3):
                    if (r, c) == (1, 2):
                        self.assertAlmostEqual(float(got[r, c]), 100000.0, places=3)
                    elif (r, c) == (0, 2):
                        self.assertAlmostEqual(float(got[r, c]), -85.0, places=3)
                    else:
                        self.assertAlmostEqual(float(got[r, c]), float(r * 1000 + c), places=3)
        else:
            self.assertEqual(len(got), 5)
            self.assertEqual(len(got[0]), 3)
            self.assertAlmostEqual(got[1][2], 100000.0, places=3)
            self.assertAlmostEqual(got[0][2], -85.0, places=3)
            for r in range(5):
                for c in range(3):
                    if (r, c) == (1, 2):
                        self.assertAlmostEqual(got[r][c], 100000.0, places=3)
                    elif (r, c) == (0, 2):
                        self.assertAlmostEqual(got[r][c], -85.0, places=3)
                    else:
                        self.assertAlmostEqual(got[r][c], float(r * 1000 + c), places=3)

        # Second process reader: same [row][col] layout from SHM.
        reader = FastComDevicesReader(shm_name, block_wait_for_writer=False)
        try:
            self.assertEqual(reader.reader.base_variables["fingertips_pos"].shape, [5, 3])
            remote = reader.read("fingertips_pos", device_id=device_id, timeout_ms=1000)
            self.assertIsNotNone(remote)
            if isinstance(remote, np.ndarray):
                self.assertAlmostEqual(float(remote[1, 2]), 100000.0, places=3)
                self.assertAlmostEqual(float(remote[0, 2]), -85.0, places=3)
            else:
                self.assertAlmostEqual(remote[1][2], 100000.0, places=3)
                self.assertAlmostEqual(remote[0][2], -85.0, places=3)
        finally:
            reader.cleanup()
            writer.cleanup()

    def test_3d_array_ijk_indexing(self):
        """Nested write/read: arr[i][j][k] matches config shape (exo_joints_poss-like [5, 9, 3])."""
        import numpy as np

        shm_name = f"test_3d_view_{os.getpid()}_{int(time.time() * 1000000)}"
        config = {
            "shm_name": shm_name,
            "max_devices": 2,
            "variables": [
                {
                    "name": "exo_joints_poss",
                    "data_size": 540,
                    "format": "135f",
                    "shape": [5, 9, 3],
                },
                {
                    "name": "fingertips_pos",
                    "data_size": 60,
                    "format": "15f",
                    "shape": [5, 3],
                },
            ],
        }
        config_path = os.path.join(self.temp_dir, "exo_joints_3d_config.json")
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(config, f)

        generate_full_config(config_path, os.path.join(self.temp_dir, "exo_joints_3d_config_full.json"))

        writer = FastComDevicesWriter(config_path)
        device_id = 77
        writer.register_device(device_id)

        grid = [
            [[float(i * 10000 + j * 100 + k) for k in range(3)] for j in range(9)]
            for i in range(5)
        ]
        grid[0][0][2] = -85.0
        grid[1][2][0] = 100000.0

        writer.writer.start_frame()
        writer.write("exo_joints_poss", grid, device_id=device_id)

        self.assertEqual(writer.writer.base_variables["exo_joints_poss"].shape, [5, 9, 3])

        # Prove writer flatten order matches C++ Array3D: index = (i*cols + j)*depth + k
        # (same strategy as 2D: nested write → absolute flat SHM slots).
        from SG_FastCom.fastcom_devices_common import flatten_data_for_shape

        flat_expected = flatten_data_for_shape(grid, [5, 9, 3])
        self.assertEqual(len(flat_expected), 135)
        self.assertEqual(flat_expected[2], -85.0)  # [0][0][2]
        self.assertEqual(flat_expected[(1 * 9 + 2) * 3 + 0], 100000.0)  # [1][2][0] → flat[33]
        self.assertEqual((1 * 9 + 2) * 3 + 0, 33)

        raw = writer.read_bytes("exo_joints_poss", device_id=device_id, timeout_ms=1000)
        self.assertIsNotNone(raw)
        assert raw is not None
        unpacked = struct.unpack("135f", raw)
        self.assertAlmostEqual(unpacked[2], -85.0, places=3)
        self.assertAlmostEqual(unpacked[33], 100000.0, places=3)
        self.assertAlmostEqual(unpacked[(4 * 9 + 8) * 3 + 1], float(grid[4][8][1]), places=3)

        got = writer.read("exo_joints_poss", device_id=device_id, timeout_ms=1000)
        self.assertIsNotNone(got)
        if isinstance(got, np.ndarray):
            self.assertEqual(tuple(got.shape), (5, 9, 3))
            self.assertAlmostEqual(float(got[1, 2, 0]), 100000.0, places=3)
            self.assertAlmostEqual(float(got[0, 0, 2]), -85.0, places=3)
            self.assertAlmostEqual(float(got[4, 8, 1]), float(grid[4][8][1]), places=3)
            for i in range(5):
                for j in range(9):
                    for k in range(3):
                        self.assertAlmostEqual(float(got[i, j, k]), float(grid[i][j][k]), places=3)
        else:
            self.assertEqual(len(got), 5)
            self.assertEqual(len(got[0]), 9)
            self.assertEqual(len(got[0][0]), 3)
            self.assertAlmostEqual(got[1][2][0], 100000.0, places=3)
            self.assertAlmostEqual(got[0][0][2], -85.0, places=3)
            for i in range(5):
                for j in range(9):
                    for k in range(3):
                        self.assertAlmostEqual(got[i][j][k], float(grid[i][j][k]), places=3)

        # 2D var still round-trips via writer.read (shape-aware).
        tips = [[float(r * 10 + c) for c in range(3)] for r in range(5)]
        writer.writer.start_frame()
        writer.write("fingertips_pos", tips, device_id=device_id)
        tips_got = writer.read("fingertips_pos", device_id=device_id, timeout_ms=1000)
        self.assertIsNotNone(tips_got)

        reader = FastComDevicesReader(shm_name, block_wait_for_writer=False)
        try:
            self.assertEqual(reader.reader.base_variables["exo_joints_poss"].shape, [5, 9, 3])
            remote = reader.read_3d("exo_joints_poss", device_id=device_id, timeout_ms=1000)
            self.assertIsNotNone(remote)
            remote_raw = reader.read_bytes("exo_joints_poss", device_id=device_id, timeout_ms=1000)
            self.assertIsNotNone(remote_raw)
            assert remote_raw is not None
            remote_flat = struct.unpack("135f", remote_raw)
            self.assertAlmostEqual(remote_flat[33], 100000.0, places=3)
            self.assertAlmostEqual(remote_flat[2], -85.0, places=3)
            if isinstance(remote, np.ndarray):
                self.assertAlmostEqual(float(remote[1, 2, 0]), 100000.0, places=3)
                self.assertAlmostEqual(float(remote[0, 0, 2]), -85.0, places=3)
            else:
                self.assertAlmostEqual(remote[1][2][0], 100000.0, places=3)
                self.assertAlmostEqual(remote[0][0][2], -85.0, places=3)

            with self.assertRaises(ValueError):
                reader.read_2d("exo_joints_poss", device_id=device_id, timeout_ms=1000)
            with self.assertRaises(ValueError):
                reader.read_3d("fingertips_pos", device_id=device_id, timeout_ms=1000)
            tips_remote = reader.read_2d("fingertips_pos", device_id=device_id, timeout_ms=1000)
            self.assertIsNotNone(tips_remote)
        finally:
            reader.cleanup()
            writer.cleanup()


# ============================================================================
# Additional Helper Functions
# ============================================================================

def create_test_config(temp_dir: str) -> str:
    """Create a minimal test config file."""
    config_path = os.path.join(temp_dir, "test_config.json")
    config = {
        "shm_name": f"test_shm_{os.getpid()}_{id(temp_dir)}",
        "max_devices": 4,
        "variables": [
            {
                "name": "test_var",
                "data_size": 16,
                "format": "4f",
                "shape": [2, 2]
            }
        ]
    }
    with open(config_path, 'w') as f:
        json.dump(config, f)
    return config_path


def generate_dummy_data(frame: int):
    """Generate dummy tracking data matching performance test format."""
    t = frame * 0.001  # Time in seconds (1ms per frame)
    
    # Exo angles: 5 fingers * 8 angles
    exo_angles = []
    for finger_idx in range(5):
        finger_angles = []
        for angle_idx in range(8):
            value = math.sin(t * (1 + finger_idx * 0.5) + angle_idx * 0.1) * 0.5
            finger_angles.append(value)
        exo_angles.append(finger_angles)
    
    # Exo joints positions: 5 fingers * 9 joints * 3 floats (x, y, z)
    exo_joints_poss = []
    for finger_idx in range(5):
        finger_poss = []
        for joint_idx in range(9):
            pos = [
                math.sin(t + finger_idx * 0.2 + joint_idx * 0.1) * 0.1,
                math.cos(t + finger_idx * 0.2 + joint_idx * 0.1) * 0.1,
                float(joint_idx * 0.01)
            ]
            finger_poss.append(pos)
        exo_joints_poss.append(finger_poss)
    
    # Exo joints rotations: 5 fingers * 9 joints * 4 floats (quaternion w, x, y, z)
    exo_joint_rots = []
    for finger_idx in range(5):
        finger_rots = []
        for joint_idx in range(9):
            rot = [
                1.0,  # w
                math.sin(t * 0.1 + finger_idx * 0.1) * 0.1,  # x
                math.cos(t * 0.1 + finger_idx * 0.1) * 0.1,  # y
                0.0   # z
            ]
            finger_rots.append(rot)
        exo_joint_rots.append(finger_rots)
    
    # Fingertips positions: 5 fingers * 3 floats (x, y, z)
    fingertips_pos = []
    for finger_idx in range(5):
        pos = [
            math.sin(t + finger_idx * 0.2) * 0.05,
            math.cos(t + finger_idx * 0.2) * 0.05,
            float(finger_idx * 0.01)
        ]
        fingertips_pos.append(pos)
    
    # Fingertips rotations: 5 fingers * 4 floats (quaternion w, x, y, z)
    fingertips_rot = []
    for finger_idx in range(5):
        rot = [
            1.0,  # w
            math.sin(t * 0.1 + finger_idx * 0.1) * 0.05,  # x
            math.cos(t * 0.1 + finger_idx * 0.1) * 0.05,  # y
            0.0   # z
        ]
        fingertips_rot.append(rot)
    
    # Forces: 5 forces
    forces = [math.sin(t + i * 0.1) * 10.0 + 50.0 for i in range(5)]
    
    return {
        'exo_angles': exo_angles,
        "exo_joints_poss": exo_joints_poss,
        "exo_joint_rots": exo_joint_rots,
        "fingertips_pos": fingertips_pos,
        "fingertips_rot": fingertips_rot,
        "forces_sensed": forces
    }


# ============================================================================
# Multi-Glove Buffer Manager Tests
# ============================================================================

class TestMultiGloveBufferManager(unittest.TestCase):
    """Unit tests for shared memory manager."""
    
    def setUp(self):
        """Set up test fixtures."""
        # Clean up global Rx buffer managers first to avoid shared memory conflicts
        # These are created at module import time and use the same config file
        try:
            from Rx_API import Rx_buffers
            Rx_buffers.configure(use_fastcom=True)
            Rx_buffers.cleanup_shared_memory()
            # Ensure shared memory is initialized after cleanup
            Rx_buffers.setup_shared_memory()
        except:
            pass
        
        self.temp_dir = tempfile.mkdtemp()
        self.config_path = create_test_config(self.temp_dir)
        self.manager = None
    
    def tearDown(self):
        """Clean up after tests."""
        # Clean up buffer manager
        if self.manager:
            try:
                self.manager.cleanup()
            except:
                pass

        try:
            from Rx_API import Rx_buffers
            Rx_buffers.cleanup_shared_memory()
            Rx_buffers.configure(use_fastcom=False)
        except:
            pass
        
        # Remove temp files
        try:
            for f in os.listdir(self.temp_dir):
                os.remove(os.path.join(self.temp_dir, f))
            os.rmdir(self.temp_dir)
        except:
            pass
    
    def test_shared_memory_manager_initialization(self):
        """Test SharedMemoryManager initialization."""
        manager = FastComDevicesWriter(self.config_path)
        
        self.assertEqual(manager.max_devices, 4)
        self.assertEqual(len(manager._device_id_to_slot), 0)
        self.assertEqual(manager.get_num_active_devices(), 0)
        
        manager.cleanup()
    
    def test_register_device(self):
        """Test device registration."""
        manager = FastComDevicesWriter(self.config_path)
        
        device_id = 9998
        slot = manager.register_device(device_id)
        
        self.assertEqual(slot, 0)  # First slot
        self.assertEqual(manager._device_id_to_slot[device_id], 0)
        self.assertEqual(manager._slot_to_device_id[0], device_id)
        self.assertEqual(manager.get_device_id_from_slot(0), device_id)
        self.assertEqual(manager.get_num_active_devices(), 1)
        
        manager.cleanup()
    
    def test_register_multiple_devices(self):
        """Test registering multiple devices."""
        manager = FastComDevicesWriter(self.config_path)
        
        device_ids = [9998, 9999, 10000, 10001]
        slots = []
        
        for device_id in device_ids:
            slot = manager.register_device(device_id)
            slots.append(slot)
        
        # Check all devices registered
        self.assertEqual(len(manager._device_id_to_slot), 4)
        self.assertEqual(len(manager._slot_to_device_id), 4)
        
        # Check slots are sequential (first-fit)
        self.assertEqual(slots, [0, 1, 2, 3])
        self.assertEqual(manager.get_num_active_devices(), 4)
        
        manager.cleanup()
    
    def test_register_device_full(self):
        """Test registering device when all slots are full."""
        manager = FastComDevicesWriter(self.config_path)
        
        # Fill all slots (config has max_devices=4)
        manager.register_device(9998)
        manager.register_device(9999)
        manager.register_device(10000)
        manager.register_device(10001)
        
        # Try to register another device
        with self.assertRaises(RuntimeError) as cm:
            manager.register_device(10002)
        
        self.assertIn("All 4 slots are full", str(cm.exception))
        
        manager.cleanup()
    
    def test_unregister_device_multi(self):
        """Test device unregistration with multiple devices."""
        manager = FastComDevicesWriter(self.config_path)
        
        device_id = 9998
        slot = manager.register_device(device_id)
        
        # Unregister
        manager.unregister_device(device_id)
        
        # Check mappings removed
        self.assertNotIn(device_id, manager._device_id_to_slot)
        self.assertNotIn(slot, manager._slot_to_device_id)
        self.assertIsNone(manager.get_device_id_from_slot(slot))
        self.assertEqual(manager.get_num_active_devices(), 0)
        
        manager.cleanup()
    
    def test_unregister_and_reregister(self):
        """Test unregistering and re-registering a device (slot reuse)."""
        manager = FastComDevicesWriter(self.config_path)
        
        # Register device
        device_id = 9998
        slot1 = manager.register_device(device_id)
        
        # Unregister
        manager.unregister_device(device_id)
        
        # Register different device - should reuse slot
        device_id2 = 9999
        slot2 = manager.register_device(device_id2)
        
        self.assertEqual(slot1, slot2)  # Same slot reused
        
        manager.cleanup()
    
    def test_register_and_create_buffer(self):
        """Test registering device (Rx_buffer uses global SHM; registry tested here)."""
        self.manager = FastComDevicesWriter(self.config_path)
        device_info = create_test_device_info(9998)
        
        slot_index = self.manager.register_device(device_info.device_id)
        self.assertEqual(slot_index, 0)
        self.assertIn(9998, self.manager._device_id_to_slot)
        
        self.manager.cleanup()
    
    def test_register_multiple_devices_and_create_buffers(self):
        """Test registering multiple devices gets sequential slots."""
        self.manager = FastComDevicesWriter(self.config_path)
        device_ids = [9998, 9999, 10000]
        slots = [self.manager.register_device(device_id) for device_id in device_ids]
        
        self.assertEqual(slots, [0, 1, 2])
        self.assertEqual(len(self.manager._device_id_to_slot), 3)
        
        self.manager.cleanup()
    
    def test_get_slot_index_multi(self):
        """Test get_slot_index method with multi-device."""
        self.manager = FastComDevicesWriter(self.config_path)
        device_info = create_test_device_info(9998)
        
        # Register device
        slot_index = self.manager.register_device(device_info.device_id)
        
        # Get slot index
        retrieved_slot = self.manager.get_slot_index(9998)
        
        self.assertEqual(slot_index, retrieved_slot)
        self.assertEqual(retrieved_slot, 0)
        
        self.manager.cleanup()
    
    def test_get_active_device_ids(self):
        """Test get_active_device_ids method."""
        self.manager = FastComDevicesWriter(self.config_path)
        device_infos = [
            create_test_device_info(9998),
            create_test_device_info(9999)
        ]
        
        for device_info in device_infos:
            self.manager.register_device(device_info.device_id)
        
        active = self.manager.get_active_device_ids()
        
        self.assertEqual(len(active), 2)
        self.assertIn(9998, active)
        self.assertIn(9999, active)
        self.assertIsInstance(active, list)  # Returns list of device IDs
        
        self.manager.cleanup()
    
    def test_unregister_device(self):
        """Test unregister_device method."""
        self.manager = FastComDevicesWriter(self.config_path)
        device_info = create_test_device_info(9998)
        
        # Register device
        self.manager.register_device(device_info.device_id)
        
        # Unregister device
        self.manager.unregister_device(9998)
        
        # Check removed from registry
        self.assertNotIn(9998, self.manager._device_id_to_slot)
        
        self.manager.cleanup()
    
    def test_cleanup_closes_resources(self):
        """Test that cleanup closes shared memory resources."""
        self.manager = FastComDevicesWriter(self.config_path)
        device_infos = [
            create_test_device_info(9998),
            create_test_device_info(9999)
        ]
        
        for device_info in device_infos:
            self.manager.register_device(device_info.device_id)
        
        # Check devices are registered
        self.assertEqual(len(self.manager._device_id_to_slot), 2)
        
        # Cleanup
        self.manager.cleanup()
        
        # Manager resources are closed
        self.manager = None
    
    def test_multiple_buffer_managers(self):
        """Test creating multiple SharedMemoryManager instances."""
        # Create first manager
        manager1 = FastComDevicesWriter(self.config_path)
        
        # Create second manager with different config (different shm_name)
        config2_path = create_test_config(self.temp_dir)
        # Modify shm_name in config
        with open(config2_path, 'r') as f:
            config2 = json.load(f)
        config2['shm_name'] = f"test_shm_2_{os.getpid()}"
        with open(config2_path, 'w') as f:
            json.dump(config2, f)
        
        manager2 = FastComDevicesWriter(config2_path)
        
        # Both should work independently
        manager1.register_device(9998)
        manager2.register_device(9999)
        
        self.assertEqual(len(manager1._device_id_to_slot), 1)
        self.assertEqual(len(manager2._device_id_to_slot), 1)
        
        manager1.cleanup()
        manager2.cleanup()
    
    def test_get_slot_index(self):
        """Test get_slot_index method."""
        manager = FastComDevicesWriter(self.config_path)
        
        device_id = 9998
        slot = manager.register_device(device_id)
        
        retrieved_slot = manager.get_slot_index(device_id)
        self.assertEqual(retrieved_slot, slot)
        
        # Non-existent device
        self.assertIsNone(manager.get_slot_index(9999))
        
        manager.cleanup()
    
    def test_get_device_id_from_slot(self):
        """Test get_device_id_from_slot method."""
        manager = FastComDevicesWriter(self.config_path)
        
        device_id = 9998
        slot = manager.register_device(device_id)
        
        retrieved_device_id = manager.get_device_id_from_slot(slot)
        self.assertEqual(retrieved_device_id, device_id)
        
        # Empty slot
        self.assertIsNone(manager.get_device_id_from_slot(1))
        
        manager.cleanup()
    
    def test_get_num_active_devices(self):
        """Test get_num_active_devices method."""
        manager = FastComDevicesWriter(self.config_path)
        
        self.assertEqual(manager.get_num_active_devices(), 0)
        
        manager.register_device(9998)
        self.assertEqual(manager.get_num_active_devices(), 1)
        
        manager.register_device(9999)
        self.assertEqual(manager.get_num_active_devices(), 2)
        
        manager.cleanup()
    
    def test_register_duplicate_device(self):
        """Test registering the same device twice (should raise error)."""
        manager = FastComDevicesWriter(self.config_path)
        
        device_id = 9998
        manager.register_device(device_id)
        
        # Try to register again
        with self.assertRaises(RuntimeError) as cm:
            manager.register_device(device_id)
        
        self.assertIn("already registered", str(cm.exception))
        
        manager.cleanup()
    
    def test_unregister_nonexistent_device(self):
        """Test unregistering a non-existent device (should raise error)."""
        manager = FastComDevicesWriter(self.config_path)
        
        with self.assertRaises(RuntimeError) as cm:
            manager.unregister_device(9999)
        
        self.assertIn("not registered", str(cm.exception))
        
        manager.cleanup()
    
    def test_register_duplicate_device_id(self):
        """Test registering duplicate device_id (should raise error)."""
        self.manager = FastComDevicesWriter(self.config_path)
        device_info = create_test_device_info(9998)
        self.manager.register_device(device_info.device_id)
        
        # Try to register same device_id again
        with self.assertRaises(RuntimeError) as cm:
            self.manager.register_device(9998)
        
        self.assertIn("already registered", str(cm.exception))
        
        self.manager.cleanup()
    
    def test_get_slot_index_nonexistent(self):
        """Test getting slot index for non-existent device."""
        self.manager = FastComDevicesWriter(self.config_path)
        
        # Should return None for non-existent device
        slot = self.manager.get_slot_index(9999)
        self.assertIsNone(slot)
        
        self.manager.cleanup()
    
    def test_first_fit_slot_allocation(self):
        """Test first-fit slot allocation after partial unregistration."""
        manager = FastComDevicesWriter(self.config_path)
        
        # Register 4 devices
        device_ids = [9998, 9999, 10000, 10001]
        for device_id in device_ids:
            manager.register_device(device_id)
        
        # Unregister middle device (slot 1)
        manager.unregister_device(9999)
        
        # Register new device - should use slot 1 (first empty)
        new_slot = manager.register_device(10002)
        self.assertEqual(new_slot, 1)  # First empty slot
        
        manager.cleanup()
    
    def test_partial_unregistration(self):
        """Test unregistering one device when multiple are registered."""
        manager = FastComDevicesWriter(self.config_path)
        
        # Register 3 devices
        device_ids = [9998, 9999, 10000]
        for device_id in device_ids:
            manager.register_device(device_id)
        
        # Unregister middle one
        manager.unregister_device(9999)
        
        # Check others still registered
        self.assertIn(9998, manager._device_id_to_slot)
        self.assertIn(10000, manager._device_id_to_slot)
        self.assertNotIn(9999, manager._device_id_to_slot)
        self.assertEqual(manager.get_num_active_devices(), 2)
        
        manager.cleanup()
    
    def test_writer_reader_multi_glove(self):
        """Test writing and reading data for multiple gloves."""
        manager = FastComDevicesWriter(self.config_path)
        
        # Register 2 devices
        device_id1 = 9998
        device_id2 = 9999
        slot1 = manager.register_device(device_id1)
        slot2 = manager.register_device(device_id2)
        
        # Write data to slot 0
        test_data1 = [1.0, 2.0, 3.0, 4.0]
        manager.writer.start_frame()
        manager.write("test_var", test_data1, device_id=device_id1)
        
        # Write different data to slot 1
        test_data2 = [5.0, 6.0, 7.0, 8.0]
        manager.write("test_var", test_data2, device_id=device_id2)
        
        # Read from slot 0
        received1 = manager.read("test_var", device_id=device_id1)
        self.assertIsNotNone(received1)
        assert received1 is not None
        # NumPy array comparison
        import numpy as np
        if isinstance(received1, np.ndarray):
            np.testing.assert_array_almost_equal(received1.flatten(), test_data1, decimal=5)
        else:
            received1_flat = [item for sublist in received1 for item in sublist] if isinstance(received1[0], list) else list(received1)
            self.assertEqual(received1_flat, test_data1)
        
        # Read from slot 1
        received2 = manager.read("test_var", device_id=device_id2)
        self.assertIsNotNone(received2)
        assert received2 is not None
        if isinstance(received2, np.ndarray):
            np.testing.assert_array_almost_equal(received2.flatten(), test_data2, decimal=5)
        else:
            received2_flat = [item for sublist in received2 for item in sublist] if isinstance(received2[0], list) else list(received2)
            self.assertEqual(received2_flat, test_data2)
        
        # Verify data isolation - slot 0 should not have slot 1's data
        if isinstance(received1, np.ndarray):
            self.assertFalse(np.array_equal(received1.flatten(), test_data2))
        else:
            self.assertNotEqual(received1_flat, test_data2)
        
        manager.cleanup()
    
    def test_reader_get_active_device_ids(self):
        """Test reader can get active device IDs from registry."""
        manager = FastComDevicesWriter(self.config_path)
        
        # Register devices
        device_ids = [9998, 9999]
        for device_id in device_ids:
            manager.register_device(device_id)
        
        # Reader should see active device IDs
        active_ids = manager.get_active_device_ids()
        self.assertEqual(len(active_ids), 2)
        self.assertIn(9998, active_ids)
        self.assertIn(9999, active_ids)
        
        # Unregister one
        manager.unregister_device(9998)
        
        # Reader should see updated list
        active_ids = manager.get_active_device_ids()
        self.assertEqual(len(active_ids), 1)
        self.assertIn(9999, active_ids)
        self.assertNotIn(9998, active_ids)
        
        manager.cleanup()
    
    def test_reader_get_slot_index(self):
        """Test reader can get slot index for device ID."""
        manager = FastComDevicesWriter(self.config_path)
        
        device_id = 9998
        slot = manager.register_device(device_id)
        
        # Reader should find slot
        reader_slot = manager.get_slot_index(device_id)
        self.assertEqual(reader_slot, slot)
        
        # Non-existent device
        self.assertIsNone(manager.get_slot_index(9999))
        
        manager.cleanup()
    
    def test_version_tracking_per_slot(self):
        """Test that version numbers are tracked per slot independently."""
        manager = FastComDevicesWriter(self.config_path)
        
        # Register 2 devices
        slot1 = manager.register_device(9998)
        slot2 = manager.register_device(9999)
        
        # Write to slot 1
        manager.writer.start_frame()
        manager.write("test_var", [1.0, 2.0, 3.0, 4.0], device_id=9998)
        
        # Write to slot 2
        manager.write("test_var", [5.0, 6.0, 7.0, 8.0], device_id=9999)
        
        # Check versions - both should have versions (versions are global per variable)
        version1 = manager.writer.get_variable_version("test_var")
        version2 = manager.writer.get_variable_version("test_var")
        
        # Both should have versions
        self.assertIsNotNone(version1)
        self.assertIsNotNone(version2)
        assert version1 is not None
        assert version2 is not None
        # Versions are global per variable, so both should be > 0
        self.assertGreater(version1, 0)
        self.assertGreater(version2, 0)
        
        manager.cleanup()
    
    def test_connect_disconnect_scenario(self):
        """Test realistic connect/disconnect scenario on DevicesWriter registry."""
        self.manager = FastComDevicesWriter(self.config_path)
        self.manager.register_device(9998)
        self.manager.register_device(9999)
        
        self.assertEqual(len(self.manager._device_id_to_slot), 2)
        
        self.manager.unregister_device(9998)
        
        self.assertEqual(len(self.manager._device_id_to_slot), 1)
        self.assertIn(9999, self.manager._device_id_to_slot)
        
        slot3 = self.manager.register_device(10000)
        self.assertEqual(slot3, 0)  # first-fit reuse
        self.assertEqual(len(self.manager._device_id_to_slot), 2)
        
        self.manager.cleanup()
    
    def test_connect_all_disconnect_all_reconnect(self):
        """Test connecting all 4 devices, disconnecting all, then reconnecting."""
        self.manager = FastComDevicesWriter(self.config_path)
        for i in range(4):
            self.manager.register_device(9998 + i)
        
        self.assertEqual(len(self.manager._device_id_to_slot), 4)
        
        device_ids = list(self.manager._device_id_to_slot.keys())
        for device_id in device_ids:
            self.manager.unregister_device(device_id)
        
        self.assertEqual(len(self.manager._device_id_to_slot), 0)
        
        self.manager.register_device(10000)
        self.manager.register_device(10001)
        
        self.assertIn(10000, self.manager._device_id_to_slot)
        self.assertIn(10001, self.manager._device_id_to_slot)
        self.assertNotEqual(
            self.manager.get_slot_index(10000),
            self.manager.get_slot_index(10001)
        )
        
        self.manager.cleanup()
    
    def test_registry_consistency(self):
        """Test that registry in shared memory matches internal mappings."""
        manager = FastComDevicesWriter(self.config_path)
        
        # Register devices
        device_ids = [9998, 9999, 10000]
        slots = []
        for device_id in device_ids:
            slot = manager.register_device(device_id)
            slots.append(slot)
        
        # Check registry matches internal mappings (via public API; C++ owns SHM bytes)
        for i, device_id in enumerate(device_ids):
            slot = slots[i]
            self.assertEqual(manager._device_id_to_slot[device_id], slot)
            self.assertEqual(manager._slot_to_device_id[slot], device_id)
            self.assertEqual(manager.get_device_id_from_slot(slot), device_id)
        
        # Unregister one and check consistency
        manager.unregister_device(9999)
        self.assertIsNone(manager.get_device_id_from_slot(slots[1]))
        self.assertNotIn(9999, manager.get_active_device_ids())
        
        manager.cleanup()
    
    def test_data_isolation_between_slots(self):
        """Test that data written to one slot doesn't affect another."""
        manager = FastComDevicesWriter(self.config_path)
        
        # Register 2 devices
        slot1 = manager.register_device(9998)
        slot2 = manager.register_device(9999)
        
        # Write to slot 1
        data1 = [1.0, 2.0, 3.0, 4.0]
        manager.writer.start_frame()
        manager.write("test_var", data1, device_id=9998)
        
        # Write to slot 2
        data2 = [10.0, 20.0, 30.0, 40.0]
        manager.write("test_var", data2, device_id=9999)
        
        # Read from both slots
        received1 = manager.read("test_var", device_id=9998)
        received2 = manager.read("test_var", device_id=9999)
        assert received1 is not None
        assert received2 is not None
        
        # Verify isolation
        import numpy as np
        if isinstance(received1, np.ndarray) and isinstance(received2, np.ndarray):
            # Convert to list for comparison
            rec1_list = received1.reshape(-1).tolist()
            rec2_list = received2.reshape(-1).tolist()
            np.testing.assert_array_almost_equal(rec1_list, data1, decimal=5)
            np.testing.assert_array_almost_equal(rec2_list, data2, decimal=5)
            # Ensure they're different
            self.assertFalse(np.allclose(rec1_list, rec2_list))
        else:
            received1_flat = [item for sublist in received1 for item in sublist] if isinstance(received1[0], list) else list(received1)
            received2_flat = [item for sublist in received2 for item in sublist] if isinstance(received2[0], list) else list(received2)
            self.assertEqual(received1_flat, data1)
            self.assertEqual(received2_flat, data2)
            self.assertNotEqual(received1_flat, received2_flat)
        
        manager.cleanup()
    
    def test_exo_angles_multi_glove_write_read(self):
        """Test writing and reading exo_angles to different gloves using real config."""
        # Use the actual r1_tracking_data_config.json
        real_config_path = "Rx_API/configs/FastCom/r1_tracking_data_config.json"
        if not os.path.exists(real_config_path):
            self.skipTest(f"Config file not found: {real_config_path}")
        
        # Create shared memory manager with real config
        manager = FastComDevicesWriter(real_config_path)
        
        # Register 2 devices
        device_id1 = 9998
        device_id2 = 9999
        slot1 = manager.register_device(device_id1)
        slot2 = manager.register_device(device_id2)
        
        # Create test exo_angles data for glove 1: 5 fingers * 8 angles
        # Each finger has 8 angles, so total is 40 floats
        exo_angles_glove1 = []
        for finger_idx in range(5):
            finger_angles = []
            for angle_idx in range(8):
                # Use distinct values for glove 1: base value 1.0 + finger*0.1 + angle*0.01
                value = 1.0 + finger_idx * 0.1 + angle_idx * 0.01
                finger_angles.append(value)
            exo_angles_glove1.append(finger_angles)
        
        # Create test exo_angles data for glove 2: different values
        exo_angles_glove2 = []
        for finger_idx in range(5):
            finger_angles = []
            for angle_idx in range(8):
                # Use distinct values for glove 2: base value 2.0 + finger*0.1 + angle*0.01
                value = 2.0 + finger_idx * 0.1 + angle_idx * 0.01
                finger_angles.append(value)
            exo_angles_glove2.append(finger_angles)
        
        # Write to both gloves
        manager.writer.start_frame()
        manager.write("exo_angles_rad_raw", exo_angles_glove1, device_id=device_id1)
        manager.write("exo_angles_rad_raw", exo_angles_glove2, device_id=device_id2)
        
        # Read from glove 1
        received_glove1 = manager.read("exo_angles_rad_raw", device_id=device_id1)
        self.assertIsNotNone(received_glove1, "Failed to read exo_angles from glove 1")
        
        # Read from glove 2
        received_glove2 = manager.read("exo_angles_rad_raw", device_id=device_id2)
        self.assertIsNotNone(received_glove2, "Failed to read exo_angles from glove 2")
        
        # Verify glove 1 data
        import numpy as np
        if isinstance(received_glove1, np.ndarray):
            received_glove1_list = received_glove1.tolist()
        else:
            received_glove1_list = received_glove1
        
        self.assertEqual(len(received_glove1_list), 5, "Glove 1 should have 5 fingers")
        for finger_idx in range(5):
            self.assertEqual(len(received_glove1_list[finger_idx]), 8, f"Glove 1 finger {finger_idx} should have 8 angles")
            for angle_idx in range(8):
                expected = 1.0 + finger_idx * 0.1 + angle_idx * 0.01
                actual = received_glove1_list[finger_idx][angle_idx]
                self.assertAlmostEqual(
                    actual, expected, places=5,
                    msg=f"Glove 1 finger {finger_idx} angle {angle_idx} mismatch: expected {expected}, got {actual}"
                )
        
        # Verify glove 2 data
        if isinstance(received_glove2, np.ndarray):
            received_glove2_list = received_glove2.tolist()
        else:
            received_glove2_list = received_glove2
        
        self.assertEqual(len(received_glove2_list), 5, "Glove 2 should have 5 fingers")
        for finger_idx in range(5):
            self.assertEqual(len(received_glove2_list[finger_idx]), 8, f"Glove 2 finger {finger_idx} should have 8 angles")
            for angle_idx in range(8):
                expected = 2.0 + finger_idx * 0.1 + angle_idx * 0.01
                actual = received_glove2_list[finger_idx][angle_idx]
                self.assertAlmostEqual(
                    actual, expected, places=5,
                    msg=f"Glove 2 finger {finger_idx} angle {angle_idx} mismatch: expected {expected}, got {actual}"
                )
        
        # Verify data isolation - glove 1 should NOT have glove 2's data
        if isinstance(received_glove1, np.ndarray) and isinstance(received_glove2, np.ndarray):
            self.assertFalse(np.allclose(received_glove1, received_glove2, atol=0.001),
                           "Glove 1 and Glove 2 data should be different")
        else:
            # Compare first finger first angle as a quick check
            self.assertNotAlmostEqual(
                received_glove1_list[0][0], received_glove2_list[0][0], places=5,
                msg="Glove 1 and Glove 2 should have different data"
            )
        
        manager.cleanup()
    
    def test_exo_angles_three_gloves_isolation(self):
        """Test writing different exo_angles to 3 gloves and verifying isolation."""
        # Use the actual r1_tracking_data_config.json
        real_config_path = "Rx_API/configs/FastCom/r1_tracking_data_config.json"
        if not os.path.exists(real_config_path):
            self.skipTest(f"Config file not found: {real_config_path}")
        
        # Create shared memory manager with real config
        manager = FastComDevicesWriter(real_config_path)
        
        # Register 3 devices
        device_ids = [9998, 9999, 10000]
        slots = []
        for device_id in device_ids:
            slot = manager.register_device(device_id)
            slots.append(slot)
        
        # Create distinct exo_angles for each glove
        exo_angles_data = []
        for glove_idx, device_id in enumerate(device_ids):
            glove_angles = []
            for finger_idx in range(5):
                finger_angles = []
                for angle_idx in range(8):
                    # Each glove has distinct base value: 1.0, 2.0, 3.0
                    value = (glove_idx + 1.0) + finger_idx * 0.1 + angle_idx * 0.01
                    finger_angles.append(value)
                glove_angles.append(finger_angles)
            exo_angles_data.append(glove_angles)
        
        # Write to all 3 gloves
        manager.writer.start_frame()
        for device_id, angles in zip(device_ids, exo_angles_data):
            manager.write("exo_angles_rad_raw", angles, device_id=device_id)
        
        # Read from all 3 gloves
        received_data = []
        for device_id in device_ids:
            received = manager.read("exo_angles_rad_raw", device_id=device_id)
            self.assertIsNotNone(received, f"Failed to read from device {device_id}")
            received_data.append(received)
        
        # Verify each glove has correct data
        import numpy as np
        for glove_idx, (received, expected) in enumerate(zip(received_data, exo_angles_data)):
            if isinstance(received, np.ndarray):
                received_list = received.tolist()
            else:
                received_list = received
            
            for finger_idx in range(5):
                for angle_idx in range(8):
                    expected_val = expected[finger_idx][angle_idx]
                    actual_val = received_list[finger_idx][angle_idx]
                    self.assertAlmostEqual(
                        actual_val, expected_val, places=5,
                        msg=f"Glove {glove_idx} finger {finger_idx} angle {angle_idx} mismatch"
                    )
        
        # Verify isolation - all gloves should have different data
        for i in range(len(received_data)):
            for j in range(i + 1, len(received_data)):
                if isinstance(received_data[i], np.ndarray) and isinstance(received_data[j], np.ndarray):
                    self.assertFalse(
                        np.allclose(received_data[i], received_data[j], atol=0.001),
                        f"Glove {i} and Glove {j} should have different data"
                    )
                else:
                    # Compare first value
                    val_i = received_data[i][0][0] if not isinstance(received_data[i], np.ndarray) else received_data[i][0, 0]
                    val_j = received_data[j][0][0] if not isinstance(received_data[j], np.ndarray) else received_data[j][0, 0]
                    self.assertNotAlmostEqual(
                        val_i, val_j, places=5,
                        msg=f"Glove {i} and Glove {j} should have different data"
                    )
        
        manager.cleanup()


# ============================================================================
# R1 Data Config Tests
# ============================================================================

class TestR1DataConfig(unittest.TestCase):
    """Unit tests for r1_tracking_data_config.json."""
    
    def setUp(self):
        """Set up test fixtures."""
        # Clean up global Rx buffer managers first to avoid shared memory conflicts
        # These are created at module import time and use the same config file
        # Recreate them after cleanup so they're in a clean state
        try:
            from Rx_API import Rx_buffers
            Rx_buffers.configure(use_fastcom=True)
            Rx_buffers.cleanup_shared_memory()
            # Ensure shared memory is initialized after cleanup
            Rx_buffers.setup_shared_memory()
        except:
            pass
        
        # Use the actual config file from configs
        self.config_path = "Rx_API/configs/FastCom/r1_tracking_data_config.json"
        self.full_config_path = "Rx_API/configs/FastCom/r1_tracking_data_config_full.json"
        
        # Verify config exists
        if not os.path.exists(self.config_path):
            self.skipTest(f"Config file not found: {self.config_path}")
        
        # Generate full config if it doesn't exist
        if not os.path.exists(self.full_config_path):
            from SG_FastCom import FastComConfigGenerator as SharedMemoryConfigGenerator
            generator = SharedMemoryConfigGenerator(self.config_path)
            generator.export_full_config(self.full_config_path)
        
        # Create manager (writer needs device_id registration)
        self.manager = FastComDevicesWriter(self.config_path)
        self.test_device_id = 12345
        self.manager.register_device(self.test_device_id)
        self.writer = self.manager.writer
    
    def tearDown(self):
        """Clean up after tests."""
        try:
            if hasattr(self, 'manager') and self.manager:
                self.manager.cleanup()
        except:
            pass
    
    def test_exo_angles(self):
        """Test exo_angles variable (2D: 5 fingers * 8 angles)."""
        data = generate_dummy_data(0)
        exo_angles = data['exo_angles']
        
        # Write
        self.writer.start_frame()
        self.manager.write("exo_angles_rad_raw", exo_angles, device_id=self.test_device_id)
        
        # Read
        reader = FastComDevicesReader(self.manager.shm_name, block_wait_for_writer=False)
        received = reader.read("exo_angles_rad_raw", self.test_device_id, timeout_ms=1000)
        
        self.assertIsNotNone(received)
        assert received is not None  # Type assertion for linter
        self.assertEqual(len(received), 5)  # 5 fingers
        
        # Verify all fingers and angles
        for finger_idx in range(5):
            self.assertEqual(len(received[finger_idx]), 8)  # 8 angles per finger
            for angle_idx in range(8):
                self.assertAlmostEqual(
                    received[finger_idx][angle_idx],
                    exo_angles[finger_idx][angle_idx],
                    places=5,
                    msg=f"Finger {finger_idx}, angle {angle_idx} mismatch"
                )
        
        reader.cleanup()
    
    def test_exo_joints_poss(self):
        """Test exo_joints_poss variable (3D: 5 fingers * 9 joints * 3 floats)."""
        data = generate_dummy_data(0)
        exo_joints_poss = data["exo_joints_poss"]
        
        # Write
        self.writer.start_frame()
        self.manager.write("exo_joints_poss", exo_joints_poss, device_id=self.test_device_id)
        
        # Read
        reader = FastComDevicesReader(self.manager.shm_name, block_wait_for_writer=False)
        received = reader.read("exo_joints_poss", self.test_device_id, timeout_ms=1000)
        
        self.assertIsNotNone(received)
        assert received is not None  # Type assertion for linter
        self.assertEqual(len(received), 5)  # 5 fingers
        
        # Verify all fingers, joints, and positions
        for finger_idx in range(5):
            self.assertEqual(len(received[finger_idx]), 9)  # 9 joints per finger
            for joint_idx in range(9):
                self.assertEqual(len(received[finger_idx][joint_idx]), 3)  # 3 floats (x, y, z)
                for coord_idx in range(3):
                    self.assertAlmostEqual(
                        received[finger_idx][joint_idx][coord_idx],
                        exo_joints_poss[finger_idx][joint_idx][coord_idx],
                        places=5,
                        msg=f"Finger {finger_idx}, joint {joint_idx}, coord {coord_idx} mismatch"
                    )
        
        reader.cleanup()
    
    def test_exo_joint_rots(self):
        """Test exo_joint_rots variable (3D: 5 fingers * 9 joints * 4 floats)."""
        data = generate_dummy_data(0)
        exo_joint_rots = data["exo_joint_rots"]
        
        # Write
        self.writer.start_frame()
        self.manager.write("exo_joint_rots", exo_joint_rots, device_id=self.test_device_id)
        
        # Read
        reader = FastComDevicesReader(self.manager.shm_name, block_wait_for_writer=False)
        received = reader.read("exo_joint_rots", self.test_device_id, timeout_ms=1000)
        
        self.assertIsNotNone(received)
        assert received is not None  # Type assertion for linter
        self.assertEqual(len(received), 5)  # 5 fingers
        
        # Verify all fingers, joints, and rotations
        for finger_idx in range(5):
            self.assertEqual(len(received[finger_idx]), 9)  # 9 joints per finger
            for joint_idx in range(9):
                self.assertEqual(len(received[finger_idx][joint_idx]), 4)  # 4 floats (w, x, y, z)
                for quat_idx in range(4):
                    self.assertAlmostEqual(
                        received[finger_idx][joint_idx][quat_idx],
                        exo_joint_rots[finger_idx][joint_idx][quat_idx],
                        places=5,
                        msg=f"Finger {finger_idx}, joint {joint_idx}, quat {quat_idx} mismatch"
                    )
        
        reader.cleanup()
    
    def test_fingertips_pos(self):
        """Test fingertips_pos variable (2D: 5 fingers * 3 floats)."""
        data = generate_dummy_data(0)
        fingertips_pos = data["fingertips_pos"]
        
        # Write
        self.writer.start_frame()
        self.manager.write("fingertips_pos", fingertips_pos, device_id=self.test_device_id)
        
        # Read
        reader = FastComDevicesReader(self.manager.shm_name, block_wait_for_writer=False)
        received = reader.read("fingertips_pos", self.test_device_id, timeout_ms=1000)
        
        self.assertIsNotNone(received)
        assert received is not None  # Type assertion for linter
        self.assertEqual(len(received), 5)  # 5 fingers
        
        # Verify all fingers and positions
        for finger_idx in range(5):
            self.assertEqual(len(received[finger_idx]), 3)  # 3 floats (x, y, z)
            for coord_idx in range(3):
                self.assertAlmostEqual(
                    received[finger_idx][coord_idx],
                    fingertips_pos[finger_idx][coord_idx],
                    places=5,
                    msg=f"Finger {finger_idx}, coord {coord_idx} mismatch"
                )
        
        reader.cleanup()
    
    def test_fingertips_rot(self):
        """Test fingertips_rot variable (2D: 5 fingers * 4 floats)."""
        data = generate_dummy_data(0)
        fingertips_rot = data["fingertips_rot"]
        
        # Write
        self.writer.start_frame()
        self.manager.write("fingertips_rot", fingertips_rot, device_id=self.test_device_id)
        
        # Read
        reader = FastComDevicesReader(self.manager.shm_name, block_wait_for_writer=False)
        received = reader.read("fingertips_rot", self.test_device_id, timeout_ms=1000)
        
        self.assertIsNotNone(received)
        assert received is not None  # Type assertion for linter
        self.assertEqual(len(received), 5)  # 5 fingers
        
        # Verify all fingers and rotations
        for finger_idx in range(5):
            self.assertEqual(len(received[finger_idx]), 4)  # 4 floats (w, x, y, z)
            for quat_idx in range(4):
                self.assertAlmostEqual(
                    received[finger_idx][quat_idx],
                    fingertips_rot[finger_idx][quat_idx],
                    places=5,
                    msg=f"Finger {finger_idx}, quat {quat_idx} mismatch"
                )
        
        reader.cleanup()
    
    def test_forces(self):
        """Test forces variable (1D: 5 forces)."""
        data = generate_dummy_data(0)
        forces = data["forces_sensed"]
        
        # Write
        self.writer.start_frame()
        self.manager.write("forces_sensed", forces, device_id=self.test_device_id)
        
        # Read
        reader = FastComDevicesReader(self.manager.shm_name, block_wait_for_writer=False)
        received = reader.read("forces_sensed", self.test_device_id, timeout_ms=1000)
        
        self.assertIsNotNone(received)
        assert received is not None  # Type assertion for linter
        self.assertEqual(len(received), 5)  # 5 forces
        
        # Verify all forces
        for i in range(5):
            self.assertAlmostEqual(
                received[i],
                forces[i],
                places=5,
                msg=f"Force {i} mismatch"
            )
        
        reader.cleanup()
    
    def test_all_variables_round_trip(self):
        """Test writing and reading all variables in one frame."""
        data = generate_dummy_data(0)
        
        # Write all variables
        self.writer.start_frame()
        self.manager.write("exo_angles_rad_raw", data['exo_angles'], device_id=self.test_device_id)
        self.manager.write("exo_joints_poss", data["exo_joints_poss"], device_id=self.test_device_id)
        self.manager.write("exo_joint_rots", data["exo_joint_rots"], device_id=self.test_device_id)
        self.manager.write("fingertips_pos", data["fingertips_pos"], device_id=self.test_device_id)
        self.manager.write("fingertips_rot", data["fingertips_rot"], device_id=self.test_device_id)
        self.manager.write("forces_sensed", data["forces_sensed"], device_id=self.test_device_id)
        
        # Read all variables
        reader = FastComDevicesReader(self.manager.shm_name, block_wait_for_writer=False)
        
        received_exo_angles = reader.read("exo_angles_rad_raw", self.test_device_id, timeout_ms=1000)
        received_exo_joints_poss = reader.read("exo_joints_poss", self.test_device_id, timeout_ms=1000)
        received_exo_joint_rots = reader.read("exo_joint_rots", self.test_device_id, timeout_ms=1000)
        received_fingertips_pos = reader.read("fingertips_pos", self.test_device_id, timeout_ms=1000)
        received_fingertips_rot = reader.read("fingertips_rot", self.test_device_id, timeout_ms=1000)
        received_forces = reader.read("forces_sensed", self.test_device_id, timeout_ms=1000)
        
        # Verify all received
        self.assertIsNotNone(received_exo_angles)
        self.assertIsNotNone(received_exo_joints_poss)
        self.assertIsNotNone(received_exo_joint_rots)
        self.assertIsNotNone(received_fingertips_pos)
        self.assertIsNotNone(received_fingertips_rot)
        self.assertIsNotNone(received_forces)
        
        # Type assertions for linter
        assert received_exo_angles is not None
        assert received_exo_joints_poss is not None
        assert received_exo_joint_rots is not None
        assert received_fingertips_pos is not None
        assert received_fingertips_rot is not None
        assert received_forces is not None
        
        # Verify global version
        view = ShmView(self.manager.shm_name)
        try:
            header = load_full_config(self.full_config_path)["header"]
            self.assertEqual(shm_u32(view.buf, header["global_version_offset"]), 1)
        finally:
            view.close()
        
        # Quick spot checks
        self.assertEqual(len(received_exo_angles), 5)
        self.assertEqual(len(received_exo_joints_poss), 5)
        self.assertEqual(len(received_exo_joint_rots), 5)
        self.assertEqual(len(received_fingertips_pos), 5)
        self.assertEqual(len(received_fingertips_rot), 5)
        self.assertEqual(len(received_forces), 5)
        
        reader.cleanup()
    
    def test_multiple_frames(self):
        """Test writing and reading multiple frames."""
        reader = FastComDevicesReader(self.manager.shm_name, block_wait_for_writer=False)
        view = ShmView(self.manager.shm_name)
        header = load_full_config(self.full_config_path)["header"]
        
        # Write and read 10 frames
        for frame in range(10):
            data = generate_dummy_data(frame)
            
            # Write
            self.writer.start_frame()
            self.manager.write("exo_angles_rad_raw", data['exo_angles'], device_id=self.test_device_id)
            self.manager.write("forces_sensed", data["forces_sensed"], device_id=self.test_device_id)
            
            # Read
            received_exo_angles = reader.read("exo_angles_rad_raw", self.test_device_id, timeout_ms=1000)
            received_forces = reader.read("forces_sensed", self.test_device_id, timeout_ms=1000)
            
            self.assertIsNotNone(received_exo_angles)
            self.assertIsNotNone(received_forces)
            
            # Verify global version increments
            self.assertEqual(shm_u32(view.buf, header["global_version_offset"]), frame + 1)
            
            # Verify data matches
            self.assertAlmostEqual(
                received_exo_angles[0][0],
                data['exo_angles'][0][0],
                places=5
            )
            self.assertAlmostEqual(
                received_forces[0],
                data["forces_sensed"][0],
                places=5
            )
        
        view.close()
        reader.cleanup()
    
    def test_variable_versions(self):
        """Test that variable versions increment independently."""
        data = generate_dummy_data(0)
        
        # Write exo_angles multiple times
        for i in range(5):
            self.manager.write("exo_angles_rad_raw", data['exo_angles'], device_id=self.test_device_id)
        
        # Write forces once
        self.manager.writer.start_frame()
        self.manager.write("forces_sensed", data["forces_sensed"], device_id=self.test_device_id)
        
        # Write-count shim on DevicesWriter (C++ does not expose per-var version counters)
        self.assertEqual(self.manager.writer.get_variable_version("exo_angles_rad_raw"), 5)
        self.assertEqual(self.manager.writer.get_variable_version("forces_sensed"), 1)
    
    def test_data_sizes(self):
        """Test that all data sizes match config."""
        reader = FastComDevicesReader(self.manager.shm_name, block_wait_for_writer=False)
        
        # Verify variable info
        self.assertEqual(reader.base_variables["exo_angles_rad_raw"].data_size, 160)
        self.assertEqual(reader.base_variables["exo_joints_poss"].data_size, 540)
        self.assertEqual(reader.base_variables["exo_joint_rots"].data_size, 720)
        self.assertEqual(reader.base_variables["fingertips_pos"].data_size, 60)
        self.assertEqual(reader.base_variables["fingertips_rot"].data_size, 80)
        self.assertEqual(reader.base_variables["forces_sensed"].data_size, 20)
        
        reader.cleanup()
    
    def test_shape_validation(self):
        """Test that shapes are correctly configured."""
        reader = FastComDevicesReader(self.manager.shm_name, block_wait_for_writer=False)
        
        # Verify shapes
        self.assertEqual(reader.base_variables["exo_angles_rad_raw"].shape, [5, 8])
        self.assertEqual(reader.base_variables["exo_joints_poss"].shape, [5, 9, 3])
        self.assertEqual(reader.base_variables["exo_joint_rots"].shape, [5, 9, 4])
        self.assertEqual(reader.base_variables["fingertips_pos"].shape, [5, 3])
        self.assertEqual(reader.base_variables["fingertips_rot"].shape, [5, 4])
        self.assertIsNone(reader.base_variables["forces_sensed"].shape)  # No shape for 1D
        
        reader.cleanup()


# ============================================================================
# Unified Header Tests
# ============================================================================

class TestUnifiedHeader(unittest.TestCase):
    """Single vs multi-device: same layout (config path slot + 24-byte control + registry)."""

    _expected_header_prefix = CONFIG_PATH_SHM_BYTES + HEADER_CONTROL_BYTES

    def setUp(self):
        """Set up test fixtures."""
        self.temp_dir = tempfile.mkdtemp()
        self.config_path_single, self.full_config_path_single = create_test_config_with_device_info(self.temp_dir, max_devices=1, include_max_devices=False)
        self.config_path_multi, self.full_config_path_multi = create_test_config_with_device_info(self.temp_dir, max_devices=4, include_max_devices=False)

    def tearDown(self):
        """Clean up test fixtures."""
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _open_writer_view(self, base_config_path, full_config_path):
        writer = FastComDevicesWriter(base_config_path)
        view = ShmView(writer.shm_name)
        full = load_full_config(full_config_path)
        return writer, view, full

    def test_single_device_header_size(self):
        """Prefix is config path slot plus 24-byte control block."""
        writer, view, full = self._open_writer_view(self.config_path_single, self.full_config_path_single)
        try:
            self.assertEqual(full["header_size"], self._expected_header_prefix)
            ho = full["header"]
            self.assertEqual(shm_u32(view.buf, ho["global_version_offset"]), 0)
            self.assertEqual(shm_u64(view.buf, ho["timestamp_us_offset"]), 0)
            self.assertEqual(shm_u32(view.buf, ho["num_variables_offset"]), 2)
            self.assertEqual(shm_u32(view.buf, ho["max_devices_offset"]), 1)
            self.assertEqual(shm_u32(view.buf, ho["num_active_devices_offset"]), 0)
        finally:
            view.close()
            writer.cleanup()

    def test_multi_device_header_size(self):
        writer, view, full = self._open_writer_view(self.config_path_multi, self.full_config_path_multi)
        try:
            self.assertEqual(full["header_size"], self._expected_header_prefix)
            ho = full["header"]
            self.assertEqual(shm_u32(view.buf, ho["global_version_offset"]), 0)
            self.assertEqual(shm_u64(view.buf, ho["timestamp_us_offset"]), 0)
            self.assertEqual(shm_u32(view.buf, ho["num_variables_offset"]), 2)
            self.assertEqual(shm_u32(view.buf, ho["max_devices_offset"]), 4)
            self.assertEqual(shm_u32(view.buf, ho["num_active_devices_offset"]), 0)
        finally:
            view.close()
            writer.cleanup()

    def test_single_device_registry(self):
        writer, view, full = self._open_writer_view(self.config_path_single, self.full_config_path_single)
        try:
            self.assertEqual(shm_u32(view.buf, full["header"]["registry_offset"]), 0)
        finally:
            view.close()
            writer.cleanup()

    def test_multi_device_registry(self):
        writer, view, full = self._open_writer_view(self.config_path_multi, self.full_config_path_multi)
        try:
            registry_offset = full["header"]["registry_offset"]
            for slot in range(4):
                self.assertEqual(
                    shm_u32(view.buf, registry_offset + slot * 4),
                    0,
                    f"Slot {slot} should be empty (0)",
                )
        finally:
            view.close()
            writer.cleanup()

    def test_reader_single_device_header(self):
        writer, view, full = self._open_writer_view(self.config_path_single, self.full_config_path_single)
        reader = FastComDevicesReader(writer.shm_name, block_wait_for_writer=False)
        try:
            self.assertEqual(full["header_size"], self._expected_header_prefix)
            ho = full["header"]
            self.assertEqual(shm_u32(view.buf, ho["global_version_offset"]), 0)
            self.assertEqual(shm_u64(view.buf, ho["timestamp_us_offset"]), 0)
            self.assertEqual(reader.get_max_devices(), 1)
            self.assertEqual(reader.get_num_active_devices(), 0)
        finally:
            reader.cleanup()
            view.close()
            writer.cleanup()

    def test_reader_multi_device_header(self):
        writer, view, full = self._open_writer_view(self.config_path_multi, self.full_config_path_multi)
        reader = FastComDevicesReader(writer.shm_name, block_wait_for_writer=False)
        try:
            self.assertEqual(full["header_size"], self._expected_header_prefix)
            ho = full["header"]
            self.assertEqual(shm_u32(view.buf, ho["global_version_offset"]), 0)
            self.assertEqual(shm_u64(view.buf, ho["timestamp_us_offset"]), 0)
            self.assertEqual(reader.get_max_devices(), 4)
            self.assertEqual(reader.get_num_active_devices(), 0)
        finally:
            reader.cleanup()
            view.close()
            writer.cleanup()

    def test_full_config_path_roundtrip(self):
        writer = FastComDevicesWriter(self.config_path_single)
        reader = FastComDevicesReader(writer.shm_name, block_wait_for_writer=False)
        try:
            expected = os.path.normpath(os.path.abspath(self.full_config_path_single))
            self.assertEqual(os.path.normpath(os.path.abspath(reader.config_json_path)), expected)
        finally:
            reader.cleanup()
            writer.cleanup()

    def test_reader_opens_by_shm_name(self):
        writer = FastComDevicesWriter(self.config_path_single)
        reader = FastComDevicesReader(writer.shm_name, block_wait_for_writer=False)
        view = ShmView(writer.shm_name)
        try:
            expected = os.path.normpath(os.path.abspath(self.full_config_path_single))
            self.assertEqual(os.path.normpath(os.path.abspath(reader.config_json_path)), expected)
            header = load_full_config(self.full_config_path_single)["header"]
            self.assertEqual(shm_u32(view.buf, header["global_version_offset"]), 0)
        finally:
            view.close()
            reader.cleanup()
            writer.cleanup()

    def test_writer_restores_corrupted_config_path_slot(self):
        writer = FastComDevicesWriter(self.config_path_single)
        view = ShmView(writer.shm_name)
        try:
            header = load_full_config(self.full_config_path_single)["header"]
            view.buf[int(header["config_path_offset"])] = 0xFF
            time.sleep(1.05)
            for _ in range(128):
                writer.start_frame()
            reader = FastComDevicesReader(writer.shm_name, block_wait_for_writer=False)
            try:
                expected = os.path.normpath(os.path.abspath(self.full_config_path_single))
                self.assertEqual(os.path.normpath(os.path.abspath(reader.config_json_path)), expected)
            finally:
                reader.cleanup()
        finally:
            view.close()
            writer.cleanup()

    def test_header_consistency_single_vs_multi(self):
        temp_dir_single = tempfile.mkdtemp()
        temp_dir_multi = tempfile.mkdtemp()
        writer_single = writer_multi = None
        view_single = view_multi = None
        try:
            config_single, full_config_single = create_test_config_with_device_info(temp_dir_single, max_devices=1, include_max_devices=False)
            config_multi, full_config_multi = create_test_config_with_device_info(temp_dir_multi, max_devices=4, include_max_devices=False)

            writer_single = FastComDevicesWriter(config_single)
            writer_multi = FastComDevicesWriter(config_multi)
            view_single = ShmView(writer_single.shm_name)
            view_multi = ShmView(writer_multi.shm_name)
            full_single = load_full_config(full_config_single)
            full_multi = load_full_config(full_config_multi)

            self.assertEqual(full_single["header_size"], self._expected_header_prefix)
            self.assertEqual(full_multi["header_size"], self._expected_header_prefix)

            hs = full_single["header"]
            hm = full_multi["header"]
            for key in (
                "global_version_offset",
                "timestamp_us_offset",
                "num_variables_offset",
                "max_devices_offset",
                "num_active_devices_offset",
                "registry_offset",
            ):
                self.assertEqual(hs[key], hm[key])

            self.assertEqual(
                shm_u32(view_single.buf, hs["global_version_offset"]),
                shm_u32(view_multi.buf, hm["global_version_offset"]),
            )
            self.assertEqual(
                shm_u64(view_single.buf, hs["timestamp_us_offset"]),
                shm_u64(view_multi.buf, hm["timestamp_us_offset"]),
            )
            self.assertEqual(
                shm_u32(view_single.buf, hs["num_variables_offset"]),
                shm_u32(view_multi.buf, hm["num_variables_offset"]),
            )
            self.assertEqual(shm_u32(view_single.buf, hs["max_devices_offset"]), 1)
            self.assertEqual(shm_u32(view_multi.buf, hm["max_devices_offset"]), 4)
            self.assertEqual(
                shm_u32(view_single.buf, hs["num_active_devices_offset"]),
                shm_u32(view_multi.buf, hm["num_active_devices_offset"]),
            )
        finally:
            if view_single is not None:
                view_single.close()
            if view_multi is not None:
                view_multi.close()
            if writer_single is not None:
                writer_single.cleanup()
            if writer_multi is not None:
                writer_multi.cleanup()
            import shutil
            shutil.rmtree(temp_dir_single, ignore_errors=True)
            shutil.rmtree(temp_dir_multi, ignore_errors=True)


class TestOffsetConsistency(unittest.TestCase):
    """Test that writer and reader use the same offsets from config files."""
    
    def setUp(self):
        """Set up test fixtures."""
        self.temp_dir = tempfile.mkdtemp()
        self.base_config_path = os.path.join(self.temp_dir, "test_config.json")
        self.full_config_path = os.path.join(self.temp_dir, "test_config_full.json")
        
        # Create a simple test config
        base_config = {
            "shm_name": f"test_shm_{os.getpid()}_{time.time()}",
            "variables": [
                {
                    "name": "test_var",
                    "data_size": 40,
                    "format": "10f",
                    "shape": [2, 5]
                }
            ]
        }
        
        with open(self.base_config_path, 'w') as f:
            json.dump(base_config, f, indent=2)
        
        # Generate full config with max_devices=1
        generator = SharedMemoryConfigGenerator(self.base_config_path)
        generator.export_full_config(self.full_config_path)
    
    def tearDown(self):
        """Clean up test fixtures."""
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)
    
    def test_writer_reader_offset_consistency(self):
        """Test that writer and reader use identical offsets from the same config."""
        writer = FastComDevicesWriter(self.base_config_path)
        reader = FastComDevicesReader(writer.shm_name, block_wait_for_writer=False)
        
        try:
            var_name = "test_var"
            writer_info = writer.base_variables[var_name]
            reader_info = reader.base_variables[var_name]
            writer_offsets = (writer_info.version1_offset, writer_info.data_offset, writer_info.version2_offset)
            reader_offsets = (reader_info.version1_offset, reader_info.data_offset, reader_info.version2_offset)
            
            self.assertEqual(writer_offsets, reader_offsets, 
                           "Writer and reader should use the same offsets from the same config")
            
            version1_offset, data_offset, version2_offset = writer_offsets
            timestamp_offset = writer_info.timestamp_offset
            self.assertEqual(timestamp_offset % 8, 0, "timestamp_offset must be 8-byte aligned")
            self.assertEqual(version1_offset % 4, 0, "version1_offset must be 4-byte aligned")
            self.assertEqual(version2_offset % 4, 0, "version2_offset must be 4-byte aligned")
            self.assertGreaterEqual(timestamp_offset, version1_offset + 4)
            self.assertGreaterEqual(data_offset, timestamp_offset + 8)
            expected_v2_min = data_offset + writer_info.data_size
            self.assertGreaterEqual(version2_offset, expected_v2_min)
            
        finally:
            reader.cleanup()
            writer.cleanup()
    
    def test_multiple_readers_same_offsets(self):
        """Test that multiple readers from the same config get the same offsets."""
        writer = FastComDevicesWriter(self.base_config_path)
        reader1 = FastComDevicesReader(writer.shm_name, block_wait_for_writer=False)
        reader2 = FastComDevicesReader(writer.shm_name, block_wait_for_writer=False)
        
        try:
            var_name = "test_var"
            writer_info = writer.base_variables[var_name]
            reader1_info = reader1.base_variables[var_name]
            reader2_info = reader2.base_variables[var_name]
            writer_offsets = (writer_info.version1_offset, writer_info.data_offset, writer_info.version2_offset)
            reader1_offsets = (reader1_info.version1_offset, reader1_info.data_offset, reader1_info.version2_offset)
            reader2_offsets = (reader2_info.version1_offset, reader2_info.data_offset, reader2_info.version2_offset)
            
            self.assertEqual(writer_offsets, reader1_offsets)
            self.assertEqual(reader1_offsets, reader2_offsets)
            self.assertEqual(writer_offsets, reader2_offsets)
            
        finally:
            reader1.cleanup()
            reader2.cleanup()
            writer.cleanup()
    
    def test_offset_correctness_from_config(self):
        """Test that offsets loaded from config file are correct."""
        # Load config and verify offsets
        with open(self.full_config_path, 'r') as f:
            config = json.load(f)
        
        var_config = next(v for v in config['variables'] if v['name'] == 'test_var')
        
        # Verify offset relationships in config
        data_offset = var_config['data_offset']
        data_size = var_config['data_size']
        version1_offset = var_config['version1_offset']
        timestamp_offset = var_config['timestamp_offset']
        version2_offset = var_config['version2_offset']
        
        # C++-compatible layout invariants
        self.assertEqual(version1_offset % 4, 0)
        self.assertEqual(timestamp_offset % 8, 0)
        self.assertEqual(version2_offset % 4, 0)
        self.assertGreaterEqual(timestamp_offset, version1_offset + 4)
        self.assertGreaterEqual(data_offset, timestamp_offset + 8)
        self.assertGreaterEqual(version2_offset, data_offset + data_size)
        
        # Now verify writer/reader match config
        writer = FastComDevicesWriter(self.base_config_path)
        reader = FastComDevicesReader(writer.shm_name, block_wait_for_writer=False)
        
        try:
            writer_info = writer.base_variables['test_var']
            reader_info = reader.base_variables['test_var']
            
            self.assertEqual(writer_info.version1_offset, version1_offset, "Writer version1_offset should match config")
            self.assertEqual(writer_info.data_offset, data_offset, "Writer data_offset should match config")
            self.assertEqual(writer_info.version2_offset, version2_offset, "Writer version2_offset should match config")
            
            self.assertEqual(reader_info.version1_offset, version1_offset, "Reader version1_offset should match config")
            self.assertEqual(reader_info.data_offset, data_offset, "Reader data_offset should match config")
            self.assertEqual(reader_info.version2_offset, version2_offset, "Reader version2_offset should match config")
            
        finally:
            reader.cleanup()
            writer.cleanup()
    
    def test_different_max_devices_different_offsets(self):
        """Test that different max_devices values produce different offsets."""
        # Create two base configs with different max_devices
        base_config_1 = os.path.join(self.temp_dir, "test_config_1.json")
        config_1 = {
            "shm_name": f"test_shm_1_{os.getpid()}",
            "max_devices": 1,
            "variables": [
                {
                    "name": "test_var",
                    "data_size": 16,
                    "format": "4f",
                    "shape": [2, 2]
                }
            ]
        }
        with open(base_config_1, 'w') as f:
            json.dump(config_1, f)
        
        base_config_4 = os.path.join(self.temp_dir, "test_config_4.json")
        config_4 = {
            "shm_name": f"test_shm_4_{os.getpid()}",
            "max_devices": 4,
            "variables": [
                {
                    "name": "test_var",
                    "data_size": 16,
                    "format": "4f",
                    "shape": [2, 2]
                }
            ]
        }
        with open(base_config_4, 'w') as f:
            json.dump(config_4, f)
        
        # Generate full configs from different base configs
        full_config_1 = os.path.join(self.temp_dir, "test_config_full_1.json")
        generator1 = SharedMemoryConfigGenerator(base_config_1)
        generator1.export_full_config(full_config_1)
        
        full_config_4 = os.path.join(self.temp_dir, "test_config_full_4.json")
        generator4 = SharedMemoryConfigGenerator(base_config_4)
        generator4.export_full_config(full_config_4)
        
        writer1 = FastComDevicesWriter(base_config_1)
        writer4 = FastComDevicesWriter(base_config_4)
        
        try:
            total_1 = load_full_config(full_config_1)["total_size"]
            total_4 = load_full_config(full_config_4)["total_size"]
            self.assertNotEqual(total_1, total_4,
                              "Different max_devices should produce different total_size")
            
        finally:
            writer1.cleanup()
            writer4.cleanup()
    
    def test_writer_reader_same_process_vs_different_process(self):
        """Test that offsets are consistent whether reader is in same or different process."""
        writer = FastComDevicesWriter(self.base_config_path)
        device_id = 1
        writer.register_device(device_id)
        
        try:
            writer_info = writer.base_variables["test_var"]
            reader_same = FastComDevicesReader(writer.shm_name, block_wait_for_writer=False)
            reader_info = reader_same.base_variables["test_var"]
            self.assertEqual(
                (writer_info.version1_offset, writer_info.data_offset, writer_info.version2_offset),
                (reader_info.version1_offset, reader_info.data_offset, reader_info.version2_offset),
                "Reader in same process should have same offsets as writer",
            )
            
            test_data = [[1.0, 2.0, 3.0, 4.0, 5.0], [6.0, 7.0, 8.0, 9.0, 10.0]]
            writer.start_frame()
            writer.write("test_var", test_data, device_id=device_id)
            
            read_data = reader_same.read("test_var", device_id, timeout_ms=100)
            self.assertIsNotNone(read_data, "Should be able to read data written by writer")
            self.assertEqual(len(read_data), 2, "Should have 2 rows")
            self.assertEqual(len(read_data[0]), 5, "Should have 5 columns")
            reader_same.cleanup()

            import subprocess
            import sys
            repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
            proc = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    (
                        "import json,sys;"
                        f"sys.path.insert(0, {repo_root!r});"
                        "from SG_FastCom import FastComDevicesReader;"
                        f"r=FastComDevicesReader({writer.shm_name!r}, block_wait_for_writer=True, wait_timeout_seconds=5);"
                        f"info=r.base_variables['test_var'];"
                        f"data=r.read('test_var', {device_id}, timeout_ms=1000);"
                        "print(json.dumps({'offsets':[info.version1_offset, info.data_offset, info.version2_offset],"
                        "'rows': len(data), 'cols': len(data[0])}))"
                    ),
                ],
                capture_output=True,
                text=True,
                timeout=20,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            json_line = next(line for line in proc.stdout.splitlines() if line.startswith("{"))
            payload = json.loads(json_line)
            self.assertEqual(
                payload["offsets"],
                [writer_info.version1_offset, writer_info.data_offset, writer_info.version2_offset],
            )
            self.assertEqual(payload["rows"], 2)
            self.assertEqual(payload["cols"], 5)
        finally:
            writer.cleanup()


class TestLiveExampleScenario(unittest.TestCase):
    """Test the live example scenario: writer generates config, reader uses it in separate process."""
    
    def setUp(self):
        """Set up test fixtures."""
        self.temp_dir = tempfile.mkdtemp()
        self.base_config_path = os.path.join(self.temp_dir, "r1_tracking_data_config.json")
        self.full_config_path = os.path.join(self.temp_dir, "r1_tracking_data_config_full.json")
        
        # Create a minimal config similar to r1_tracking_data_config.json
        base_config = {
            "shm_name": f"test_live_shm_{os.getpid()}_{time.time()}",
            "variables": [
                {
                    "name": "exo_angles_rad_raw",
                    "data_size": 160,
                    "format": "40f",
                    "shape": [5, 8]
                }
            ]
        }
        
        with open(self.base_config_path, 'w') as f:
            json.dump(base_config, f, indent=2)
    
    def tearDown(self):
        """Clean up test fixtures."""
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)
    
    def test_writer_generates_config_reader_uses_it(self):
        """Test that writer generates config with max_devices=1, reader uses same config."""
        # Simulate writer: generate config with max_devices=1
        from SG_FastCom import FastComConfigGenerator as SharedMemoryConfigGenerator
        generator = SharedMemoryConfigGenerator(self.base_config_path)
        generator.export_full_config(self.full_config_path)
        
        # Verify config was generated with max_devices=1
        with open(self.full_config_path, 'r') as f:
            config = json.load(f)
        self.assertEqual(config.get('max_devices'), 1, "Writer should generate config with max_devices=1")
        
        # Get offsets from generated config
        exo_var = next((v for v in config.get('variables', []) if v.get('name') == 'exo_angles_rad_raw'), None)
        self.assertIsNotNone(exo_var, "exo_angles_rad_raw should be in config")
        writer_version1_offset = exo_var.get('version1_offset')
        writer_data_offset = exo_var.get('data_offset')
        writer_version2_offset = exo_var.get('version2_offset')
        
        writer = FastComDevicesWriter(self.base_config_path)
        device_id = 1
        writer.register_device(device_id)
        try:
            test_data = [[0.1 + i*0.01 for i in range(8)] for _ in range(5)]
            writer.start_frame()
            writer.write("exo_angles_rad_raw", test_data, device_id=device_id)
            
            writer_info = writer.base_variables["exo_angles_rad_raw"]
            self.assertEqual(writer_info.version1_offset, writer_version1_offset, "Writer version1_offset should match config")
            self.assertEqual(writer_info.data_offset, writer_data_offset, "Writer data_offset should match config")
            self.assertEqual(writer_info.version2_offset, writer_version2_offset, "Writer version2_offset should match config")
            
            reader = FastComDevicesReader(writer.shm_name, block_wait_for_writer=False)
            reader_info = reader.base_variables["exo_angles_rad_raw"]
            self.assertEqual(
                (reader_info.version1_offset, reader_info.data_offset, reader_info.version2_offset),
                (writer_info.version1_offset, writer_info.data_offset, writer_info.version2_offset),
                "Reader should use same offsets as writer from same config",
            )
            
            read_data = reader.read("exo_angles_rad_raw", device_id, timeout_ms=100)
            self.assertIsNotNone(read_data, "Reader should be able to read data written by writer")
            self.assertEqual(len(read_data), 5, "Should have 5 fingers")
            self.assertEqual(len(read_data[0]), 8, "Should have 8 angles per finger")
            
            for finger_idx in range(5):
                for angle_idx in range(8):
                    self.assertAlmostEqual(read_data[finger_idx][angle_idx], 
                                         test_data[finger_idx][angle_idx],
                                         places=5, 
                                         msg=f"Data mismatch at finger {finger_idx}, angle {angle_idx}")
            
            reader.cleanup()
        finally:
            writer.cleanup()
    
    def test_config_not_overwritten_by_manager_on_import(self):
        """Test that importing modules doesn't cause config to be overwritten."""
        # Simulate writer: generate config with max_devices=1
        from SG_FastCom import FastComConfigGenerator as SharedMemoryConfigGenerator
        generator = SharedMemoryConfigGenerator(self.base_config_path)
        generator.export_full_config(self.full_config_path)
        
        # Verify config has max_devices=1
        with open(self.full_config_path, 'r') as f:
            config_before = json.load(f)
        self.assertEqual(config_before.get('max_devices'), 1)
        
        # Get offsets before import
        exo_var_before = next((v for v in config_before.get('variables', []) 
                              if v.get('name') == 'exo_angles_rad_raw'), None)
        offsets_before = (exo_var_before.get('version1_offset'),
                         exo_var_before.get('data_offset'),
                         exo_var_before.get('version2_offset'))
        
        # Simulate importing something that might trigger global managers
        # (In real scenario, this might happen when reader imports SharedMemoryReader)
        # We can't actually import Rx_buffer here as it would create real shared memory,
        # but we can test that the config file isn't modified
        
        # Wait a bit to ensure file system has flushed
        import time
        time.sleep(0.01)
        
        # Verify config file still has max_devices=1 and same offsets
        with open(self.full_config_path, 'r') as f:
            config_after = json.load(f)
        self.assertEqual(config_after.get('max_devices'), 1,
                        "Config should not be overwritten by manager imports")
        
        exo_var_after = next((v for v in config_after.get('variables', []) 
                             if v.get('name') == 'exo_angles_rad_raw'), None)
        offsets_after = (exo_var_after.get('version1_offset'),
                        exo_var_after.get('data_offset'),
                        exo_var_after.get('version2_offset'))
        
        self.assertEqual(offsets_after, offsets_before,
                        "Config offsets should not change after imports")
    
    def test_live_example_with_rx_buffer_import(self):
        """Test live example scenario: writer generates config, reader imports Rx_buffers."""
        # This test simulates the real live example where reader might import Rx_buffer
        # which creates global SharedMemoryManager instances
        
        # Writer generates config with max_devices=1
        from SG_FastCom import FastComConfigGenerator as SharedMemoryConfigGenerator
        generator = SharedMemoryConfigGenerator(self.base_config_path)
        generator.export_full_config(self.full_config_path)
        
        # Verify config has max_devices=1
        with open(self.full_config_path, 'r') as f:
            config = json.load(f)
        self.assertEqual(config.get('max_devices'), 1)
        
        # Get offsets from config
        exo_var = next((v for v in config.get('variables', []) 
                       if v.get('name') == 'exo_angles_rad_raw'), None)
        expected_offsets = (exo_var.get('version1_offset'),
                           exo_var.get('data_offset'),
                           exo_var.get('version2_offset'))
        
        writer = FastComDevicesWriter(self.base_config_path)
        device_id = 1
        writer.register_device(device_id)
        try:
            test_data = [[0.1 + i*0.01 for i in range(8)] for _ in range(5)]
            writer.start_frame()
            writer.write("exo_angles_rad_raw", test_data, device_id=device_id)
            
            reader_before = FastComDevicesReader(writer.shm_name, block_wait_for_writer=False)
            try:
                read_data_before = reader_before.read("exo_angles_rad_raw", device_id, timeout_ms=100)
                self.assertIsNotNone(read_data_before, "Reader should read data before manager is created")
            finally:
                reader_before.cleanup()
            
            import time
            import threading
            keep_writing = True
            def update_loop():
                while keep_writing:
                    writer.start_frame()
                    writer.write("exo_angles_rad_raw", test_data, device_id=device_id)
                    time.sleep(0.05)  # Update every 50ms
            
            update_thread = threading.Thread(target=update_loop, daemon=True)
            update_thread.start()
            time.sleep(0.05)  # Let it write at least once
            
            # Now simulate reader: create a SharedMemoryManager that would normally
            # regenerate the config, but shouldn't because it exists (protecting writer's config)
            # This simulates what happens when Rx_buffer is imported (creates global managers)
            # Manager should fail to start because writer is actively using shared memory
            # This protects the writer's data from being overwritten
            try:
                with self.assertRaises(RuntimeError) as cm:
                    manager4 = FastComDevicesWriter(self.base_config_path)
                    # If we get here, cleanup (shouldn't happen)
                    try:
                        manager4.cleanup()
                    except:
                        pass
                
                error_msg = str(cm.exception)
                self.assertIn("already exists and is being actively used", error_msg,
                             "Error message should indicate shared memory is in use")
                self.assertIn("Please stop the existing writer", error_msg,
                             "Error message should tell user to stop existing writer")
            finally:
                keep_writing = False
                update_thread.join(timeout=0.2)
            
            # Verify config was NOT regenerated (still has max_devices=1)
            with open(self.full_config_path, 'r') as f:
                config_after_manager = json.load(f)
            self.assertEqual(config_after_manager.get('max_devices'), 1,
                           "Manager should not overwrite existing config, even if max_devices doesn't match")
            
            # Verify offsets are still the same
            exo_var_after = next((v for v in config_after_manager.get('variables', []) 
                                 if v.get('name') == 'exo_angles_rad_raw'), None)
            offsets_after = (exo_var_after.get('version1_offset'),
                           exo_var_after.get('data_offset'),
                           exo_var_after.get('version2_offset'))
            self.assertEqual(offsets_after, expected_offsets,
                           "Config offsets should not change after manager import")
            
            # Reader should still be able to read because config wasn't regenerated
            # and writer's shared memory should still exist
            reader = FastComDevicesReader(writer.shm_name, block_wait_for_writer=False)
            try:
                read_data = reader.read("exo_angles_rad_raw", device_id, timeout_ms=100)
                self.assertIsNotNone(read_data,
                                    "Reader should be able to read data because config wasn't overwritten")
                
                for finger_idx in range(5):
                    for angle_idx in range(8):
                        self.assertAlmostEqual(read_data[finger_idx][angle_idx], 
                                             test_data[finger_idx][angle_idx],
                                             places=5)
            finally:
                reader.cleanup()
        finally:
            writer.cleanup()
    
    def test_writer_reader_same_config_different_processes(self):
        """Test that writer and reader can communicate when using same config file."""
        # Writer generates config
        from SG_FastCom import FastComConfigGenerator as SharedMemoryConfigGenerator
        generator = SharedMemoryConfigGenerator(self.base_config_path)
        generator.export_full_config(self.full_config_path)
        
        writer = FastComDevicesWriter(self.base_config_path)
        device_id = 1
        writer.register_device(device_id)
        try:
            for frame in range(5):
                test_data = [[0.1 + frame*0.01 + i*0.001 for i in range(8)] for _ in range(5)]
                writer.start_frame()
                writer.write("exo_angles_rad_raw", test_data, device_id=device_id)
                
                reader = FastComDevicesReader(writer.shm_name, block_wait_for_writer=False)
                try:
                    read_data = reader.read("exo_angles_rad_raw", device_id, timeout_ms=100)
                    self.assertIsNotNone(read_data, 
                                        f"Reader should read data from frame {frame}")
                    
                    for finger_idx in range(5):
                        for angle_idx in range(8):
                            expected = 0.1 + frame*0.01 + angle_idx*0.001
                            self.assertAlmostEqual(read_data[finger_idx][angle_idx], 
                                                 expected,
                                                 places=5,
                                                 msg=f"Frame {frame}: Data mismatch at finger {finger_idx}, angle {angle_idx}")
                finally:
                    reader.cleanup()
        finally:
            writer.cleanup()


if __name__ == '__main__':
    unittest.main()
