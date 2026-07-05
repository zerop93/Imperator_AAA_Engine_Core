"""Headless Blender lighting builder.

Opens an existing .blend, removes any existing lights (so reruns don't
stack duplicates), computes the asset's combined world-space bounding box,
and adds a simple three-point-style rig scaled to that size: a Sun (key),
an Area light (fill), and a smaller Area light (rim). This is meant for
generating readable preview renders, not shipped game lighting -- Unreal
handles its own runtime lighting for the actual game asset.

Usage (matches blender_ticket_pipeline.py's invocation pattern):
    blender.exe --background --python lighting_builder.py -- <asset_blend_path> <report_json_path>

Writes a report JSON: {"lights_added": N, "max_dimension_m": float}

NOTE: this must run through Blender's own Python -- bpy isn't a normal pip
package -- which is why the pipeline invokes it as a headless Blender
subprocess rather than importing it directly.
"""
from __future__ import annotations

import json
import sys

import bpy
from mathutils import Vector


def compute_bounds():
    mesh_objects = [obj for obj in bpy.data.objects if obj.type == "MESH"]
    if not mesh_objects:
        return None, 0.0

    min_corner = Vector((float("inf"), float("inf"), float("inf")))
    max_corner = Vector((float("-inf"), float("-inf"), float("-inf")))
    for obj in mesh_objects:
        for corner in obj.bound_box:
            world_corner = obj.matrix_world @ Vector(corner)
            min_corner.x = min(min_corner.x, world_corner.x)
            min_corner.y = min(min_corner.y, world_corner.y)
            min_corner.z = min(min_corner.z, world_corner.z)
            max_corner.x = max(max_corner.x, world_corner.x)
            max_corner.y = max(max_corner.y, world_corner.y)
            max_corner.z = max(max_corner.z, world_corner.z)

    center = (min_corner + max_corner) / 2
    dimensions = max_corner - min_corner
    return center, max(dimensions.x, dimensions.y, dimensions.z)


def clear_lights() -> None:
    for obj in [o for o in bpy.data.objects if o.type == "LIGHT"]:
        bpy.data.objects.remove(obj, do_unlink=True)


def add_light(name: str, light_type: str, location, energy: float, size: float | None = None):
    light_data = bpy.data.lights.new(name=name, type=light_type)
    light_data.energy = energy
    if size is not None and hasattr(light_data, "size"):
        light_data.size = size
    light_obj = bpy.data.objects.new(name=name, object_data=light_data)
    bpy.context.scene.collection.objects.link(light_obj)
    light_obj.location = location
    return light_obj


def point_at(obj, target) -> None:
    direction = target - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def build_lighting(asset_blend_path: str) -> dict:
    bpy.ops.wm.open_mainfile(filepath=asset_blend_path)
    clear_lights()

    center, max_dim = compute_bounds()
    if center is None:
        center, max_dim = Vector((0.0, 0.0, 0.0)), 10.0

    rig_distance = max(max_dim, 1.0) * 1.5

    key = add_light("preview_key_light", "SUN", center + Vector((rig_distance, -rig_distance, rig_distance)), 3.0)
    point_at(key, center)

    fill = add_light(
        "preview_fill_light", "AREA",
        center + Vector((-rig_distance, -rig_distance * 0.5, rig_distance * 0.5)),
        500.0, size=max(max_dim * 0.5, 0.1),
    )
    point_at(fill, center)

    rim = add_light(
        "preview_rim_light", "AREA",
        center + Vector((0.0, rig_distance, rig_distance * 0.6)),
        300.0, size=max(max_dim * 0.3, 0.1),
    )
    point_at(rim, center)

    bpy.ops.wm.save_mainfile(filepath=asset_blend_path)

    return {"lights_added": 3, "max_dimension_m": max_dim}


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:]
    asset_blend_path, report_json_path = argv[0], argv[1]
    report = build_lighting(asset_blend_path)
    with open(report_json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"wrote {report_json_path}")
