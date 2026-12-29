"""SG_FastCom lives at repo root and still finds Rx_API FastCom configs."""

import os
import unittest

import SG_FastCom
from Rx_API.Rx_fastcom_buffer import _repo_cfg_dir


class TestSGFastComPackageLocation(unittest.TestCase):
    def test_package_is_top_level(self):
        pkg_file = SG_FastCom.__file__.replace("\\", "/")
        self.assertTrue(pkg_file.endswith("SG_FastCom/__init__.py"), pkg_file)

    def test_repo_default_config_dir_is_under_rx_api(self):
        cfg_dir = os.path.normpath(_repo_cfg_dir())
        self.assertTrue(cfg_dir.endswith(os.path.normpath(os.path.join("Rx_API", "configs", "FastCom"))))
        self.assertTrue(os.path.isdir(cfg_dir), cfg_dir)
        self.assertTrue(os.path.isfile(os.path.join(cfg_dir, "r1_tracking_data_config.json")))
