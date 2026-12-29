"""
Example of how to use two SenseGlove Rx gloves without a GUI.
It is faster, may run at higher framerate.

Questions? Written by:
- Amber Elferink
Docs:    https://senseglove.github.io/Rx_api_python/
Support: https://www.senseglove.com/support/
"""

import sys
import os


# Add Rx_API to path
sys.path.append(os.path.abspath('.'))

from Rx_API import Rx_main, Rx_types as Rx_T
from Rx_API import Rx_FPS

fps_gl1 = Rx_FPS.FPSCounter(0.2, "FPS_gl1")
fps_gl2 = Rx_FPS.FPSCounter(0.2, "FPS_gl2")
def main():

    """
    TO PUT 2 HANDS to REAL Devices:
    """
    device_ids = Rx_main.init(2, Rx_T.Config(mode=Rx_T.Mode.REAL_GLOVE_USB))

    """
    TO PUT 1 (RIGHT) HAND to SIMULATED & 1 (LEFT) to REAL:
    """
    # device_ids = Rx_main.init(1, Rx_T.Config(mode=Rx_T.Mode.REAL_GLOVE_USB))
    # Rx_main.init_rx_sim(Rx_T.Hand.LEFT, Rx_T.Simulation_Mode.FINGERS_OPEN_CLOSE)
    """
    Change RIGHT to LEFT if getting "Right hand device not found" error.
    """

    if (left_hand_id := Rx_main.get_left_hand_deviceid()) is None:
        raise RuntimeError("Left hand device not found")
    if (right_hand_id := Rx_main.get_right_hand_deviceid()) is None:
        raise RuntimeError("Right hand device not found")

    if Rx_main.get_COM_type(left_hand_id) == Rx_T.Mode.SIMULATED_GLOVE:
        Rx_main.Rx_sim.set_mode(left_hand_id, Rx_T.Simulation_Mode.FINGERS_OPEN_CLOSE)
        print("Left hand simulated")

    if Rx_main.get_COM_type(right_hand_id) == Rx_T.Mode.SIMULATED_GLOVE:
        Rx_main.Rx_sim.set_mode(right_hand_id, Rx_T.Simulation_Mode.FINGERS_OPEN_CLOSE)
        print("Right hand simulated")

    def on_new_data(from_device_id):
        if from_device_id == left_hand_id:
            exo_poss, exo_rots = Rx_main.get_exo_joints_poss_rots(left_hand_id)
            fingertip_poss, fingertip_rots = Rx_main.get_fingertips_pos_rot(left_hand_id)
            flexion_perc_bents, abduction_perc_bents = Rx_main.get_percentage_bents(left_hand_id)
            #print("left", fingertip_poss)
            fps_gl1.update()
            
            pass
        elif from_device_id == right_hand_id:
            exo_poss, exo_rots = Rx_main.get_exo_joints_poss_rots(right_hand_id)
            fingertip_poss, fingertip_rots = Rx_main.get_fingertips_pos_rot(right_hand_id)
            flexion_perc_bents, abduction_perc_bents = Rx_main.get_percentage_bents(right_hand_id)
            #print("right", fingertip_poss)
            fps_gl2.update()
            pass

    Rx_main.subscr_rx_data_callback(on_new_data)

    Rx_main.keep_program_running()



if __name__ == "__main__":
    main()
