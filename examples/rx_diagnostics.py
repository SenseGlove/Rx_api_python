"""

Script running a glove Diagnostics GUI, meant to test individual features of the RX glove(s).
THIS IS A PRODUCTION TOOL, NOT A PROPER DEMO. Despite that, sales uses it as such.

Questions? Written by:
- Max Lammers
Docs:    https://senseglove.gitlab.io/rembrandt/rembrandt-api/
Support: https://www.senseglove.com/support/
"""

import sys
import os
import traceback
import threading
import time

#------------ Necessary for Rx_API include ------------------------
sys.path.append(os.path.abspath('.')) # so it recognizes the Rx_API folder

from Rx_API import Rx_main, Rx_types as Rx_T 

from Rx_API.diagnostics import rx_diagnostics_classes

#---------------- Always import Pyside6 after Rx_API to prevent Windows .dll import shenanigens ------------------------
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

#------------ Global Defines - for quick overall changes ------------------------
#Rx_T.Mode.REAL_GLOVE_USB and Rx_T.Mode.SIMULATED_GLOVE 
glove_mode = Rx_T.Mode.REAL_GLOVE_USB
simulation_mode = Rx_T.Simulation_Mode.FINGERS_OPEN_CLOSE

gui_refresh_rate = 25 #Hz
gui_sleep_timer = 1000 / gui_refresh_rate
gui_delta_time = gui_sleep_timer / 1000

#threading items for the GUI upfate thread.
app_running = True
prev_time = time.time()

# ------------------------
# Run App
# ------------------------

try: 
    
    print(f"Running QC Program at {gui_refresh_rate}Hz -> {gui_sleep_timer}ms between ticks. dT[s] = {gui_delta_time}")

    # Start of program
    app = QApplication(sys.argv)
    gui = rx_diagnostics_classes.Rx_Diagnostics_Window()
    gui.show()
    
    #Hold until a glove connects
    wait_for_x_gloves = 1
    device_ids = Rx_main.init(wait_for_x_gloves, Rx_T.Config(mode=glove_mode, simulation_mode=simulation_mode)) 
    hand_id = device_ids[0]
    
    # (Re) generate GUI based on Glove data
    gui.generate_tests(hand_id)

    def update_gui():
        gui.on_gui_update(hand_id, gui_delta_time)

    # Create signaler for thread-safe updates
    timer = QTimer()
    timer.timeout.connect(update_gui)
    timer.start(gui_refresh_rate)

    # ------------ Callback made when new data is available on the glove (1000Hz). Mainly relevant for recording and FPS calculation.  ------------------
    def on_new_data(from_device_id):
        if from_device_id == hand_id:
            gui.on_new_data(from_device_id)

    # Subscribe to activate on_new_data callback
    Rx_main.subscr_rx_data_callback(on_new_data)

    # End of program
    app.exec() 
    app_running = False
    sys.exit(1)
        


except Exception as X:
    print("Exception")
    traceback.print_exc()
    sys.exit(1)


