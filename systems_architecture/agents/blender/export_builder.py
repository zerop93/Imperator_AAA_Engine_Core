"""Headless Blender export builder.

Exports the asset's CURRENT .blend state to FBX and glTF. Runs as part of
export_lane, positioned after every lane that modifies the mesh (mesh,
rigging, assembly, material) -- a deliberate architectural fix. Previously,
export happened inline in each blockout builder immediately after the
initial mesh was built, which meant materials applied later by
material_lane (and any rigging from rigging_lane, and parts from
assembly_lane) never actually reached the exported file, even though they
were visible in the .blend itself (and in camera_preview_lane's renders
and ai_qa_lane's visual QA). Centralizing export here, after those lanes
have run, fixes that for every asset type.

Usage (matches blender_ticket_pipeline.py's invocation pattern):
    blender.exe --background --python export_builder.py -- <asset_blend_path> <fbx_path> <glb_path> <report_path>

Writes a report JSON:
    {"fbx_path": ..., "glb_path": ..., "fbx_bytes": N, "glb_bytes": N}
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import bpy


def export_asset(asset_blend_path: str, fbx_path: str, glb_path: str) -> dict:
    bpy.ops.wm.open_mainfile(filepath=asset_blend_path)

    Path(fbx_path).parent.mkdir(parents=True, exist_ok=True)
    Path(glb_path).parent.mkdir(parents=True, exist_ok=True)

    bpy.ops.export_scene.fbx(filepath=fbx_path, add_leaf_bones=False, use_mesh_modifiers=True)
    bpy.ops.export_scene.gltf(filepath=glb_path, export_format="GLB", export_apply=True)

    return {
        "fbx_path": fbx_path,
        "glb_path": glb_path,
        "fbx_bytes": Path(fbx_path).stat().st_size if Path(fbx_path).exists() else 0,
        "glb_bytes": Path(glb_path).stat().st_size if Path(glb_path).exists() else 0,
    }


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:]
    asset_blend_path, fbx_path, glb_path, report_path = argv[0], argv[1], argv[2], argv[3]
    report = export_asset(asset_blend_path, fbx_path, glb_path)
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"wrote {report_path}")

