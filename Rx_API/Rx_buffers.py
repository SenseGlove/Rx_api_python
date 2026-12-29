# The goal of this class is to purely temporarily store 1 frame of raw data.
# It is purely made to contain or exchange data. The data can be set/retreived from anywhere.
# It stores the raw angles and force sensor data coming in.
#
# FastCom is optional: enable via configure(use_fastcom=True) / Rx_main.init(..., settings).
# When disabled, SG_FastCom is never imported.

from .SG_logger import sg_logger
from . import Rx_types as Rx_T
from Rx_API import Rx_data as Rx_rd
from . import Rx_transcode
from .Rx_timer import get_us_since_epoch

from typing import Dict, Optional, List

_use_fastcom: bool = False

_dict_device_id_raw_devices: Dict[int, "Rx_buffer"] = {}


def configure(use_fastcom: bool = False) -> None:
    """Select buffer backend. Call before create_buffer / setup_shared_memory."""
    global _use_fastcom
    _use_fastcom = bool(use_fastcom)


def is_fastcom_enabled() -> bool:
    return _use_fastcom


def setup_shared_memory():
    """Initialize FastCom shared memory when enabled. No-op if use_fastcom is False.

    Raises ImportError if FastCom was requested but ``_sgfastcom`` is not built.
    """
    if not _use_fastcom:
        return
    from .Rx_fastcom_buffer import setup_shared_memory as _setup
    _setup()


def cleanup_shared_memory():
    """Release FastCom shared memory if it was set up. Safe when FastCom was never enabled."""
    import sys
    fc_mod = sys.modules.get("Rx_API.Rx_fastcom_buffer")
    if fc_mod is None:
        return
    fc_mod.cleanup_shared_memory()


