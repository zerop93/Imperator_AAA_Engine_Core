from __future__ import annotations
import sys
from pathlib import Path
import bpy

Z_ANKLE = 0.08
Z_KNEE = 0.50
Z_HIP = 0.95
Z_PELVIS_TOP = 1.07
Z_WAIST = Z_PELVIS_TOP + 0.18
Z_SHOULDER = 1.62
Z_NECK_TOP = 1.68
Z_HEAD_TOP = 1.92
Z_ELBOW = Z_SHOULDER - 0.30
Z_WRIST = Z_ELBOW - 0.27

LEG_X = 0.09
ARM_X = 0.24


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()


def add_subsurf_and_smooth(obj, levels: int = 2) -> None:
    mod = obj.modifiers.new(name="Subdivision", type="SUBSURF")
    mod.levels = levels
    mod.render_levels = levels
    bpy.ops.object.shade_smooth()


def add_cube(name: str, location: tuple[float, float, float], scale: tuple[float, float, float]) -> None:
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    add_subsurf_and_smooth(obj)


def add_tapered_cylinder(
    name: str,
    location: tuple[float, float, float],
    radius_bottom: float,
    radius_top: float,
    depth: float,
    vertices: int = 16,
):
    bpy.ops.mesh.primitive_cone_add(
        vertices=vertices, radius1=radius_bottom, radius2=radius_top, depth=depth, location=location,
    )
    obj = bpy.context.object
    obj.name = name
    add_subsurf_and_smooth(obj)
    return obj


def add_pelvis(
    name: str,
    location: tuple[float, float, float],
    radius_bottom: float,
    radius_top: float,
    depth: float,
    y_squash: float = 0.6,
    vertices: int = 16,
):
    obj = add_tapered_cylinder(name, location, radius_bottom, radius_top, depth, vertices=vertices)
    obj.scale.y *= y_squash
    return obj


def add_sphere(name: str, location: tuple[float, float, float], radius: float) -> None:
    bpy.ops.mesh.primitive_uv_sphere_add(radius=radius, location=location, segments=16, ring_count=12)
    obj = bpy.context.object
    obj.name = name
    add_subsurf_and_smooth(obj)


def build_character() -> None:
    for side, sx in (("l", -LEG_X), ("r", LEG_X)):
        add_cube(f"foot_{side}_proxy", (sx, 0.06, Z_ANKLE / 2), (0.10, 0.26, Z_ANKLE))

    for side, sx in (("l", -LEG_X), ("r", LEG_X)):
        add_tapered_cylinder(f"lower_leg_{side}_proxy", (sx, 0, (Z_ANKLE + Z_KNEE) / 2),
                              radius_bottom=0.05, radius_top=0.07, depth=Z_KNEE - Z_ANKLE)

    for side, sx in (("l", -LEG_X), ("r", LEG_X)):
        add_tapered_cylinder(f"upper_leg_{side}_proxy", (sx, 0, (Z_KNEE + Z_HIP) / 2),
                              radius_bottom=0.07, radius_top=0.09, depth=Z_HIP - Z_KNEE)

    add_pelvis("pelvis_proxy", (0, 0, (Z_HIP + Z_PELVIS_TOP) / 2),
               radius_bottom=0.11, radius_top=0.17, depth=Z_PELVIS_TOP - Z_HIP)

    add_tapered_cylinder("waist_proxy", (0, 0, (Z_PELVIS_TOP + Z_WAIST) / 2),
                          radius_bottom=0.15, radius_top=0.14, depth=Z_WAIST - Z_PELVIS_TOP, vertices=20)
    add_tapered_cylinder("chest_proxy", (0, 0, (Z_WAIST + Z_SHOULDER) / 2),
                          radius_bottom=0.14, radius_top=0.23, depth=Z_SHOULDER - Z_WAIST, vertices=20)

    add_tapered_cylinder("neck_proxy", (0, 0, (Z_SHOULDER + Z_NECK_TOP) / 2),
                          radius_bottom=0.05, radius_top=0.045, depth=Z_NECK_TOP - Z_SHOULDER)

    head_radius = (Z_HEAD_TOP - Z_NECK_TOP) / 2
    add_sphere("head_proxy", (0, 0, Z_NECK_TOP + head_radius), head_radius)

    for side, sx in (("l", -ARM_X), ("r", ARM_X)):
        add_tapered_cylinder(f"upper_arm_{side}_proxy", (sx, 0, (Z_ELBOW + Z_SHOULDER) / 2),
                              radius_bottom=0.045, radius_top=0.06, depth=Z_SHOULDER - Z_ELBOW)
        add_tapered_cylinder(f"lower_arm_{side}_proxy", (sx, 0, (Z_WRIST + Z_ELBOW) / 2),
                              radius_bottom=0.035, radius_top=0.045, depth=Z_ELBOW - Z_WRIST)
        add_cube(f"hand_{side}_proxy", (sx, 0, Z_WRIST - 0.09), (0.08, 0.05, 0.18))


def main() -> None:
    if "--" not in sys.argv:
        raise RuntimeError("Expected output stem after --")
    out_stem = Path(sys.argv[sys.argv.index("--") + 1])
    out_stem.parent.mkdir(parents=True, exist_ok=True)
    clear_scene()
    build_character()
    bpy.ops.wm.save_as_mainfile(filepath=str(out_stem.with_suffix(".blend")))
    print(f"Saved: {out_stem.with_suffix('.blend')}")


if __name__ == "__main__":
    main()
