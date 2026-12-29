# This file has all definitions used throughout the whole API
from enum import Enum, IntEnum, IntFlag
from dataclasses import dataclass, field, fields
from typing import Dict, Union, List, Tuple, Optional, Sequence
import numpy as np
import numpy.typing as npt
import re

# Only C convertable types allowed, since this will be used in C

# enum classes are obviously all enums
class Hand(IntEnum):
    LEFT = 0
    RIGHT = 1

class Finger(IntEnum):
    THUMB  = 0
    INDEX  = 1
    MIDDLE = 2
    RING   = 3
    PINKY  = 4


class ErrorTypeDevice(IntEnum):
    FOUND    = 0
    NOTFOUND = 1

class DeviceType(Enum):
    REMBRANDT = "rembrandt"

class Mode(Enum):
    UNIT_TEST = "unit_test"
    SIMULATED_GLOVE = "simulated_glove: customize from Rx_main.Rx_sim" 
    REAL_GLOVE_USB = "raw_usb: default rembrandt communication"

class RXVersion_type(Enum):
    R1 = 1
    R2 = 2

class Data_Origin(Enum):
    CPP_SDK = "DATA_BUFFER" # also for CPP API
    LIVE_TEST_SIM = "LIVE_TEST_SIM"
    
class Control_Mode(IntEnum):
    FORCE_GOAL_DEFAULT  = 0
    """This is the default mode. The motors will try to reach the force goal set. Set the force goal to 0 to move freely."""
    OFF = 9999 
    """Motors will fully turn off, so also not move with your finger"""
    CALIBRATE_TRACKING_NEVER_EVER_USE = 42666 
    """DON'T EVER SEND THIS TO THE GLOVE, it will reset tracking offset angles. It will ruin it the glove for good and requires customer support to fix it."""


    
class Filter_type(Enum):
    AUTO = "auto"
    """Let init choose: SUSPICION on R1, OFF on other glove versions."""
    SUSPICION = "suspicion_tight_filter"
    OFF = "off"


class Simulation_Mode(Enum):
    """
    Enumeration of available simulation modes for the glove simulator.
    
    **Modes:**
    - **STEADY_MODE**: Static finger pose; sim fires the data callback each update
    - **FINGERS_OPEN_CLOSE**: Auto-plays the bundled ``finger_close_open.csv`` recording (full open/close)
    - **FINGERS_OPEN_CLOSE_SINE**: Smooth sine-based open/close (not full range of motion)
    - **CUSTOM_FUNCTION**: Angles come from a user function set via ``set_simulation_fn``
    - **PLAYBACK_MODE**: Passive mode for ``Rx_recorder.play_recording`` or manual ``set_angles_*``;
      sim does not drive angles or fire an extra callback (avoids double ``on_new_data`` per sample)
    
    **Examples:**
    ```python
    Rx_main.Rx_sim.set_mode(device_id, Rx_T.Simulation_Mode.STEADY_MODE)
    Rx_main.Rx_sim.set_mode(device_id, Rx_T.Simulation_Mode.FINGERS_OPEN_CLOSE)
    Rx_main.Rx_sim.set_mode(device_id, Rx_T.Simulation_Mode.PLAYBACK_MODE)
    ```
    """
    STEADY_MODE = "steady"
    FINGERS_OPEN_CLOSE = "fingers_open_close_recording"
    FINGER_PINCHES = "finger_pinches_recording"
    THUMB_TOUCH_JOINTS = "thumb_touch_joints_recording"
    FINGERS_OPEN_CLOSE_SINE = "fingers_open_close_sine"
    CUSTOM_FUNCTION = "custom_function"
    PLAYBACK_MODE = "playback_mode"


# currently not distinguishing between encoding type to the buffer and encoding type from firmware.
# maybe in the future
class Encoding_type(Enum):
    REMBRANDT_v01 = "rembrandt_v01"


# for what linkage dimension is, see exo_dimensions.py
class Exo_linkage_type(Enum):
    REMBRANDT_PROTO_02 = "rembrandt_linkage_v02" # R1 v0.2
    REMBRANDT_PROTO_03 = "rembrandt_linkage_v03" # R1 v0.3
    REMBRANDT_PROTO_04 = "rembrandt_linkage_v04" # R1 v0.4
    REMBRANDT_PROTO_05 = "rembrandt_linkage_v05" # R1 v0.5
    REMBRANDT_PROTO_10 = "rembrandt_linkage_v10" # R2 v1.0


@dataclass(order = True)
class Version_type:
    major : int
    minor : int
    patch : int
    tags : List[str] = field(default_factory=list, compare=False)

    _PATTERN = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:-([\w.-]+))?$")

    def __str__(self) -> str:
        base = f"{self.major}.{self.minor}.{self.patch}"
        if self.tags:
            return f"{base}-{'-'.join(self.tags)}"
        return base

    def __repr__(self) -> str:
        return str(self)

    @classmethod
    def from_string(cls, text: str) -> "Version_type":
        text = text.strip()
        if text == "?.?.?":
            return cls(0, 0, 0)
        match = cls._PATTERN.match(text.strip())
        if not match:
            raise ValueError(f"Invalid version string: {text!r}")
        major, minor, patch, tag_str = match.groups()
        tags = tag_str.split(".") if tag_str else []


        return cls(int(major), int(minor), int(patch), tags)


