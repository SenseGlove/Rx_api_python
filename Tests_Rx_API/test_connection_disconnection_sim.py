"""
Unit tests for device connection/disconnection with simulation devices.
Tests include:
- Creating multiple simulation devices
- Disconnecting devices
- Reconnecting devices (same and new device_id)
- Verifying shared memory slot reuse
- Verifying shared memory stays active throughout
"""

import unittest
import pytest
import Rx_API.Rx_main as Rx_main
import Rx_API.Rx_types as Rx_T
import Rx_API.Rx_simulator as Rx_sim
import Rx_API.Rx_devices as Rx_devices
import Rx_API.Rx_callback_manager as Rx_cb
import Rx_API.Rx_timer as Rx_timer
from Rx_API import Rx_buffers


def _sim_device_info(device_id: int, hand: Rx_T.Hand) -> Rx_T.Device_Info:
    n, nf = 5, 4
    sim_v = Rx_T.Version_type(0, 0, 0, ["sim"])
    return Rx_T.Device_Info(
        device_id=device_id,
        hand=hand,
        nr_fingers_tracking=n,
        nr_fingers_force=nf,
        firmware_version=sim_v,
        device_type=Rx_T.DeviceType.REMBRANDT,
        communication_type=Rx_T.Mode.SIMULATED_GLOVE,
        exo_linkage_types=[Rx_T.Exo_linkage_type.REMBRANDT_PROTO_04] * n,
        encoding_type=Rx_T.Encoding_type.REMBRANDT_v01,
        data_origin=Rx_T.Data_Origin.LIVE_TEST_SIM,
        hardware_version=sim_v,
        finger_hardware_versions=[sim_v] * n,
        finger_qc_versions=[sim_v] * n,
        affb_hardware_versions=[sim_v] * nf,
        exo_in_use_mask=(1 << n) - 1,
        affb_in_use_mask=(1 << nf) - 1,
        rx_version=Rx_T.RXVersion_type.R1,
    )


