from __future__ import annotations

import json

def normalize_path(value):
    value = str(value).strip().strip("@")
    if value.startswith("/mnt/c/"):
        return Path("C:/" + value[len("/mnt/c/"):])
    return Path(value)
import sys
from pathlib import Path

import bpy


def get_spec() -> dict:
    if "--" not in sys.argv:
        raise RuntimeError("Missing -- spec argument")
    index = sys.argv.index("--")
    receipt_path = Path(sys.argv[index + 1]); receipt = json.loads(receipt_path.read_text(encoding="utf-8")); return receipt["spec"]


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()


def add_cube(name: str, location: tuple[float, float, float], scale: tuple[float, float, float]) -> None:
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale


def add_uv_sphere(name: str, location: tuple[float, float, float], scale: tuple[float, float, float]) -> None:
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale


def build_gladiator_proxy(asset_name: str) -> None:
    add_uv_sphere(f"{asset_name}_head_helmet", (0, 0, 175), (18, 16, 22))
    add_cube(f"{asset_name}_torso", (0, 0, 115), (28, 14, 45))
    add_cube(f"{asset_name}_hips", (0, 0, 75), (24, 12, 14))

    add_cube(f"{asset_name}_left_arm", (-35, 0, 115), (8, 8, 38))
    add_cube(f"{asset_name}_right_arm", (35, 0, 115), (8, 8, 38))

    add_cube(f"{asset_name}_left_leg", (-12, 0, 35), (8, 8, 38))
    add_cube(f"{asset_name}_right_leg", (12, 0, 35), (8, 8, 38))

    add_cube(f"{asset_name}_shield", (-55, -6, 105), (6, 8, 45))
    add_cube(f"{asset_name}_gladius", (42, -4, 78), (4, 3, 35))
    add_cube(f"{asset_name}_helmet_crest", (0, 0, 205), (6, 4, 12))
    add_cube(f"{asset_name}_collision_proxy", (0, 0, 90), (35, 20, 90))


def main() -> None:
    spec = get_spec()
    asset_name = spec["asset_name"]

    clear_scene()
    build_gladiator_proxy(asset_name)

    blend_path = normalize_path(spec["exports"]["blend"])
    fbx_path = normalize_path(spec["exports"]["fbx"])
    glb_path = normalize_path(spec["exports"]["glb"])

    blend_path.parent.mkdir(parents=True, exist_ok=True)
    fbx_path.parent.mkdir(parents=True, exist_ok=True)
    glb_path.parent.mkdir(parents=True, exist_ok=True)

    blend_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    bpy.ops.export_scene.fbx(filepath=str(fbx_path))
    bpy.ops.export_scene.gltf(filepath=str(glb_path), export_format="GLB")


if __name__ == "__main__":
    main()



