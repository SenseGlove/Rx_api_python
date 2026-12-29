"""
Plays recordings of a real glove as a simulated glove (Simulation_Mode.PLAYBACK_MODE).
Can be used to develop without a physical glove.

Set the recording filename in the top of the file.

If you want to use the output in for example ROS, either use the built in simulated glove mode (only our prerecorded motions), 
or adjust the Rx_main.init + simulated glove/recording startup same as below to play your own recordings.

Questions? Written by:
- Amber Elferink
Docs:    https://senseglove.github.io/Rx_api_python/
Support: https://www.senseglove.com/support/
"""

recording_filename = "finger_close_open_all_data.csv"  #(included in package) or absolute/relative path to a custom recording


# common imports
import sys
import numpy as np
import math
import os
import sys
import traceback
import time
import warnings

from typing import List, Tuple




#------------ Necessary for Rx_API include ------------------------
sys.path.append(os.path.abspath('.')) # so it recognizes the Rx_API folder

from Rx_API import Rx_main, Rx_types as Rx_T 
from Rx_API import Rx_recorder

# ------------ GUI init ------------------
import Rx_API.Rx_GUI as GUI

app = GUI.QApplication(sys.argv)
gui = GUI.UI_Exo_Display_With_PercentageBent()
gui.show()
app.processEvents()



#------------- Rx ----------







try:
    """
        The recording file should be in "./recordings/" (cwd), packaged demos, or
        "internal/recordings/", or pass an absolute / relative path to a custom recording.
    """

    recording_device_info = Rx_recorder.get_device_info(recording_filename)
    if recording_device_info is None:
        raise ValueError(
            f"Recording '{recording_filename}' has no metadata. "
            "Use a JSON recording from record_glove.py, or a CSV (raw_/filtered_ columns)."
        )

    Rx_main.init(0, Rx_T.Config(mode=Rx_T.Mode.SIMULATED_GLOVE))

    recording_device_info.device_id = (9999 if recording_device_info.hand == Rx_T.Hand.RIGHT else 9998    )
    simulator = Rx_main.Rx_sim.create_glove_sim_device(recording_device_info, Rx_T.Simulation_Mode.PLAYBACK_MODE)
    hand_id = simulator.device_id

    Rx_recorder.play_recording(simulator.device_info, recording_filename, loop=True)


    exo_poss, rots = Rx_main.get_exo_joints_poss_rots(hand_id)
    gui.create_hand_exo(exo_poss)

    def on_new_data(from_device_id):
        if from_device_id == hand_id:
            exo_poss, exo_rots = Rx_main.get_exo_joints_poss_rots(hand_id)
            gui.update_hand_exo(exo_poss)

            fingertips_poss, fingertips_rots = Rx_main.get_fingertips_pos_rot(hand_id)
            gui.set_fingertip_points(fingertips_poss, fingertips_rots)
            
            thimble_dims = Rx_main.get_fingertip_thimble_dims(hand_id)
            gui.set_fingertip_thimbles(thimble_dims)

            flexion_perc_bents, abduction_perc_bents = Rx_main.get_percentage_bents(hand_id)
            gui.update_percentage_bent(flexion_perc_bents, abduction_perc_bents)

    Rx_main.subscr_rx_data_callback(on_new_data)
    Rx_recorder.restart_playback(hand_id)
    on_new_data(hand_id)

    app.exec()
    
    sys.exit()
    


   

except Exception as X:
    print("Exception")
    print(traceback.print_exc())
    quit()



