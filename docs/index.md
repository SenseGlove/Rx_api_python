# Docs for R1/R2 gloves (Rx)
These pages contain the developer docs for all supported Rx software.

Most features are freely available as described below. Some advanced features, such as hand skeleton data and advanced robot hand mappers, are available with [Senseglove Rx pro license](./Rx_pro.md) only.

# What can the R2 do?

## Robot hand mapping
Quick implementable mapping to:

- Robot hands with 1DOF (degree of freedom) per finger, and 2DOF thumb: supported, needing some configuration to make pinches match. See [Robot hand mapper](./robot_hand_mapper.md) for more information.
- Robot hands with more DOF's per finger: Supported with [SenseGlove Rx pro license](./Rx_pro.md).

## Glove tracking data
40 (5 fingers x 8 sensors) rotary hall effect sensors enable robust tracking of all five fingers, providing millimeter level precision at the fingertips and along each phalanx. Data can be retrieved from software in the following formats: fingertip position/rotations, exoskeleton rotations/positions, and percentage bents. [SenseGlove Rx pro license](./Rx_pro.md) also supports (OpenXR) hand skeleton data.


![Senseglove Rx Tracking options](images/tracking_options.png)
     

| **Tracking specs**                        | **Error**    |
| ----------------------------------------- | ------------ |
| **Average absolute deviation per joint:** | 0,42 degrees |
| **Max deviation measured in a joint:**    | 3,0 degrees  |
| **Exo fingertip open finger:**            | up to 3 mm   |
| **Exo fingertip near closed hand**        | up to 7 mm   |

Notes:

-	When using our robot hand mapper algorithm, this compensates for the tracking error resulting in pinch perfect accuracy.
-	Above values are for aligned exoskeleton linkages in a jig. The exoskeleton can bend sideways which allows for ergonomics of, for example, the ring finger and pinky. This can cause additional deviations in position. 
-	These values are for a prototype, R2 has improved tolerances and calibration, which may result in more accurate tracking.

For further tracking possibilities, measurement conditions and tracking definitions [see the tracking docs](./tracking.md).




## Force feedback
The thumb, index, middle and ring finger (excluding pinky) feature Active Force Feedback (AFFB). The AFFB module can provide resistance on the operator’s fingers, simulating the presence of a rigid object in the robot’s grasp – as well as actively pulling force on the fingers, simulating for example an elastic object compressed by the robot hand. The active force feedback can simulate the resistance of a firm grip.

[See the force docs ](./forces.md)for more information.

# FPS and latency
| FPS<br>(frames per second) | Up to 1kHz\* for single glove, 0.5kHz for two gloves. <br> \*depending on CPU specifications |
| ------------------------------ | ------------------------------------------------------------------------------------------------ |
| **Latency**                    | Rx-PC one way latency: ~10ms                                             |

This is achievable with no GUI open. Disable that for the best performance.
See [Performance](./performance.md) for more benchmarks and information to have your program reach the specs.




#### 📚 Documentation Sections

🚀 **[Getting Started](getting_started.md)** - Supported software, and basic examples. Read this first!  
🎯 **[Tracking Data](tracking.md)** - Finger tracking and position data  
⚡ **[Forces](forces.md)** - Force feedback and sensors  
🤖 **[Robot hand mapper](robot_hand_mapper.md)** - Robot hand mapper, easily map to robot hands.  
✨ **[Rx pro license](Rx_pro.md)** - All about the Rx pro license and features.  
🎬 **[Recordings and playback](recordings_and_playback.md)** - develop without physical glove, or for machine learning.  
📖 **[API Reference](api_reference.md)** - Available functions and their docs.  
🔧 **[Troubleshooting](troubleshooting.md)** - FAQ and Troubleshooting  
📈 **[Performance](performance.md)** - FPS, latency, and jitter tips

📦 **[Releases](releases.md)** - Changelog of new releases