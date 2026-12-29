import unittest

from Tests_GUI.test_dual_hand_gui_visual import usb_visual_plan


class TestUsbVisualPlan(unittest.TestCase):
    def test_no_usb_skips_every_required_mode(self):
        for required in ("left", "right", "both"):
            plan = usb_visual_plan(required, False, False)
            self.assertEqual(plan.skip_reason, "no USB glove connected")
            self.assertIsNone(plan.sim_hand)

    def test_left_required_skips_when_only_right_connected(self):
        plan = usb_visual_plan("left", False, True)
        self.assertEqual(plan.skip_reason, "left USB glove not connected")

    def test_right_required_skips_when_only_left_connected(self):
        plan = usb_visual_plan("right", True, False)
        self.assertEqual(plan.skip_reason, "right USB glove not connected")

    def test_both_required_skips_when_one_hand_missing(self):
        self.assertEqual(
            usb_visual_plan("both", True, False).skip_reason,
            "right USB glove not connected",
        )
        self.assertEqual(
            usb_visual_plan("both", False, True).skip_reason,
            "left USB glove not connected",
        )

    def test_left_only_sims_right_and_checks_right_motion(self):
        plan = usb_visual_plan("left", True, False)
        self.assertIsNone(plan.skip_reason)
        self.assertEqual(plan.sim_hand, "right")
        self.assertEqual(plan.check, "sim_motion_right")

    def test_right_only_sims_left_and_checks_left_motion(self):
        plan = usb_visual_plan("right", False, True)
        self.assertIsNone(plan.skip_reason)
        self.assertEqual(plan.sim_hand, "left")
        self.assertEqual(plan.check, "sim_motion_left")

    def test_both_usb_needs_no_sim_and_checks_both_panes(self):
        for required in ("left", "right", "both"):
            plan = usb_visual_plan(required, True, True)
            self.assertIsNone(plan.skip_reason)
            self.assertIsNone(plan.sim_hand)
            self.assertEqual(plan.check, "both_visible")
