from __future__ import annotations
import sys
from pathlib import Path
import bpy

# Unlike arena_map_builder.py, dimensions here are authored directly in
# meters -- Blender's default (1 unit = 1 meter), no conversion needed.
# Stating the convention plainly per-script is cheaper than a shared
# conversion constant that's easy to misapply when reading a script in
# isolation (that mismatch is exactly what caused the arena's 100x-oversized
# bug earlier in this project).


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()


def add_cube(name: str, location: tuple[float, float, float], scale: tuple[float, float, float]) -> None:
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale


def add_cylinder(
    name: str,
    location: tuple[float, float, float],
    radius: float,
    depth: float,
    vertices: int = 24,
) -> None:
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, location=location)
    obj = bpy.context.object
    obj.name = name


def build_column() -> None:
    # Simple classical-column proxy: base plinth, shaft, flared capital,
    # square abacus on top. No fluting/carving detail yet -- that's a
    # High Poly Modeling / Sculpting stage concern, not Blockout's job.
    base_height = 0.3
    shaft_height = 3.2
    capital_height = 0.3
    abacus_height = 0.1

    add_cube("column_base_proxy", (0, 0, base_height / 2), (0.6, 0.6, base_height))

    shaft_z = base_height + shaft_height / 2
    add_cylinder("column_shaft_proxy", (0, 0, shaft_z), 0.25, shaft_height)

    capital_z = base_height + shaft_height + capital_height / 2
    add_cylinder("column_capital_proxy", (0, 0, capital_z), 0.35, capital_height)

    abacus_z = base_height + shaft_height + capital_height + abacus_height / 2
    add_cube("column_abacus_proxy", (0, 0, abacus_z), (0.55, 0.55, abacus_height))
    # Total height: 0.3 + 3.2 + 0.3 + 0.1 = 3.9m -- a plausible real-world
    # classical column proportion.


def main() -> None:
    if "--" not in sys.argv:
        raise RuntimeError("Expected output stem after --")
    out_stem = Path(sys.argv[sys.argv.index("--") + 1])
    out_stem.parent.mkdir(parents=True, exist_ok=True)
    clear_scene()
    build_column()
    bpy.ops.wm.save_as_mainfile(filepath=str(out_stem.with_suffix(".blend")))
    print(f"Saved: {out_stem.with_suffix('.blend')}")
    # Export no longer happens here -- see export_builder.py.


if __name__ == "__main__":
    main()

