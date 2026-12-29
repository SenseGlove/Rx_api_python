"""
Rx_main contains all functions the user needs from the API. See Getting Started docs for a general explanation of how to use it.

Questions? Written by:

- Amber Elferink

Docs:    https://senseglove.github.io/Rx_api_python/

Support: https://www.senseglove.com/support/

"""

import numpy as np
import warnings
from typing import Any, List, Tuple, Callable, Optional
import numpy.typing as npt
from datetime import datetime
import sys
import traceback
import time
from typing import Dict, Sequence, Union

from Rx_API import Rx_buffers, Rx_math
from Rx_API import Rx_devices

from Rx_API import Rx_simulator as Rx_sim
from Rx_API import Rx_exo_dimensions as Rx_exo
from Rx_API import Rx_callback_manager as Rx_cb
from Rx_API import Rx_types as Rx_T
from Rx_API import Rx_recorder
from Rx_API import Rx_timer
from Rx_API.SG_logger import sg_logger

SG_sim = Rx_sim  # legacy alias (SG_ renamed to Rx_)
SG_cb = Rx_cb  # legacy alias (SG_ renamed to Rx_)



# main file, C compatible language to communicate with API (no class objects passed by returns/parameters)

# this class contains the C++ and user friendly layer. This will transition through a user non-friendly C layer to pass language barriers. Basically the same class will exist behind the C layer again. 
# The functions below it are the C layer that will exist and translate that.




#  --------------- Init, ALWAYS CALL AT START OF PROGRAM ---------------
def init(wait_for_x_gloves : int, settings : Optional[Rx_T.Config] = None) -> List[int]:
    """
    Initializes the API and connection searching. 
    
    wait_for_x_gloves stays a separate init argument.
    settings holds the rest of init: mode, simulation_mode, FastCom, filter, and Rx_Pro options.
    If settings is omitted, Config defaults are used. settings.mode selects a real USB glove or a simulated glove.

    If wait_for_x_gloves is not 0, the program will not move on until it finds at least x gloves. Returns list of device_ids connected after init.
    
    If setting Mode to SIMULATED_GLOVE it will generate a single right hand simulator. The movement can be set with settings.simulation_mode (which is not used when the REAL glove mode is on). Common modes: FINGERS_OPEN_CLOSE (bundled recording), STEADY_MODE (static), PLAYBACK_MODE (custom recording / manual angles), CUSTOM_FUNCTION, FINGERS_OPEN_CLOSE_SINE. See docs/simulated_glove.md.

    settings.use_fastcom: If True, enable SG_FastCom shared-memory so other processes (Unity/C++) can retrieve data.

    settings.filter_type: AUTO lets the device choose (SUSPICION on R1, OFF otherwise). Set SUSPICION or OFF to override.
    settings.smoothing_EWMA: If 0, no final smoothing is applied, resulting in no delay (except for moments when there is jitter actively being surpressed). If > 0, the final smoothing is applied using the EWMA filter. 
    The higher the number (0 to 1), the more responsive. The closer to 0, the more smooth and more delayed.
    
    **Examples:**
    ```python
    device_ids = Rx_main.init(1)  # Block program until 1 real USB glove connects
    device_ids = Rx_main.init(2)  # Block program until 2 gloves connect
    device_ids = Rx_main.init(1, Rx_T.Config(mode=Rx_T.Mode.SIMULATED_GLOVE))  # Simulate 1 glove (max 1 simulated glove via this init, create more with init_rx_sim())
    device_ids = Rx_main.init(0)  # Doesn't block the program, may return no device_ids. 
    device_ids = Rx_main.init(1, Rx_T.Config(use_fastcom=True))  # Enable FastCom SHM
    ```
    If you choose to set it to 0, you can use the `subscr_on_connected_callback()` function to capture the device_id on connection, or retrieve the device_ids with `get_device_ids()`, `get_right_hand_deviceid()`, `get_left_hand_deviceid()` after a connection.
    """
    if settings is None:
        settings = Rx_T.Config()
    com_type = settings.mode
    SIMULATION_MODE = settings.simulation_mode
    if SIMULATION_MODE is None:
        SIMULATION_MODE = Rx_T.Simulation_Mode.FINGERS_OPEN_CLOSE

    Rx_cb.running = True
    Rx_devices._shutdown_in_progress = False
    Rx_devices.set_init_settings(settings)

    #Logging
    sg_logger.enable_file_logging(datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + "-Rx_API.log")
    sg_logger.set_console_level(sg_logger.WARNING)

    def log_uncaught_exceptions(exctype, value, tb):
        if issubclass(exctype, KeyboardInterrupt):
            try:
                from PySide6.QtWidgets import QApplication
                app = QApplication.instance()
                if app is not None:
                    app.quit()
            except Exception:
                pass
            raise SystemExit(0)
        tb_str = ''.join(traceback.format_exception(exctype, value, tb))
        sg_logger.log("Uncaught exception:\n", tb_str, level=sg_logger.CRITICAL)

    sys.excepthook = log_uncaught_exceptions

    Rx_buffers.configure(use_fastcom=settings.use_fastcom)
    Rx_buffers.setup_shared_memory()

    #sg_logger.log("Waiting for glove to connect...", level=sg_logger.USER_INFO)

    Rx_devices.initiate_add_device_on_connection(com_type)
    if com_type == Rx_T.Mode.SIMULATED_GLOVE and wait_for_x_gloves > 0:
        init_rx_sim(Rx_T.Hand.RIGHT, SIMULATION_MODE)
    if com_type == Rx_T.Mode.SIMULATED_GLOVE and wait_for_x_gloves > 1:
        init_rx_sim(Rx_T.Hand.LEFT,  SIMULATION_MODE)


    Rx_cb.on_high_freq_loop_callback_manager.add(_update)
    Rx_cb.init_high_freq_timer()

    _waiting_logged = False
    _painted_waiting_bg = False
    while(len(get_device_ids()) < wait_for_x_gloves):
        if not _waiting_logged:
            sg_logger.log("Waiting for glove connection... program blocks until", wait_for_x_gloves, "gloves connected. If you want the program to continue despite not having a connected glove, instead call Rx_main.init(wait_for_x_gloves = 0), or set to SIMULATED_GLOVE.", level=sg_logger.USER_INFO)
            _waiting_logged = True
        if Rx_cb.device_connected_event.wait(timeout=0.05):
            Rx_cb.device_connected_event.clear()
        # Keep Qt GUI painted (opaque white on Linux) while blocked waiting for a glove.
        if "Rx_API.Rx_GUI" in sys.modules:
            try:
                from PySide6.QtWidgets import QApplication as _QtApp
                from Rx_API.Rx_GUI import paint_all_waiting_backgrounds
                _app = _QtApp.instance()
                if _app is not None:
                    if not _painted_waiting_bg:
                        paint_all_waiting_backgrounds()
                        _painted_waiting_bg = True
                    _app.processEvents()
            except Exception:
                pass

    sg_logger.log("Unblocked waiting for glove.", level=sg_logger.USER_INFO)


    # C++ loguru steals SIGINT during Initialize(). Reclaim only for Qt GUI apps.
    # Do NOT install headless signal wrappers: rclpy installs C-level SIGINT/SIGTERM
    # handlers that set context.ok()=False. Python signal.signal() replaces those,
    # so wrapping/chaining breaks ROS shutdown (launch escalates to SIGKILL).
    if "Rx_API.Rx_GUI" in sys.modules:
        try:
            from Rx_API.Rx_GUI import install_sigint_handler
            install_sigint_handler()
        except Exception:
            pass
    
    device_ids = get_device_ids()
    sg_logger.info("Initiated Device ids: " + str(device_ids))
    if len(device_ids) == 0 and wait_for_x_gloves > 0:
        sg_logger.warn("No glove device initialized! Call Rx_main.init(1) to make sure it always has 1 glove before here.")
    return device_ids


       

