"""Headless Blender QA builder.

Opens an existing .blend (after assembly_lane/material_lane have run) and
checks, across all mesh objects combined:
  - manifold-ness (same check as mesh_inspector.py, but re-run here since
    assembly_lane can add new geometry after mesh_lane's own check)
  - every mesh object has at least one material slot with a material
    assigned

Usage (matches blender_ticket_pipeline.py's invocation pattern):
    blender.exe --background --python qa_builder.py -- <asset_blend_path> <report_json_path>

Writes a report JSON:
    {"mesh_object_count": N, "manifold": bool, "non_manifold_edges": N,
     "objects_missing_material": [names...]}

NOTE: this must run through Blender's own Python -- bpy/bmesh aren't
available as a normal pip package -- which is why the pipeline invokes this
as a headless Blender subprocess rather than importing it directly.
"""
from __future__ import annotations

import json
import sys

import bmesh
import bpy


def run_qa(asset_blend_path: str) -> dict:
    bpy.ops.wm.open_mainfile(filepath=asset_blend_path)

    mesh_objects = [obj for obj in bpy.data.objects if obj.type == "MESH"]

    manifold = True
    non_manifold_edges = 0
    objects_missing_material = []

    for obj in mesh_objects:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        for edge in bm.edges:
            if not edge.is_manifold:
                manifold = False
                non_manifold_edges += 1
        bm.free()

        materials = [slot.material for slot in obj.material_slots if slot.material is not None]
        if not materials:
            objects_missing_material.append(obj.name)

    return {
        "mesh_object_count": len(mesh_objects),
        "manifold": manifold,
        "non_manifold_edges": non_manifold_edges,
        "objects_missing_material": objects_missing_material,
    }


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:]
    asset_blend_path, report_json_path = argv[0], argv[1]
    report = run_qa(asset_blend_path)
    with open(report_json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"wrote {report_json_path}")