def __getattr__(name: str):
    """Lazy re-export of FastCom globals for tests that import fc_writer_tracking / fc_reader_force."""
    if name in ("fc_writer_tracking", "fc_reader_force"):
        from . import Rx_fastcom_buffer as fc_mod
        return getattr(fc_mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class Rx_buffer:
    """In-memory frame buffer. Source of truth is ``self._data`` (Rx_v1_data)."""

    def __init__(self, device_info: Rx_T.Device_Info):
        self.device_info = device_info
        self.device_id = device_info.device_id
        self.slot_index = None

        self._data = Rx_rd.Rx_v1_data(self.device_id, self.device_info)
        Rx_rd.init_data_values(self._data)
        self.write_default_values_tracking()

    def write_default_values_tracking(self):
        """Publish current ``_data`` defaults through setters (FastCom subclass adds SHM writes)."""
        d = self._data
        self.set_exo_angles_rad_raw(d.exo_angles_rad_raw)
        self.set_exo_angles_rad_filtered(d.exo_angles_rad_filtered)
        self.set_exo_joints_poss(d.exo_joints_poss)
        self.set_exo_joint_rots(d.exo_joint_rots)
        self.set_forces_sensed(d.forces_sensed)
        self.set_fingertips_pos(d.fingertips_pos)
        self.set_fingertips_rot(d.fingertips_rot)
        self.set_perc_bents_abduction(d.perc_bents_abduction)
        self.set_perc_bents_flexion(d.perc_bents_flexion)

    # Does: unpack a C++ glove packet into raw exo angles, forces, and firmware extras.
    # Original before optimization:
    #     def update_incoming_data_raw(self, new_raw_data, pad_to_five: bool = False):
    #         """
    #         From the glove (C++): jagged packet — first 5 rows are per-finger
    #         [8 raw halls, 1 force]; firmware >= 1.0.0 appends error/temp/IMU/FPS/timestamp rows.
    #         pad_to_five kept for call-site compatibility (unused; FastCom setters pad to SHM).
    #         """
    #         # Finger block is always slots 0..4 in the CPP packet (not a single rectangular array).
    #         exo_and_force_data = new_raw_data[:5]
    # 
    #         if isinstance(exo_and_force_data, list):
    #             exo_and_force_data = np.array(exo_and_force_data, dtype=np.int32)
    # 
    #         n = self.device_info.nr_fingers_tracking
    #         if n == 5 and exo_and_force_data.shape != (5, 9):
    #             sg_logger.log(
    #                 f"5 fingers buffer, so angles + force array must have shape (5, 9) "
    #                 f"(8 angles + 1 force sensor), got {exo_and_force_data.shape}",
    #                 level=sg_logger.ERROR,
    #             )
    #             return False
    #         if n == 4 and exo_and_force_data.shape != (4, 9):
    #             # 4-finger devices may still send 5 finger slots; accept the first 4.
    #             if exo_and_force_data.shape == (5, 9):
    #                 exo_and_force_data = exo_and_force_data[:4]
    #             else:
    #                 sg_logger.log(
    #                     f"4 fingers buffer, so angles + force array must have shape (4, 9) "
    #                     f"(8 angles + 1 force sensor), got {exo_and_force_data.shape}",
    #                     level=sg_logger.ERROR,
    #                 )
    #                 return False
    # 
    #         exo_angles_rad_raw = Rx_transcode.raw_hall_to_rads(
    #             exo_and_force_data[:, :8].tolist(),
    #             self.device_info.exo_linkage_types,
    #             self.device_info.hand,
    #         )
    #         self.set_exo_angles_rad_raw(exo_angles_rad_raw)
    #         self.set_forces_sensed(exo_and_force_data[:, 8].tolist())
    # 
    #         fw = self.device_info.firmware_version
    #         if not isinstance(fw, Rx_T.Version_type):
    #             try:
    #                 fw = Rx_T.Version_type.from_string(str(fw))
    #             except ValueError:
    #                 fw = Rx_T.Version_type(0, 0, 0)
    # 
    #         if fw >= Rx_T.Version_type(1, 0, 0):
    #             index = 5
    #             errormask_data = new_raw_data[index]
    #             index += 1
    #             if len(errormask_data) != 6:
    #                 sg_logger.log(
    #                     f"error mask data should be 6 long, got {len(errormask_data)}",
    #                     level=sg_logger.ERROR,
    #                 )
    #                 return False
    # 
    #             self._data.system_error_mask = Rx_T.SystemError_type(errormask_data[0])
    #             self._data.finger_error_masks = [
    #                 Rx_T.FingerError_type(errormask_data[1]),
    #                 Rx_T.FingerError_type(errormask_data[2]),
    #                 Rx_T.FingerError_type(errormask_data[3]),
    #                 Rx_T.FingerError_type(errormask_data[4]),
    #                 Rx_T.FingerError_type(errormask_data[5]),
    #             ]
    # 
    #             motor_temperature_data = new_raw_data[index]
    #             index += 1
    #             if len(motor_temperature_data) != 5:
    #                 sg_logger.log(
    #                     f"temperature data should be 5 long, got {len(motor_temperature_data)}",
    #                     level=sg_logger.ERROR,
    #                 )
    #                 return False
    # 
    #             for i in range(len(motor_temperature_data)):
    #                 self._data.motor_temperature_data[i] = (
    #                     Rx_transcode._to_int16(motor_temperature_data[i]) / 10.0
    #                 )
    # 
    #             imu_quaternion = new_raw_data[index]
    #             index += 1
    #             imu_gravity = new_raw_data[index]
    #             index += 1
    #             imu_linear_acc = new_raw_data[index]
    #             index += 1
    #             imu_euler = new_raw_data[index]
    #             index += 1
    # 
    #             if len(imu_quaternion) != 4:
    #                 sg_logger.log(
    #                     f"imu quaternian should be 4 long, got {len(imu_quaternion)}",
    #                     level=sg_logger.ERROR,
    #                 )
    #                 return False
    #             if len(imu_gravity) != 3:
    #                 sg_logger.log(
    #                     f"imu gravity should be 3 long, got {len(imu_gravity)}",
    #                     level=sg_logger.ERROR,
    #                 )
    #                 return False
    #             if len(imu_linear_acc) != 3:
    #                 sg_logger.log(
    #                     f"imu linear acceleration should be 3 long, got {len(imu_linear_acc)}",
    #                     level=sg_logger.ERROR,
    #                 )
    #                 return False
    #             if len(imu_euler) != 3:
    #                 sg_logger.log(
    #                     f"imu euler angles should be 3 long, got {len(imu_euler)}",
    #                     level=sg_logger.ERROR,
    #                 )
    #                 return False
    # 
    #             self._data.imu_quaternian = Rx_transcode.raw_imu_quaternian_to_value(imu_quaternion)
    #             self._data.imu_gravity = Rx_transcode.raw_imu_gravity_to_value(imu_gravity)
    #             self._data.imu_linear_acceleration = Rx_transcode.raw_imu_linear_acceleration_to_value(
    #                 imu_linear_acc
    #             )
    #             self._data.imu_euler_angles = Rx_transcode.raw_imu_euler_angles_to_value(imu_euler)
    # 
    #             fps_data = new_raw_data[index]
    #             index += 1
    #             if len(fps_data) != 2:
    #                 sg_logger.log(
    #                     f"fps should be 2 long, got {len(fps_data)}",
    #                     level=sg_logger.ERROR,
    #                 )
    #                 return False
    #             self._data.fps_data = list(fps_data)
    # 
    #             timestamp_data = new_raw_data[index]
    #             index += 1
    #             if len(timestamp_data) != 5:
    #                 sg_logger.log(
    #                     f"internal timestamps should be 5 long, got {len(timestamp_data)}",
    #                     level=sg_logger.ERROR,
    #                 )
    #                 return False
    #             self._data.internal_firmware_timestamps = list(timestamp_data)
    # 
    #             real_time_data = new_raw_data[index]
    #             index += 1
    #             if len(real_time_data) != 4:
    #                 sg_logger.log(
    #                     f"real time data should be 4 long, got {len(real_time_data)}",
    #                     level=sg_logger.ERROR,
    #                 )
    #                 return False
    # 
    #             self._data.timestamp_tracking = (
    #                 real_time_data[0] << 48
    #                 | real_time_data[1] << 32
    #                 | real_time_data[2] << 16
    #                 | real_time_data[3] << 0
    #             )
    #             self._data.latency_api_roundtrip = (
    #                 get_us_since_epoch() - self._data.timestamp_tracking
    #             )
    # 
    #         return True
    # 
    def update_incoming_data_raw(self, new_raw_data, pad_to_five: bool = False):
        """
        From the glove (C++): jagged packet — first 5 rows are per-finger
        [8 raw halls, 1 force]; firmware >= 1.0.0 appends error/temp/IMU/FPS/timestamp rows.
        pad_to_five kept for call-site compatibility (unused; FastCom setters pad to SHM).
        """
        # First n rows are per-finger [8 halls, 1 force]. Extra 5th slot on 4-finger gloves is ignored.
        finger_rows = new_raw_data[:self.device_info.nr_fingers_tracking]
        if len(finger_rows) != self.device_info.nr_fingers_tracking or len(finger_rows[-1]) != 9:
            sg_logger.log(
                f"{self.device_info.nr_fingers_tracking} fingers buffer, expected {self.device_info.nr_fingers_tracking} rows of 9, got {len(finger_rows)} rows",
                level=sg_logger.ERROR,
            )
            return False

        exo_angles_rad_raw = Rx_transcode.raw_hall_to_rads(
            [row[:8] for row in finger_rows],
            self.device_info.exo_linkage_types,
            self.device_info.hand,
        )
        self.set_exo_angles_rad_raw(exo_angles_rad_raw)
        self.set_forces_sensed([row[8] for row in finger_rows])

        fw = self.device_info.firmware_version
        if not isinstance(fw, Rx_T.Version_type):
            try:
                fw = Rx_T.Version_type.from_string(str(fw))
            except ValueError:
                fw = Rx_T.Version_type(0, 0, 0)

        if fw >= Rx_T.Version_type(1, 0, 0):
            index = 5
            errormask_data = new_raw_data[index]
            index += 1
            if len(errormask_data) != 6:
                sg_logger.log(
                    f"error mask data should be 6 long, got {len(errormask_data)}",
                    level=sg_logger.ERROR,
                )
                return False

            self._data.system_error_mask = Rx_T.SystemError_type(errormask_data[0])
            self._data.finger_error_masks = [
                Rx_T.FingerError_type(errormask_data[1]),
                Rx_T.FingerError_type(errormask_data[2]),
                Rx_T.FingerError_type(errormask_data[3]),
                Rx_T.FingerError_type(errormask_data[4]),
                Rx_T.FingerError_type(errormask_data[5]),
            ]

            motor_temperature_data = new_raw_data[index]
            index += 1
            if len(motor_temperature_data) != 5:
                sg_logger.log(
                    f"temperature data should be 5 long, got {len(motor_temperature_data)}",
                    level=sg_logger.ERROR,
                )
                return False

            for i in range(len(motor_temperature_data)):
                self._data.motor_temperature_data[i] = (
                    Rx_transcode._to_int16(motor_temperature_data[i]) / 10.0
                )

            imu_quaternion = new_raw_data[index]
            index += 1
            imu_gravity = new_raw_data[index]
            index += 1
            imu_linear_acc = new_raw_data[index]
            index += 1
            imu_euler = new_raw_data[index]
            index += 1

            if len(imu_quaternion) != 4:
                sg_logger.log(
                    f"imu quaternian should be 4 long, got {len(imu_quaternion)}",
                    level=sg_logger.ERROR,
                )
                return False
            if len(imu_gravity) != 3:
                sg_logger.log(
                    f"imu gravity should be 3 long, got {len(imu_gravity)}",
                    level=sg_logger.ERROR,
                )
                return False
            if len(imu_linear_acc) != 3:
                sg_logger.log(
                    f"imu linear acceleration should be 3 long, got {len(imu_linear_acc)}",
                    level=sg_logger.ERROR,
                )
                return False
            if len(imu_euler) != 3:
                sg_logger.log(
                    f"imu euler angles should be 3 long, got {len(imu_euler)}",
                    level=sg_logger.ERROR,
                )
                return False

            self._data.imu_quaternian = Rx_transcode.raw_imu_quaternian_to_value(imu_quaternion)
            self._data.imu_gravity = Rx_transcode.raw_imu_gravity_to_value(imu_gravity)
            self._data.imu_linear_acceleration = Rx_transcode.raw_imu_linear_acceleration_to_value(
                imu_linear_acc
            )
            self._data.imu_euler_angles = Rx_transcode.raw_imu_euler_angles_to_value(imu_euler)

            fps_data = new_raw_data[index]
            index += 1
            if len(fps_data) != 2:
                sg_logger.log(
                    f"fps should be 2 long, got {len(fps_data)}",
                    level=sg_logger.ERROR,
                )
                return False
            self._data.fps_data = list(fps_data)

            timestamp_data = new_raw_data[index]
            index += 1
            if len(timestamp_data) != 5:
                sg_logger.log(
                    f"internal timestamps should be 5 long, got {len(timestamp_data)}",
                    level=sg_logger.ERROR,
                )
                return False
            self._data.internal_firmware_timestamps = list(timestamp_data)

            real_time_data = new_raw_data[index]
            index += 1
            if len(real_time_data) != 4:
                sg_logger.log(
                    f"real time data should be 4 long, got {len(real_time_data)}",
                    level=sg_logger.ERROR,
                )
                return False

            self._data.timestamp_tracking = (
                real_time_data[0] << 48
                | real_time_data[1] << 32
                | real_time_data[2] << 16
                | real_time_data[3] << 0
            )
            self._data.latency_api_roundtrip = (
                get_us_since_epoch() - self._data.timestamp_tracking
            )

        return True

    def get_exo_angles_rad_raw(self):
        return self._data.exo_angles_rad_raw

    def set_exo_angles_rad_raw(self, exo_angles_rad):
        self._data.exo_angles_rad_raw = Rx_rd.store_float_array(exo_angles_rad)

    def get_exo_angles_rad_filtered(self):
        return self._data.exo_angles_rad_filtered

    def set_exo_angles_rad_filtered(self, exo_angles_rad_filtered):
        self._data.exo_angles_rad_filtered = Rx_rd.store_float_array(exo_angles_rad_filtered)

    def get_exo_joints_poss(self):
        return self._data.exo_joints_poss

    def set_exo_joints_poss(self, exo_joints_poss):
        self._data.exo_joints_poss = Rx_rd.store_float_array(exo_joints_poss)

    def get_exo_joint_rots(self):
        return self._data.exo_joint_rots

    def set_exo_joint_rots(self, exo_joint_rots):
        self._data.exo_joint_rots = Rx_rd.store_float_array(exo_joint_rots)

    def get_fingertips_pos(self):
        return self._data.fingertips_pos

    def set_fingertips_pos(self, fingertips_pos):
        self._data.fingertips_pos = Rx_rd.store_float_array(fingertips_pos)

    def get_fingertips_rot(self):
        return self._data.fingertips_rot

    def set_fingertips_rot(self, fingertips_rot):
        self._data.fingertips_rot = Rx_rd.store_float_array(fingertips_rot)

    def get_perc_bents_abduction(self):
        return self._data.perc_bents_abduction

    def set_perc_bents_abduction(self, perc_bents_abduction):
        self._data.perc_bents_abduction = [int(v) for v in perc_bents_abduction]

    def get_perc_bents_flexion(self):
        return self._data.perc_bents_flexion

    def set_perc_bents_flexion(self, perc_bents_flexion):
        self._data.perc_bents_flexion = [int(v) for v in perc_bents_flexion]

    def get_forces_sensed(self):
        return self._data.forces_sensed

    def set_forces_sensed(self, forces_sensed):
        self._data.forces_sensed = forces_sensed

    def get_force_goals(self) -> Optional[List[int]]:
        """Remote force goals (FastCom only). Base always returns None."""
        return None

    def cleanup(self):
        if self.device_id in _dict_device_id_raw_devices:
            del _dict_device_id_raw_devices[self.device_id]


def create_buffer(device_info: Rx_T.Device_Info):
    if device_info.device_id not in _dict_device_id_raw_devices:
        if _use_fastcom:
            from .Rx_fastcom_buffer import Rx_FastCom_buffer
            buffer = Rx_FastCom_buffer(device_info)
        else:
            buffer = Rx_buffer(device_info)
        _dict_device_id_raw_devices[device_info.device_id] = buffer
        return buffer
    raise RuntimeError(
        f"Device ID {device_info.device_id} already exists in _dict_device_id_raw_devices "
        f"{list(_dict_device_id_raw_devices.keys())}"
    )


def get_buffer(device_id: int):
    if device_id in _dict_device_id_raw_devices:
        return _dict_device_id_raw_devices[device_id]
    raise RuntimeError("Device ID not found in _dict_device_id_raw_devices")


def clear_buffers():
    """Clear all buffer instances and release FastCom shared memory if used."""
    _dict_device_id_raw_devices.clear()
    cleanup_shared_memory()


def remove_buffer(device_id: int):
    if device_id in _dict_device_id_raw_devices:
        del _dict_device_id_raw_devices[device_id]
