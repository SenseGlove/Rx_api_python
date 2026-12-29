
from .SG_logger import sg_logger

from . import Rx_types as Rx_T
from datetime import datetime

from . import Rx_data 
from . import Rx_math as Rx_math
from . import Rx_exo_dimensions
from . import Rx_buffers
from . import Rx_simulator as Rx_sim
from . import Rx_callback_manager as Rx_cb
from . import Rx_FPS
#from . import Rx_recorder

from . import Rx_filter

import math
import numpy as np
import numpy.typing as npt
import copy

from typing import List, Dict, Tuple, Sequence, Union

# For now, this will be the way users interface with devices.
# But eventually it is the idea that this is only internal (in C++), and then only accessed through the C layer
# this internal C++ layer is called.
# then behind the C layer, a similar class layout as this is built up again (in any language, python or C++), using those C layer functions internally

# TODO: handle removing device from the _active_devices list if no longer used. Also stop the connection first and destroy the connection

# TODO: PUT Device types everywhere

class Rx_IDevice_Internal:
    def __init__(self, id, handedness : Rx_T.Hand, firmware_version : str, device_type : Rx_T.DeviceType, communication_type : Rx_T.Mode, buffer : Rx_buffers.Rx_buffer):
        self._device_id = id
        self.device_type = device_type
        self.handedness = handedness
        self.firmware_version = firmware_version
        self.communication_type = communication_type
        self.buffers = buffer


        

_active_deviceIds : List[int] = []
_active_devices : List[Rx_IDevice_Internal] = []
_shutdown_in_progress = False



# device id to device
_device_dict  : Dict[int, Rx_IDevice_Internal] = {}  

_init_settings: Rx_T.Config = Rx_T.Config()


def set_init_settings(settings: Rx_T.Config) -> None:
    global _init_settings
    _init_settings = settings


def get_init_settings() -> Rx_T.Config:
    return _init_settings


def resolve_filter_type(filter_type: Rx_T.Filter_type, rx_version: Rx_T.RXVersion_type) -> Rx_T.Filter_type:
    if filter_type != Rx_T.Filter_type.AUTO:
        return filter_type
    if rx_version == Rx_T.RXVersion_type.R1:
        return Rx_T.Filter_type.SUSPICION
    return Rx_T.Filter_type.OFF


def normalize_angle_to_2pi(angle):
    """Normalize angle to range [-2π, 2π]"""
    angle = np.asarray(angle)
    return ((angle + 2*np.pi) % (4*np.pi)) - 2*np.pi

def wrap_to_pi(angle):
    """Wrap an angle in radians to the range [-π, π)."""
    #return (angle + math.pi) % (2 * math.pi) - math.pi
    if angle > math.pi: #toto; more refined...
        return (angle + math.pi) % (2 * math.pi) - math.pi
    elif angle < -math.pi:
        return (angle + math.pi) % (2 * math.pi) - math.pi
    return angle


# Wrapping all angles (that will be +/- 2Pi into the -60 to 300 range. Could possibly also be 0 .. 360 range.)
#defined here for efficiency
perc_b_low  = math.radians(-60)
perc_b_high = math.radians(300)
range_size = perc_b_high - perc_b_low  # full cycle. Should be 2Pi!
def wrap_angle_to_perc_range(angle):
    # Shift into [0, 2π) and add perc_b_low.
    angle = (angle - perc_b_low) % range_size + perc_b_low
    return angle


