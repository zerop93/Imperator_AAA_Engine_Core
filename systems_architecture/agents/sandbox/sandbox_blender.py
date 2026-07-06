#!/usr/bin/env python3
"""Sandbox stand-in for blender.exe.

Runs no real Blender and no bpy code at all. Recognizes which script it's
being asked to run (by filename) and writes a plausible canned result
matching that script's real contract, so the whole 9-lane pipeline can be
exercised locally in about a second per lane -- no real Blender install
needed, zero risk to real assets.

Anything NOT one of the known infrastructure scripts (mesh_inspector.py,
assembly_builder.py, material_builder.py, lighting_builder.py,
camera_preview_builder.py, qa_builder.py) is treated as a generic asset
builder script and just gets fake .blend/.fbx/.glb files written for it --
meaning a brand new asset type's builder script works in sandbox mode
automatically, with no changes needed here, the same way real asset types
need no lane changes.

IMPORTANT: this validates the *pipeline's* orchestration logic (does
mesh_lane wire together the builder+inspector calls correctly, does
material_lane's failure policy actually fire, etc) -- it says nothing
about whether a specific builder script's real bpy code is correct. Every
builder/inspector script still needs verifying against real Blender at
least once, the same way every script in this project already was.

Usage: point --blender-exe at this file's path -- it mimics blender.exe's
`--background --python <script> -- <args...>` calling convention closely
enough for BlenderAgent to use it unmodified.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def handle_builder_script(out_stem: str) -> int:
    out_path = Path(out_stem)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.with_suffix(".blend").write_text("sandbox blend -- not a real Blender file\n")
    out_path.with_suffix(".fbx").write_text("sandbox fbx -- not a real export\n")
    out_path.with_suffix(".glb").write_text("sandbox glb -- not a real export\n")
    print(f"[sandbox] wrote fake {out_path}.blend/.fbx/.glb")
    return 0


def handle_mesh_inspector(_blend_path: str, report_path: str) -> int:
    Path(report_path).write_text(json.dumps({
        "mesh_object_count": 5, "tri_count": 500, "max_dimension_m": 2.0,
        "bounds_dimensions_m": [2.0, 1.0, 1.0], "origin_offset_m": [0.0, 0.0, 0.0],
        "manifold": True, "non_manifold_edges": 0,
    }, indent=2))
    print(f"[sandbox] wrote fake geometry report {report_path}")
    return 0


def handle_assembly_builder(_asset_blend: str, parts_json: str, report_path: str) -> int:
    parts = json.loads(Path(parts_json).read_text(encoding="utf-8"))
    Path(report_path).write_text(json.dumps({
        "parts_requested": len(parts), "parts_succeeded": len(parts),
        "object_count_after": 5 + len(parts), "failures": [],
    }, indent=2))
    print(f"[sandbox] wrote fake assembly report {report_path}")
    return 0


def handle_material_builder(_asset_blend: str, materials_json: str, report_path: str) -> int:
    materials = json.loads(Path(materials_json).read_text(encoding="utf-8"))
    Path(report_path).write_text(json.dumps({
        "materials_requested": len(materials), "materials_succeeded": len(materials),
        "failures": [],
    }, indent=2))
    print(f"[sandbox] wrote fake material report {report_path}")
    return 0


def handle_lighting_builder(_asset_blend: str, report_path: str) -> int:
    Path(report_path).write_text(json.dumps({"lights_added": 3, "max_dimension_m": 2.0}, indent=2))
    print(f"[sandbox] wrote fake lighting report {report_path}")
    return 0


def handle_camera_preview_builder(_asset_blend: str, preview_png: str, report_path: str) -> int:
    Path(preview_png).parent.mkdir(parents=True, exist_ok=True)
    Path(preview_png).write_bytes(b"sandbox preview -- not a real render\n")
    Path(report_path).write_text(json.dumps({"preview_path": preview_png, "resolution": [960, 540]}, indent=2))
    print(f"[sandbox] wrote fake preview {preview_png}")
    return 0


def handle_qa_builder(_asset_blend: str, report_path: str) -> int:
    Path(report_path).write_text(json.dumps({
        "mesh_object_count": 5, "manifold": True, "non_manifold_edges": 0,
        "objects_missing_material": [],
    }, indent=2))
    print(f"[sandbox] wrote fake QA report {report_path}")
    return 0


DISPATCH = {
    "mesh_inspector.py": handle_mesh_inspector,
    "assembly_builder.py": handle_assembly_builder,
    "material_builder.py": handle_material_builder,
    "lighting_builder.py": handle_lighting_builder,
    "camera_preview_builder.py": handle_camera_preview_builder,
    "qa_builder.py": handle_qa_builder,
}


def main() -> int:
    argv = sys.argv[1:]
    script_path = Path(argv[argv.index("--python") + 1])
    script_args = argv[argv.index("--") + 1:]
    script_name = script_path.name

    handler = DISPATCH.get(script_name)
    if handler is not None:
        return handler(*script_args)
    # Not a known infrastructure script -- treat as a generic asset
    # builder. Every real builder script takes exactly one positional arg
    # (the output path stem).
    return handle_builder_script(*script_args)


if __name__ == "__main__":
    sys.exit(main())
