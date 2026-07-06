from __future__ import annotations
import math
import sys
from pathlib import Path
import bpy

# Dimensions authored directly in meters, same convention as
# column_builder.py -- 1 Blender unit = 1 meter, no conversion needed.


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()


def add_cylinder(
    name: str,
    location: tuple[float, float, float],
    radius: float,
    depth: float,
    vertices: int = 12,
) -> None:
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, location=location)
    obj = bpy.context.object
    obj.name = name


def add_cone(
    name: str,
    location: tuple[float, float, float],
    radius: float,
    depth: float,
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0),
    vertices: int = 8,
) -> None:
    bpy.ops.mesh.primitive_cone_add(
        vertices=vertices, radius1=radius, radius2=0.0, depth=depth, location=location,
    )
    obj = bpy.context.object
    obj.name = name
    obj.rotation_euler = rotation


def build_trident() -> None:
    # A real retiarius trident (fuscina) runs roughly 2-2.2m overall, with
    # three tines arranged in a single plane (like a pitchfork), not
    # radially around the shaft -- the two outer prongs fan outward in the
    # X-Z plane here, center prong stays straight.
    shaft_length = 1.8
    shaft_radius = 0.02
    add_cylinder("trident_shaft_proxy", (0, 0, shaft_length / 2), shaft_radius, shaft_length)

    socket_height = 0.06
    socket_z = shaft_length + socket_height / 2
    add_cylinder("trident_socket_proxy", (0, 0, socket_z), shaft_radius * 1.8, socket_height)

    prong_length = 0.35
    prong_radius = 0.015
    prong_base_z = shaft_length + socket_height
    prong_angle = math.radians(20)
    prong_offset_x = 0.12

    add_cone(
        "trident_prong_center_proxy",
        (0, 0, prong_base_z + prong_length / 2),
        prong_radius, prong_length,
    )
    add_cone(
        "trident_prong_left_proxy",
        (-prong_offset_x, 0, prong_base_z + prong_length / 2 * 0.95),
        prong_radius, prong_length,
        rotation=(0, -prong_angle, 0),
    )
    add_cone(
        "trident_prong_right_proxy",
        (prong_offset_x, 0, prong_base_z + prong_length / 2 * 0.95),
        prong_radius, prong_length,
        rotation=(0, prong_angle, 0),
    )
    # Total overall length: ~1.8 + 0.06 + 0.35 = ~2.21m -- matches the
    # real-world proportion this is meant to approximate.


def main() -> None:
    if "--" not in sys.argv:
        raise RuntimeError("Expected output stem after --")
    out_stem = Path(sys.argv[sys.argv.index("--") + 1])
    out_stem.parent.mkdir(parents=True, exist_ok=True)
    clear_scene()
    build_trident()
    bpy.ops.wm.save_as_mainfile(filepath=str(out_stem.with_suffix(".blend")))
    print(f"Saved: {out_stem.with_suffix('.blend')}")
    # Export no longer happens here -- see export_builder.py.


if __name__ == "__main__":
    main()