class TestConnectionDisconnectionSim(unittest.TestCase):
    """Test device connection/disconnection scenarios using simulation devices."""
    
    def setUp(self):
        """Set up test fixtures - initialize API and shared memory but keep it active."""
        # Clean up first to ensure clean state
        try:
            Rx_buffers.cleanup_shared_memory()
            Rx_devices.clear_buffers()
        except:
            pass
        
        # Initialize API (similar to test_kinematics)
        # Note: init(0, ...) means don't block, but it still creates a default device
        Rx_main.init(
            0,
            Rx_T.Config(
                mode=Rx_T.Mode.SIMULATED_GLOVE,
                simulation_mode=Rx_T.Simulation_Mode.STEADY_MODE,
                use_fastcom=True,
            ))
        
        # Stop the high frequency timer FIRST to avoid interference when removing devices
        Rx_timer.stop_timer(Rx_cb._high_freq_timer_id)
        
        # Remove the default device created by init() to have clean state
        # The default device is typically 9999 (right) or 9998 (left)
        # NOTE: This reveals the bug - _remove_device() doesn't clean up shared memory slots!
        default_device_ids = Rx_devices.get_deviceIds().copy()
        for device_id in default_device_ids:
            Rx_devices._remove_device(device_id)
            # Manually clean up shared memory slots (this should be done by _remove_device)
            from Rx_API.Rx_buffers import fc_writer_tracking, fc_reader_force
            force_shm = fc_reader_force
            if device_id in fc_writer_tracking._device_id_to_slot:
                fc_writer_tracking.unregister_device(device_id)
            if device_id in force_shm._device_id_to_slot:
                force_shm.unregister_device(device_id)
        
        # Access global managers
        from Rx_API.Rx_buffers import fc_writer_tracking, fc_reader_force
        self.tracking_shm = fc_writer_tracking
        self.force_shm = fc_reader_force
        
        # Store simulators for cleanup
        self.simulators = []
        self.device_ids = []
    
    def tearDown(self):
        """Clean up after tests."""
        # Stop all simulators first
        try:
            Rx_sim.stop_all_glove_sims()
        except:
            pass
        
        # Clean up devices (this will call cleanup() on buffers which unregisters from shared memory)
        try:
            device_ids = Rx_devices.get_deviceIds().copy()
            for device_id in device_ids:
                Rx_devices._remove_device(device_id)
            Rx_devices.clear_buffers()
        except:
            pass
        
        # Clean up shared memory managers to ensure clean state for next test
        try:
            Rx_buffers.cleanup_shared_memory()
        except:
            pass
        
        # Clean up API
        try:
            Rx_main.exit()
        except:
            pass
    
    def test_create_four_devices(self):
        """Test creating 4 simulation devices."""
        # Create 4 devices with different device_ids
        device_ids = [30001, 30002, 30003, 30004]
        
        for i, device_id in enumerate(device_ids):
            device_info = _sim_device_info(device_id, Rx_T.Hand.LEFT if i % 2 == 0 else Rx_T.Hand.RIGHT)
            sim = Rx_sim.create_glove_sim_device(device_info, Rx_T.Simulation_Mode.STEADY_MODE)
            self.simulators.append(sim)
            self.device_ids.append(device_id)
        
        # Verify all 4 devices are registered
        active_device_ids = Rx_devices.get_deviceIds()
        self.assertEqual(len(active_device_ids), 4, "Should have 4 active devices")
        for device_id in device_ids:
            self.assertIn(device_id, active_device_ids, f"Device {device_id} should be in active devices")
        
        # Verify all devices are in tracking shared memory (API owns tracking writer)
        self.assertEqual(len(self.tracking_shm._device_id_to_slot), 4, "Should have 4 devices in tracking shared memory")
        
        # Verify tracking shared memory is active
        self.assertIsNotNone(self.tracking_shm.writer)
        self.assertIsNotNone(self.tracking_shm.writer.shm)
        # Force side is a reader attached to external haptics writer (may be closed if none)
        self.assertIsNotNone(self.force_shm)
    
    def test_disconnect_one_device_same_id_reconnect(self):
        """Test Case 1: Disconnect one device, reconnect with same device_id."""
        # Step 1: Create 4 devices
        device_ids = [30011, 30012, 30013, 30014]
        
        for i, device_id in enumerate(device_ids):
            device_info = _sim_device_info(device_id, Rx_T.Hand.LEFT if i % 2 == 0 else Rx_T.Hand.RIGHT)
            sim = Rx_sim.create_glove_sim_device(device_info, Rx_T.Simulation_Mode.STEADY_MODE)
            self.simulators.append(sim)
            self.device_ids.append(device_id)
        
        # Verify all 4 devices are registered
        self.assertEqual(len(Rx_devices.get_deviceIds()), 4)
        self.assertEqual(len(self.tracking_shm._device_id_to_slot), 4)
        
        # Get the slot index of device 30012 (the one we'll disconnect)
        disconnected_device_id = device_ids[1]  # 30012
        original_slot = self.tracking_shm.get_slot_index(disconnected_device_id)
        self.assertIsNotNone(original_slot, "Device should have a slot")
        
        # Step 2: Disconnect device 30012
        # Stop the simulator first
        sim_to_remove = None
        for sim in self.simulators:
            if hasattr(sim, 'device_info') and sim.device_info.device_id == disconnected_device_id:
                sim_to_remove = sim
                break
        
        if sim_to_remove:
            sim_to_remove.stop()
            self.simulators.remove(sim_to_remove)
        
        # Remove device using _remove_device (simulates normal disconnect)
        Rx_devices._remove_device(disconnected_device_id)
        
        # Verify device is removed from active devices
        self.assertEqual(len(Rx_devices.get_deviceIds()), 3, "Should have 3 devices after disconnect")
        self.assertNotIn(disconnected_device_id, Rx_devices.get_deviceIds(), "Disconnected device should not be in active devices")
        
        # CRITICAL: Manually clean up shared memory slots (this should be done by _remove_device)
        # This demonstrates the bug - _remove_device should unregister from shared memory
        if disconnected_device_id in self.tracking_shm._device_id_to_slot:
            self.tracking_shm.unregister_device(disconnected_device_id)
        if disconnected_device_id in self.force_shm._device_id_to_slot:
            self.force_shm.unregister_device(disconnected_device_id)
        
        # Also clean up buffer dict (this should be done by _remove_device)
        from Rx_API.Rx_buffers import _dict_device_id_raw_devices
        if disconnected_device_id in _dict_device_id_raw_devices:
            del _dict_device_id_raw_devices[disconnected_device_id]
        
        slots_after_disconnect = len(self.tracking_shm._device_id_to_slot)
        
        # Verify other 3 devices are still registered
        remaining_ids = [device_ids[0], device_ids[2], device_ids[3]]
        for device_id in remaining_ids:
            self.assertIn(device_id, Rx_devices.get_deviceIds(), f"Device {device_id} should still be active")
            self.assertIn(device_id, self.tracking_shm._device_id_to_slot, f"Device {device_id} should still be in shared memory")
        
        # CRITICAL: Verify tracking shared memory is still active
        self.assertIsNotNone(self.tracking_shm.writer)
        self.assertIsNotNone(self.tracking_shm.writer.shm)
        self.assertIsNotNone(self.force_shm)
        
        # Step 3: Reconnect with same device_id (30012)
        device_info_reconnect = _sim_device_info(disconnected_device_id, Rx_T.Hand.RIGHT)
        sim_reconnect = Rx_sim.create_glove_sim_device(device_info_reconnect, Rx_T.Simulation_Mode.STEADY_MODE)
        self.simulators.append(sim_reconnect)
        
        # Verify device is re-registered
        self.assertEqual(len(Rx_devices.get_deviceIds()), 4, "Should have 4 devices after reconnect")
        self.assertIn(disconnected_device_id, Rx_devices.get_deviceIds(), "Reconnected device should be in active devices")
        
        # Verify slot was reused (should be the same slot if cleanup worked)
        new_slot = self.tracking_shm.get_slot_index(disconnected_device_id)
        if slots_after_disconnect == 3:
            # If cleanup worked, slot should be reused
            self.assertEqual(original_slot, new_slot, "Slot should be reused for same device_id")
        else:
            # If cleanup didn't work, we might get a new slot or error
            self.fail(f"Shared memory slot not cleaned up! Expected 3 slots after disconnect, got {slots_after_disconnect}. "
                     f"This indicates _remove_device() is not properly unregistering from shared memory.")
    
    def test_disconnect_one_device_new_id_reconnect(self):
        """Test Case 2: Disconnect one device, reconnect with new device_id."""
        # Step 1: Create 4 devices
        device_ids = [30021, 30022, 30023, 30024]
        
        for i, device_id in enumerate(device_ids):
            device_info = _sim_device_info(device_id, Rx_T.Hand.LEFT if i % 2 == 0 else Rx_T.Hand.RIGHT)
            sim = Rx_sim.create_glove_sim_device(device_info, Rx_T.Simulation_Mode.STEADY_MODE)
            self.simulators.append(sim)
            self.device_ids.append(device_id)
        
        # Verify all 4 devices are registered
        self.assertEqual(len(Rx_devices.get_deviceIds()), 4)
        self.assertEqual(len(self.tracking_shm._device_id_to_slot), 4)
        
        # Get the slot index of device 30022 (the one we'll disconnect)
        disconnected_device_id = device_ids[1]  # 30022
        original_slot = self.tracking_shm.get_slot_index(disconnected_device_id)
        self.assertIsNotNone(original_slot)
        
        # Step 2: Disconnect device 30022
        # Stop the simulator first
        sim_to_remove = None
        for sim in self.simulators:
            if hasattr(sim, 'device_info') and sim.device_info.device_id == disconnected_device_id:
                sim_to_remove = sim
                break
        
        if sim_to_remove:
            sim_to_remove.stop()
            self.simulators.remove(sim_to_remove)
        
        # Remove device using _remove_device
        Rx_devices._remove_device(disconnected_device_id)
        
        # Verify device is removed
        self.assertEqual(len(Rx_devices.get_deviceIds()), 3)
        self.assertNotIn(disconnected_device_id, Rx_devices.get_deviceIds())
        
        # CRITICAL: Manually clean up shared memory slots (this should be done by _remove_device)
        # This demonstrates the bug - _remove_device should unregister from shared memory
        if disconnected_device_id in self.tracking_shm._device_id_to_slot:
            self.tracking_shm.unregister_device(disconnected_device_id)
        if disconnected_device_id in self.force_shm._device_id_to_slot:
            self.force_shm.unregister_device(disconnected_device_id)
        
        # Also clean up buffer dict (this should be done by _remove_device)
        from Rx_API.Rx_buffers import _dict_device_id_raw_devices
        if disconnected_device_id in _dict_device_id_raw_devices:
            del _dict_device_id_raw_devices[disconnected_device_id]
        
        slots_after_disconnect = len(self.tracking_shm._device_id_to_slot)
        
        # CRITICAL: Verify shared memory is still active
        self.assertIsNotNone(self.tracking_shm.writer)
        self.assertIsNotNone(self.tracking_shm.writer.shm)
        
        # Step 3: Reconnect with NEW device_id (30025)
        new_device_id = 30025
        device_info_new = _sim_device_info(new_device_id, Rx_T.Hand.LEFT)
        sim_new = Rx_sim.create_glove_sim_device(device_info_new, Rx_T.Simulation_Mode.STEADY_MODE)
        self.simulators.append(sim_new)
        
        # Verify new device is registered
        self.assertEqual(len(Rx_devices.get_deviceIds()), 4)
        self.assertIn(new_device_id, Rx_devices.get_deviceIds())
        
        # Verify old device_id is NOT registered
        self.assertNotIn(disconnected_device_id, Rx_devices.get_deviceIds())
        
        # Verify slot was reused (should be the same slot if cleanup worked)
        new_slot = self.tracking_shm.get_slot_index(new_device_id)
        if slots_after_disconnect == 3:
            # If cleanup worked, slot should be reused
            self.assertEqual(original_slot, new_slot, "Slot should be reused for new device_id")
        else:
            # If cleanup didn't work, we might get a new slot or error
            self.fail(f"Shared memory slot not cleaned up! Expected 3 slots after disconnect, got {slots_after_disconnect}. "
                     f"This indicates _remove_device() is not properly unregistering from shared memory.")
    
    def test_disconnect_reconnect_works_after_fix(self):
        """Test that verifies _remove_device() properly cleans up resources.
        
        This test verifies that after _remove_device() is called, reconnection works
        because shared memory slots and buffer dict are properly cleaned up.
        """
        # Step 1: Create 4 devices
        device_ids = [30031, 30032, 30033, 30034]
        
        for i, device_id in enumerate(device_ids):
            device_info = _sim_device_info(device_id, Rx_T.Hand.LEFT if i % 2 == 0 else Rx_T.Hand.RIGHT)
            sim = Rx_sim.create_glove_sim_device(device_info, Rx_T.Simulation_Mode.STEADY_MODE)
            self.simulators.append(sim)
            self.device_ids.append(device_id)
        
        # Verify all 4 devices are registered
        self.assertEqual(len(Rx_devices.get_deviceIds()), 4)
        self.assertEqual(len(self.tracking_shm._device_id_to_slot), 4)
        
        # Get the slot index of device 30032 (the one we'll disconnect)
        disconnected_device_id = device_ids[1]  # 30032
        original_slot = self.tracking_shm.get_slot_index(disconnected_device_id)
        self.assertIsNotNone(original_slot)
        
        # Step 2: Disconnect device 30032
        # Stop the simulator first
        sim_to_remove = None
        for sim in self.simulators:
            if hasattr(sim, 'device_info') and sim.device_info.device_id == disconnected_device_id:
                sim_to_remove = sim
                break
        
        if sim_to_remove:
            sim_to_remove.stop()
            self.simulators.remove(sim_to_remove)
        
        # Remove device using _remove_device (simulates normal disconnect)
        # NOTE: We do NOT manually clean up shared memory slots or buffer dict here
        # This will reveal the bug if _remove_device() doesn't clean up properly
        Rx_devices._remove_device(disconnected_device_id)
        
        # Verify device is removed from active devices
        self.assertEqual(len(Rx_devices.get_deviceIds()), 3)
        self.assertNotIn(disconnected_device_id, Rx_devices.get_deviceIds())
        
        # CRITICAL: Verify that _remove_device() properly cleaned up resources
        # If _remove_device() worked correctly, these should be False
        slot_still_in_tracking = disconnected_device_id in self.tracking_shm._device_id_to_slot
        slot_still_in_force = disconnected_device_id in self.force_shm._device_id_to_slot
        slots_count_after_disconnect = len(self.tracking_shm._device_id_to_slot)
        
        # Check if buffer dict still contains the device
        from Rx_API.Rx_buffers import _dict_device_id_raw_devices
        buffer_still_in_dict = disconnected_device_id in _dict_device_id_raw_devices
        
        # Verify cleanup worked
        self.assertFalse(slot_still_in_tracking, f"Device {disconnected_device_id} should not be in tracking_shm after _remove_device()")
        self.assertFalse(slot_still_in_force, f"Device {disconnected_device_id} should not be in force_shm after _remove_device()")
        self.assertFalse(buffer_still_in_dict, f"Device {disconnected_device_id} should not be in _dict_device_id_raw_devices after _remove_device()")
        self.assertEqual(slots_count_after_disconnect, 3, f"Should have 3 slots after disconnect, got {slots_count_after_disconnect}")
        
        # Verify shared memory is still active
        self.assertIsNotNone(self.tracking_shm.writer)
        self.assertIsNotNone(self.tracking_shm.writer.shm)
        
        # Step 3: Reconnect with same device_id - this should work now!
        device_info_reconnect = _sim_device_info(disconnected_device_id, Rx_T.Hand.RIGHT)
        
        # This should now succeed because cleanup worked
        sim_reconnect = Rx_sim.create_glove_sim_device(device_info_reconnect, Rx_T.Simulation_Mode.STEADY_MODE)
        self.simulators.append(sim_reconnect)
        
        # Verify device is re-registered
        self.assertEqual(len(Rx_devices.get_deviceIds()), 4, "Should have 4 devices after reconnect")
        self.assertIn(disconnected_device_id, Rx_devices.get_deviceIds(), "Reconnected device should be in active devices")
        
        # Verify slot was reused (should be the same slot)
        new_slot = self.tracking_shm.get_slot_index(disconnected_device_id)
        self.assertEqual(original_slot, new_slot, "Slot should be reused for same device_id after proper cleanup")


if __name__ == '__main__':
    unittest.main()