def init_rx_sim(handedness : Rx_T.Hand, simulation_mode: Rx_T.Simulation_Mode, starting_angles = [0.0, -0.2617993877991494, 0.7853981633974483, -1.5707963267948966, 2.0943951023931953, -1.7453292519943295, 1.5707963267948966, 0.7]) -> Optional[Rx_sim.Glove_Simulator]:
    """
    Creates a simulated hand to test without physical Rx glove. For more options directly create it via Rx_sim.create_glove_sim_device(). Currently does max 2 gloves from this function. A right and a left one.
    
    Examples:
    ```python
    right_sim = Rx_main.init_rx_sim(Rx_T.Hand.RIGHT, Rx_T.Simulation_Mode.FINGERS_OPEN_CLOSE)
    left_sim = Rx_main.init_rx_sim(Rx_T.Hand.LEFT, Rx_T.Simulation_Mode.STEADY_MODE)
    ```
    """
    #TODO: This currently only supports one LEFT and one RIGHT glove (id 0 and 1). So to fix that make this a loop that increases device_id if not odd/even for handedness AND not present in current get_device_ids(). Use that device_id to make the glove. 
    device_id = 9998
    if handedness == Rx_T.Hand.RIGHT:  device_id = 9999
    if handedness == Rx_T.Hand.LEFT:  device_id = 9998

    device_info = Rx_T.Device_Info(
        device_id=device_id,
        hand=handedness,
        nr_fingers_tracking=5,
        nr_fingers_force=4,
        firmware_version="0.0.0-sim",
        device_type=Rx_T.DeviceType.REMBRANDT,
        communication_type=Rx_T.Mode.SIMULATED_GLOVE,
        exo_linkage_types=[Rx_T.Exo_linkage_type.REMBRANDT_PROTO_05,Rx_T.Exo_linkage_type.REMBRANDT_PROTO_05,Rx_T.Exo_linkage_type.REMBRANDT_PROTO_05,Rx_T.Exo_linkage_type.REMBRANDT_PROTO_05,Rx_T.Exo_linkage_type.REMBRANDT_PROTO_05],
        encoding_type=Rx_T.Encoding_type.REMBRANDT_v01,
        data_origin=Rx_T.Data_Origin.LIVE_TEST_SIM,
        hardware_version=Rx_T.Version_type(0,0,0,["sim"]),
        finger_hardware_versions=[Rx_T.Version_type(0,0,0,["sim"]),Rx_T.Version_type(0,0,0,["sim"]),Rx_T.Version_type(0,0,0,["sim"]),Rx_T.Version_type(0,0,0,["sim"]),Rx_T.Version_type(0,0,0,["sim"])],
        finger_qc_versions=[Rx_T.Version_type(0,0,0,["sim"]),Rx_T.Version_type(0,0,0,["sim"]),Rx_T.Version_type(0,0,0,["sim"]),Rx_T.Version_type(0,0,0,["sim"]),Rx_T.Version_type(0,0,0,["sim"])],
        affb_hardware_versions=[Rx_T.Version_type(0,0,0,["sim"]),Rx_T.Version_type(0,0,0,["sim"]),Rx_T.Version_type(0,0,0,["sim"]),Rx_T.Version_type(0,0,0,["sim"]),Rx_T.Version_type(0,0,0,["sim"])],
        exo_in_use_mask=0b00011111,
        affb_in_use_mask=0b00001111,
        rx_version=Rx_T.RXVersion_type.R1    
    )
    glove_sim = Rx_sim.create_glove_sim_device(device_info, simulation_mode)
    return glove_sim
    # final link orientation seems to be stupid. TODO!!