# this will be a child class of a glove interface in C++
# Do not make an instance of this yourself. Instead add_device should be called from the communication setup
class Rx_Device_Internal(Rx_IDevice_Internal):

    def __init__(self, device_info : Rx_T.Device_Info):
        self.callback_fps_updated_data = Rx_FPS.FPSCounter(1.0, "update_data_device_" + str(device_info.device_id) + " FPS", sg_logger.USER_INFO)
        self._device_id = device_info.device_id
        self._device_info = device_info
        self.filter_type = resolve_filter_type(_init_settings.filter_type, device_info.rx_version)
        #self.raw_recorder = Rx_recorder.GloveCsvRecorder(self._device_info)
        self.writing_recording = False
        #self.filtered_recorder = Rx_recorder.GloveCsvRecorder(self._device_info)

        # Create buffers first; device and buffer share the same Rx_v1_data.
        self.buffer = Rx_buffers.create_buffer(device_info)
        self._data = self.buffer._data

        Rx_IDevice_Internal.__init__(self, 
                                     id= self._device_id, 
                                     handedness=self.get_handedness(), 
                                     firmware_version= self._data.device_info.firmware_version, 
                                     device_type= Rx_T.DeviceType.REMBRANDT, 
                                     communication_type=self._data.device_info.communication_type, 
                                     buffer=self.buffer)
    
        # Default PID gains should here also be obtained from the device (should be written in eeprom).
        
        self._data.exo_joints_poss, self._data.exo_joint_rots = Rx_exo_dimensions.get_default_exo_poss_rots(device_info)

        self.buffer.set_exo_joints_poss(self._data.exo_joints_poss)
        self.buffer.set_exo_joint_rots(self._data.exo_joint_rots)
        
        self.set_percentage_bent_vars()
        # ExoAnglesMedianFilter applies MedianFilter per joint across the full glove structure
        #self.exo_angles_filter = Rx_filter.ExoAnglesMedianFilter(window_size=5)
        self.exo_angles_filter = Rx_filter.ExoAnglesFilterSuspicion(
            hand=self.get_handedness(),
            final_smoothing_EWMA=_init_settings.smoothing_EWMA,
        )
        self.flex_angles = []
        self.abd_angles = []


    # returns a dataclass (should be implemented as struct in C) of all data
    def get_all_data(self) -> Rx_data.Rx_v1_data:
        return self._data
    
    def get_exo_type(self,finger : int = 0) -> Rx_T.Exo_linkage_type:
        return self._data.device_info.exo_linkage_types[finger % 5]

    def get_exo_types(self) -> List[Rx_T.Exo_linkage_type]:
        return self._data.device_info.exo_linkage_types

    
    def update_data(self):
        # Get raw exo angles data
        raw_exo_angles = self.get_exo_angles_rad_raw()
        self._data.exo_angles_rad_raw = raw_exo_angles
        # raw exo angles are set in the buffer update_incoming_data_raw function.

        #print("Rx_device-raw_exo_angles: " + sg_logger.nested_array_to_str(raw_exo_angles))
        
        if self.filter_type == Rx_T.Filter_type.SUSPICION:
            self._data.exo_angles_rad_filtered = self.exo_angles_filter.update(raw_exo_angles)
        elif self.filter_type == Rx_T.Filter_type.OFF:
            self._data.exo_angles_rad_filtered = raw_exo_angles
        
        self.buffer.set_exo_angles_rad_filtered( self._data.exo_angles_rad_filtered )

        #self.raw_recorder.update_manually(raw_exo_angles, self._data.exo_angles_rad_filtered)
        
       # print("exo_angles_rad_raw " + sg_logger.nested_array_to_str(self._data.exo_angles_rad_raw))
        self._data.exo_joints_poss, self._data.exo_joint_rots = Rx_exo_dimensions.get_exo_joints_poss_rots(self.get_exo_types(), self.handedness, self._data.exo_angles_rad_filtered)
        self.buffer.set_exo_joints_poss(self._data.exo_joints_poss)
        self.buffer.set_exo_joint_rots(self._data.exo_joint_rots)
        
        # Calculate both world-space and local fingertip rotations
        self._data.fingertips_pos, self._data.fingertips_rot, self._data.fingertips_rot_local = Rx_exo_dimensions.get_fingertips_pos_rot_with_local(self.get_exo_types(), self.handedness, (self._data.exo_joints_poss, self._data.exo_joint_rots))
        self.buffer.set_fingertips_pos(self._data.fingertips_pos)
        self.buffer.set_fingertips_rot(self._data.fingertips_rot)


        self._perc_bent_calc()
        self.buffer.set_perc_bents_flexion(self._data.perc_bents_flexion)
        self.buffer.set_perc_bents_abduction(self._data.perc_bents_abduction)

        self._data.forces_sensed = self.buffer.get_forces_sensed()

        Rx_cb.on_rx_pro_update.call_all(self._device_id)
        Rx_cb.on_new_rx_data.call_all(self._device_id)
        #self.callback_fps_updated_data.update()


        

        # om forces te zetten moeten we die lezen van shared mem even schrijven naar ._data  
        if not _shutdown_in_progress:
            self.send_haptic_data() # bundle latest vibro + force data and send to glove


    def get_exo_angles_rad_filtered(self) -> Rx_T.Sequence[Sequence[Union[int, float]]]:
        """
        returns: [[]]. outer array: 5 fingers, thumb to pinky. #inner array: 8 angles of the exoskeleton in radians (note the first one is perpendicular, for finger splay), proximal to distal
        """
        return self.buffer.get_exo_angles_rad_filtered()

    def get_exo_angles_rad_raw(self) -> Rx_T.Sequence[Sequence[Union[int, float]]]:
        return self.buffer.get_exo_angles_rad_raw()
    
    def get_exo_angles_deg(self) -> Rx_T.Sequence[Sequence[Union[int, float]]]:
        rads = self.get_exo_angles_rad_filtered()
        angles_deg = Rx_math.to_clamped_degrees(rads)
        return angles_deg.tolist()
    

    # outer array: 5 fingers, thumb to pinky. Each 
    def get_forces_sensed(self) -> Rx_T.Sequence[Union[int, float]]: 
        """
        returns: []. array: 5 fingers, thumb to pinky, with the force of each finger.
        """
        return self.buffer.get_forces_sensed()
    
           
    
    #odd number is right, uneven is left
    def get_handedness(self) -> Rx_T.Hand:
        return self._device_info.hand
    

    def nr_of_fingers_tracking(self):
        return self._device_info.nr_fingers_tracking

    def nr_of_fingers_force(self):
        return self._device_info.nr_fingers_force

    def get_finger_offsets(self) -> Tuple[List[Rx_T.Vec3_type], List[Rx_math.Quaternion]]:
        """
        Returns positional vec [x,y,z], rotational quat ([w,x,y,z]) offset of each finger
        Position is x, y of the first joint of the exoskeleton (splay), at the z where the next flexion joint is, relative to a base position in the hub."
        """
        return Rx_exo_dimensions.get_finger_offsets(self.get_exo_types(), self.handedness)

    def get_fingertips_pos_rot(self):
        # TODO: make this cache the forwardkinematics and only recalculate that on new data
        """
        returns: fingertip position (vec3), fingertip rotation (quat)
        """
        return self._data.fingertips_pos, self._data.fingertips_rot


    def get_fingertip_distances(self) -> Sequence[float]:
        """
        returns: fingertip distances from thumb to each other finger (float in mm), in finger order
        (index, middle, ring, pinky for a full hand). Length is ``nr_of_fingers_tracking() - 1``.
        """
        pos = self._data.fingertips_pos
        if len(pos) < 2:
            return []
        thumb = pos[0]
        return [Rx_math.distance(thumb, pos[i]) for i in range(1, len(pos))]

    def get_thumb_to_finger_joint_distances(self) -> Sequence[Sequence[float]]:
        """
        returns: distance (float in mm) from the thumb tip to [MCP, PIP, DIP, FINGERTIP] joint
        along each finger's chain for [index, middle, ring, pinky]
        """
        thumb_tip = self._data.fingertips_pos[0]
        nr_fingers = self.nr_of_fingers_tracking()
        distances = []

        # only indices 1, 3, 5 sits on the real finger (MCP/PIP/DIP-ish)
        for finger_idx in range(1, nr_fingers):
            kine_chain = self._data.exo_joints_poss[finger_idx]
            points = [kine_chain[1], kine_chain[3], kine_chain[5], self._data.fingertips_pos[finger_idx]]
            distances.append([Rx_math.distance(thumb_tip, p) for p in points])

        return distances
    
    def get_fingertip_thimble_dims(self):
        """
        returns: List of Thimble_dims for each finger
        """
        return Rx_exo_dimensions.get_fingertip_thimble_dims(self.get_exo_types(), self.handedness, self._data.exo_joints_poss, (self._data.fingertips_pos, self._data.fingertips_rot))
    
    def get_exo_joints_poss_rots(self) -> Tuple[Rx_T.Sequence[Sequence[Rx_T.Vec3_type]], Rx_T.Sequence[Sequence[Rx_T.Quat_type]]]:
        """
        Returns tuple of positions (x,y,z) and rotations (quat) of each exoskeleton joint
        Call: 
        Can be indexed like: `[finger_nr][exo_joint_nr][xyz_index/quat_wxyz_index]`
        """
        return self._data.exo_joints_poss, self._data.exo_joint_rots
    

    def _get_percentage_bents_flat(self, fingertip_rots, min_angles, max_angles, axes):
        nr_fingers = len(fingertip_rots)
        zeros = np.zeros(nr_fingers, dtype=np.float64)

        angles = Rx_math.batch_quat_to_axis_angle_optimized(fingertip_rots, axes)
        # print("angles", angles)
        # print("angles", angles)
        # print("min_angles", min_angles)
        # print("max_angles", max_angles)
        # print("self._out_max_perc_bents", self._out_max_perc_bents)
        percentage_bent =  Rx_math.rescale(angles, min_angles, max_angles, zeros, self._out_max_perc_bents)
        percentage_bent = Rx_math.clamp(percentage_bent, zeros, self._out_max_perc_bents)
        result =  (percentage_bent, angles)
        return result

    def set_percentage_bent_vars(self,   
        min_thetas_flexion: npt.NDArray[np.float64] = np.array([0, 0.524, 0.345, 0.414, 0.4]), 
        max_thetas_flexion: npt.NDArray[np.float64] = np.array([2.3, 3.5, 3.9, 3.9, 3.4]), 
        min_thetas_abduction: npt.NDArray[np.float64] = np.array([0.03,   0.3307, 0.338,  0.261, 0.152]),
        mid_thetas_abduction: npt.NDArray[np.float64] = np.array([0.5, -0.0082, -0.0515, -0.0414, -0.1274]),
        max_thetas_abduction: npt.NDArray[np.float64] = np.array([0.99, -0.2993, -0.448, -0.5, -0.556]), 
        out_max_perc_bent: int = 10000) -> None:
        """
        min_thetas: minimum angle the hand wearing the R1 range of freedom can do.
        mid_thetas_abduction: midpoint of abduction angle: fingers are straight forward. Thumb is between flat hand and thumb radially extetnded.
        max_thetas: maximum angle the hand wearing the R1 range of freedom can do.
        All per finger, thumb to pinky.
        Can be printed to calibrate this with get_fingertip_angles_local
        """

        self._out_max_perc_bents = np.array([out_max_perc_bent] * self.nr_of_fingers_tracking())
        self._min_thetas_flexion = min_thetas_flexion
        self._max_thetas_flexion = max_thetas_flexion
        self._min_thetas_abduction = min_thetas_abduction
        self._max_thetas_abduction = max_thetas_abduction
        self._mid_thetas_abduction = mid_thetas_abduction


    


    def set_force_goals_with_control_mode(self, force_goals : Rx_T.Sequence[Union[int, float]], control_modes : Rx_T.Control_mode_per_finger_type):
        """
        Sets force goals for each finger.
        
        > ⚠️ **Development Status**
        >
        > This is still in development. 

        **Use:**
        ```python
        force_goals = [100, 200, 150, 180, 120]  # forces per finger
        Rx_main.set_force_goals(device_id, force_goals)
        ```

        **Parameters:**
        - **force_goals**: List of force goals per finger

        """
        # Input validation: Check if force_goals is a valid list-like type
        if not hasattr(force_goals, '__len__'):
            sg_logger.log("Invalid input type for force_goals. Expected list, numpy array, or single number, but got: " + str(type(force_goals)), level=sg_logger.CRITICAL)
            return
        
        if len(force_goals) < self.nr_of_fingers_force():
            sg_logger.log(
                "Attempted to set force goals for "
                + str(len(force_goals))
                + " fingers, but the device has "
                + str(self.nr_of_fingers_force())
                + " fingers. Provide force goals for at least that many fingers.",
                level=sg_logger.CRITICAL,
            )
            return

        modes = control_modes

        # current_percentage_bent_flexion, _ = self.get_percentage_bents()
        # current_percentage_bent_flexion_np = np.array(current_percentage_bent_flexion) * 6.5534 
        # current_percentage_bent_flexion_np = Rx_math.clamp(current_percentage_bent_flexion_np, 0, 65535)

        # self._data.perc_bents_flexion_firmware = current_percentage_bent_flexion_np.astype(np.uint16).tolist()
        #forces_glove = force_goals + K * (from_percentage_bent - current_percentage_bent)
        self._data.force_goals = np.maximum(force_goals, 0).astype(np.uint16).tolist()

        self._data.control_modes = [int(mode) for mode in modes]
            

    def set_force_goals(self, force_goals : Rx_T.Sequence[Union[int, float]]):
        """
        Sets force goals for each finger.

        **Use:**
        ```python
        force_goals = [100, 200, 150, 180, 120]  # forces per finger
        Rx_main.set_force_goals(device_id, force_goals)
        ```

        **Parameters:**
        - **force_goals**: List of force goals per finger

        """

        self.set_force_goals_with_control_mode(force_goals, [Rx_T.Control_Mode.FORCE_GOAL_DEFAULT] * len(force_goals))

    def set_vibro_data(self, vibro_data):
        """
        Sets vibration data for the device.
        
        Parameters:
        - vibro_data: List of vibration data per actuator
        """
        self._data.raw_vibro_data = vibro_data


    def send_haptic_data(self):
        """ Sends the haptic data stored in the provided data object to the glove."""
        remote_force_goals = self.buffer.get_force_goals()
        if remote_force_goals is not None:
            self._data.force_goals = remote_force_goals

        force_data = list(map(list, zip(self._data.force_goals, self._data.perc_bents_flexion_firmware, self._data.control_modes))) 
        vibro_data = self._data.raw_vibro_data

        if self._device_info.data_origin == Rx_T.Data_Origin.CPP_SDK:
            Rx_cb.send_haptic_data(self._device_info, force_data, vibro_data)
        

    # Does: flexion and abduction percent-bent from filtered exo angles.
    # Original before optimization:
    # def _perc_bent_calc(self):
    #     # Simplest approach:
    #     # - Abduction: direct from exo angles
    #     # - Flexion: direct from exo angles, summed.
    #     # Extract flexion angles by 'summing' all of the angles.
    #     nr_fingers = len(self._data.exo_angles_rad_filtered)
    #
    #     flex_angles_from_fingertips = []
    #     for finger_idx in range(nr_fingers):
    #         finger_angles = np.array(self._data.exo_angles_rad_filtered[finger_idx], dtype=float)
    #         flexion_sum = 0
    #         for i in range(1, len(finger_angles)):
    #             # flexion_sum += wrap_to_pi(finger_angles[i])
    #             flexion_sum += finger_angles[i]
    #         flexion_sum -= math.pi/2 # now point the thimble forward
    #
    #         flexion_sum = wrap_angle_to_perc_range(flexion_sum)
    #         flex_angles_from_fingertips.append(flexion_sum)
    #
    #     # Remove tiny float noise introduced by float32 tracking data
    #     flex_angles_from_fingertips = [
    #     0.0 if abs(angle) < 1e-7 else angle for angle in flex_angles_from_fingertips
    #     ]
    #
    #     # Extract abduction angles directly from exo joint angles (this works correctly)
    #     abd_angles_direct = []
    #     for finger_idx in range(nr_fingers):
    #         finger_angles = np.array(self._data.exo_angles_rad_filtered[finger_idx], dtype=float)
    #         if self.handedness == Rx_T.Hand.LEFT:
    #             finger_angles[0] = finger_angles[0] * -1
    #
    #         elif self.handedness == Rx_T.Hand.RIGHT:
    #             finger_angles[0] = finger_angles[0]
    #
    #         splay_angle = finger_angles[0]  # Index 0 is splay (abduction around Z)
    #         abd_angles_direct.append(splay_angle)
    #
    #     abd_angles_direct = [
    #         0.0 if abs(angle) < 1e-7 else angle for angle in abd_angles_direct
    #     ]
    #
    #     # Truncate min/max theta arrays to match the number of fingers
    #     min_thetas_flexion = self._min_thetas_flexion[:nr_fingers]
    #     max_thetas_flexion = self._max_thetas_flexion[:nr_fingers]
    #     min_thetas_abduction = self._min_thetas_abduction[:nr_fingers]
    #     max_thetas_abduction = self._max_thetas_abduction[:nr_fingers]
    #     mid_thetas_abduction = self._mid_thetas_abduction[:nr_fingers]
    #
    #     # Calculate percentage bent
    #     zeros = [0] * nr_fingers
    #
    #     # Flexion from fingertip rotations
    #     flexion = Rx_math.rescale(flex_angles_from_fingertips, min_thetas_flexion, max_thetas_flexion, zeros, self._out_max_perc_bents)
    #     self._data.perc_bents_flexion = [int(round(v)) for v in Rx_math.clamp(flexion, zeros, self._out_max_perc_bents).tolist()]
    #     self.flex_angles = flex_angles_from_fingertips
    #
    #     # Abduction from direct exo angles, using a two-segment linear map (min->mid->max)
    #     abd_angles_np = np.asarray(abd_angles_direct, dtype=np.float64)
    #     half_out = self._out_max_perc_bents / 2.0
    #     increasing = max_thetas_abduction >= min_thetas_abduction
    #     on_lower_segment = np.where(increasing, abd_angles_np <= mid_thetas_abduction, abd_angles_np >= mid_thetas_abduction)
    #     abductions_lower = Rx_math.rescale(abd_angles_np, min_thetas_abduction, mid_thetas_abduction, zeros, half_out)
    #     abductions_upper = Rx_math.rescale(abd_angles_np, mid_thetas_abduction, max_thetas_abduction, half_out, self._out_max_perc_bents)
    #     abductions = np.where(on_lower_segment, abductions_lower, abductions_upper)
    #
    #     self._data.perc_bents_abduction = [int(round(v)) for v in Rx_math.clamp(abductions, zeros, self._out_max_perc_bents).tolist()]
    #     self.abd_angles = abd_angles_direct
    def _perc_bent_calc(self):
        # Simplest approach: 
        # - Abduction: direct from exo angles
        # - Flexion: direct from exo angles, summed.
        # Extract flexion angles by 'summing' all of the angles.
        nr_fingers = len(self._data.exo_angles_rad_filtered)
        exo_angles = self._data.exo_angles_rad_filtered

        flex_angles_from_fingertips = [0.0] * nr_fingers
        half_pi = math.pi / 2
        for finger_idx in range(nr_fingers):
            finger_angles = exo_angles[finger_idx]
            flexion_sum = 0.0
            for i in range(1, len(finger_angles)):
                # flexion_sum += wrap_to_pi(finger_angles[i])
                flexion_sum += finger_angles[i]
            flexion_sum -= half_pi  # now point the thimble forward

            flexion_sum = wrap_angle_to_perc_range(flexion_sum)
            # Remove tiny float noise introduced by float32 tracking data
            flex_angles_from_fingertips[finger_idx] = 0.0 if abs(flexion_sum) < 1e-7 else float(flexion_sum)

        # Extract abduction angles directly from exo joint angles (this works correctly)
        splay_sign = -1.0 if self.handedness == Rx_T.Hand.LEFT else 1.0
        abd_angles_direct = [0.0] * nr_fingers
        for finger_idx in range(nr_fingers):
            splay_angle = exo_angles[finger_idx][0] * splay_sign  # Index 0 is splay (abduction around Z)
            abd_angles_direct[finger_idx] = 0.0 if abs(splay_angle) < 1e-7 else float(splay_angle)

        # Truncate min/max theta arrays to match the number of fingers
        min_thetas_flexion = self._min_thetas_flexion[:nr_fingers]
        max_thetas_flexion = self._max_thetas_flexion[:nr_fingers]
        min_thetas_abduction = self._min_thetas_abduction[:nr_fingers]
        max_thetas_abduction = self._max_thetas_abduction[:nr_fingers]
        mid_thetas_abduction = self._mid_thetas_abduction[:nr_fingers]

        # Calculate percentage bent
        zeros = np.zeros(nr_fingers, dtype=np.float64)
        flex_angles_np = np.asarray(flex_angles_from_fingertips, dtype=np.float64)
        abd_angles_np = np.asarray(abd_angles_direct, dtype=np.float64)

        # Flexion from fingertip rotations
        flexion = Rx_math.rescale(flex_angles_np, min_thetas_flexion, max_thetas_flexion, zeros, self._out_max_perc_bents)
        self._data.perc_bents_flexion = [int(round(v)) for v in Rx_math.clamp(flexion, zeros, self._out_max_perc_bents).tolist()]
        self.flex_angles = flex_angles_from_fingertips

        # Abduction from direct exo angles, using a two-segment linear map (min->mid->max)
        # so mid_thetas_abduction lands exactly on half of out_max_perc_bent (5000 by default).
        half_out = self._out_max_perc_bents / 2.0
        increasing = max_thetas_abduction >= min_thetas_abduction
        on_lower_segment = np.where(increasing, abd_angles_np <= mid_thetas_abduction, abd_angles_np >= mid_thetas_abduction)
        abductions_lower = Rx_math.rescale(abd_angles_np, min_thetas_abduction, mid_thetas_abduction, zeros, half_out)
        abductions_upper = Rx_math.rescale(abd_angles_np, mid_thetas_abduction, max_thetas_abduction, half_out, self._out_max_perc_bents)
        abductions = np.where(on_lower_segment, abductions_lower, abductions_upper)

        self._data.perc_bents_abduction = [int(round(v)) for v in Rx_math.clamp(abductions, zeros, self._out_max_perc_bents).tolist()]
        self.abd_angles = abd_angles_direct


    def get_percentage_bents(self) -> Tuple[Rx_T.Sequence[int], Rx_T.Sequence[int]]:
        """
        Returns the percentage bent values for flexion and abduction of each finger.

        Returns:
            Tuple[List[int], List[int]]: A tuple containing:
                - flexion_perc_bents: Array of flexion percentages (0-out_max_perc_bent (10000 by default))
                - abduction_perc_bents: Array of abduction percentages (0-out_max_perc_bent (10000 by default))

        Notes:
            - Values range from 0 (finger open) to out_max_perc_bent (finger closed)
            - For the thumb:
                - Flexion: 0 = extended, out_max_perc_bent = fully flexed
                - Abduction: 0 = in plane with palm, out_max_perc_bent = maximally radially extended
            - For other fingers:
                - Flexion: 0 = extended, out_max_perc_bent = fully flexed
                - Abduction: 0 = neutral, out_max_perc_bent = maximally abducted
            - 10000 is used by default instead of 100 to avoid floating point inaccuracies.
            - Use set_perc_bent_vars to change the max perc bent value and how 0 and 10000 are mapped to the finger angles.
            - It calculates this based on the fingertip orientation with respect to the finger base orientation.
            - This method is used because it's independent of user hand sizes, and requires no calibration.
        """
        return self._data.perc_bents_flexion, self._data.perc_bents_abduction

    def get_device_info(self) -> Rx_T.Device_Info:
        return self._device_info

    def get_fingertip_angles_local(self) -> Tuple[Rx_T.Sequence[Union[int, float]], Rx_T.Sequence[Union[int, float]]]:
        """
        Returns the raw flexion and abduction angles used to calculate percentage bent.
        Returns: (flex_angles, abd_angles)
        Each is an array of the fingers, containing the raw angles in radians.
        These angles are calculated from the fingertip orientations.
        """
        return self.flex_angles, self.abd_angles

    def set_tracking_filter(self, filter_type: Rx_T.Filter_type, smoothing_EWMA: float):
        """
        Sets the tracking filter type to prevent jitter.
        """
        self.filter_type = resolve_filter_type(filter_type, self._device_info.rx_version)
        self.exo_angles_filter = Rx_filter.ExoAnglesFilterSuspicion(hand=self.get_handedness(), final_smoothing_EWMA=smoothing_EWMA)
        
    
    def get_imu_data(self) -> Rx_T.IMU_Data:
        imu_data : Rx_T.IMU_Data = Rx_T.IMU_Data()
        imu_data.quaternion                 = self._data.imu_quaternian
        imu_data.gravity                    = self._data.imu_gravity
        imu_data.linear_acceleration        = self._data.imu_linear_acceleration
        imu_data.euler_angles               = self._data.imu_euler_angles
        return imu_data

    def get_motor_temperatures(self):
        return self._data.motor_temperature_data

    def get_timestamp_us(self) -> int:
        return self._data.timestamp_tracking

    def get_latency_api_roundtrip_us(self) -> int:
        return self._data.latency_api_roundtrip

    # def save_recording(self, filename: str):
    #     self.writing_recording = True
    #     self.raw_recorder.save_recording(filename)
    #     print("raw_recording saved at: " + filename)
    #     pass






