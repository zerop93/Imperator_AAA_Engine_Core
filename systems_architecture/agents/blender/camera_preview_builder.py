"""Headless Blender camera + preview render builder.

Opens an existing .blend (after lighting_lane has added a light rig),
computes the asset's bounding box, places a camera to frame the whole
asset from a three-quarter angle, and renders a quick Eevee preview image.

Usage (matches blender_ticket_pipeline.py's invocation pattern):
    blender.exe --background --python camera_preview_builder.py -- <asset_blend_path> <preview_png_path> <report_json_path>

Writes a report JSON: {"preview_path": ..., "resolution": [w, h]}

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
        return Vector((0.0, 0.0, 0.0)), 10.0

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


def point_at(obj, target) -> None:
    direction = target - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def set_eevee_engine(scene) -> None:
    # Blender renamed the Eevee engine id across versions
    # (BLENDER_EEVEE -> BLENDER_EEVEE_NEXT in 4.2+). Try the newer id first,
    # fall back to the older one, so this keeps working across versions.
    for engine_id in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            scene.render.engine = engine_id
            return
        except TypeError:
            continue
    raise RuntimeError("Could not set an Eevee render engine (tried BLENDER_EEVEE_NEXT and BLENDER_EEVEE).")


def build_preview(asset_blend_path: str, preview_png_path: str) -> dict:
    bpy.ops.wm.open_mainfile(filepath=asset_blend_path)

    for obj in [o for o in bpy.data.objects if o.type == "CAMERA"]:
        bpy.data.objects.remove(obj, do_unlink=True)

    center, max_dim = compute_bounds()
    distance = max(max_dim, 1.0) * 1.8

    cam_data = bpy.data.cameras.new("preview_camera")
    cam_obj = bpy.data.objects.new("preview_camera", cam_data)
    bpy.context.scene.collection.objects.link(cam_obj)
    cam_obj.location = center + Vector((distance * 0.7, -distance * 0.7, distance * 0.5))
    point_at(cam_obj, center)
    bpy.context.scene.camera = cam_obj

    scene = bpy.context.scene
    set_eevee_engine(scene)
    scene.render.resolution_x = 960
    scene.render.resolution_y = 540
    scene.render.filepath = preview_png_path
    scene.render.image_settings.file_format = "PNG"

    bpy.ops.render.render(write_still=True)

    return {"preview_path": preview_png_path, "resolution": [960, 540]}


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:]
    asset_blend_path, preview_png_path, report_json_path = argv[0], argv[1], argv[2]
    report = build_preview(asset_blend_path, preview_png_path)
    with open(report_json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"wrote {report_json_path}")
