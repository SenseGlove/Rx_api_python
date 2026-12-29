# FastCom-backed Rx buffer. Only imported when use_fastcom=True.

from __future__ import annotations

import os
import re
from typing import List, Optional

import numpy as np

from SG_FastCom import FastComDevicesWriter
from SG_FastCom import FastComDevicesReader
from SG_FastCom import get_default_config_dir
from SG_FastCom import get_repo_default_config_dir

from . import Rx_types as Rx_T
from .Rx_buffers import Rx_buffer

fc_writer_tracking: Optional[FastComDevicesWriter] = None
fc_reader_force: Optional[FastComDevicesReader] = None


def _repo_cfg_dir() -> str:
    cfg_dir = get_default_config_dir()
    if cfg_dir:
        return cfg_dir
    # Rx_API owns configs/; SG_FastCom's repo default still points at the pre-rename SG_API/ folder.
    candidate = os.path.join(os.path.dirname(os.path.abspath(__file__)), "configs", "FastCom")
    return candidate if os.path.isdir(candidate) else get_repo_default_config_dir()


def setup_shared_memory():
    """Initialize global tracking/force-feedback shared memory."""
    global fc_writer_tracking, fc_reader_force
    if fc_writer_tracking is None:
        cfg_dir = _repo_cfg_dir()
        config_path = os.path.join(cfg_dir, "r1_tracking_data_config.json")
        fc_writer_tracking = FastComDevicesWriter(config_json_path=config_path)
    if fc_reader_force is None:
        fc_reader_force = FastComDevicesReader("r1_force_feedback")


def cleanup_shared_memory():
    """Release global shared memory."""
    global fc_writer_tracking, fc_reader_force
    if fc_writer_tracking:
        fc_writer_tracking.cleanup()
    fc_writer_tracking = None
    fc_reader_force = None