# Factory for Rx devices. Rx_Pro may replace this with Rx_Device_Pro.
_device_cls = Rx_Device_Internal

attempts_add_device = 0
def _add_device(device_info : Rx_T.Device_Info):
    global attempts_add_device
    device_id = device_info.device_id
    if device_info.device_id not in _active_deviceIds:
        if device_info.device_type == Rx_T.DeviceType.REMBRANDT:

            _device = _device_cls(device_info)
            Rx_cb.setup_data_origin(device_id, device_info.data_origin)
    
            _active_devices.append(_device)
            _active_deviceIds.append(device_id)
            _device_dict[device_id] = _device

            Rx_cb.on_data_source_updated.add(update_data_rx)

            attempts_add_device = 0

            sg_logger.log("Device connected!    ID:" + str(device_info.device_id) + " | " + str(_device.handedness) + " | Connected device_ids:" + str(_active_deviceIds), level=sg_logger.USER_INFO)
    else:
        _remove_device(device_id)
        if attempts_add_device < 3:
            _add_device(device_info)
            sg_logger.warn("Attempted to add device " + str(device_id) + ". This device already existed, so closed connection, destroyed, and recreated the device.")
            attempts_add_device += 1
        
        # delete buffer, communication and other objects related to a device.



    


def _remove_device(device_id : int):
    if device_id in _active_deviceIds:
        # disable connection TODO

        # Buffers will be cleaned up by Python garbage collection
        device = get_device(device_id)
        device.buffers.cleanup()
        
        

        # remove from both lists
        if get_device(device_id) is not None:
            _active_devices.remove(_device_dict[device_id])
            _active_deviceIds.remove(device_id)
        
        # destroy object
        del _device_dict[device_id]
        sg_logger.info("Device " + str(device_id) + " and sub components destroyed.")
    else:
        sg_logger.warn("attempted to destroy device " + str(device_id) + " but the device was not in _active_deviceIds anymore")


        
        
     



