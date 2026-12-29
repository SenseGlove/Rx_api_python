"""
Contains all data calculated and stored for the Rx glove. Is used in the buffer and Rx_devices to store the data.

Questions? Written by:
- Amber Elferink
Docs:    https://senseglove.github.io/Rx_api_python/
Support: https://www.senseglove.com/support/
"""

from dataclasses import dataclass, field


from . import Rx_types as Rx_T
from typing import Any, List, Sequence, Union
from Rx_API.SG_logger import sg_logger
import numpy as np


def store_float_array(data):
    return np.ascontiguousarray(data, dtype=np.float64)

# dataclasses should be implemented as struct in C

@dataclass 
class PID_settings:
    kp: float
    ki: float
    kd: float

@dataclass
class Force_settings:
    PID_gains : PID_settings
    #todo: define the others.




@dataclass
class Rx_v1_data:
    device_id: int
    device_info: Rx_T.Device_Info
    
    # force_settings : Force_settings                # all force control related settings. Commented for now, but initial values should be obtained from initial settings message.

    #currently init with factory, but I also call init_data_values after in Rx_Device which should do a similar thing in C++

    # outer array: fingers thumb to pinky, inner array proximal to distal angles in radians
    exo_angles_rad_raw : Rx_T.Sequence[Sequence[Union[int, float]]]         = field(default_factory=lambda: np.zeros((5, 8), dtype=np.float64))
    exo_angles_rad_filtered : Rx_T.Sequence[Sequence[Union[int, float]]]    = field(default_factory=lambda: np.zeros((5, 8), dtype=np.float64))
    exo_joints_poss : Rx_T.Sequence[Sequence[Rx_T.Vec3_type]]               = field(default_factory=lambda: np.zeros((5, 9, 3), dtype=np.float64))
    exo_joint_rots : Rx_T.Sequence[Sequence[Rx_T.Quat_type]]                = field(default_factory=lambda: np.tile(np.array([1.0, 0.0, 0.0, 0.0]), (5, 9, 1)))

    # fingers thumb to pinky containing the measured force for each finger
    forces_sensed : Rx_T.Sequence[Union[int, float]]                        = field(default_factory=lambda:     [0,0,0,0,0])

    fingertips_pos : Rx_T.Sequence[Rx_T.Vec3_type]                          = field(default_factory=lambda: np.zeros((5, 3), dtype=np.float64))
    fingertips_rot : Rx_T.Sequence[Rx_T.Quat_type]                          = field(default_factory=lambda: np.tile(np.array([1.0, 0.0, 0.0, 0.0]), (5, 1)))
    
    # Pre-offset fingertip rotations (finger-local space, before finger offset transformation)
    # Used for percentage bent calculations to avoid undoing transformations
    fingertips_rot_local : Rx_T.Sequence[Rx_T.Quat_type]                    = field(default_factory=lambda:    [(1,0,0,0),(1,0,0,0),(1,0,0,0),(1,0,0,0),(1,0,0,0)])

    perc_bents_abduction : List[int]                                        = field(default_factory=lambda:    [0,0,0,0,0]) # 0 to 10000, see tracking docs for more info
    perc_bents_flexion : List[int]                                          = field(default_factory=lambda:    [0,0,0,0,0]) # 0 (open) to 10000 (closed), see tracking docs for more info

    perc_bents_flexion_firmware : List[int]                                 = field(default_factory=lambda:    [0,0,0,0,0]) # 0 (open) to 65535 (closed)


    # Outgoing data:
    # fingers thumb to pinky containing force goals set on the glove in the controller
    force_goals   : List[int]                                               = field(default_factory=lambda:    [0,0,0,0,0]) # in milli-newton
    control_modes : List[int]                                               = field(default_factory=lambda:    [Rx_T.Control_Mode.FORCE_GOAL_DEFAULT] * 5 )
   
    raw_vibro_data :List[List[Any]]                                         = field(default_factory=lambda: [               # Prepare vibration data: per vibration actuator (each finger + 3 palm)
                                                                                    # Format: [command | Amplitude | total waveforms | waveform1_index, waveform1_phase, waveform1_amplitude | waveform2_index, waveform2_phase, waveform2_amplitude]
                                                                                    
                                                                                        [0, 0, 0], # example: [0b10, 127, 2, 1, 0, 127, 2, 0, 127],  # Finger 1 (thumb) - active with 2 waveforms
                                                                                        [0, 0, 0],                              # Finger 2 (index) - inactive
                                                                                        [0, 0, 0],                              # Finger 3 (middle) - inactive  
                                                                                        [0, 0, 0],                              # Finger 4 (ring) - inactive
                                                                                        [0, 0, 0],                              # Finger 5 (pinky) - inactive
                                                                                        [0, 0, 0],                              # Palm actuator 1 - inactive
                                                                                        [0, 0, 0],                              # Palm actuator 2 - inactive
                                                                                        [0, 0, 0]                               # Palm actuator 3 - inactive
                                                                                    ])
    device_command : int                                                    = field(default_factory=lambda: 0x00)

    system_error_mask : Rx_T.SystemError_type                               = field(default_factory=lambda: Rx_T.SystemError_type(0))
    finger_error_masks : List[Rx_T.FingerError_type]                        = field(default_factory=lambda: [Rx_T.FingerError_type(0), Rx_T.FingerError_type(0), Rx_T.FingerError_type(0), Rx_T.FingerError_type(0), Rx_T.FingerError_type(0)])


    motor_temperature_data : List[float]                                    = field(default_factory=lambda: [0,0,0,0,0])

    imu_quaternian              : List[float]                               = field(default_factory=lambda: [1.0,   0.0,  0.0,  0.0])
    imu_gravity                 : List[float]                               = field(default_factory=lambda: [0.0,   0.0,  0.0])
    imu_linear_acceleration     : List[float]                               = field(default_factory=lambda: [0.0,   0.0,  0.0])
    imu_euler_angles            : List[float]                               = field(default_factory=lambda: [0.0,   0.0,  0.0])


    fps_data : List[int]                                                    = field(default_factory=lambda: [0,0])
    internal_firmware_timestamps : List[int]                                = field(default_factory=lambda: [0,0,0,0,0]) #[0] -> internal USB 
    timestamp_tracking : int                                                = field(default_factory=lambda: -1) ## timestamp_tracking

    latency_api_roundtrip : int                                             = field(default_factory=lambda: -1) ## latency_api_roundtrip

 