def get_COM_type(device_id: int) -> Rx_T.Mode:
    """
    Returns the communication type of the specified device.
    Use:
    ```python
    com_type = Rx_main.get_COM_type(device_id)
    ```
    
    Examples:
    ```python
    com_type = Rx_main.get_COM_type(12345)  # Rx_T.Mode.REAL_GLOVE_USB or Rx_T.Mode.SIMULATED_GLOVE
    ```
    """
    return Rx_devices.get_device(device_id).communication_type


def set_filter(device_id: int, filter_type: Rx_T.Filter_type, smoothing_EWMA: float):
    """
    Is enabled by default even when not called with Rx_T.Filter_type.SUSPICION, smoothing 0.25. The SUSPICION should not cause delay, but smoothing > 0 will cause a slight delay.
    Sets the tracking filter type to prevent jitter for prototypes that have issues with that. Call only once per hand on startup.

    - **filter_type**: The filter type to use. Currently only SUSPICION is supported, which filters out most jitter without any delay (it will repeat data for moments when there is jitter actively being surpressed).
    - **smoothing_EWMA**: EWMA = Exponentially Weighted Moving Average filter, which smooths out the sudden jumps. If 0, no final smoothing is applied, and no latency is introduced.
        If > 0, the final smoothing is applied using the EWMA filter. 
       The higher the number (0 to 1), the more responsive. The closer to 0, the more smooth and more delayed.
    
    Use:
    ```python
    Rx_main.set_filter(device_id, Rx_T.Filter_type.SUSPICION, 0.25) # on with regular settings, causes some delay but no sudden jumps when it catches up after jitter.
    Rx_main.set_filter(device_id, Rx_T.Filter_type.SUSPICION, 0) # on with no smoothing, filters out most jitter without delay on correct data, but has sudden jumps when it catches up after jitter, and may still show smaller or prolonged jitter.
    Rx_main.set_filter(device_id, Rx_T.Filter_type.OFF, 0) # raw data is used, jitter is not filtered out. No smoothing.
    ```
    """
    Rx_devices.get_rx_device(device_id).set_tracking_filter(filter_type, smoothing_EWMA)

# ----------------- Update, This is called by the high_freq_update_callback. Updates INCOMING DATA FOR PROTOCOLS THAT USE POLLING (such as livesim or python serial) ----------
def _update():
    """
    Refreshes incoming data for simulation and polling functions. Automatically called by the update_callback (subscribed from init).
    
    Preferably run this >1kHz. In the API version of July 2025 (current), this does not impact the real glove, but only simulation.

    This function is internal. User code should subscribe with `subscr_rx_data_callback()` and keep the program alive with `keep_program_running()`.

        
    > ⚠️ **Important Note**
    >
    > Add the `time.sleep(0.001)` or it will eat up all the CPU, not allowing the real glove to update the callback at 1kHz!
    
    """
    if Rx_cb.running:
        Rx_recorder.update_all_recorders() 
        Rx_sim.update_all_glove_sims()