# scans port and refreshes which devices are found in the devices list
def initiate_add_device_on_connection(com_type : Rx_T.Mode):
    if com_type == Rx_T.Mode.REAL_GLOVE_USB:
        Rx_cb.on_connected_callback_manager.add(_add_device)
        Rx_cb.on_disconnected_callback_manager.add(_remove_device)
        Rx_cb.init()

    if com_type == Rx_T.Mode.SIMULATED_GLOVE:
        Rx_cb.on_connected_callback_manager.add(_add_device)

    return


def nr_active_devices():
    return len(_active_devices)

def get_deviceIds():
    return _active_deviceIds



def get_device(device_id : int) -> Rx_IDevice_Internal: 
    if device_id in _device_dict:
        return _device_dict[device_id]
    else:
        raise RuntimeError("deviceId " + str(device_id) + " not found in active devices")
    
def get_rx_device(device_id : int) -> Rx_Device_Internal:
    device = None
    if device_id is not None and device_id in _device_dict:
        device = _device_dict[device_id]
        if device.device_type == Rx_T.DeviceType.REMBRANDT:
            return device  # type: ignore
        else:
            raise RuntimeError("device " + str(device_id) + " found but not of type rx as requested")
    else:
        raise RuntimeError("deviceId " + str(device_id) + " not found in active devices")

