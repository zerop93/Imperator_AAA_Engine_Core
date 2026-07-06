#!/usr/bin/env python3
"""Sandbox stand-in for UnrealEditor-Cmd.exe.

Runs no real Unreal Editor at all. Reads the job request via the same
environment variables UnrealAgent.run_script() sets for a real invocation
(IMPORT_JOB_REQUEST / IMPORT_JOB_RESULT), and writes a canned success
result -- doesn't parse any of the real command-line arguments (uproject
path, -ExecutePythonScript, etc.) since it isn't running Unreal at all.

Usage: point --unreal-editor-exe at this file's path.
"""
from __future__ import annotations

import json
import os
import sys


def main() -> int:
    request_path = os.environ.get("IMPORT_JOB_REQUEST")
    result_path = os.environ.get("IMPORT_JOB_RESULT")
    if not request_path or not result_path:
        print("[sandbox] missing IMPORT_JOB_REQUEST/IMPORT_JOB_RESULT env vars", file=sys.stderr)
        return 1

    with open(request_path, "r", encoding="utf-8") as f:
        request = json.load(f)

    result = {
        "success": True,
        "imported_assets": [f"{request['destination_path']}/SandboxImportedMesh"],
        "error": None,
    }
    with open(result_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)

    print(f"[sandbox] wrote fake import result {result_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
