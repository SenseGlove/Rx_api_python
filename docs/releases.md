# Releases
To update the API:

- Enter the Rx_API folder.
```bash
cd to the parent folder of Rx_API, containing setup.py
git pull
# activate python environment if any!!!
pip install .
```


# R2 releases


## v1.0.0
R2 is now officially out and supported!

### New features for both R1 and R2
***Rx_Pro*** 

Rx_Pro is now available for license holders. It has:
- A more advanced robot hand mapper for higher DOF robot hands.
- Tracking for individual hand skeleton of the user coming soon.
- NVIDIA Isaac and Unity support coming soon.

See our Rx pro licensing docs for more information.

***SG_FastCom***

This is our own low latency high FPS inter process communication method. 

It will be used for Isaac and Unity support. You can also obtain all R2 data from C++ via Fastcom. More information will be on the Fastcom docs soon.

***New features limited to R2***

For the R2 we now support:
- Timestamped data. This timestamp is posted as close as possible to when the tracking data was actually seen. See the performance docs for more information.
```python
   timestamp_us = Rx_main.get_timestamp_us(device_id)
   latency_us = Rx_main.get_latency_api_roundtrip_us(device_id)  # both -1 on firmware < 1.0.0
```

- IMU data
```python
    imu_quat, imu_gravity, imu_linear_acceleration, imu_euler_angles = Rx_main.get_imu_data(device_id)
```
Note: with high forces, the magnetic field of the motors might disturb the IMU heading reading.

- Motor temperature sensing
```python
    motor_temps = Rx_main.get_motor_temperatures_celcius(device_id)
```

- Better force controller. The controller on the glove now more closely matches the desired forcegoals, and the free motion force is lower, resulting in smoother less effort hand movement.


### Breaking changes
What to adjust if you were already using the API for R1?

A. ***Delete and fully reclone the Rx_api_python with the submodules command***, as it now relies on several submodules. Pip install again. This is explained in the Python Getting Started docs.

B. The SenseGlove Github organisation was still called Adjuvo. This is now renamed, as well as projects have been renamed. This may cause broken links to the SenseGlove git remotes. Update any other remotes such as Rx_ros by recloning your remotes, or update your remotes, for example:
```
git remote set-url origin git@github.com:SenseGlove/Rx_ros.git
```


C. There were siginificant breaking renamings, such as:
- SG_main to Rx_main, SG_types to Rx_types, etc.
```python
# before
from SG_API import SG_main, SG_types as SG_T
from SG_API import SG_Rx_buffer
SG_main.SG_sim.set_mode(...); SG_main.SG_cb...
path = "SG_API/recordings/x.csv"
# after
from Rx_API import Rx_main, Rx_types as Rx_T   # keeping `as SG_T` also works
from Rx_API import Rx_buffers                  # class: from Rx_API.Rx_buffers import Rx_buffer
Rx_main.Rx_sim.set_mode(...); Rx_main.Rx_cb...
path = "Rx_API/recordings/x.csv"
```

Previous:
```python
Rx_main.subscr_r1_data_callback(on_new_data)
```

Now:
```python
Rx_main.subscr_rx_data_callback(on_new_data)
```

Rename to match the new Rx style.

D. The init now has a Config parameter, for easy non clutter settings.

Previous init, example:
```python
device_ids = Rx_main.init(wait_for_x_gloves=1, Rx_T.Com_type.REAL_GLOVE_USB)
```

Now, different config settings can be defined in the init Config, examples, enabling: filter, hand skeleton, fastcom, simulation playback motion). If not set, they remain default:
```python
device_ids = Rx_main.init(wait_for_x_gloves=1, settings=Rx_T.Config(mode=Rx_T.Mode.REAL_GLOVE_USB))
```

E. Also see the v0.1.0 release notes below for other breaking changes if you have not updated in a while.



# Legacy R1 releases

## v0.1.3
2026-11-03

Minor recording doc changes

## v0.1.2
2026-11-02

- Example recording script including fingertips, percentage bents, and angles
- Docs with tips for recording and machine learning
- Docs/comments changes from Rembrandt towards Rx

## v0.1.1
2026-10-20

- Updates for simulated gloves, and resolved shutdown hangs for Linux.
- Updated to work with the latest ROS release.
- Better split for the Rx_Pro functions. If you want to have better hand mapping with Rx_Pro, for many degree of freedom hands, please contact sales.
- Default simulated gloves can now play back actual position recordings we made in our office, without wearing the glove. You can get data exactly as you would normally from the real glove.

To try, find the init in your program, and turn on SIMULATED_GLOVE, and set the Mode.

```
 device_ids = Rx_main.init(wait_for_x_gloves=1, settings=Rx_T.Config(mode=Rx_T.Mode.SIMULATED_GLOVE, simulation_mode=Rx_T.Simulation_Mode.FINGERS_OPEN_CLOSE))
``` 
Init with for example FINGERS_OPEN_CLOSE or FINGER_PINCHES.