def hand_to_id(handedness :Rx_T.Hand):
    for device in _active_devices:
        if device.handedness == handedness:
             return device._device_id
    sg_logger.warn("no " + str(handedness) + " hand device found")
    return None


def update_data_rx(device_id : int):
    rb = get_rx_device(device_id)
    rb.update_data()






def close_devices(remove: bool = True):
    global _shutdown_in_progress
    sg_logger.log("Closing devices", level=sg_logger.INFO)
    
    # Set shutdown flag to prevent any further haptic data sending
    _shutdown_in_progress = True
    
    # Stop all data update callbacks to prevent overwriting our zero values
    Rx_cb.on_data_source_updated.clear()
    
    for id in list(_active_deviceIds):
        rb_device = get_rx_device(id)
        if rb_device is not None:

            # Set all forces to zero
            rb_device.set_force_goals([0] * rb_device.nr_of_fingers_tracking())
            # Set all vibration actuators to off (correct format: 8 actuators, each with [0, 0, 0])
            rb_device.set_vibro_data([[0, 0, 0]] * 8)
            rb_device.send_haptic_data()

            #rb_device.save_recording("test_recording.csv")
            

            sg_logger.log("Closing, set force goals to 0 for device " + str(id), level=sg_logger.USER_INFO)

    if remove:
        for id in list(_active_deviceIds):
            _remove_device(id)



def clear_buffers():
    Rx_buffers.clear_buffers()







# class Glove:
    



#     //GetDevices starts the thread searching for devices, and updating the devices
#     SGCORE_API std::vector<std::shared_ptr<SGDevice>> devices = SGCore::DeviceList::GetDevices();
#     for (const auto& device : devices) {
#       DriverLog("Found device with ID: %s", device->GetDeviceId().c_str());
#     }