# def _fmt(v) -> str:
#     if isinstance(v, Enum):
#         return v.name
#     if isinstance(v, (list, tuple)):
#         return "[" + ", ".join(_fmt(i) for i in v) + "]"
#     return str(v)

@dataclass
class Config:
    """
    Settings passed to ``Rx_main.init()``. If omitted, these defaults are used.

    **Params:**
    - **mode** (`Mode`): Select `Mode.REAL_GLOVE_USB` or `Mode.SIMULATED_GLOVE`: simulated glove playing based on a recording. 
    - **simulation_mode** (`Simulation_Mode`): Movement played when testing with a simulated glove. Ignored for a real glove. See `Simulation_Mode` in Rx_types for available modes.
    - **use_fastcom** (`bool`): If True, enable SG_FastCom shared-memory so other processes including C++ can retrieve data with low latency through shared memory.
    - **filter_type** (`Filter_type`): `AUTO` lets the device choose (`SUSPICION` on R1, `OFF` otherwise). `SUSPICION` or `OFF` overrides that choice.
    - **smoothing_EWMA** (`float`): Final EWMA after the tracking filter if enabled. `0` means no extra smoothing. Higher values (0 to 1) are more responsive; closer to 0 is smoother and more delayed.
    - **rx_pro_hand_skeleton** (`bool`): Update estimated hand skeleton in the data callback. Only available for Rx_Pro license. Enable if you need it; leave False to save performance.

    **Examples:**
    ```python
    device_ids = Rx_main.init(1)  # uses Config defaults, including a real USB glove
    device_ids = Rx_main.init(1, Rx_T.Config(use_fastcom=True))
    device_ids = Rx_main.init(1, Rx_T.Config(mode=Rx_T.Mode.SIMULATED_GLOVE, simulation_mode=Rx_T.Simulation_Mode.STEADY_MODE))
    device_ids = Rx_main.init(1, Rx_T.Config(rx_pro_hand_skeleton=True))  # Rx_Pro only
    device_ids = Rx_main.init(
        1,
        Rx_T.Config(
            mode=Rx_T.Mode.REAL_GLOVE_USB,
            use_fastcom=True,
            filter_type=Rx_T.Filter_type.SUSPICION,
            smoothing_EWMA=0.25,
        ),
    )
    ```
    """
    mode: Mode = Mode.REAL_GLOVE_USB
    simulation_mode: Simulation_Mode = Simulation_Mode.FINGERS_OPEN_CLOSE
    use_fastcom: bool = False
    filter_type: Filter_type = Filter_type.AUTO
    smoothing_EWMA: float = 0.25
    rx_pro_hand_skeleton: bool = False


@dataclass
class IMU_Data:
    quaternion              : List[float]                               = field(default_factory=lambda: [1.0,   0.0,  0.0,  0.0])
    gravity                 : List[float]                               = field(default_factory=lambda: [0.0,   0.0,  0.0])
    linear_acceleration     : List[float]                               = field(default_factory=lambda: [0.0,   0.0,  0.0])
    euler_angles            : List[float]                               = field(default_factory=lambda: [0.0,   0.0,  0.0])

@dataclass
class Device_Info:
    device_id : int
    hand : Hand
    nr_fingers_tracking : int
    nr_fingers_force : int
    firmware_version : Version_type
    device_type : DeviceType
    communication_type: Mode
    exo_linkage_types : List[Exo_linkage_type]
    encoding_type : Encoding_type
    data_origin : Data_Origin
    hardware_version            : Version_type
    finger_hardware_versions    : List[Version_type]
    finger_qc_versions          : List[Version_type]
    affb_hardware_versions      : List[Version_type]
    exo_in_use_mask             : int
    affb_in_use_mask            : int
    rx_version                  : RXVersion_type

# def get_hand_from_device_id(device_id : int) -> Hand:
#     if device_id % 2 == 0:
#         return Hand.LEFT
#     else:
#         return Hand.RIGHT
    
    

# Type definitions for data structures
# Accepts both Python types (list/tuple) and NumPy arrays for API compatibility
Vec3_type = Sequence[Union[int, float]]# Python list/tuple

"""List, tuple, or np array of 3 numbers: x, y, z"""          

Quat_type = Sequence[Union[int, float]] # Python list/tuple/numpy
"""List, tuple, or np array of 4 numbers: w, x, y, z"""

