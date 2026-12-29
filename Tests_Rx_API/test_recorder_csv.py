"""CSV load/playback helpers for raw and all_data recording formats."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from Rx_API import Rx_recorder
from Rx_API import Rx_types as Rx_T

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_RECORDING = REPO_ROOT / "Rx_API" / "recordings" / "finger_close_open.csv"
ALL_DATA_RECORDING = REPO_ROOT / "Rx_API" / "recordings" / "finger_close_open_all_data.csv"


def test_timestamp_column_accepts_unix_us_label():
    assert Rx_recorder._timestamp_column(["timestamp_unix_us", "exo_f0_j0"]) == "timestamp_unix_us"
    assert Rx_recorder._timestamp_column(["timestamp", "raw_f0_j0"]) == "timestamp"
    with pytest.raises(ValueError):
        Rx_recorder._timestamp_column(["exo_f0_j0"])


def test_angles_from_all_data_csv_row_ignores_extra_columns():
    header = [
        "timestamp_unix_us",
        "fingertip_pos_f0_x",
        "fingertip_pos_f0_y",
        "fingertip_pos_f0_z",
        "flexion_perc_f0",
        "abduction_perc_f0",
        "exo_f0_j0",
        "exo_f0_j1",
        "exo_f1_j0",
        "exo_f1_j1",
    ]
    row = ["1000000", "1", "2", "3", "10", "20", "0.1", "0.2", "0.3", "0.4"]
    angles, filtered = Rx_recorder._angles_from_csv_row(header, row)
    assert angles == [[0.1, 0.2], [0.3, 0.4]]
    assert filtered == angles


def test_angles_from_raw_csv_still_works():
    header = ["timestamp", "raw_f0_j0", "raw_f0_j1", "raw_f1_j0", "raw_f1_j1"]
    row = ["0.01", "1.0", "2.0", "3.0", "4.0"]
    angles, filtered = Rx_recorder._angles_from_csv_row(header, row)
    assert angles == [[1.0, 2.0], [3.0, 4.0]]
    assert filtered == angles


def test_count_fingers_from_all_data_header():
    header = [
        "timestamp_unix_us",
        "fingertip_pos_f0_x",
        "exo_f0_j0",
        "exo_f1_j0",
        "exo_f2_j0",
        "exo_f3_j0",
        "exo_f4_j0",
    ]
    assert Rx_recorder._count_fingers_from_csv_header(header) == 5


def test_load_all_data_csv_uses_relative_seconds_from_unix_us(tmp_path):
    assert ALL_DATA_RECORDING.is_file(), f"missing {ALL_DATA_RECORDING}"

    with ALL_DATA_RECORDING.open("r", newline="", encoding="utf-8") as src:
        reader = csv.reader(src)
        header = next(reader)
        rows = [next(reader) for _ in range(3)]

    tiny = tmp_path / "all_data_tiny.csv"
    with tiny.open("w", newline="", encoding="utf-8") as dst:
        writer = csv.writer(dst)
        writer.writerow(header)
        writer.writerows(rows)

    device_info = Rx_recorder.default_playback_device_info(nr_fingers_tracking=5)
    device_info.device_id = 4242
    recorder = Rx_recorder.GloveRecorder(device_info)
    recorder.load_recording(str(tiny))

    assert len(recorder.recorded_data) == 3
    ts0 = recorder.recorded_data[0]["timestamp"]
    ts1 = recorder.recorded_data[1]["timestamp"]
    # Relative to first frame (not absolute unix seconds)
    assert ts0 == pytest.approx(0.0)
    expected_delta_s = (int(rows[1][0]) - int(rows[0][0])) / 1_000_000.0
    assert ts1 == pytest.approx(expected_delta_s)

    angles = recorder.recorded_data[0]["angles_rad"]
    assert len(angles) == 5
    assert len(angles[0]) == 8
    exo_idx = header.index("exo_f0_j0")
    assert angles[0][0] == pytest.approx(float(rows[0][exo_idx]))


def test_get_device_info_accepts_all_data_csv():
    assert ALL_DATA_RECORDING.is_file()
    info = Rx_recorder.get_device_info(str(ALL_DATA_RECORDING))
    assert info is not None
    assert info.nr_fingers_tracking == 5
    assert info.device_type == Rx_T.DeviceType.REMBRANDT


def test_load_raw_csv_unchanged():
    assert RAW_RECORDING.is_file()
    device_info = Rx_recorder.default_playback_device_info(nr_fingers_tracking=5)
    device_info.device_id = 4243
    recorder = Rx_recorder.GloveRecorder(device_info)
    recorder.load_recording(str(RAW_RECORDING))
    assert len(recorder.recorded_data) > 100
    assert recorder.recorded_data[0]["timestamp"] == pytest.approx(9.298324584960938e-06)
    assert len(recorder.recorded_data[0]["angles_rad"]) == 5


def test_all_data_timing_matches_raw_deltas():
    """Relative frame spacing should match the original raw recording."""
    raw_info = Rx_recorder.default_playback_device_info(nr_fingers_tracking=5)
    raw_info.device_id = 5001
    raw_rec = Rx_recorder.GloveRecorder(raw_info)
    raw_rec.load_recording(str(RAW_RECORDING))

    all_info = Rx_recorder.default_playback_device_info(nr_fingers_tracking=5)
    all_info.device_id = 5002
    all_rec = Rx_recorder.GloveRecorder(all_info)
    all_rec.load_recording(str(ALL_DATA_RECORDING))

    n = 50
    raw_origin = raw_rec.recorded_data[0]["timestamp"]
    for i in range(1, n):
        raw_off = raw_rec.recorded_data[i]["timestamp"] - raw_origin
        all_off = all_rec.recorded_data[i]["timestamp"]  # already relative to 0
        assert all_off == pytest.approx(raw_off, abs=1e-6)


def test_flip_splay_angles_negates_j0_only():
    angles = [[0.5, 1.0, 2.0], [-0.3, 0.1]]
    Rx_recorder._flip_splay_angles_inplace(angles)
    assert angles == [[-0.5, 1.0, 2.0], [0.3, 0.1]]


def test_angles_for_playback_flips_splay_for_opposite_hand():
    right_info = Rx_recorder.default_playback_device_info(hand=Rx_T.Hand.RIGHT)
    left_info = Rx_recorder.default_playback_device_info(hand=Rx_T.Hand.LEFT)
    angles = [[0.4, 1.0], [-0.2, 0.5]]

    right_rec = Rx_recorder.GloveRecorder(right_info)
    right_rec._recording_metadata = {"hand": Rx_T.Hand.RIGHT.value}
    assert right_rec._angles_for_playback(angles) == angles

    left_rec = Rx_recorder.GloveRecorder(left_info)
    left_rec._recording_metadata = {"hand": Rx_T.Hand.RIGHT.value}
    flipped = left_rec._angles_for_playback(angles)
    assert flipped == [[-0.4, 1.0], [0.2, 0.5]]
    # Stored source angles must stay unchanged across frames / loops
    assert angles == [[0.4, 1.0], [-0.2, 0.5]]


def test_angles_for_playback_no_flip_same_hand_left_recording():
    left_info = Rx_recorder.default_playback_device_info(hand=Rx_T.Hand.LEFT)
    angles = [[0.4, 1.0], [-0.2, 0.5]]
    rec = Rx_recorder.GloveRecorder(left_info)
    rec._recording_metadata = {"hand": Rx_T.Hand.LEFT.value}
    assert rec._angles_for_playback(angles) == angles


def test_angles_for_playback_defaults_missing_metadata_to_right():
    left_info = Rx_recorder.default_playback_device_info(hand=Rx_T.Hand.LEFT)
    angles = [[0.7, 0.0]]
    rec = Rx_recorder.GloveRecorder(left_info)
    rec._recording_metadata = None
    assert rec._angles_for_playback(angles) == [[-0.7, 0.0]]


def test_update_playback_applies_left_hand_splay_flip(monkeypatch):
    left_info = Rx_recorder.default_playback_device_info(hand=Rx_T.Hand.LEFT)
    left_info.device_id = 6101
    rec = Rx_recorder.GloveRecorder(left_info)
    rec._recording_metadata = {"hand": Rx_T.Hand.RIGHT.value}
    rec.recorded_data = [
        {"timestamp": 0.0, "angles_rad": [[0.5, 1.0], [-0.25, 0.0]]},
    ]
    applied = []

    def capture_set_angles(device_info, angles_rad):
        applied.append((device_info.hand, [list(f) for f in angles_rad]))

    monkeypatch.setattr(Rx_recorder.Rx_sim, "set_angles_rad", capture_set_angles)
    now = {"t": 100.0}
    monkeypatch.setattr(Rx_recorder.time, "time", lambda: now["t"])
    rec.start_playback()
    now["t"] = 100.05
    rec.update_playback()

    assert applied == [(Rx_T.Hand.LEFT, [[-0.5, 1.0], [0.25, 0.0]])]
    assert rec.recorded_data[0]["angles_rad"] == [[0.5, 1.0], [-0.25, 0.0]]
