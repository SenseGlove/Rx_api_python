"""
Hold a FastComDevicesWriter open for cross-language reconnect tests.
Args: <base_config.json> <device_id> <marker_float> <hold_seconds> [ready_file]
"""
from __future__ import annotations

import os
import sys
import time
import traceback

# Repo root = Tests_Rx_API/helpers/../..
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)


def main() -> int:
    if len(sys.argv) < 5:
        print(
            "usage: hold_fastcom_writer.py base.json device_id marker hold_s [ready_file]",
            file=sys.stderr,
        )
        return 2
    base = sys.argv[1]
    device_id = int(sys.argv[2])
    marker = float(sys.argv[3])
    hold_s = float(sys.argv[4])
    ready_file = sys.argv[5] if len(sys.argv) > 5 else None

    try:
        from SG_FastCom import FastComDevicesWriter

        writer = FastComDevicesWriter(base)
        writer.register_device(device_id)
        writer.writer.start_frame()
        writer.write("forces_sensed", [marker] * 5, device_id=device_id)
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
