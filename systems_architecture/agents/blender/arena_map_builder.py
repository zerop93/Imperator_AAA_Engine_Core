from __future__ import annotations
import sys
from pathlib import Path
import bpy

# arena_map_builder.py's numbers below are all authored in Unreal-style
# centimeters (see the original "# Unreal scale: centimeters" comment) --
# but Blender's primitive_*_add operators treat bare numbers as raw Blender
# units, and this scene's default unit system is 1 Blender unit = 1 meter.
# That mismatch was making everything build 100x too large (e.g. a "1650"
# meant to be 16.5m was becoming a 1650m radius).
#
# Fix: convert cm -> Blender units (meters) once, inside the two geometry
# helpers below, so every call site keeps using its existing centimeter
# numbers unchanged. Only length-like values (location, radius, depth, and
# cube scale, since primitive_cube_add(size=1) makes obj.scale a literal
# world-space dimension) go through this conversion. The anisotropic
# obj.scale.x / obj.scale.y tweaks applied after creation elsewhere in this
# file (1.45, 0.9, 1.35, 0.8, etc.) are unitless stretch ratios, not
# lengths -- they are deliberately left untouched.
CM_TO_BU = 0.01


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()


def add_cube(name: str, location: tuple[float, float, float], scale: tuple[float, float, float]) -> None:
    bpy.ops.mesh.primitive_cube_add(
        size=1,
        location=tuple(v * CM_TO_BU for v in location),
    )
    obj = bpy.context.object
    obj.name = name
    obj.scale = tuple(v * CM_TO_BU for v in scale)


def add_cylinder(
    name: str,
    location: tuple[float, float, float],
    radius: float,
    depth: float,
    vertices: int = 96,
) -> None:
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=vertices,
        radius=radius * CM_TO_BU,
        depth=depth * CM_TO_BU,
        location=tuple(v * CM_TO_BU for v in location),
    )
    obj = bpy.context.object
    obj.name = name


def build_arena() -> None:
    # Unreal scale: centimeters (see CM_TO_BU above -- these numbers are
    # unchanged from the original script; only the helpers changed).
    add_cylinder("arena_floor_oval_proxy", (0, 0, 0), 1500, 20)
    bpy.context.object.scale.x = 1.45
    bpy.context.object.scale.y = 0.9

    add_cylinder("outer_wall_proxy", (0, 0, 160), 1650, 320)
    bpy.context.object.scale.x = 1.45
    bpy.context.object.scale.y = 0.9

    add_cylinder("inner_combat_ring_marker", (0, 0, 25), 950, 10)
    bpy.context.object.scale.x = 1.35
    bpy.context.object.scale.y = 0.8

    # Gates
    add_cube("north_gate_proxy", (0, 1350, 120), (180, 60, 120))
    add_cube("south_gate_proxy", (0, -1350, 120), (180, 60, 120))

    # Seating blocks
    add_cube("west_stands_proxy", (-1700, 0, 240), (160, 1100, 220))
    add_cube("east_stands_proxy", (1700, 0, 240), (160, 1100, 220))

    # Throne / viewing box
    add_cube("imperial_viewing_box_proxy", (0, -1650, 300), (350, 120, 180))

    # Central obstacle
    add_cube("central_spina_proxy", (0, 0, 45), (500, 60, 40))

    # Nav/collision markers
    add_cube("navmesh_bounds_proxy", (0, 0, 100), (2100, 1500, 200))


def main() -> None:
    if "--" not in sys.argv:
        raise RuntimeError("Expected output stem after --")
    out_stem = Path(sys.argv[sys.argv.index("--") + 1])
    out_stem.parent.mkdir(parents=True, exist_ok=True)
    clear_scene()
    build_arena()
    bpy.ops.wm.save_as_mainfile(filepath=str(out_stem.with_suffix(".blend")))
    bpy.ops.export_scene.fbx(filepath=str(out_stem.with_suffix(".fbx")))
    bpy.ops.export_scene.gltf(filepath=str(out_stem.with_suffix(".glb")), export_format="GLB")
    print(f"Saved: {out_stem.with_suffix('.blend')}")
    print(f"Exported: {out_stem.with_suffix('.fbx')}")
    print(f"Exported: {out_stem.with_suffix('.glb')}")


if __name__ == "__main__":
    main()
