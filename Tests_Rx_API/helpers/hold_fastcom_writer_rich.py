"""
Hold a FastComDevicesWriter with int + 2D float payloads for cross-language tests.
Args: <base_config.json> <device_id> <hold_seconds> [ready_file]
"""
from __future__ import annotations

import os
import sys
import time
import traceback

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)


def main() -> int:
    if len(sys.argv) < 4:
        print(
            "usage: hold_fastcom_writer_rich.py base.json device_id hold_s [ready_file]",
            file=sys.stderr,
        )
        return 2
    base = sys.argv[1]
    device_id = int(sys.argv[2])
    hold_s = float(sys.argv[3])
    ready_file = sys.argv[4] if len(sys.argv) > 4 else None

    try:
        from SG_FastCom import FastComDevicesWriter

        writer = FastComDevicesWriter(base)
        writer.register_device(device_id)
        writer.start_frame()
        writer.write("perc_bents_flexion", [10, 20, 30, 40, 50], device_id=device_id)
        # 5x3; plant sentinel at Python [1][2]
        tips = [[0.0, 0.0, 0.0] for _ in range(5)]
        tips[1][2] = 1.23
        writer.write("fingertips_pos", tips, device_id=device_id)
        print("WRITER_READY", flush=True)
        if ready_file:
            with open(ready_file, "w", encoding="utf-8") as f:
                f.write("ready\n")
        time.sleep(hold_s)
        writer.cleanup()
        return 0
    except Exception:
        traceback.print_exc()
        if ready_file:
            with open(ready_file, "w", encoding="utf-8") as f:
                f.write("error\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