class Rx_FastCom_buffer(Rx_buffer):
    """Stores in ``_data`` (via base setters) and write-through to FastCom shared memory."""

    def __init__(self, device_info: Rx_T.Device_Info):
        global fc_writer_tracking, fc_reader_force
        if fc_writer_tracking is None or fc_reader_force is None:
            setup_shared_memory()

        self.tracking_writer = fc_writer_tracking
        self.force_reader = fc_reader_force

        device_id = device_info.device_id
        track_slot = self.tracking_writer.get_slot_index(device_id)
        if track_slot is None:
            track_slot = self.tracking_writer.register_device(device_id)
        self.force_reader.get_slot_index(device_id)

        self._shm_finger_counts = {}
        super().__init__(device_info)
        self.slot_index = track_slot

        self.tracking_writer.start_frame()
        self.tracking_writer.write_device_info(device_info, self.device_id)

    # Does: store raw exo angles and write them to FastCom SHM.
    # Original before optimization:
    # def set_exo_angles_rad_raw(self, exo_angles_rad):
    #     super().set_exo_angles_rad_raw(exo_angles_rad)
    #     padded = self._pad_to_shm_fingers(self._data.exo_angles_rad_raw, [0.0] * 8, "exo_angles_rad_raw")
    #     self.tracking_writer.start_frame()
    #     self.tracking_writer.write("exo_angles_rad_raw", padded, self.device_id)
    def set_exo_angles_rad_raw(self, exo_angles_rad):
        Rx_buffer.set_exo_angles_rad_raw(self, exo_angles_rad) #saves performance compared to super().set_
        padded = self._pad_to_shm_fingers(self._data.exo_angles_rad_raw, [0.0] * 8, "exo_angles_rad_raw")
        self.tracking_writer.start_frame()
        self.tracking_writer.write("exo_angles_rad_raw", padded, self.device_id)

    # Does: store filtered exo angles and write them to FastCom SHM.
    # Original before optimization:
    # def set_exo_angles_rad_filtered(self, exo_angles_rad_filtered):
    #     super().set_exo_angles_rad_filtered(exo_angles_rad_filtered)
    #     padded = self._pad_to_shm_fingers(
    #         self._data.exo_angles_rad_filtered, [0.0] * 8, "exo_angles_rad_filtered"
    #     )
    #     self.tracking_writer.write("exo_angles_rad_filtered", padded, self.device_id)
    def set_exo_angles_rad_filtered(self, exo_angles_rad_filtered):
        Rx_buffer.set_exo_angles_rad_filtered(self, exo_angles_rad_filtered) #saves performance compared to super().set_
        padded = self._pad_to_shm_fingers(
            self._data.exo_angles_rad_filtered, [0.0] * 8, "exo_angles_rad_filtered"
        )
        self.tracking_writer.write("exo_angles_rad_filtered", padded, self.device_id)

    # Does: store exo joint positions and write them to FastCom SHM.
    # Original before optimization:
    # def set_exo_joints_poss(self, exo_joints_poss):
    #     super().set_exo_joints_poss(exo_joints_poss)
    #     padded = self._pad_to_shm_fingers(self._data.exo_joints_poss, [(0, 0, 0)] * 9, "exo_joints_poss")
    #     self.tracking_writer.write("exo_joints_poss", padded, self.device_id)
    def set_exo_joints_poss(self, exo_joints_poss):
        Rx_buffer.set_exo_joints_poss(self, exo_joints_poss) #saves performance compared to super().set_
        padded = self._pad_to_shm_fingers(self._data.exo_joints_poss, [(0, 0, 0)] * 9, "exo_joints_poss")
        self.tracking_writer.write("exo_joints_poss", padded, self.device_id)

    # Does: store exo joint rotations and write them to FastCom SHM.
    # Original before optimization:
    # def set_exo_joint_rots(self, exo_joint_rots):
    #     super().set_exo_joint_rots(exo_joint_rots)
    #     padded = self._pad_to_shm_fingers(self._data.exo_joint_rots, [(1, 0, 0, 0)] * 9, "exo_joint_rots")
    #     self.tracking_writer.write("exo_joint_rots", padded, self.device_id)
    def set_exo_joint_rots(self, exo_joint_rots):
        Rx_buffer.set_exo_joint_rots(self, exo_joint_rots) #saves performance compared to super().set_
        padded = self._pad_to_shm_fingers(self._data.exo_joint_rots, [(1, 0, 0, 0)] * 9, "exo_joint_rots")
        self.tracking_writer.write("exo_joint_rots", padded, self.device_id)

    # Does: store fingertip positions and write them to FastCom SHM.
    # Original before optimization:
    # def set_fingertips_pos(self, fingertips_pos):
    #     super().set_fingertips_pos(fingertips_pos)
    #     padded = self._pad_to_shm_fingers(self._data.fingertips_pos, (0, 0, 0), "fingertips_pos")
    #     self.tracking_writer.write("fingertips_pos", padded, self.device_id)
    def set_fingertips_pos(self, fingertips_pos):
        Rx_buffer.set_fingertips_pos(self, fingertips_pos) #saves performance compared to super().set_
        padded = self._pad_to_shm_fingers(self._data.fingertips_pos, (0, 0, 0), "fingertips_pos")
        self.tracking_writer.write("fingertips_pos", padded, self.device_id)

    # Does: store fingertip rotations and write them to FastCom SHM.
    # Original before optimization:
    # def set_fingertips_rot(self, fingertips_rot):
    #     super().set_fingertips_rot(fingertips_rot)
    #     padded = self._pad_to_shm_fingers(self._data.fingertips_rot, (1, 0, 0, 0), "fingertips_rot")
    #     self.tracking_writer.write("fingertips_rot", padded, self.device_id)
    def set_fingertips_rot(self, fingertips_rot):
        Rx_buffer.set_fingertips_rot(self, fingertips_rot) #saves performance compared to super().set_
        padded = self._pad_to_shm_fingers(self._data.fingertips_rot, (1, 0, 0, 0), "fingertips_rot")
        self.tracking_writer.write("fingertips_rot", padded, self.device_id)

    # Does: store abduction percent-bent and write it to FastCom SHM.
    # Original before optimization:
    # def set_perc_bents_abduction(self, perc_bents_abduction):
    #     super().set_perc_bents_abduction(perc_bents_abduction)
    #     padded = self._pad_to_shm_fingers(
    #         self._data.perc_bents_abduction, 0, "perc_bents_abduction"
    #     )
    #     self.tracking_writer.write("perc_bents_abduction", padded, self.device_id)
    def set_perc_bents_abduction(self, perc_bents_abduction):
        Rx_buffer.set_perc_bents_abduction(self, perc_bents_abduction) #saves performance compared to super().set_
        padded = self._pad_to_shm_fingers(
            self._data.perc_bents_abduction, 0, "perc_bents_abduction"
        )
        self.tracking_writer.write("perc_bents_abduction", padded, self.device_id)

    # Does: store flexion percent-bent and write it to FastCom SHM.
    # Original before optimization:
    # def set_perc_bents_flexion(self, perc_bents_flexion):
    #     super().set_perc_bents_flexion(perc_bents_flexion)
    #     padded = self._pad_to_shm_fingers(
    #         self._data.perc_bents_flexion, 0, "perc_bents_flexion"
    #     )
    #     self.tracking_writer.write("perc_bents_flexion", padded, self.device_id)
    def set_perc_bents_flexion(self, perc_bents_flexion):
        Rx_buffer.set_perc_bents_flexion(self, perc_bents_flexion) #saves performance compared to super().set_
        padded = self._pad_to_shm_fingers(
            self._data.perc_bents_flexion, 0, "perc_bents_flexion"
        )
        self.tracking_writer.write("perc_bents_flexion", padded, self.device_id)

    # Does: store sensed forces and write them to FastCom SHM.
    # Original before optimization:
    # def set_forces_sensed(self, forces_sensed):
    #     super().set_forces_sensed(forces_sensed)
    #     padded = self._pad_to_shm_fingers(forces_sensed, 0.0, "forces_sensed")
    #     self.tracking_writer.write("forces_sensed", padded, self.device_id)
    def set_forces_sensed(self, forces_sensed):
        Rx_buffer.set_forces_sensed(self, forces_sensed) #saves performance compared to super().set_forces_sensed
        padded = self._pad_to_shm_fingers(forces_sensed, 0.0, "forces_sensed")
        self.tracking_writer.write("forces_sensed", padded, self.device_id)

    def get_force_goals(self) -> Optional[List[int]]:
        if self.force_reader.writer_appears_dead:
            return [0] * int(self.device_info.nr_fingers_force)
        return self.force_reader.read("force_goals", self.device_id, timeout_ms=10)

    def cleanup(self):
        super().cleanup()
        try:
            self.tracking_writer.unregister_device(self.device_id)
        except RuntimeError:
            pass

    def _shm_finger_count(self, variable_name: str) -> int:
        cached = self._shm_finger_counts.get(variable_name)
        if cached is not None:
            return cached
        var = self.tracking_writer.writer.base_variables[variable_name]
        if var.shape:
            count = int(var.shape[0])
        else:
            match = re.match(r"^(\d+)[a-zA-Z]$", var.format or "")
            if not match:
                raise ValueError(
                    f"Cannot infer finger count for '{variable_name}' from FastCom config "
                    f"(shape={var.shape}, format={var.format!r})"
                )
            count = int(match.group(1))
        self._shm_finger_counts[variable_name] = count
        return count

    def _pad_to_shm_fingers(self, data, fill, variable_name: str):
        if data is None:
            return data
        target = self._shm_finger_count(variable_name)
        n = len(data)
        if n >= target:
            return data
        arr = np.asarray(data)
        out = np.empty((target,) + arr.shape[1:], dtype=arr.dtype)
        out[:n] = arr
        out[n:] = np.asarray(fill, dtype=arr.dtype)
        return out
