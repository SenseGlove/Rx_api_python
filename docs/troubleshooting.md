# My glove won't connect / It hangs on "Blocking program until x gloves connected"

## Step 1, make sure you install the driver.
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

OR manually:

```bash
echo 'SUBSYSTEM=="usb", ATTR{idVendor}=="2e8a", ATTR{idProduct}=="10f3", MODE="0666"' \
  | sudo tee /etc/udev/rules.d/99-rembrandt.rules
sudo udevadm control --reload-rules && sudo udevadm trigger
```

## Step 2, check the device shows up.
If it is not appearing when executing below instructions, check you used the correct power supply and cables of the correct specs. If this is is not done properly, the glove can disable itself. See [Getting started](./getting_started.md)
### Linux
```bash
lsusb
```
Should print for example:
```Bus 003 Device 019: ID 2e8a:10f3 SenseGlove Rx```

### Windows
On Windows > Device Manager
Under Universal Serial Bus Devices, it should show "Rx" if a glove is connected.


# Failed to initialize libusb device handle
```
Failed to initialize libusb device handle: Access denied (insufficient permissions) - { VID: 2e8a, DeviceID: 0, Hand: , Fing: 73, AFFB: 0, Firm: , MaxIn: 68, MaxOut: 95, BN: 3, PN: 2, DA: 23 }
The libusb device handle has not been initialized! - { VID: 2e8a, DeviceID: 0, Hand: , Fing: 73, AFFB: 0, Firm: , MaxIn: 68, MaxOut: 95, BN: 3, PN: 2, DA: 23 }
```
An error like this means that you probably still have a process that uses the Rx device running, so you cannot access it. Kill the other process before starting a new one.

# Rx_Pro features require a license
```
ModuleNotFoundError: Rx_Pro features require a license; contact SenseGlove sales, or if you have the license, see the Troubleshooting docs.
```
The public API does not include `Rx_API/Rx_Pro`. 

Contact SenseGlove sales for a license. 

If you already have a license, the `Rx_API/Rx_Pro` folder must be present. Make sure you have access to our [Rx Pro Github](https://github.com/SenseGlove/Rx_pro_python), and clone with the --recurse-submodules tag, see the [Getting Started](getting_started.md) of your respective software.