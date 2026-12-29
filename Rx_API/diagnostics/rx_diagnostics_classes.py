"""

GUI Logic and classes for the Rx Diagnostics program. In a separate file to allow re-use in other scripts where needed
Also to separate it from the main API.

Questions? Written by:
- Max Lammers
Docs:    https://senseglove.gitlab.io/rembrandt/rembrandt-api/
Support: https://www.senseglove.com/support/
"""

import sys
import os
import time
import math
import threading

from Rx_API import Rx_main, Rx_types as Rx_T 
import Rx_API.Rx_GUI as SGGUI #use this as a dockable GUI window for the 3D exo model

from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QMainWindow, QVBoxLayout, QHBoxLayout, QStackedWidget, QDockWidget, QLabel, QWidget, QPushButton, QSlider

# ------------------------------------------------------------------------------------------------------------------------
# Main Diagnostics Suite Window
# ------------------------------------------------------------------------------------------------------------------------

class Rx_Diagnostics_Window(QMainWindow):

    def __init__(self, window_width=1200, window_height=800):
        super().__init__()
        
        # Define some variables that aren't yet used (until we know what glove we're dealing with) but are required later.
        self.hand_id = -1 #the hand-id of the glove this UI is linked to. Used to grab data from Rx_Main

        self.call_count = 0 #counts up each time the on_new_data is fired
        self.fps = 0 #calculated once per second based on call_count
        self.lock = threading.Lock() #thread safe lock for (shared) data like FPS count(s)
        self.prev_fps_time = time.time() #calculate time between

        self.test_vibration_pattern = [0b10, 127, 1, 4, 0, 127] #play 1 waveform at 100%, waveform 4 - pase 0 - amplityde 100%
        self.no_vibration_pattern = [0, 0, 0] #no vibration pattern
        self.isVibrating = False
        self.vibro_activation_time = 1.0 #time in seconds
        self.vibro_timer = time.time() #Since we can only acitvate 1 vibration motor at the same time, I can use this timer for all of them.
        self.vibration_motor_amount = 8 #TODO: Update this based on device info?

        self.active_forces = [0.0] * 5 #Current force goal for each finger. Filled and sent whenever somethins needs an update
        self.sine_wave_active = False
        self.sine_wave_timer = time.time()

        #create the window
        self.setWindowTitle("Rx Glove Diagnostics")
        
        # Central container
        container = QWidget()
        self.setCentralWidget(container)
        main_layout = QHBoxLayout(container)

        # Create main layout
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        # Create 3D exoskeleton display
        self.exo_display = SGGUI.UI_Exo_Display()
        exo_container = QWidget.createWindowContainer(self.exo_display)
        main_layout.addWidget(exo_container, 5)  # 3D view gets 75% of space
        
        # Create Side UI
        self.diagnostic_gui = Diagnostics_Side_GUI()
        self.diagnostic_gui.setMaximumWidth(500)
        main_layout.addWidget(self.diagnostic_gui, 1)  # Percentage bent gets 25%
        
        self.setGeometry(100, 100, window_width, window_height)

        self.setMaximumWidth(1920)  # adjust as needed

        #now that we have a functioning UI, time to add some functionality
        for i in range(self.diagnostic_gui.get_vibro_button_amount()):
            self.diagnostic_gui.get_vibro_button_click(i).connect(lambda checked=False, x=i: self.test_vibro_motor(x))
        self.diagnostic_gui.sine_wave_button.clicked.connect(self.toggle_sine_wave)

    def get_affb_slider_values(self):
        return self.diagnostic_gui.get_affb_slider_values()

    def set_affb_slider_values(self, values):
        self.diagnostic_gui.set_affb_slider_values(values)

    def set_affb_global_value(self, value):
        self.diagnostic_gui.set_affb_global_value(value)


    # ------------------- GUI Generation -after- the device connects---------------------
    def generate_tests(self, for_device_id):

        self.hand_id = for_device_id

        # Generate 3D Model for Exoskeleton
        exo_poss, rots = Rx_main.get_exo_joints_poss_rots(self.hand_id)
        self.exo_display.create_hand_exo(exo_poss)

        #Update Window title for clarity's sake
        glove_info = Rx_main.get_device_info(for_device_id)
        handSide = ("L" if glove_info.hand == Rx_T.Hand.LEFT else "R")
        newTitle = f"Rx Diagnostics Suite - Rx-{glove_info.device_id}-{handSide}"
        self.setWindowTitle(newTitle)

        #TODO: Show / Hide buttons / UI elements here
        self.diagnostic_gui.update_for_device(glove_info)
        self.active_forces = [0.0] * glove_info.nr_fingers_force #reset the active forces to 0.0 for each finger

    # ------------------- New data coming in from the glvoe at some 1000Hz ---------------------
    def on_new_data(self, from_device_id):

        if from_device_id != self.hand_id:
            return #not our glove

        """
        FPS Data
        """
        self.call_count +=1

        """
        Update Exoskeleton Model - if the window is active
        """
        exo_poss, exo_rots = Rx_main.get_exo_joints_poss_rots(self.hand_id)
        self.exo_display.update_hand_exo(exo_poss)

        fingertips_poss, fingertips_rots = Rx_main.get_fingertips_pos_rot(self.hand_id)
        self.exo_display.set_fingertip_points(fingertips_poss, fingertips_rots)
        
        thimble_dims = Rx_main.get_fingertip_thimble_dims(self.hand_id)
        self.exo_display.set_fingertip_thimbles(thimble_dims)

        #TODO: Do some caching of data if needed for diagnostics
        

    # ------------------- GUI Updates - From a worker thread at low frequency 10-30Hz---------------------
    def on_gui_update(self, from_device_id, delta_time):

        if from_device_id != self.hand_id:
            return #this is not our glove.

        # Update my global variables (where applicable)
        # when to calculate FPS
        fps_elapsed = time.time() - self.prev_fps_time
        if (fps_elapsed >= 1):
            with self.lock: #since self.call_count is alled inside the 1000Hz callback
                calls =  self.call_count
                self.call_count = 0  # reset for next second

            currTime = time.time()
            self.fps = int( round( (calls / (currTime - self.prev_fps_time)) ) ) #divide by time between last sample #TODO: prevent div/0
            self.prev_fps_time = currTime

        #update sensor data displays
        forces_sensed = Rx_main.get_forces_sensed(self.hand_id)
        # Update the GUI elements here
        self.diagnostic_gui.update_sensor_values(self.fps, forces_sensed)

        #update running tests
        if self.isVibrating:
            vibro_elapsed = time.time() - self.vibro_timer
            if (vibro_elapsed >= self.vibro_activation_time):
                self.isVibrating = False
                raw_vibro_command = [self.no_vibration_pattern] * self.vibration_motor_amount #array with no pattern
                Rx_main.set_raw_vibro_data(self.hand_id, raw_vibro_command)
                print(f"Vibration test completed after {vibro_elapsed:.2f} seconds.")

        if self.sine_wave_active:
            sine_elapsed = time.time() - self.sine_wave_timer
            self.active_forces = self.simulate_since_forces(sine_elapsed * 0.1)
            self.diagnostic_gui.set_affb_slider_values(self.active_forces)
        else:
            self.active_forces = self.get_affb_slider_values()
        Rx_main.set_force_goals(self.hand_id, self.active_forces)
    
    def test_vibro_motor(self, vibro_index):

        #turn on the vibro for a finger for X second, then turn it off again.
        print(f"Testing Vibro on motor {vibro_index}")
        self.vibro_timer = time.time() #reset the timer
        vibro_timer = 0.0 #reset the timer
        self.isVibrating = True
        raw_vibro_command = [self.no_vibration_pattern] * self.vibration_motor_amount #array with no pattern
        raw_vibro_command[vibro_index] = self.test_vibration_pattern
        Rx_main.set_raw_vibro_data(self.hand_id, raw_vibro_command)


    
    def toggle_sine_wave(self, _checked=False):
        self.sine_wave_active = not self.sine_wave_active
        self.diagnostic_gui.set_sine_wave_active(self.sine_wave_active)
        if self.sine_wave_active:
            self.sine_wave_timer = time.time()
            self.active_forces = [0] * len(self.active_forces)
            self.diagnostic_gui.set_affb_global_value(0)
            self.diagnostic_gui.set_affb_sliders_enabled(False)
            if self.hand_id >= 0:
                Rx_main.set_force_goals(self.hand_id, self.active_forces)
            print("Sine wave force test activated.")
        else:
            self.active_forces = [0] * len(self.active_forces)
            self.diagnostic_gui.set_affb_global_value(0)
            self.diagnostic_gui.set_affb_sliders_enabled(True)
            if self.hand_id >= 0:
                Rx_main.set_force_goals(self.hand_id, self.active_forces)
            print("Sine wave force test deactivated.")
        
        
    @staticmethod
    def stop_forces(hand_id):

        glove_info = Rx_main.get_device_info(hand_id)
        finger_forces = [0.0] * glove_info.nr_fingers_force
        #TODO: Check force control mode?
        Rx_main.set_force_goals(hand_id, finger_forces)

    @staticmethod
    def stop_vibros(hand_id):
        #vibro's off
        vibration_motor_amount = 8 #TODO: Update this based on device info?
        raw_vibro_command = [get_vibro_off_pattern(hand_id)] * vibration_motor_amount #array with no pattern
        Rx_main.set_raw_vibro_data(hand_id, raw_vibro_command)

    @staticmethod
    def get_vibro_off_pattern(hand_id):
        return [0, 0, 0]

    @staticmethod
    def smoothstep(t):
            return t * t * (3 - 2 * t)  # Custom easing function
    
    def simulate_since_forces(self, t):
        MIN_FORCE_GOAL = 0
        MAX_FORCE_GOAL = 20000
        t_normalized = 0.5 * (1 - math.cos(2 * math.pi * t))  

        force = MIN_FORCE_GOAL + self.smoothstep(t_normalized) * (
            MAX_FORCE_GOAL - MIN_FORCE_GOAL
        )
        return [int(round(force))] * len(self.active_forces)


