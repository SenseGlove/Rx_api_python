"""FastComDevicesWriter regenerates *_full.json when base variable layout changes."""
import json
import os
import tempfile
import unittest

from SG_FastCom import FastComDevicesWriter


class TestFullConfigRegeneration(unittest.TestCase):
    def test_regenerates_when_base_format_changes(self):
        temp_dir = tempfile.mkdtemp()
        base_path = os.path.join(temp_dir, "cfg.json")
        full_path = base_path.replace(".json", "_full.json")

        def write_base(fmt: str) -> None:
            with open(base_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "shm_name": "py_regen_test",
                        "max_devices": 1,
                        "variables": [{"name": "x", "data_size": 20, "format": fmt}],
                    },
                    f,
                )

        write_base("5f")
        writer = FastComDevicesWriter(base_path)
        writer.writer.close()
        with open(full_path, encoding="utf-8") as f:
            self.assertIn('"format": "5f"', f.read())

        write_base("5i")
        writer2 = FastComDevicesWriter(base_path)
        writer2.writer.close()
        with open(full_path, encoding="utf-8") as f:
            content = f.read()
        self.assertIn('"format": "5i"', content)
        self.assertNotIn('"format": "5f"', content)


if __name__ == "__main__":
    unittest.main()
