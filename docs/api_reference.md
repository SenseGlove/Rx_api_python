# API Reference
- The free functions you will need are in [Rx_main](#Rx_API.Rx_main). 
- The Pro functionalities (only available with license), are in [Rx_Pro.Rx_main](#Rx_API.Rx_Pro.Rx_main). You can `import Rx_Pro.Rx_main as Rx_main` instead of importing Rx_main seperately to make both free and licensed functions work with `Rx_main.afunction()`.
- For details on the simulator to work without physical gloves see [Rx_simulator](#Rx_API.Rx_simulator)

::: Rx_API.Rx_main

::: Rx_API.Rx_Pro.Rx_main
    options:
      toc_label: Rx_Pro.Rx_main
      members:
        - init
        - exit
        - get_percentage_bents_distal
        - get_percentage_bents_proximal
        - get_raw_percentage_bent_distal_angles
        - get_raw_percentage_bent_proximal_angles
        - set_percentage_bent_distal_vars
        - set_percentage_bent_proximal_vars
        - get_hand_skeleton_poss
        - get_hand_skeleton_rots
        - Rx_hand_skeleton_poss_to_OpenXR
        - Rx_hand_skeleton_rots_to_OpenXR

::: Rx_API.Rx_simulator

::: Rx_API.Rx_types