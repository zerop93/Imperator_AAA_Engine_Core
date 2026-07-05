from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
RECEIPT = ROOT / "projects/Project_Gladiator/generated_receipts/gladiator_1137_receipt.json"
SCRIPT = ROOT / "systems_architecture/agents/blender/proxy_scene_builder.py"

BLENDER_EXE = "/mnt/c/Program Files/Blender Foundation/Blender 5.1/blender.exe"


def main() -> None:
    receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
    spec = receipt["spec"]

    cmd = [
        BLENDER_EXE,
        "--background",
        "--python",
        str(SCRIPT),
        "--",
        json.dumps(spec),
    ]

    env = dict(os.environ)
    env["TBB_MALLOC_DISABLE_REPLACEMENT"] = "1"
    subprocess.run(cmd, check=True, env=env)


if __name__ == "__main__":
    main()
