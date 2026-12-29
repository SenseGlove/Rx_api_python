# Getting Started

Note: You can also work on tracking without physical gloves. For that use Simulation Mode (see the docs).

If you are working with one or two physical gloves, this is how to connect them with the linkbox. Note it doesn't matter what glove is in what port. 

![R2 connection diagram](images/R2_connection.png) 

> ⚠️ **Always use the specified charger and cables**
>
> The Rx gloves need a 100W charger + cable, and high power, fast data cables (60 W PD 3.0, PPS USB-C + USB2.0 (480 MBit), shielded). If using other cables or charger than delivered, the gloves may not work as intended, or can disable themselves!


Always use the specified charger, cable and linkbox.




## Supported OS:
- Windows
- Linux Ubuntu >= 20.04, and other Linux systems with >= GCC 9 
- Coming soon: NVIDIA Jetson boards



## Glove installation
### Windows
For Windows, install the WinUSB driver: [Zadig](https://zadig.akeo.ie/). Linux does not require a driver.

   * Open this, with the glove plugged in
   * Select Rx (Composite Parent, Interface 0 or similar) in the dropdown. Don't change any other settings. Click Install Driver.

### Linux
No driver is required. However, to allow non-root access to the Rx over USB, you need to add a custom udev rule.

Run this script from the software packages.

```bash
./scripts/install_udev_rule.sh
```
or, see [Troubleshooting](./troubleshooting.md)


## Mount:
To mount the glove to a tracker or other device, you can unscrew the R1 logo, then use the holes with the following dimensions on the back of the glove.

![R1 mount](./images/R1_05mount.png)

R1 mount dimensions

R2 mount dimensions to be published soon. We do provide R2 HTC Vive tracker mounts on request. 

An interface to mount to haptic arms will be made available in the future. 

Note: Mounting the glove directly to a haptic arm can be dangerous, as the arm may generate unintended high forces or speeds while the user is strapped into the glove. Until the release of our haptic arm interface, do not mount the Rx gloves onto haptic arms or robot arms.

## Getting started in supported software:

[![Python](images/python_logo.png)](./python_getting_started.md)

[The Rx Python API](./python_getting_started.md) is the main API.

[![ROS2](images/ROS2_logo.png)](https://github.com/SenseGlove/Rx_ros)

[The ROS2 Git](https://github.com/SenseGlove/Rx_ros) is a wrapper around the Python API. Please let us know if your project requires ROS1. Our current python API can support ROS1, requiring **python 3.8.x**.

![NVIDIA Isaac](images/nvidia-isaac.webp)

Coming soon

### Other software
Please contact sales to discuss projects needing  other software support. 


## More docs:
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