@dataclass
class Thimble_dims:
    """
    To draw the users fingertip thimble, we use a sphere and a cilinder. These are the dimensions of the sphere and cilinder.
    """
    sphere_center_pos: Vec3_type
    rot: Quat_type
    radius: float
    cilinder_center_pos: Vec3_type
    cilinder_length: float

# Device ID type
device_id_type = Optional[int]
"""
Unique identifier for a connected device. Can be obtained with Rx_main.
- init(), 
- get_device_ids(), 
- get_right_hand_deviceid, get_left_hand_deviceid()
"""



class SystemError_type(IntFlag):
    DEVICE_META_NOT_FOUND               = 1 << 0
    DEVICE_STARTING_UP                  = 1 << 1
    DEVICE_FAILED_TO_START              = 1 << 2
    INCORRECT_FINGER_VERSIONS           = 1 << 3
    USB_STREAM_STOPPED                  = 1 << 4
    INCORRECT_EXO                       = 1 << 5
    INCORRECT_AFFB                      = 1 << 6
    MOTOR_WARNING                       = 1 << 7
    MOTOR_PROTECTION                    = 1 << 8
    IMU_STARTING                        = 1 << 9
    IMU_ERROR                           = 1 << 10
    IMU_ACCELEROMETER_NOT_CALIBRATED    = 1 << 11
    IMU_GYROSCOPE_NOT_CALIBRATED        = 1 << 12



class FingerError_type(IntFlag):
    NOT_CONNECTED                       = 1 << 0
    META_NOT_FOUND                      = 1 << 1
    INCORRECT_EXO                       = 1 << 2
    INCORRECT_AFFB                      = 1 << 3
    CABLE_NOT_ROLLED_UP_CORRECTLY       = 1 << 4
    CABLE_STUCK                         = 1 << 5
    MOTOR_WARNING                       = 1 << 6
    MOTOR_PROTECTION                    = 1 << 7
    TOO_MANY_HALL_ERRORS                = 1 << 8
    FORCE_ADC_NOT_CONNECTED             = 1 << 9
    TEMPERATURE_SENSOR_NOT_CONNECTED    = 1 << 10


Exo_pos_type = Sequence[Vec3_type]
"""
List of positions of all exo joints for a single finger. Can be indexed like: `array[exo_joint_nr][vec_xyz]`
"""
Exo_rot_type = Sequence[Quat_type]
"""
List of rotations of all exo joints for a single finger. Can be indexed like: `array[exo_joint_nr][quat_wxyz]`
"""

# Exoskeleton types
Exo_poss_type = Sequence[Sequence[Vec3_type]] 
"""
List of positions of all exo joints. Can be indexed like: `array[finger_nr][exo_joint_nr][vec_xyz]`
"""

Exo_rots_type = Sequence[Sequence[Quat_type]]
"""
List of rotations of all exo joints. Can be indexed like: `array[finger_nr][exo_joint_nr][quat_wxyz]`
"""





Exo_angles_type = Sequence[Sequence[Union[int, float]]]
"""
List of angles for all exo joints. Can be indexed like: `array[finger_nr][exo_joint_nr]`
"""

Exo_linkage_lengths_type = Sequence[Sequence[Union[int, float]]]
"""
List of linkage lengths for all exo joints. Can be indexed like: `array[finger_nr][exo_joint_nr]`
"""

Force_per_finger_sensed_type = Sequence[Union[int, float]]
"""
List of forces sensed for each finger. Can be indexed like: print(array[finger_nr]) # prints force 
"""

# Force control types
Force_goals_type = Sequence[Union[int, float]]
"""
List of force goals in milliNewtons for each finger. Can be indexed like: array[finger_nr]
"""


Control_mode_per_finger_type = Optional[Sequence[Control_Mode]]
"""
List of control modes for each finger. Can be indexed like: array[finger_nr]. Use 0 for default force feedback.
"""

# Fingertip types
Fingertip_pos_type = Sequence[Vec3_type]
"""
List of fingertip positions. Can be indexed like: `array[finger_nr][vec_xyz]`
"""

Fingertip_rot_type = Sequence[Quat_type]
"""
List of fingertip rotations. Can be indexed like: `array[finger_nr][quat_wxyz]`
"""

Value_per_finger_type = Sequence[Union[int, float]]
"""
Value for each finger. Can be indexed like: array[finger_nr]
"""


# -------------------firmware sends int, convert to type functions -----------------

code_to_linkage_type : Dict[int, Exo_linkage_type] = { 
    2 : Exo_linkage_type.REMBRANDT_PROTO_02,
    3 : Exo_linkage_type.REMBRANDT_PROTO_03,
    4 : Exo_linkage_type.REMBRANDT_PROTO_04
}


def linkage_type_from_nr(linkage_config_code : int):
    return code_to_linkage_type[linkage_config_code]


code_to_device_type : Dict[int, DeviceType] = { 66 : DeviceType.REMBRANDT }
def device_type_from_nr(device_type_code : int):
    return code_to_device_type[device_type_code]