def keep_program_running():
    """
    This is a while true loop with a sleep and exit check. 
    Exits cleanly on Ctrl+C, window close, or stop_program_running()

    > ⚠️ **Important Notes**
    
    > 1. Code after this call will NOT execute until exit
    > 2. Use this instead of a custom while loop to avoid performance issues with 1000hz glove data (subscr_rx_data_callback)


    Usage:
    ```python
    Rx_main.subscr_rx_data_callback(on_new_data)
    Rx_main.keep_program_running()
    # code here won't execute until exit
    ```

    How it's implemented (for reference):
    ```python
    def keep_program_running():
        try:
            while Rx_main.Rx_cb.running:
                time.sleep(1)  # This loop does not do anything but keep the program alive. Some sleep is important to not eat all CPU capacity.
        except: 
            pass # important errors will still log due to sg_logger. This try/except just ignores the keyboard interrupt error on Ctrl+C.
    ```

    If you use your own while loop instead (without the sleep), that may steal all CPU capacity, and the data callback will not be called often, which can result in only 70fps glove data update rate in bad cases.
    
    So if you use your own while loop, make sure to add the sleep, and preferably the shutdown check for clean exit.
    """
    try:
        while Rx_cb.running:
            time.sleep(1)  # Sleep 1 second at a time, check if still running. Sleep is important to not eat all CPU capacity.
    except:
        pass

# ----------------- Device ID/specific device info retrieval -----------

def is_device_active(device_id: int) -> bool:
    """
    Checks if a device with given device_id is currently active/connected.
    Use:
    ```python
    is_active = Rx_main.is_device_active(device_id)
    ```
    """
    device = Rx_devices.get_device(device_id)
    if device == None:
        return False
    else:
        return True

def get_device_ids() -> List[int]:
    """
    Returns list with device_ids of all active devices.  

    Examples:
    ```python
    device_ids = Rx_main.get_device_ids()  # [123, 678] - two gloves connected
    ```
    """
    return Rx_devices.get_deviceIds()


def get_right_hand_deviceid() -> Optional[int]:
    """
    Returns the first right hand device_id found in active devices.
    Use:
    ```
    right_id = Rx_main.get_right_hand_deviceid() #returns device_id, or None if no right hand
    ```
    """
    return Rx_devices.hand_to_id(Rx_T.Hand.RIGHT)
    

def get_left_hand_deviceid() -> Optional[int]:
    """
    Returns the first left hand device_id found in active devices.

    Examples:

    ```python
    left_id = Rx_main.get_left_hand_deviceid()  # returns device_id or None if no left hand
    ```
    """
    return Rx_devices.hand_to_id(Rx_T.Hand.LEFT)

def is_left_hand(device_id: int):
    """
    Checks if a device is left handed. Returns True for left hand, False for right hand.
    
    ```python
    is_left = Rx_main.is_left_hand(device_id)
    ```
    """
    if Rx_devices.get_device(device_id).handedness == Rx_T.Hand.LEFT:
        return True
    else:
        return False

def get_handedness(device_id: int) -> Rx_T.Hand:
    """
    Returns the handedness (left or right) of the specified device.
    
    ```python
    handedness = Rx_main.get_handedness(device_id)   # Rx_T.Hand.LEFT or Rx_T.Hand.RIGHT
    ```

    """
    return Rx_devices.get_rx_device(device_id).get_handedness()

def nr_of_fingers_tracking(device_id: int):
    """
    Returns the number of fingers supported by the device for tracking.
    Use:
    ```python
    finger_count = Rx_main.nr_of_fingers_tracking(device_id)
    ```
    """
    return Rx_devices.get_rx_device(device_id).nr_of_fingers_tracking()

def nr_of_fingers_force(device_id: int):
    """
    Returns the number of fingers supported by the device for force feedback.
    Use:
    ```python
    finger_count = Rx_main.nr_of_fingers_force(device_id)
    ```
    """
    return Rx_devices.get_rx_device(device_id).nr_of_fingers_force()

# ------------------------ Obtaining tracking data -------------------------

