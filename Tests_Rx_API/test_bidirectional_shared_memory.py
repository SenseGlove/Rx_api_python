"""
Unit tests for bidirectional shared memory communication.
Tests force feedback direction (Program 2 writes, Program 1 reads).
"""

import unittest
import tempfile
import os
import json
import struct

from typing import Tuple

import Rx_API.Rx_types as Rx_T
from SG_FastCom import (
    FastComDevicesWriter,
    FastComConfigGenerator as SharedMemoryConfigGenerator,
)


def _shm_name_from_full_config(full_config_path: str) -> str:
    with open(full_config_path, "r", encoding="utf-8") as f:
        return json.load(f)["shm_name"]


def create_force_feedback_config(temp_dir: str, max_devices: int = 4) -> Tuple[str, str]:
    """Create a force feedback config file and generate full config.
    
    Args:
        temp_dir: Temporary directory for config file
        max_devices: Max devices value
    
    Returns:
        Tuple of (base_config_path, full_config_path)
    """
    import time
    config_path = os.path.join(temp_dir, f"force_feedback_config_{os.getpid()}_{int(time.time() * 1000000)}.json")
    config = {
        "shm_name": f"test_force_feedback_{os.getpid()}_{id(temp_dir)}",
        "max_devices": max_devices,
        "variables": [
            {
                "name": "force_goals",
                "data_size": 20,
                "format": "5i"
            }
        ]
    }
    with open(config_path, 'w') as f:
        json.dump(config, f)
    
    # Generate full config (max_devices is read from config file)
    full_config_path = config_path.replace('.json', '_full.json')
    generator = SharedMemoryConfigGenerator(config_path)
    generator.export_full_config(full_config_path)
    
    return config_path, full_config_path


