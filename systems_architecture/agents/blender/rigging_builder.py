from __future__ import annotations
import json
import sys
from pathlib import Path
import bpy

Z_ANKLE = 0.08
Z_KNEE = 0.50
Z_HIP = 0.95
Z_PELVIS_TOP = 1.07
Z_SHOULDER = 1.62
Z_NECK_TOP = 1.68
Z_HEAD_TOP = 1.92
Z_ELBOW = Z_SHOULDER - 0.30
Z_WRIST = Z_ELBOW - 0.27
LEG_X = 0.09
ARM_X = 0.24
HAND_LENGTH = 0.18
FOOT_LENGTH = 0.19


def add_bone(edit_bones, name: str, head, tail, parent=None):
    bone = edit_bones.new(name)
    bone.head = head
    bone.tail = tail
    if parent is not None:
        bone.parent = parent
        bone.use_connect = False
    return bone


def build_armature():
    bpy.ops.object.armature_add(enter_editmode=True, location=(0, 0, 0))
    armature_obj = bpy.context.object
    armature_obj.name = "character_armature"
    edit_bones = armature_obj.data.edit_bones
    edit_bones.remove(edit_bones[0])

    root = add_bone(edit_bones, "root", (0, 0, 0), (0, 0, 0.05))
    pelvis = add_bone(edit_bones, "pelvis", (0, 0, Z_HIP), (0, 0, Z_PELVIS_TOP), parent=root)
    spine_01 = add_bone(edit_bones, "spine_01", (0, 0, Z_PELVIS_TOP), (0, 0, Z_SHOULDER), parent=pelvis)
    neck_01 = add_bone(edit_bones, "neck_01", (0, 0, Z_SHOULDER), (0, 0, Z_NECK_TOP), parent=spine_01)
    add_bone(edit_bones, "head", (0, 0, Z_NECK_TOP), (0, 0, Z_HEAD_TOP), parent=neck_01)

    for side, sx in (("l", -ARM_X), ("r", ARM_X)):
        clavicle = add_bone(edit_bones, f"clavicle_{side}", (0, 0, Z_SHOULDER), (sx, 0, Z_SHOULDER), parent=spine_01)
        upper = add_bone(edit_bones, f"upperarm_{side}", (sx, 0, Z_SHOULDER), (sx, 0, Z_ELBOW), parent=clavicle)
        lower = add_bone(edit_bones, f"lowerarm_{side}", (sx, 0, Z_ELBOW), (sx, 0, Z_WRIST), parent=upper)
        add_bone(edit_bones, f"hand_{side}", (sx, 0, Z_WRIST), (sx, 0, Z_WRIST - HAND_LENGTH), parent=lower)

    for side, sx in (("l", -LEG_X), ("r", LEG_X)):
        thigh = add_bone(edit_bones, f"thigh_{side}", (sx, 0, Z_HIP), (sx, 0, Z_KNEE), parent=pelvis)
        calf = add_bone(edit_bones, f"calf_{side}", (sx, 0, Z_KNEE), (sx, 0, Z_ANKLE), parent=thigh)
        add_bone(edit_bones, f"foot_{side}", (sx, 0, Z_ANKLE), (sx, FOOT_LENGTH, Z_ANKLE), parent=calf)

    bpy.ops.object.mode_set(mode="OBJECT")
    return armature_obj


def rig_and_skin(asset_blend_path: str) -> dict:
    bpy.ops.wm.open_mainfile(filepath=asset_blend_path)

    mesh_objects = [obj for obj in bpy.data.objects if obj.type == "MESH"]
    if not mesh_objects:
        raise RuntimeError("No mesh objects found to rig -- did mesh_lane succeed?")

    armature_obj = build_armature()

    bpy.ops.object.select_all(action="DESELECT")
    for obj in mesh_objects:
        obj.select_set(True)
    armature_obj.select_set(True)
    bpy.context.view_layer.objects.active = armature_obj
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")

    bpy.ops.wm.save_mainfile(filepath=asset_blend_path)

    bone_count = len(armature_obj.data.bones)
    vertex_groups_total = sum(len(obj.vertex_groups) for obj in mesh_objects)

    return {
        "bone_count": bone_count,
        "mesh_objects_rigged": len(mesh_objects),
        "vertex_groups_total": vertex_groups_total,
    }


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:]
    asset_blend_path, report_path = argv[0], argv[1]
    report = rig_and_skin(asset_blend_path)
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"wrote {report_path}")