# ------------------------ CALLBACK BASED ---------------------------------------------
def subscr_rx_data_callback(cb : Callable[[int], None]):
    """
    Expects a callback function that takes device_id as a parameter. 
    
    That function will trigger if new data is available for the Rx device.
    Within your function, call other API functions to retrieve specific data.


    > ⚠️ **Important Note**
    >
    > Do not put too heavy computing into this callback, since it will slow down the update rate of data retrieval from the glove, which must remain ~1kHz for optimal haptic performance. Preferably only place data into variables here.
    
    ```python
    # on_new_data will be called when new data is available for the Rx device
    def on_new_data(device_id): 
        angles = Rx_main.get_exo_angles_rad(device_id)
        
    Rx_main.subscr_rx_data_callback(on_new_data)  # subscribes on_new_data to be called
    ```
    """
    Rx_cb.on_new_rx_data.add(cb)

def subscr_on_connected_callback(cb : Callable[[Rx_T.Device_Info], None]):
    """
    Expects a callback function that takes Rx_types.Device_Info as a parameter. 
    
    That function will trigger if a new device is connected.
    Within your function, call other API functions to retrieve specific data.

    You can add the following code even before the Rx_main.init() call to make sure you capture the connection..
    ```python
    def on_new_device(device_info):
        print(f"New device connected: {device_info.device_id}")
    Rx_main.subscr_on_connected_callback(on_new_device)
    ```
    """
    Rx_cb.on_connected_callback_manager.add(cb)

# ------------------------ POLLING BASED ------------------------------------------------
# Note: The Qt GUI will not animate with a while loop running in the main thread. And threats in python perform horribly. So use callback based if you need our GUI.

def get_exo_angles_rad(device_id: int) -> Sequence[Sequence[float]]:
    """
    Retrieves exoskeleton joint angles in radians.
    
    ```python
    exo_angles = Rx_main.get_exo_angles_rad(device_id)
    ```
    
    **Can be indexed like:**
    
    - ``exo_angle = exo_angles[finger_nr][exo_joint_nr]``

    **Angle definitions:** 
    
    - A fully extended straight exoskeleton gives all angles 0
    - Rotating a joint towards hand palm gives angle > 0
    - Rotating joint towards back of hand angle < 0 
    - The first angle is the splay angle. Those after are the flexion angles
    
    **Examples:**
    ```python
    thumb_splay_angle = exo_angles[0][0]  # thumb splay angle in radians
    index_flex1_angle = exo_angles[1][1]  # index finger 1st flexion in radians
    ```
    """
    rb_device = Rx_devices.get_rx_device(device_id)
    return rb_device.get_exo_angles_rad_filtered()

def get_device_info(device_id: int) -> Rx_T.Device_Info:
    """
    Returns the device info (such as firmware version, nr_fingers, handedness, etc) for the specified device.
    Use:
    ```python
    device_info = Rx_main.get_device_info(device_id)
    ```
    """
    return Rx_devices.get_rx_device(device_id).get_device_info()

def get_exo_angles_deg(device_id: int) -> Sequence[Sequence[float]]:
    """
    Retrieves exoskeleton joint angles in degrees (same as get_exo_angles_rad but degrees).
    Use:
    ```python
    exo_angles = Rx_main.get_exo_angles_deg(device_id)
    ```
    
    Examples:
    ```python
    thumb_splay_deg = exo_angles[0][0]  # thumb splay angle in degrees
    index_flex1_angle = exo_angles[1][1]  # index finger 1st flexion in degrees
    ```
    """
    rb_device = Rx_devices.get_rx_device(device_id)
    return rb_device.get_exo_angles_deg()

def get_exo_linkage_lengths(device_id: int) -> Sequence[Sequence[Union[int, float]]]:
    """
    Returns the linkage lengths of the exoskeleton for the specified device in mm.
    Use:
    ```python
    linkage_lengths = Rx_main.get_exo_linkage_lengths(device_id) # [11.62, 35, 35, 35, 35, 35, 35, 10] # in mm
    ```
    """
    device = Rx_devices.get_rx_device(device_id)
    return Rx_exo.get_linkage_lengths(device._device_info)

def get_fingertips_pos_rot(device_id: int) -> Tuple[Sequence[Rx_T.Vec3_type], Sequence[Rx_T.Quat_type]]:
    """
    Returns tuple of positions (x,y,z) and rotations (quat) of each fingertip with respect to the finger base origin. See tracking documentation for more info.
    
    ```python
    fingertips_pos, fingertips_rot = Rx_main.get_fingertips_pos_rot(device_id)
    ```
    
    **Can be indexed like:**
    
    - `fingertip_pos_xyz = fingertips_pos[finger_nr][xyz_index]`
    - `fingertip_rot_quat = fingertips_rot[finger_nr][quat_wxyz_index]`
    
    **Examples:**
    ```python
    thumb_pos_x = fingertips_pos[0][0]  # thumb x position
    index_rot_w = fingertips_rot[1][0]  # index finger quaternion w
    ```
    """
    poss, rots = Rx_devices.get_rx_device(device_id).get_fingertips_pos_rot()
    return poss, rots