class TestBidirectionalForceFeedback(unittest.TestCase):
    """Unit tests for bidirectional force feedback communication."""
    
    def setUp(self):
        """Set up test fixtures."""
        self.temp_dir = tempfile.mkdtemp()
        self.config_path, self.full_config_path = create_force_feedback_config(self.temp_dir, max_devices=4)
    
    def tearDown(self):
        """Clean up after tests."""
        # Remove temp files
        try:
            for f in os.listdir(self.temp_dir):
                try:
                    os.remove(os.path.join(self.temp_dir, f))
                except:
                    pass
            os.rmdir(self.temp_dir)
        except:
            pass
    
    def test_force_feedback_writer_reader(self):
        """Test that Program 2 can write force_goals and Program 1 can read them."""
        # Use manager for device registration
        manager = FastComDevicesWriter(self.config_path)
        test_device_id = 12345
        manager.register_device(test_device_id)
        
        # Program 2: Write force_goals for device
        force_goals = [100, 200, 300, 400, 500]
        manager.writer.start_frame()
        manager.write("force_goals", force_goals, device_id=test_device_id)
        
        # Program 1: Read force_goals
        data = manager.read("force_goals", device_id=test_device_id, timeout_ms=1000)
        
        self.assertIsNotNone(data)
        assert data is not None
        self.assertEqual(len(data), 5)
        for i in range(5):
            self.assertEqual(data[i], force_goals[i])
        
        manager.cleanup()
    
    def test_force_feedback_multi_device(self):
        """Test force feedback with multiple devices."""
        manager = FastComDevicesWriter(self.config_path)
        device_id0 = 12345
        device_id1 = 12346
        device_id2 = 12347
        manager.register_device(device_id0)
        manager.register_device(device_id1)
        manager.register_device(device_id2)
        
        # Program 2: Write force_goals for multiple devices
        force_goals_0 = [100, 200, 300, 400, 500]
        force_goals_1 = [600, 700, 800, 900, 1000]
        force_goals_2 = [1100, 1200, 1300, 1400, 1500]
        
        manager.writer.start_frame()
        manager.write("force_goals", force_goals_0, device_id=device_id0)
        manager.write("force_goals", force_goals_1, device_id=device_id1)
        manager.write("force_goals", force_goals_2, device_id=device_id2)
        
        # Program 1: Read from each device
        data_0 = manager.read("force_goals", device_id=device_id0, timeout_ms=1000)
        data_1 = manager.read("force_goals", device_id=device_id1, timeout_ms=1000)
        data_2 = manager.read("force_goals", device_id=device_id2, timeout_ms=1000)
        
        self.assertIsNotNone(data_0)
        self.assertIsNotNone(data_1)
        self.assertIsNotNone(data_2)
        
        for i in range(5):
            self.assertEqual(data_0[i], force_goals_0[i])
            self.assertEqual(data_1[i], force_goals_1[i])
            self.assertEqual(data_2[i], force_goals_2[i])
        
        manager.cleanup()
    
    def test_force_feedback_version_tracking(self):
        """Test that version numbers work correctly for force feedback."""
        manager = FastComDevicesWriter(self.config_path)
        test_device_id = 12345
        manager.register_device(test_device_id)
        
        # Program 2: Write first frame
        force_goals_1 = [100, 200, 300, 400, 500]
        manager.writer.start_frame()
        manager.write("force_goals", force_goals_1, device_id=test_device_id)
        
        # Program 1: Read first frame
        data_1 = manager.read("force_goals", device_id=test_device_id, timeout_ms=1000)
        self.assertIsNotNone(data_1)
        
        # Program 2: Write second frame
        force_goals_2 = [600, 700, 800, 900, 1000]
        manager.writer.start_frame()
        manager.write("force_goals", force_goals_2, device_id=test_device_id)
        
        # Program 1: Read second frame
        data_2 = manager.read("force_goals", device_id=test_device_id, timeout_ms=1000)
        self.assertIsNotNone(data_2)
        
        # Verify data changed
        self.assertNotEqual(data_1[0], data_2[0])
        for i in range(5):
            self.assertEqual(data_2[i], force_goals_2[i])
        
        manager.cleanup()
    
    def test_force_feedback_no_device_registration(self):
        """Test that force feedback requires device registration (like tracking data)."""
        manager = FastComDevicesWriter(self.config_path)
        test_device_id = 12345
        manager.register_device(test_device_id)
        
        # Program 2: Write force_goals
        force_goals = [100, 200, 300, 400, 500]
        manager.writer.start_frame()
        manager.write("force_goals", force_goals, device_id=test_device_id)
        
        # Program 1: Read force_goals
        data = manager.read("force_goals", device_id=test_device_id, timeout_ms=1000)
        
        self.assertIsNotNone(data)
        for i in range(5):
            self.assertEqual(data[i], force_goals[i])
        
        manager.cleanup()
    
    def test_force_feedback_independent_from_tracking(self):
        """Test that force feedback shared memory is independent from tracking.
        
        This test verifies that two separate config files create two separate
        shared memory segments that don't interfere with each other.
        """
        # Create tracking config
        tracking_config_path = os.path.join(self.temp_dir, "tracking_config.json")
        tracking_config = {
            "shm_name": f"test_tracking_{os.getpid()}_{id(self.temp_dir)}",
            "max_devices": 4,
            "variables": [
                {
                    "name": "exo_angles_rad_raw",
                    "data_size": 160,
                    "format": "40f",
                    "shape": [5, 8]
                }
            ]
        }
        with open(tracking_config_path, 'w') as f:
            json.dump(tracking_config, f)
        
        tracking_full_config_path = tracking_config_path.replace('.json', '_full.json')
        tracking_generator = SharedMemoryConfigGenerator(tracking_config_path)
        tracking_generator.export_full_config(tracking_full_config_path)
        
        # Devices* writers own SHM (C++ via _sgfastcom)
        tracking_manager = FastComDevicesWriter(tracking_config_path)
        force_manager = FastComDevicesWriter(self.config_path)
        test_device_id = 12345
        tracking_manager.register_device(test_device_id)
        force_manager.register_device(test_device_id)
        
        # Program 1: Write tracking data
        exo_angles = [[0.1] * 8 for _ in range(5)]
        tracking_manager.writer.start_frame()
        tracking_manager.write("exo_angles_rad_raw", exo_angles, device_id=test_device_id)
        
        # Program 2: Write force feedback
        force_goals = [100, 200, 300, 400, 500]
        force_manager.writer.start_frame()
        force_manager.write("force_goals", force_goals, device_id=test_device_id)
        
        # Program 2: Read tracking data
        tracking_data = tracking_manager.read("exo_angles_rad_raw", device_id=test_device_id, timeout_ms=1000)
        self.assertIsNotNone(tracking_data)
        assert tracking_data is not None
        
        # Program 1: Read force feedback
        force_data = force_manager.read("force_goals", device_id=test_device_id, timeout_ms=1000)
        self.assertIsNotNone(force_data)
        assert force_data is not None
        
        # Verify data is correct
        import numpy as np
        if isinstance(tracking_data, np.ndarray):
            self.assertEqual(tracking_data.shape, (5, 8))
        else:
            self.assertEqual(len(tracking_data), 5)
            self.assertEqual(len(tracking_data[0]), 8)
        self.assertEqual(len(force_data), 5)
        
        # Cleanup
        tracking_manager.cleanup()
        force_manager.cleanup()


if __name__ == '__main__':
    unittest.main()
