import bpy
import json
import sys
import os
import math
from pathlib import Path
from mathutils import Vector

DEFAULT_RECEIPT = {
    "body_sections": [
        {"name": "head", "shape": "sphere", "location": [0, 0, 1.72], "scale": [0.14, 0.15, 0.18], "material": "skin"},
        {"name": "neck", "shape": "capsule", "location": [0, 0, 1.52], "scale": [0.07, 0.07, 0.08], "material": "skin"},
        {"name": "upper_torso", "shape": "beveled_box", "location": [0, 0, 1.35], "scale": [0.24, 0.15, 0.20], "material": "armor"},
        {"name": "lower_torso", "shape": "beveled_box", "location": [0, 0, 1.10], "scale": [0.20, 0.13, 0.15], "material": "leather"},
        {"name": "pelvis", "shape": "beveled_box", "location": [0, 0, 0.92], "scale": [0.20, 0.14, 0.12], "material": "leather"},
        {"name": "left_upper_arm", "shape": "capsule", "location": [-0.30, 0, 1.35], "scale": [0.07, 0.07, 0.16], "material": "skin"},
        {"name": "left_forearm", "shape": "capsule", "location": [-0.30, 0, 1.05], "scale": [0.06, 0.06, 0.14], "material": "skin"},
        {"name": "left_hand", "shape": "beveled_box", "location": [-0.30, 0, 0.82], "scale": [0.05, 0.03, 0.09], "material": "skin"},
        {"name": "right_upper_arm", "shape": "capsule", "location": [0.30, 0, 1.35], "scale": [0.07, 0.07, 0.16], "material": "skin"},
        {"name": "right_forearm", "shape": "capsule", "location": [0.30, 0, 1.05], "scale": [0.06, 0.06, 0.14], "material": "skin"},
        {"name": "right_hand", "shape": "beveled_box", "location": [0.30, 0, 0.82], "scale": [0.05, 0.03, 0.09], "material": "skin"},
        {"name": "left_thigh", "shape": "capsule", "location": [-0.10, 0, 0.65], "scale": [0.10, 0.10, 0.22], "material": "skin"},
        {"name": "left_shin", "shape": "capsule", "location": [-0.10, 0, 0.28], "scale": [0.07, 0.07, 0.20], "material": "skin"},
        {"name": "left_foot", "shape": "beveled_box", "location": [-0.10, 0.08, 0.04], "scale": [0.06, 0.12, 0.04], "material": "leather"},
        {"name": "right_thigh", "shape": "capsule", "location": [0.10, 0, 0.65], "scale": [0.10, 0.10, 0.22], "material": "skin"},
        {"name": "right_shin", "shape": "capsule", "location": [0.10, 0, 0.28], "scale": [0.07, 0.07, 0.20], "material": "skin"},
        {"name": "right_foot", "shape": "beveled_box", "location": [0.10, 0.08, 0.04], "scale": [0.06, 0.12, 0.04], "material": "leather"},
        {"name": "weapon_or_shield_anchor", "shape": "empty", "location": [0.45, 0, 0.85], "scale": [0.02, 0.02, 0.05]}
    ]
}

BONE_PARENTS = {
    "pelvis": None,
    "lower_torso": "pelvis",
    "upper_torso": "lower_torso",
    "neck": "upper_torso",
    "head": "neck",
    "left_upper_arm": "upper_torso",
    "left_forearm": "left_upper_arm",
    "left_hand": "left_forearm",
    "right_upper_arm": "upper_torso",
    "right_forearm": "right_upper_arm",
    "right_hand": "right_forearm",
    "left_thigh": "pelvis",
    "left_shin": "left_thigh",
    "left_foot": "left_shin",
    "right_thigh": "pelvis",
    "right_shin": "right_thigh",
    "right_foot": "right_shin",
    "weapon_or_shield_anchor": "right_hand",
}

def normalize_path(value):
    value = str(value).strip().strip("@").replace("\\", "/")
    if value.startswith("/mnt/c/"):
        return Path("C:/" + value[len("/mnt/c/"):])
    if value.startswith("mnt/c/"):
        return Path("C:/" + value[len("mnt/c/"):])
    return Path(value)

def clear_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()

def material(name):
    mats = {
        "skin": (0.72, 0.48, 0.35, 1),
        "armor": (0.55, 0.55, 0.58, 1),
        "leather": (0.28, 0.14, 0.06, 1),
        "red": (0.65, 0.05, 0.03, 1),
        "dark": (0.05, 0.05, 0.05, 1),
    }
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.diffuse_color = mats.get(name, (0.8, 0.8, 0.8, 1))
    return mat

def shade_and_weight(obj):
    if obj.type == "MESH":
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        try:
            bpy.ops.object.shade_smooth()
        except Exception:
            pass
        mod = obj.modifiers.new("Weighted_Normal", "WEIGHTED_NORMAL")
        try:
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.modifier_apply(modifier=mod.name)
        except Exception:
            pass
        obj.select_set(False)

def apply_material(obj, mat_name):
    if obj.type == "MESH":
        obj.data.materials.append(material(mat_name))

def make_sphere(name, loc, scale, mat_name):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=1, location=loc)
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    apply_material(obj, mat_name)
    shade_and_weight(obj)
    return obj