def get_fingertip_thimble_dims(device_id: int) -> List[Rx_T.Thimble_dims]:
    """
    Returns thimble dimensions info for each fingertip to approximate its drawing with sphere and a cylinder. See Rx_types.Thimble_dims for more info.
    ```python
    thimble_dims = Rx_main.get_fingertip_thimble_dims(device_id)
    ```
    
    **Example:**
    ```python
    thumb_dims = thimble_dims[0].radius  # thumb thimble radius
    ```
    """
    return Rx_devices.get_rx_device(device_id).get_fingertip_thimble_dims()


def get_fingertip_distances(device_id: int) -> Sequence[float]:
    """
    returns: fingertip distances between thumb and [index, middle, ring, pinky] (float in mm)
    """
    return Rx_devices.get_rx_device(device_id).get_fingertip_distances()

def get_thumb_to_finger_joint_distances(device_id: int) -> Sequence[Sequence[float]]:
    """returns: corrected distance (mm) from thumb tip to [MCP, PIP, DIP, FINGERTIP] joint per finger"""
    return Rx_devices.get_rx_device(device_id).get_thumb_to_finger_joint_distances()

def get_default_exo_poss(device_info: Rx_T.Device_Info) -> Sequence[Sequence[Rx_T.Vec3_type]]:
    """
    Default exoskeleton joint positions for a device configuration (no glove connection required).
    Use to build the GUI before Rx_main.init().
    """
    return Rx_exo.get_default_exo_poss(device_info)


# 
def get_exo_joints_poss_rots(device_id: int) -> Tuple[Sequence[Sequence[Rx_T.Vec3_type]], Sequence[Sequence[Rx_T.Quat_type]]]:
    """
    Returns tuple of positions (x,y,z) and rotations (quat) of each exoskeleton joint.
    Use: 
    ```python
    exo_poss, exo_rot = Rx_main.get_exo_joints_poss_rots(hand_id)
    ```
    Can be indexed like: 
    - `joint_pos_xyz = exo_poss[finger_nr][exo_joint_nr][xyz_index]`
    - `joint_rot_quat = exo_rot[finger_nr][exo_joint_nr][quat_wxyz_index]`

    **Examples:**
    ```python
    thumb_flexion_1_z: exo_poss[0][1][2] # thumb 1st flexion joint z
    middlefinger_splay_y: exo_poss[2][0][1] # middle finger splay joint y
    ```
    """
    return Rx_devices.get_rx_device(device_id).get_exo_joints_poss_rots()


def get_percentage_bents(device_id: int) -> Tuple[Rx_T.Sequence[int], Rx_T.Sequence[int]]:
    """
    Returns percentage bent values for flexion and abduction of each finger.
    
    Returns tuple containing:
    
    - **flexion_perc_bents**: Array of flexion percentages (0-out_max_perc_bent, 10000 by default)
    - **abduction_perc_bents**: Array of abduction percentages (0-out_max_perc_bent, 10000 by default)
    
    ```python
    flex_bents, abd_bents = Rx_main.get_percentage_bents(device_id)
    ```
    
    **Can be indexed like:**
    
    - `finger_flex_bent = flex_bents[finger_nr]`
    - `finger_abd_bent = abd_bents[finger_nr]`
    
    **Examples:**
    ```python
    thumb_flex_bent = flex_bents[0]  # 0 (open) to 10000 (closed)
    thumb_abd_bent = abd_bents[0]    # 0 (in plane with palm) to 10000 (maximally radially extended)
    index_abd_bent = abd_bents[1]    # 0 abducted to y, 5000 (neutral) to 10000 (abducted to the -y)
    ```

    **Notes:**
    
    - Values range from 0 (finger open) to out_max_perc_bent (finger closed)
    - **For the thumb:**
        - Flexion: 0 = extended, out_max_perc_bent = fully flexed
        - Abduction: 0 = in plane with palm, out_max_perc_bent = maximally radially extended
    - **For other fingers:**
        - Flexion: 0 = extended, out_max_perc_bent = fully flexed
        - Abduction: 0 = neutral, out_max_perc_bent = maximally abducted

    **Other notes:**
    
    - 10000 is used by default instead of 100 to avoid floating point inaccuracies
    - It calculates this based on the fingertip orientation with respect to the finger base orientation
    - This method is used because it's independent of user hand sizes, and requires no calibration
    - Use set_perc_bent_vars() to change the max perc bent values to control and how 0 and 10000 are mapped to the raw values (from get_fingertip_angles_local())
    """
    result =  Rx_devices.get_rx_device(device_id).get_percentage_bents()
    return result


