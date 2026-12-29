"""
Serialization and decoding helpers for Rx data and Device_Info.
Handles Device_Info integer/byte conversion, raw hall to radians, and live IMU/temperature decoding.
"""

import struct
from typing import List, Tuple, Sequence, Union
from enum import IntEnum
from . import Rx_types as Rx_T
from . import Rx_exo_dimensions


# ============================================================================
# Device_Info Serialization
# ============================================================================

# Device_Info binary layout (all as integers for zero-copy):
# - device_id: I (4 bytes)
# - hand: I (4 bytes, IntEnum value)
# - nr_fingers_tracking: I (4 bytes)
# - nr_fingers_force: I (4 bytes)
# - firmware_version: 32s (32 bytes, fixed-size string, null-terminated)
# - device_type: I (4 bytes, enum value - index in DeviceType enum)
# - communication_type: I (4 bytes, enum value - index in Com_type enum)
# - exo_linkage_type: I (4 bytes, enum value - index in Exo_linkage_type enum)
# - encoding_type: I (4 bytes, enum value - index in Encoding_type enum)
# - data_origin: I (4 bytes, enum value - index in Data_Origin enum)
# Total: 4 + 4 + 4 + 4 + 32 + 4 + 4 + 4 + 4 + 4 = 68 bytes

DEVICE_INFO_SIZE = 68
FIRMWARE_VERSION_SIZE = 32
DEVICE_INFO_FORMAT = 'I I I I 32s I I I I I'  # struct format string


def enum_to_int(enum_value) -> int:
    """
    Convert enum to integer for serialization.
    
    Args:
        enum_value: Enum instance (IntEnum or Enum)
        
    Returns:
        Integer value:
        - For IntEnum: returns the enum's integer value
        - For Enum: returns the index in the enum's member list
    """
    if isinstance(enum_value, IntEnum):
        # IntEnum: use the value directly
        return int(enum_value)
    else:
        # Regular Enum: use index in member list
        members = list(type(enum_value).__members__.values())
        return members.index(enum_value)


def int_to_enum(enum_class, int_value: int):
    """
    Convert integer to enum for deserialization.
    
    Args:
        enum_class: Enum class (e.g., Hand, DeviceType)
        int_value: Integer value
        
    Returns:
        Enum instance
    """
    if issubclass(enum_class, IntEnum):
        # IntEnum: use value directly
        return enum_class(int_value)
    else:
        # Regular Enum: use index to get member
        members = list(enum_class.__members__.values())
        if 0 <= int_value < len(members):
            return members[int_value]
        else:
            raise ValueError(f"Invalid enum index {int_value} for {enum_class.__name__}")


def _firmware_to_bytes(firmware_version) -> bytes:
    firmware_str = str(firmware_version)
    firmware_bytes = firmware_str.encode('utf-8')[:FIRMWARE_VERSION_SIZE - 1]
    return firmware_bytes + b'\x00' * (FIRMWARE_VERSION_SIZE - len(firmware_bytes))


def _sim_version() -> Rx_T.Version_type:
    return Rx_T.Version_type(0, 0, 0, ["sim"])


def device_info_to_ints(device_info: Rx_T.Device_Info) -> Tuple[int, int, int, int, bytes, int, int, int, int, int]:
    """
    Convert Device_Info to tuple of integers/bytes for serialization.
    
    Args:
        device_info: Device_Info instance
        
    Returns:
        Tuple of (device_id, hand_int, nr_fingers_tracking, nr_fingers_force, firmware_bytes, device_type_int, 
                 communication_type_int, exo_linkage_type_int, encoding_type_int, data_origin_int)
    """
    # FastCom SHM layout stores a single exo linkage; use finger 0.
    exo_linkage = device_info.exo_linkage_types[0]
    
    return (
        device_info.device_id,
        enum_to_int(device_info.hand),
        device_info.nr_fingers_tracking,
        device_info.nr_fingers_force,
        _firmware_to_bytes(device_info.firmware_version),
        enum_to_int(device_info.device_type),
        enum_to_int(device_info.communication_type),
        enum_to_int(exo_linkage),
        enum_to_int(device_info.encoding_type),
        enum_to_int(device_info.data_origin)
    )


