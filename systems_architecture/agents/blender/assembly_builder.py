"""Headless Blender assembly builder.

Opens an existing .blend (the asset's current state, typically produced by
mesh_lane), appends one or more additional part objects from other .blend
files, optionally parenting each to an existing object or armature bone in
the base file, and saves the result back to the same file.

Usage (matches blender_ticket_pipeline.py's invocation pattern):
    blender.exe --background --python assembly_builder.py -- <asset_blend_path> <parts_json_path> <report_json_path>

parts_json is a JSON array; each entry:
    {
        "source": "<path to a .blend file containing the part>",
        "object_name": "<optional: only import the object with this name;
                          if omitted, imports every object in the source file>",
        "parent_to_object": "<optional: name of an existing object in the
                              base file to parent this part to>",
        "parent_to_bone": {"armature": "<armature object name>", "bone": "<bone name>"}
                          "<optional: bone-parent this part instead, e.g.
                           attaching a sword to a hand bone>"
    }
Give at most one of parent_to_object / parent_to_bone per part. If neither
is given, the part is appended at its original transform with no parenting.

Writes a report JSON:
    {"parts_requested": N, "parts_succeeded": N, "object_count_after": N,
     "failures": [{"source": ..., "reason": ...}, ...]}
A part that fails (missing file, missing object, missing parent/bone) is
recorded in "failures" but does not stop the rest of the parts from being
attempted -- the file is still saved with whatever succeeded.

NOTE: this must run through Blender's own Python -- bpy isn't a normal pip
package -- which is why the pipeline invokes it as a second headless
Blender subprocess rather than importing it directly.
"""
from __future__ import annotations

import json
import sys

import bpy


def append_objects(source_path: str, object_name: str | None) -> list:
    with bpy.data.libraries.load(source_path, link=False) as (data_from, data_to):
        if object_name:
            if object_name not in data_from.objects:
                raise ValueError(f"Object {object_name!r} not found in {source_path}")
            data_to.objects = [object_name]
        else:
            data_to.objects = list(data_from.objects)

    appended = []
    for obj in data_to.objects:
        if obj is None:
            continue
        bpy.context.scene.collection.objects.link(obj)
        appended.append(obj)
    if not appended:
        raise ValueError(f"No objects appended from {source_path}")
    return appended


def parent_to_object(obj, parent_name: str) -> None:
    parent = bpy.data.objects.get(parent_name)
    if parent is None:
        raise ValueError(f"parent_to_object target {parent_name!r} not found in base file")
    obj.parent = parent
    obj.matrix_parent_inverse = parent.matrix_world.inverted()


def parent_to_bone(obj, armature_name: str, bone_name: str) -> None:
    armature_obj = bpy.data.objects.get(armature_name)
    if armature_obj is None or armature_obj.type != "ARMATURE":
        raise ValueError(f"parent_to_bone armature {armature_name!r} not found or not an armature")
    if bone_name not in armature_obj.data.bones:
        raise ValueError(f"Bone {bone_name!r} not found on armature {armature_name!r}")
    obj.parent = armature_obj
    obj.parent_type = "BONE"
    obj.parent_bone = bone_name
    pose_bone = armature_obj.pose.bones[bone_name]
    obj.matrix_parent_inverse = (armature_obj.matrix_world @ pose_bone.matrix).inverted()


def run_assembly(asset_blend_path: str, parts: list) -> dict:
    bpy.ops.wm.open_mainfile(filepath=asset_blend_path)

    failures = []
    succeeded = 0

    for part in parts:
        source = part.get("source")
        try:
            if not source:
                raise ValueError("part is missing 'source'")
            appended = append_objects(source, part.get("object_name"))

            parent_obj_name = part.get("parent_to_object")
            bone_spec = part.get("parent_to_bone")
            for obj in appended:
                if parent_obj_name:
                    parent_to_object(obj, parent_obj_name)
                elif bone_spec:
                    parent_to_bone(obj, bone_spec["armature"], bone_spec["bone"])
            succeeded += 1
        except Exception as exc:
            failures.append({"source": source, "reason": str(exc)})

    bpy.ops.wm.save_mainfile(filepath=asset_blend_path)

    return {
        "parts_requested": len(parts),
        "parts_succeeded": succeeded,
        "object_count_after": len(bpy.data.objects),
        "failures": failures,
    }


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:]
    asset_blend_path, parts_json_path, report_json_path = argv[0], argv[1], argv[2]
    parts = json.loads(open(parts_json_path, encoding="utf-8").read())
    report = run_assembly(asset_blend_path, parts)
    with open(report_json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"wrote {report_json_path}")