def get_fingertip_angles_local(device_id: int) -> Tuple[Rx_T.Sequence[float], Rx_T.Sequence[float]]:
    """
    Returns the raw flexion and abduction angles.
    Returns: (flex_angles, abd_angles)
    Each is an array of the fingers, containing the raw angles in radians. See the tracking documentation for more info.
    Use:
    ```python
    flex_angles, abd_angles = Rx_main.get_fingertip_angles_local(device_id)
    ```
    Can be indexed like:
    - `finger_flex_angle = flex_angles[finger_nr]`
    - `finger_abd_angle = abd_angles[finger_nr]`
    
    Examples:
    ```python
    thumb_flex = flex_angles[0]  # thumb flexion angle in radians
    index_abd = abd_angles[1]   # index abduction angle in radians
    ```
    """
    rb_device = Rx_devices.get_rx_device(device_id)
    return rb_device.get_fingertip_angles_local()


def set_percentage_bent_vars(device_id: int,
        min_thetas_flexion: npt.NDArray[np.float64] = np.array([0, 0.524, 0.345, 0.414, 0.4]),
        max_thetas_flexion: npt.NDArray[np.float64] = np.array([2.3, 3.5, 3.9, 3.9, 3.4]),
        min_thetas_abduction: npt.NDArray[np.float64] = np.array([0.03, 0.3307, 0.338, 0.261, 0.152]),
        mid_thetas_abduction: npt.NDArray[np.float64] = np.array([0.5, -0.0082, -0.0515, -0.0414, -0.1274]),
        max_thetas_abduction: npt.NDArray[np.float64] = np.array([0.99, -0.2993, -0.448, -0.5, -0.556]),
        out_max_perc_bent: int = 10000):
    """
    Sets the variables used to calculate percentage bent values.
    With this you can override when a finger is considered bent or open:

    **Steps:**

    1. Monitor your values from get_fingertip_angles_local()
    2. Move your fingers and note down the values per finger of your desired bent, mid (straight), and open
    3. Set the min, mid, and max values to the values you noted down on startup of your program, just after init()

    **Example:**
    ```python
    device_ids = Rx_main.init(1)
    device_id = device_ids[0]
    Rx_main.set_percentage_bent_vars(device_id,
        min_thetas_flexion=[0.23, -0.27, -0.27, -0.27, 0.1],
        max_thetas_flexion=[1.00, 2.75, 2.75, 2.75, 2.75],
        min_thetas_abduction=[0.04, -0.18, -0.27, -0.27, 0.1],
        mid_thetas_abduction=[0.5, -0.0082, -0.0515, -0.0414, -0.1274],
        max_thetas_abduction=[0.6, 0.18, 0.27, 0.27, 0.1])

    # using Rx_main.get_percentage_bents(device_id) you can now see the adjusted percentage bent values for each finger.
    ```
    """
    rb_device = Rx_devices.get_rx_device(device_id)
    rb_device.set_percentage_bent_vars(
        min_thetas_flexion,
        max_thetas_flexion,
        min_thetas_abduction,
        mid_thetas_abduction,
        max_thetas_abduction,
        out_max_perc_bent,
    )

def get_imu_data(device_id: int) -> Tuple[List[float], List[float], List[float], List[float]]:
    """
    Returns the IMU data of the device: orientation (quat), gravity vector,
    linear acceleration and euler angles.
    Use: 
    ```python
    imu_quat, imu_gravity, imu_linear_acceleration, imu_euler_angles = Rx_main.get_imu_data(device_id)
    ```

    **Examples:**
    ```python
    imu_quat[0]          # quaternion w component
    imu_gravity[2]             # gravity z
    imu_linear_acceleration[1] # linear acceleration y
    imu_euler_angles[0]        # euler angle x
    ```
    """

    rb_device = Rx_devices.get_rx_device(device_id)
    imu_data = rb_device.get_imu_data()
    return imu_data.quaternion, imu_data.gravity, imu_data.linear_acceleration, imu_data.euler_angles

def get_motor_temperatures_celcius(device_id: int):
    """
    Returns the motor temperatures in degrees Celsius, one value per finger motor.
    The array is ordered thumb -> pinky (index 0 -> 4). The pinky usually has no motor,
    so index 4 is often not available.
    If there is no temperature available for a motor, the value is -99.9.
    Values are always formatted as dd.d (one decimal).
    Use: 
    ```python
    motor_temps = Rx_main.get_motor_temperatures_celcius(device_id)
    ```
    Can be indexed like: 
    - `motor_temp_c = motor_temps[finger_nr]`

    **Examples:**
    ```python
    thumb_temp: motor_temps[0]   # thumb motor temperature, e.g. 36.5
    index_temp: motor_temps[1]   # index finger motor temperature
    pinky_temp: motor_temps[4]   # pinky motor temperature, -99.9 if no motor / no data
    ```
    """

    rb_device = Rx_devices.get_rx_device(device_id)
    return rb_device.get_motor_temperatures()

