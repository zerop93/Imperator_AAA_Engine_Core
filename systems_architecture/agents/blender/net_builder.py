from __future__ import annotations
import math
import sys
from pathlib import Path
import bpy

# Dimensions authored directly in meters. A real retiarius casting net
# (rete) is roughly circular in use, but for a blockout proxy a flat
# square/diamond lattice is a reasonable simplification -- actual rope
# draping/simulation is a later pipeline stage (Simulation) that doesn't
# exist yet.


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()


def add_rope(name: str, location: tuple[float, float, float], length: float, radius: float, axis: str) -> None:
    """A thin cylinder standing in for a rope strand. Blender's cylinder
    primitive is Z-aligned by default; axis='X'/'Y' rotates it to lie flat
    along that axis instead."""
    bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=radius, depth=length, location=location)
    obj = bpy.context.object
    obj.name = name
    if axis == "X":
        obj.rotation_euler = (0, math.radians(90), 0)
    elif axis == "Y":
        obj.rotation_euler = (math.radians(90), 0, 0)
    # axis == "Z" needs no rotation -- default orientation.


def add_weight(name: str, location: tuple[float, float, float], radius: float) -> None:
    bpy.ops.mesh.primitive_uv_sphere_add(radius=radius, location=location, segments=8, ring_count=6)
    obj = bpy.context.object
    obj.name = name


def build_net() -> None:
    grid_size = 2.4       # overall span, meters
    divisions = 5          # strands per axis
    rope_radius = 0.015
    weight_radius = 0.04
    spacing = grid_size / (divisions - 1)
    half = grid_size / 2

    for i in range(divisions):
        y = -half + i * spacing
        add_rope(f"net_strand_h_{i}_proxy", (0, y, 0), grid_size, rope_radius, axis="X")

    for i in range(divisions):
        x = -half + i * spacing
        add_rope(f"net_strand_v_{i}_proxy", (x, 0, 0), grid_size, rope_radius, axis="Y")

    corners = [(-half, -half), (-half, half), (half, -half), (half, half)]
    for idx, (cx, cy) in enumerate(corners):
        add_weight(f"net_weight_{idx}_proxy", (cx, cy, 0), weight_radius)
    # 5 + 5 strands + 4 corner weights = 14 objects total, all low-poly
    # (8-sided cylinders, low-subdivision spheres) -- a recognizable net
    # silhouette without modeling actual rope weave.


def main() -> None:
    if "--" not in sys.argv:
        raise RuntimeError("Expected output stem after --")
    out_stem = Path(sys.argv[sys.argv.index("--") + 1])
    out_stem.parent.mkdir(parents=True, exist_ok=True)
    clear_scene()
    build_net()
    bpy.ops.wm.save_as_mainfile(filepath=str(out_stem.with_suffix(".blend")))
    print(f"Saved: {out_stem.with_suffix('.blend')}")
    # Export no longer happens here -- see export_builder.py.


if __name__ == "__main__":
    main()