def ints_to_device_info(data: Tuple[int, int, int, int, bytes, int, int, int, int, int]) -> Rx_T.Device_Info:
    """
    Convert tuple of integers/bytes to Device_Info for deserialization.
    
    Args:
        data: Tuple from struct.unpack (device_id, hand_int, nr_fingers_tracking, nr_fingers_force, firmware_bytes, ...)
        
    Returns:
        Device_Info instance with typed enums
    """
    device_id, hand_int, nr_fingers_tracking, nr_fingers_force, firmware_bytes, device_type_int, \
    communication_type_int, exo_linkage_type_int, encoding_type_int, data_origin_int = data
    
    # Decode firmware_version (remove null bytes)
    firmware_str = firmware_bytes.rstrip(b'\x00').decode('utf-8', errors='replace')
    try:
        firmware_version = Rx_T.Version_type.from_string(firmware_str)
    except ValueError:
        firmware_version = _sim_version()

    exo_linkage = int_to_enum(Rx_T.Exo_linkage_type, exo_linkage_type_int)
    n = max(int(nr_fingers_tracking), 1)
    sim_v = _sim_version()
    
    return Rx_T.Device_Info(
        device_id=device_id,
        hand=int_to_enum(Rx_T.Hand, hand_int),
        nr_fingers_tracking=nr_fingers_tracking,
        nr_fingers_force=nr_fingers_force,
        firmware_version=firmware_version,
        device_type=int_to_enum(Rx_T.DeviceType, device_type_int),
        communication_type=int_to_enum(Rx_T.Mode, communication_type_int),
        exo_linkage_types=[exo_linkage] * n,
        encoding_type=int_to_enum(Rx_T.Encoding_type, encoding_type_int),
        data_origin=int_to_enum(Rx_T.Data_Origin, data_origin_int),
        hardware_version=sim_v,
        finger_hardware_versions=[sim_v] * n,
        finger_qc_versions=[sim_v] * n,
        affb_hardware_versions=[sim_v] * max(int(nr_fingers_force), 1),
        exo_in_use_mask=(1 << n) - 1,
        affb_in_use_mask=(1 << max(int(nr_fingers_force), 0)) - 1,
        rx_version=Rx_T.RXVersion_type.R1,
    )


def device_info_to_bytes(device_info: Rx_T.Device_Info) -> bytes:
    """
    Convert Device_Info to bytes for writing to shared memory.
    
    Args:
        device_info: Device_Info instance
        
    Returns:
        Bytes representation (68 bytes)
    """
    ints = device_info_to_ints(device_info)
    return struct.pack(DEVICE_INFO_FORMAT, *ints)


def bytes_to_device_info(data: bytes) -> Rx_T.Device_Info:
    """
    Convert bytes to Device_Info for reading from shared memory.
    
    Args:
        data: Bytes from shared memory (68 bytes)
        
    Returns:
        Device_Info instance with typed enums
    """
    if len(data) != DEVICE_INFO_SIZE:
        raise ValueError(f"Expected {DEVICE_INFO_SIZE} bytes for Device_Info, got {len(data)}")
    
    unpacked = struct.unpack(DEVICE_INFO_FORMAT, data)
    return ints_to_device_info(unpacked)


# ============================================================================
# Raw Hall to Radians Conversion
# ============================================================================

def raw_hall_to_rads(raw_angles: List[List[int]], exo_types: List[Rx_T.Exo_linkage_type], hand: Rx_T.Hand):
    """
    Convert raw hall sensor values to radians using the correct exo dimensions.
    
    Args:
        raw_angles: List of lists containing raw hall sensor values for each finger
                    Format: [[finger0_hall_values], [finger1_hall_values], ...]
        exo_types: Exo linkage type per finger
        hand: Hand side (LEFT or RIGHT)
        
    Returns:
        Sequence of sequences containing exo angles in radians for each finger
    """
    exo_angles: Rx_T.Sequence[Sequence[Union[int, float]]] = []
    exo_dims = Rx_exo_dimensions.get_exo_obj(exo_types, hand)
    for fingerNr, finger_data in enumerate(raw_angles):
        angle_exo_data = exo_dims[fingerNr].convert_halls_to_rads(finger_data)
        exo_angles.append(angle_exo_data)
    return exo_angles


# ============================================================================
# Live packet decoding used by Rx_buffer
# ============================================================================

def _to_int16(value):
    """Reinterpret the lower 16 bits of an int as a signed int16."""
    value &= 0xFFFF
    return value - 0x10000 if value & 0x8000 else value


def raw_imu_quaternian_to_value(raw_data):
    return [_to_int16(v) / 16384.0 for v in raw_data[:4]]


def raw_imu_gravity_to_value(raw_data):
    return [_to_int16(v) / 100.0 for v in raw_data[:3]]


def raw_imu_linear_acceleration_to_value(raw_data):
    return [_to_int16(v) / 100.0 for v in raw_data[:3]]


def raw_imu_euler_angles_to_value(raw_data):
    return [_to_int16(v) / 16.0 for v in raw_data[:3]]