def get_timestamp_us(device_id: int) -> int:
    """
    Returns the timestamp received with the latest glove data, in microseconds.
    Returns -1 if there is no timestamp available (simulated glove, firmware < 1.0.0, or no data received yet).
    Use: 
    ```python
    timestamp_us = Rx_main.get_timestamp_us(device_id)
    ```
    """
    return Rx_devices.get_rx_device(device_id).get_timestamp_us()

def get_latency_api_roundtrip_us(device_id: int) -> int:
    """
    Returns the API roundtrip latency in microseconds: the time between the timestamp of the latest glove data (see get_timestamp_us) and its arrival in the API.
    Returns -1 if no timestamp has been received yet (simulated glove, firmware < 1.0.0, or no data received yet).
    Use: 
    ```python
    latency_us = Rx_main.get_latency_api_roundtrip_us(device_id)
    ```
    """
    return Rx_devices.get_rx_device(device_id).get_latency_api_roundtrip_us()




############## TODO:

#def set_fingertip_offset_pos_rot(device_id, finger)
#def get_fingertip_offset_pos_rot(device_id, finger)


########################### FORCES ----------------------------------------------


def get_forces_sensed(device_id: int) -> Rx_T.Sequence[Union[int, float]]:
    """
    Returns the currently sensed forces for each finger.
    Use:
    ```python
    forces = Rx_main.get_forces_sensed(device_id)
    ```
    Can be indexed like:
    - `finger_force = forces[finger_nr]`
    
    Examples:
    ```python
    thumb_force = forces[0]  # thumb sensed force
    index_force = forces[1]  # index finger sensed force
    ```
    """
    rb_device = Rx_devices.get_rx_device(device_id)
    return rb_device.get_forces_sensed()


def set_force_goals(device_id: int, force_goals : Rx_T.Sequence[Union[int, float]]):
    """
    Sets force goals for each finger (thumb to ringfinger) in milliNewtons. Note: pinky has no force module  
    Set between 0 and ~20000mN. See force docs. You won't break anything by other settings.

    > ⚠️ **Warning for motor jitter**
    >
    > Do not use `if contact -> set force_goal to full force` logic, since that is not stable around the contact point. Instead, use: `force_goal = K * distance_to_contact` or another gradual function, tuning K to stability.
    
    **Use:**
    ```python
    force_goals = [3000, 3000, 3000, 3000]  # forces in mN per finger thumb to ring. 
    Rx_main.set_force_goals(device_id, force_goals)
    ```

    **Parameters:**
    - **force_goals**: List of force goals per finger

    **Troubleshooting jittering:**
    - If you notice jittering, plot your input data (easy with Teleplot extension VScode).
    - Check sudden force goal changes you command, improve data FPS, reduce K or in another way transition force goals more gradually. 
    - Note that filtering/averaging your data too much can cause delays, which can cause instable feedback loops as result!
    

    """

    rb_device = Rx_devices.get_rx_device(device_id)
    rb_device.set_force_goals(force_goals)


def set_force_goals_with_control_mode(device_id: int, force_goals : Rx_T.Sequence[Union[int, float]], control_modes : Optional[Sequence[Rx_T.Control_Mode]]):
    rb_device = Rx_devices.get_rx_device(device_id)
    rb_device.set_force_goals_with_control_mode(force_goals, control_modes)
    
 

def set_raw_vibro_data(device_id: int, vibro_data : Sequence[Sequence[int]]):
    """
    Sets vibration data for the specified device.
    
    Parameters:
    - device_id: ID of the device
    - vibro_data: List of vibration data per actuator.

    Still in development. See examples/vibration_example.py for an example of the current format.
    """
    device = Rx_devices.get_rx_device(device_id)
    device.set_vibro_data(vibro_data)


# ----------------- Exit -----------------


def exit():
    """
    Closes all connections and cleans up resources. This is AUTOMATICALLY CALLED by the atexit module. (no need to manually call this)
    
    ```python
    Rx_main.exit()
    ```
    """
    # Stop the 1kHz loop first so callbacks cannot run during teardown.
    Rx_cb.stop_high_freq_timer()
    Rx_sim.stop_all_glove_sims()
    #TODO: stop_glove_data_exchanges, with in there stop_glove_sim, but also set force back to free mode, and no longer wanting to receive cb bool

    # Zero forces; Rx_cb.close() hard-exits (Terminate hangs with live USB).
    Rx_devices.close_devices(remove=False)
    Rx_cb.close()
    Rx_buffers.cleanup_shared_memory()
    Rx_devices.set_init_settings(Rx_T.Config())

    sg_logger.log("Exited and Closed SenseGlove API", level=sg_logger.USER_INFO)



import atexit
atexit.register(exit)