# in C++ instead of factory, use this. This is called in the init of rx_internal_device to be sure.
def init_data_values(rb_v1_data : Rx_v1_data):
    nr = rb_v1_data.device_info.nr_fingers_tracking
    # outer array: fingers thumb to pinky, inner array proximal to distal angles in radians
    rb_v1_data.exo_angles_rad_raw = np.zeros((nr, 8), dtype=np.float64)
    rb_v1_data.exo_angles_rad_filtered = np.zeros((nr, 8), dtype=np.float64)
    rb_v1_data.forces_sensed = [0] * nr   # fingers thumb to pinky containing the measured force for each finger
    rb_v1_data.force_goals = [0] * nr   # fingers thumb to pinky containing force goals set on the glove in the controller
    rb_v1_data.control_modes = [int(Rx_T.Control_Mode.FORCE_GOAL_DEFAULT)] * nr
    rb_v1_data.perc_bents_flexion = [0] * nr
    rb_v1_data.perc_bents_abduction = [0] * nr

    # Prepare vibration data: per vibration actuator (each finger + 3 palm)
    # Format: [command | Amplitude | total waveforms | waveform1_index, waveform1_phase, waveform1_amplitude | waveform2_index, waveform2_phase, waveform2_amplitude]
    # Using dummy/test data for now
    rb_v1_data.raw_vibro_data =  [
                [0, 0, 0], #example:[0b10, 127, 2, 1, 0, 127, 2, 0, 127],  # Finger 1 (thumb) - active with 2 waveforms
                [0, 0, 0],                              # Finger 2 (index) - inactive
                [0, 0, 0],                              # Finger 3 (middle) - inactive  
                [0, 0, 0],                              # Finger 4 (ring) - inactive
                [0, 0, 0],                              # Finger 5 (pinky) - inactive
                [0, 0, 0],                              # Palm actuator 1 - inactive
                [0, 0, 0],                              # Palm actuator 2 - inactive
                [0, 0, 0]                               # Palm actuator 3 - inactive
            ]

    rb_v1_data.device_command   = 0x00

    rb_v1_data.fingertips_pos = np.zeros((nr, 3), dtype=np.float64)

    rb_v1_data.system_error_mask                                = Rx_T.SystemError_type(0)
    rb_v1_data.finger_error_masks                               = [Rx_T.FingerError_type(0),Rx_T.FingerError_type(0),Rx_T.FingerError_type(0),Rx_T.FingerError_type(0),Rx_T.FingerError_type(0)]

    rb_v1_data.motor_temperature_data                           = [0,0,0,0,0]

    rb_v1_data.imu_quaternian                                   = [1.0, 0.0, 0.0, 0.0]
    rb_v1_data.imu_gravity                                      = [0.0, 0.0, 0.0]
    rb_v1_data.imu_linear_acceleration                          = [0.0, 0.0, 0.0]
    rb_v1_data.imu_euler_angles                                 = [0.0, 0.0, 0.0]

    rb_v1_data.fps_data                                         = [0,0]
    rb_v1_data.internal_firmware_timestamps                                   = [0,0,0,0,0]
    rb_v1_data.timestamp_tracking                                   = -1

    rb_v1_data.latency_api_roundtrip                                          = -1