# ------------------------------------------------------------------------------------------------------------------------
# Diagnostics Side Window
# ------------------------------------------------------------------------------------------------------------------------

class Diagnostics_Side_GUI(QWidget):
    """Simple GUI showing Extra fields"""

    AFFB_MIN_FORCE_MN = 0
    AFFB_MAX_FORCE_MN = 20000
    AFFB_NAME_COLUMN_WIDTH = 80
    AFFB_SLIDER_MIN_WIDTH = 100
    AFFB_VALUE_COLUMN_WIDTH = 72
    
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Diagnostics Info")
        
        main = QVBoxLayout()
        main.setSpacing(5)
        main.setAlignment(Qt.AlignTop)
        
        # Title
        title = QLabel("Diagnostics Info")
        title.setStyleSheet("font-weight: bold;")
        title.setAlignment(Qt.AlignLeft)
        main.addWidget(title)
        
        # Items only updated on connect
        generalTitle = self.make_static_title("\nDevice Info")
        main.addWidget(generalTitle)
        self.lb_device = self.make_updateable_txt_block("???? Hand\r\nSN:\t\t12345\r\nFirmware:\tv1.0.0")
        main.addWidget(self.lb_device)


        # Per-finger force-goal controls; values are in mN.
        affb_title = self.make_static_title("\nForce-Feedback Tests")
        main.addWidget(affb_title)
        affb_tests = ["Thumb", "Index", "Middle", "Ring", "Pinky"]

        self.affb_global_row, self.affb_global_slider, self.affb_global_value_label = (
            self._make_affb_slider_row("All fingers")
        )
        self.affb_global_row.layout().setContentsMargins(0, 8, 0, 0)
        self.affb_global_slider.valueChanged.connect(self._apply_affb_global_value)
        #added to the layout AFTER the fingers

        self.affb_sliders = []
        self.affb_slider_rows = []
        self.affb_value_labels = []
        self._active_affb_slider_count = len(affb_tests)
        for finger in affb_tests:
            row, slider, value_label = self._make_affb_slider_row(finger)
            main.addWidget(row)
            self.affb_sliders.append(slider)
            self.affb_slider_rows.append(row)
            self.affb_value_labels.append(value_label)

        self.affb_fingers = ["Th:\t", "In:\t", "Mi:\t", "Ri:\t", "Pi:\t"]

        main.addWidget(self.affb_global_row) #global slider row is added after the individual sliders, together with the other controls
        keyboard_shortcut_ffb = "Space"
        self.affb_toggle_button = self.make_simple_button(f"Toggle AFFB [{keyboard_shortcut_ffb}]")
        self.affb_toggle_button.clicked.connect(self.toggle_affb_values)
        main.addWidget(self.affb_toggle_button)
        self.affb_toggle_shortcut = QShortcut(QKeySequence(keyboard_shortcut_ffb), self)
        self.affb_toggle_shortcut.activated.connect(self.toggle_affb_values)

        self.sine_wave_button = self.make_simple_button("Sine wave")
        main.addWidget(self.sine_wave_button)


        #vibration Test Button
        vibro_title = self.make_static_title("Finger Vibration")
        main.addWidget(vibro_title)
        vibro_tests = ["Thumb", "Index", "Middle", "Ring", "Pinky"]
        self.vibro_buttons = []
        for i in range(len(vibro_tests)):
            btn = self.make_simple_button(vibro_tests[i])
            self.vibro_buttons.append(btn)
            main.addWidget(btn)

        vibro_palm_title = self.make_static_title("Palm Vibration")
        main.addWidget(vibro_palm_title)
        vibro_tests = ["Palm 01", "Palm 02", "Palm 03"]
        for i in range(len(vibro_tests)):
            btn = self.make_simple_button(vibro_tests[i])
            self.vibro_buttons.append(btn)
            main.addWidget(btn)

        # Dynamic items that are updated (semi)regularly

        # Update FPS
        fpsTitle = self.make_static_title("Update Rates")
        main.addWidget(fpsTitle)
        self.lb_fps = self.make_updateable_txt_block("Pyhon:\t0Hz")
        main.addWidget(self.lb_fps)

        # Force / Temp
        # todo: create / destroy these based on -if- the device has an IMU present
        ft_title = self.make_static_title("Forces Sensed")
        main.addWidget(ft_title)

        #todo: based on which fingers have ABBF unit?
        affb_fingers = ["Thumb:\t", "Index:\t\t", "Middle:\t", "Ring:\t\t", "Pinky:\t\t"]
        initial_labels = f"{affb_fingers[0]}XX mN / XX °C"
        for finger in affb_fingers[1:]:
            initial_labels +=  f"\n{finger}XX mN / XX °C"
        self.lb_force_temp = self.make_updateable_txt_block(initial_labels)
        main.addWidget(self.lb_force_temp)
        

        # IMU
        # todo: create / destroy these based on -if- the device has an IMU present
        imuTitle = self.make_static_title("IMU")
        #main.addWidget(imuTitle)
        self.lb_imu = self.make_updateable_txt_block("Quat\t0.00, 0.00, 0.00, 1.00\nAcc:\t0.00, 0.00, 0.00\nGyro:\t0.00, 0.00, 0.00\nHead\t0.00, 0.00, 0.00")
        #main.addWidget(self.lb_imu)

        self.setLayout(main)
    


    def get_vibro_button_amount(self):
        return len(self.vibro_buttons)
    
    def get_vibro_button_click(self, index):
        return self.vibro_buttons[index].clicked
    
    def get_affb_slider_values(self):
        """Return active per-finger force-goal values in mN, Thumb to Pinky."""
        return [
            slider.value()
            for slider in self.affb_sliders[:self._active_affb_slider_count]
        ]

    def set_affb_slider_values(self, values):
        """Set active per-finger force-goal values in mN, Thumb to Pinky."""
        values = list(values)
        if len(values) != self._active_affb_slider_count:
            raise ValueError(
                f"Expected {self._active_affb_slider_count} AFFB values, got {len(values)}"
            )
        for value in values:
            self._validate_affb_value(value)

        for slider, value in zip(self.affb_sliders, values):
            slider.setValue(value)

        if values and all(value == values[0] for value in values):
            self.affb_global_slider.setValue(values[0])

    def set_affb_global_value(self, value):
        """Set every active AFFB slider to the same force-goal value in mN."""
        self._validate_affb_value(value)
        self.affb_global_slider.setValue(value)
        self._apply_affb_global_value(value)

    def set_affb_sliders_enabled(self, enabled):
        self.affb_global_slider.setEnabled(enabled)
        for slider in self.affb_sliders:
            slider.setEnabled(enabled)
        self.affb_toggle_button.setEnabled(enabled)

    def toggle_affb_values(self, _checked=False):
        values = self.get_affb_slider_values()
        if not values:
            return

        target_value = (
            self.AFFB_MAX_FORCE_MN
            if any(value != self.AFFB_MAX_FORCE_MN for value in values)
            else self.AFFB_MIN_FORCE_MN
        )
        self.set_affb_global_value(target_value)

    def _apply_affb_global_value(self, value):
        for slider in self.affb_sliders[:self._active_affb_slider_count]:
            slider.setValue(value)

    def _make_affb_slider_row(self, name):
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)

        name_label = QLabel(name)
        name_label.setFixedWidth(self.AFFB_NAME_COLUMN_WIDTH)
        row_layout.addWidget(name_label)

        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(self.AFFB_MIN_FORCE_MN, self.AFFB_MAX_FORCE_MN)
        slider.setMinimumWidth(self.AFFB_SLIDER_MIN_WIDTH)
        row_layout.addWidget(slider, 1)

        value_label = QLabel(f"{slider.value()} mN")
        value_label.setFixedWidth(self.AFFB_VALUE_COLUMN_WIDTH)
        value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        slider.valueChanged.connect(
            lambda value, label=value_label: label.setText(f"{value} mN")
        )
        row_layout.addWidget(value_label)

        return row, slider, value_label

    def _validate_affb_value(self, value):
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError("AFFB values must be integers in mN")
        if not self.AFFB_MIN_FORCE_MN <= value <= self.AFFB_MAX_FORCE_MN:
            raise ValueError(
                f"AFFB values must be between {self.AFFB_MIN_FORCE_MN} "
                f"and {self.AFFB_MAX_FORCE_MN} mN"
            )

    def make_updateable_txt_block(self, initialText):
        lbl = QLabel(initialText)
        lbl.setAlignment(Qt.AlignLeft)
        return lbl


    def make_static_title(self, initialText):
        lbl = QLabel(initialText)
        lbl.setAlignment(Qt.AlignLeft)
        lbl.setStyleSheet("font-weight: bold;")
        return lbl


    def make_simple_button(self, initialText):
        button = QPushButton(initialText)
        button.setGeometry(100, 80, 100, 40)
        return button

    def set_sine_wave_active(self, active):
        stylesheet = "background-color: green; color: white;" if active else ""
        self.sine_wave_button.setStyleSheet(stylesheet)


    def update_for_device(self, device_info: Rx_T.Device_Info):

        hand = "Right Hand" if device_info.hand == 1 else "Left Hand"  #LEFT = 0 RIGHT = 1
        self.lb_device.setText(f"{hand}\nSN:\t\t{device_info.device_id}\nFirmware:\t{device_info.firmware_version}")

        print(f"affb on {device_info.nr_fingers_force} fingers")
        
        self._active_affb_slider_count = min(
            device_info.nr_fingers_force, len(self.affb_sliders)
        )
        self.affb_fingers = ["Th:\t", "In:\t", "Mi:\t", "Ri:\t", "Pi:\t"][
            :self._active_affb_slider_count
        ]
        for index, row in enumerate(self.affb_slider_rows):
            row.setVisible(index < self._active_affb_slider_count)

        #TODO: Update the field(s) for Glove / Finger error masks?


    def update_sensor_values(self, fps, forces_sensed):
    
        #FPS Labels
        self.lb_fps.setText(f"Pyhon:\t\t{fps}Hz")

        # Force-Sensors & Temp Sensors
        if ( len(forces_sensed) > 0 ):
            #self.affb_fingers = ["Th:\t", "In:\t", "Mi:\t", "Ri:\t", "Pi:\t"]
            labels = ""
            for i in range(len(self.affb_fingers)):
                if i != 0:
                    labels += "\n"
                labels += f"{self.affb_fingers[i]}{forces_sensed[i]} mN"
            self.lb_force_temp.setText(labels)

        # TODO: IMU Labels
        self.lb_imu.setText("")
        #self.lb_imu.setText("Quat\t0.00, 0.00, 0.00, 1.00\nAcc:\t0.00, 0.00, 0.00\nGyro:\t0.00, 0.00, 0.00\nHead\t0.00, 0.00, 0.00")

