"""Headless Blender geometry inspector.

Opens a saved .blend file and reports, across all mesh objects combined:
  - tri_count            total triangles (mesh is triangulated in-memory first,
                          so n-gons/quads are counted correctly)
  - bounds_dimensions_m   world-space bounding box size as [x, y, z]
  - max_dimension_m       the largest of the three bounding box dimensions
  - origin_offset_m       world-space center of the combined bounding box
                          (useful for an "origin at world zero" style check)
  - manifold              True only if every edge in every mesh is manifold
  - non_manifold_edges    count of non-manifold edges found, for diagnostics

Writes the result as JSON to the given output path.

Usage (matches blender_ticket_pipeline.py's invocation pattern):
    blender.exe --background --python mesh_inspector.py -- <blend_path> <output_json_path>

NOTE: this must run through Blender's own Python -- bpy/bmesh aren't
available as a normal pip package -- which is why the pipeline invokes this
as a second headless Blender subprocess rather than importing it directly.
"""
from __future__ import annotations

import json
import sys

import bmesh
import bpy
from mathutils import Vector


def compute_report(blend_path: str) -> dict:
    bpy.ops.wm.open_mainfile(filepath=blend_path)

    mesh_objects = [obj for obj in bpy.data.objects if obj.type == "MESH"]

    if not mesh_objects:
        return {
            "mesh_object_count": 0,
            "tri_count": 0,
            "bounds_dimensions_m": [0.0, 0.0, 0.0],
            "max_dimension_m": 0.0,
            "origin_offset_m": None,
            "manifold": None,
            "non_manifold_edges": 0,
            "error": "No mesh objects found in file.",
        }

    total_tris = 0
    manifold = True
    non_manifold_edges = 0
    min_corner = Vector((float("inf"), float("inf"), float("inf")))
    max_corner = Vector((float("-inf"), float("-inf"), float("-inf")))

    for obj in mesh_objects:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.triangulate(bm, faces=bm.faces)
        total_tris += len(bm.faces)

        for edge in bm.edges:
            if not edge.is_manifold:
                manifold = False
                non_manifold_edges += 1

        bm.free()

        for corner in obj.bound_box:
            world_corner = obj.matrix_world @ Vector(corner)
            min_corner.x = min(min_corner.x, world_corner.x)
            min_corner.y = min(min_corner.y, world_corner.y)
            min_corner.z = min(min_corner.z, world_corner.z)
            max_corner.x = max(max_corner.x, world_corner.x)
            max_corner.y = max(max_corner.y, world_corner.y)
            max_corner.z = max(max_corner.z, world_corner.z)

    dimensions = max_corner - min_corner
    center = (max_corner + min_corner) / 2.0

    return {
        "mesh_object_count": len(mesh_objects),
        "tri_count": total_tris,
        "bounds_dimensions_m": [dimensions.x, dimensions.y, dimensions.z],
        "max_dimension_m": max(dimensions.x, dimensions.y, dimensions.z),
        "origin_offset_m": [center.x, center.y, center.z],
        "manifold": manifold,
        "non_manifold_edges": non_manifold_edges,
    }


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:]
    blend_path, output_path = argv[0], argv[1]
    report = compute_report(blend_path)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"wrote {output_path}")