If updating, run `pip install .` again after!

## v0.1.0
2026-10-06
BREAKING CHANGES! For users using Robot hand mapper and minor changes for percentage_bents. See notes below.

Better implementation, manual tuning GUI, and docs for the 1DOF RobotHandMapper included.

For Pro users/integration projects, we can also provide a better handmapper, which moves in multiple DOFS per finger while still pinching well. If interested, please contact sales.

In short:
- New robot hand mapper example, with manual tuning GUI.
- Simplified the robot hand mapper, made it easier to tune the pinches, and improved docs.
- Renaming and other improvements for code consistency.
- See examples/robot_pinch_mapper_example.py for an updated example.

Changes to make it work again with your implementation, rename in order: 

- `Rx_robot_hand_mapper` -> `Rx_robot_pinch_mapper`
- `RobotHandMapper` -> `Robot_Pinch_Mapper`
- `PinchMapperGUI` -> `Robot_Pinch_GUI`
- `from Rx_API.Rx_robot_pinch_mapper import PinchConfig` -> `from Rx_API.Rx_robot_pinch_mapper import Robot_Pinch_Config`


Other changes for PinchConfig (Now Robot_Pinch_Config):
- distance_thresholds no longer has enter_distance and exit_distance. Just min and max distance. In practice this removal causes no change, since it was unused/duplicate.
- blend_weight is no longer a single float, but now split with thumb and distance

Percentage_bent changes:
Still outputs the same format, however we updated minimum/maximum exo angles mapping to 0 - 10000, especially for abduction. 
While abduction angle 0 is forward for the glove, it doesn't work well for natural straight hand pose.
Therefore we added midpoint angles now, to properly get 5000 with fingers straight forward, irrespective of assymetric finger min/max limits.
It should not change too much. If you notices it changes your mapping undesirably, and you want to revert to old behavior, use set_perc_bent_vars() with midpoint [0.5, 0, 0, 0, 0], and min/max values of the previous release.



## v0.0.26
2026-07-23

- Fixed .csv and other files not being found correctly for pip install . or uv, by adding a pyproject.toml file.
- Docs improvements


## v0.0.25
2026-07-03
Changed the jitter filter thresholds specifically for the first joint (abduction). These generally move slower.


## v0.0.24
2026-06-26
The jitter filter is improved, and an optional smoothing filter was added to smooth out any remaining sudden jumps on recovery of signal.The jitter filter itself causes no extra delay while detecting correct data.  However, this smoothing filter causes some slight delay. See [Delay](performance.md#delay--latency-related-issues) on how to disable or adjust.

## v0.0.23
2026-06-25
B- Fix for left gloves thumb abduction.
- Improved the jitter filter even further.


## v0.0.22
2026-06-15

Summary: Improved jitter filter, frames per seconds (FPS) improvements, and a breaking change for simulated gloves.

- New jitter filter that severely reduces jitter. It has less latency than the previous median 5 filter and better performance. Succesfully filters more values and FPS increased significantly.
- FPS increase for Windows PC's, more than doubling the fps on some pc's.
- Breaking change for simulated gloves: Simulation_Mode.PLAYBACK_MODE now exists. This should replace STEADY_MODE in situations where you would update the simulation exo_angles yourself, or play a recording. This is so the new_data function doesn't go off twice per sample, reducing the FPS. Make sure you replace it if you have custom scripts updating sim angles where necessary.
- Better recording implementation, now also supports recording and playback of csv's, and at higher framerates.
- By default now creates 0.5 prototype exoskeleton instead of a 0.4 for simulated glove, preventing position based mismatches .


## v0.0.21
2026-04-02

- Improved docs: Getting started, force control, and added spec sheet information.
- Turned on tracking median filter by default.


## v0.0.20
2026-03-12

Fixed serial number >= 60 having connection issues.

## v0.0.19
2026-03-06

Small readme alignment update

## v0.0.18
2026-03-06

Fixed readme's Gitlab instead of Github link, and mentioned 3.11 python support in it.

## v0.0.17
- Added support for Python 3.11.
- Added troubleshooting instructions for WSL (Windows Subsystem for Linux) installs.
- Improved Qt import error troubleshooting logs

### v0.0.16
Added Fingertip distances to Rx_main.
Replaced docs links to actual Release docs.

### v0.0.15
Minor changes to the documentation. First version actually sent to customers.

### v0.0.14
Minor changes to the documentation.

### v0.0.13
Github pages update

### v0.0.12
Docs and docs for releases update.

### v0.0.11
Addition of Github pages for docs.

### v0.0.10
First formal release of the R1 API going to customers with license on Github.

### v0.0.9
First formal release of the R1 API going to customers.