def make_capsule(name, loc, scale, mat_name):
    radius = (scale[0] + scale[1]) / 2
    depth = max(scale[2] * 2 - radius * 2, 0.01)

    bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=radius, depth=depth, location=loc)
    cyl = bpy.context.object
    cyl.name = name + "_cyl"

    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=radius, location=(loc[0], loc[1], loc[2] + depth / 2))
    top = bpy.context.object

    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=radius, location=(loc[0], loc[1], loc[2] - depth / 2))
    bottom = bpy.context.object

    bpy.ops.object.select_all(action="DESELECT")
    for o in [cyl, top, bottom]:
        o.select_set(True)
    bpy.context.view_layer.objects.active = cyl
    bpy.ops.object.join()
    obj = bpy.context.object
    obj.name = name
    apply_material(obj, mat_name)
    shade_and_weight(obj)
    return obj

def make_beveled_box(name, loc, scale, mat_name):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale

    bevel = obj.modifiers.new("Bevel", "BEVEL")
    bevel.width = 0.025
    bevel.segments = 3

    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=bevel.name)

    apply_material(obj, mat_name)
    shade_and_weight(obj)
    return obj

def make_empty(name, loc, scale, mat_name):
    bpy.ops.object.empty_add(type="PLAIN_AXES", location=loc)
    obj = bpy.context.object
    obj.name = name
    return obj

def build_section(sec):
    name = sec["name"]
    shape = sec.get("shape", "beveled_box")
    loc = sec.get("location", [0, 0, 0])
    scale = sec.get("scale", [0.1, 0.1, 0.1])
    mat_name = sec.get("material", "skin")

    if shape == "sphere":
        obj = make_sphere(name, loc, scale, mat_name)
    elif shape == "capsule":
        obj = make_capsule(name, loc, scale, mat_name)
    elif shape == "empty":
        obj = make_empty(name, loc, scale, mat_name)
    else:
        obj = make_beveled_box(name, loc, scale, mat_name)

    rot = sec.get("rotation", [0, 0, 0])
    obj.rotation_euler = [math.radians(v) for v in rot]
    return obj

def build_armature(objects):
    bpy.ops.object.armature_add(enter_editmode=True, location=(0, 0, 0))
    arm = bpy.context.object
    arm.name = "Gladiator_Armature"
    bones = arm.data.edit_bones
    bones.remove(bones[0])

    positions = {name: Vector(obj.location) for name, obj in objects.items()}

    for name, pos in positions.items():
        b = bones.new(name)
        b.head = pos
        b.tail = pos + Vector((0, 0, 0.08))

    children = {}
    for child, parent in BONE_PARENTS.items():
        children.setdefault(parent, []).append(child)

    for name in positions:
        b = bones.get(name)
        parent = BONE_PARENTS.get(name)
        if parent and parent in bones:
            b.parent = bones[parent]
            b.use_connect = False
        kids = [k for k in children.get(name, []) if k in positions]
        if kids:
            b.tail = positions[kids[0]]

    bpy.ops.object.mode_set(mode="OBJECT")
    return arm

def bind_to_bones(objects, arm):
    for name, obj in objects.items():
        if obj.type != "MESH":
            continue
        obj.parent = arm
        obj.parent_type = "BONE"
        obj.parent_bone = name
        obj.matrix_parent_inverse = arm.matrix_world.inverted()

def add_gladiator_gear(objects):
    make_beveled_box("gladiator_shield", [0.48, -0.04, 1.05], [0.05, 0.08, 0.35], "armor")
    make_beveled_box("gladius_blade", [-0.42, 0.02, 0.78], [0.025, 0.02, 0.28], "armor")
    make_capsule("gladius_grip", [-0.42, 0.02, 1.02], [0.025, 0.025, 0.08], "leather")
    make_beveled_box("helmet_crest", [0, 0, 1.95], [0.05, 0.03, 0.12], "red")

def export_all(output_base):
    output_base = normalize_path(output_base)
    output_base.parent.mkdir(parents=True, exist_ok=True)

    bpy.ops.object.select_all(action="SELECT")

    blend = str(output_base.with_suffix(".blend"))
    fbx = str(output_base.with_suffix(".fbx"))
    glb = str(output_base.with_suffix(".glb"))

    bpy.ops.wm.save_as_mainfile(filepath=blend)

    bpy.ops.export_scene.fbx(
        filepath=fbx,
        use_selection=True,
        add_leaf_bones=False,
        bake_anim=False
    )

    bpy.ops.export_scene.gltf(
        filepath=glb,
        export_format="GLB",
        use_selection=True
    )

    print("Saved:", blend)
    print("Exported:", fbx)
    print("Exported:", glb)

def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []

    receipt_path = argv[0] if len(argv) > 0 else None
    output_base = argv[1] if len(argv) > 1 else "gladiator_18_section"

    if receipt_path and Path(receipt_path).exists():
        data = json.loads(Path(receipt_path).read_text(encoding="utf-8"))
    else:
        data = DEFAULT_RECEIPT

    clear_scene()

    objects = {}
    for sec in data["body_sections"]:
        obj = build_section(sec)
        objects[sec["name"]] = obj

    arm = build_armature(objects)
    bind_to_bones(objects, arm)
    add_gladiator_gear(objects)

    export_all(output_base)

if __name__ == "__main__":
    main()
