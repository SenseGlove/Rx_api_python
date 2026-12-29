"""
Example of how to use the SenseGlove Rx glove without a GUI.
It is faster, may run at higher framerate.

Questions? Written by:
- Amber Elferink
Docs:    https://senseglove.github.io/Rx_api_python/
Support: https://www.senseglove.com/support/
"""

import sys
import os
import time


# Add Rx_API to path  
sys.path.append(os.path.abspath('.'))

from Rx_API import Rx_types as Rx_T 

## For Rx Pro license users:
# from Rx_API.Rx_Pro import Rx_main

## For free users:
from Rx_API import Rx_main


from Rx_API import Rx_FPS
fps_gl = Rx_FPS.FPSCounter(1, "FPS")


def main():

    wait_for_x_gloves = 1
    device_ids = Rx_main.init(
        wait_for_x_gloves,
        Rx_T.Config(mode=Rx_T.Mode.REAL_GLOVE_USB, use_fastcom=False),  
        # Adjust any settings if needed in Config. Fastcom is example. Others: hand_skeleton, filter, simulated glove movement, etc.
    ) 
    hand_id = device_ids[0]
    
    
    def on_new_data(from_device_id):
        if from_device_id == hand_id:
            exo_poss, exo_rots = Rx_main.get_exo_joints_poss_rots(hand_id)
            fingertip_poss, fingertip_rots = Rx_main.get_fingertips_pos_rot(hand_id)
            flexion_perc_bents, abduction_perc_bents = Rx_main.get_percentage_bents(hand_id)
            #print(fingertip_poss)
            Rx_main.set_force_goals(hand_id, [5000, 5000, 5000, 5000])
            fps_gl.update()
            pass
    
    Rx_main.subscr_rx_data_callback(on_new_data)
    
    Rx_main.keep_program_running()



if __name__ == "__main__":
    main()