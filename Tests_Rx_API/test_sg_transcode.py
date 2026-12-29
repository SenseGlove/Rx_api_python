"""Rx_transcode owns Device_Info serialization and live IMU/temperature decoding."""

import Rx_API.Rx_transcode as Rx_transcode
import Rx_API.Rx_types as Rx_T


def _device_info():
    fw = Rx_T.Version_type(1, 0, 0)
    return Rx_T.Device_Info(
        device_id=7,
        hand=Rx_T.Hand.RIGHT,
        nr_fingers_tracking=5,
        nr_fingers_force=4,
        firmware_version=fw,
        device_type=Rx_T.DeviceType.REMBRANDT,
        communication_type=Rx_T.Mode.REAL_GLOVE_USB,
        exo_linkage_types=[Rx_T.Exo_linkage_type.REMBRANDT_PROTO_05] * 5,
        encoding_type=Rx_T.Encoding_type.REMBRANDT_v01,
        data_origin=Rx_T.Data_Origin.CPP_SDK,
        hardware_version=fw,
        finger_hardware_versions=[fw] * 5,
        finger_qc_versions=[fw] * 5,
        affb_hardware_versions=[fw] * 4,
        exo_in_use_mask=0b11111,
        affb_in_use_mask=0b1111,
        rx_version=Rx_T.RXVersion_type.R2,
    )


def test_device_info_roundtrip_keeps_fastcom_enum_ints():
    info = _device_info()
    packed = Rx_transcode.device_info_to_ints(info)
    assert packed[5] == 0  # DeviceType.REMBRANDT index
    assert packed[6] == 2  # Mode.REAL_GLOVE_USB index
    restored = Rx_transcode.bytes_to_device_info(Rx_transcode.device_info_to_bytes(info))
    assert restored.device_id == 7
    assert restored.hand == Rx_T.Hand.RIGHT
    assert restored.communication_type == Rx_T.Mode.REAL_GLOVE_USB
    assert restored.exo_linkage_types[0] == Rx_T.Exo_linkage_type.REMBRANDT_PROTO_05


def test_live_imu_and_int16_decoding():
    assert Rx_transcode._to_int16(0xFFFF) == -1
    assert Rx_transcode.raw_imu_quaternian_to_value([16384, 0, 0, 0]) == [1.0, 0.0, 0.0, 0.0]
    assert Rx_transcode.raw_imu_gravity_to_value([100, -100, 0]) == [1.0, -1.0, 0.0]
    assert Rx_transcode.raw_imu_linear_acceleration_to_value([250, 0, -50]) == [2.5, 0.0, -0.5]
    assert Rx_transcode.raw_imu_euler_angles_to_value([16, 32, -16]) == [1.0, 2.0, -1.0]
