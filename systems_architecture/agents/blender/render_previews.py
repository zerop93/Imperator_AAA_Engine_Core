from __future__ import annotations

import math
import sys
from pathlib import Path

import bpy


def render_view(name: str, location: tuple[float, float, float], rotation: tuple[float, float, float], out: Path) -> None:
    cam_data = bpy.data.cameras.new(f"camera_{name}")
    cam = bpy.data.objects.new(f"camera_{name}", cam_data)
    bpy.context.collection.objects.link(cam)

    cam.location = location
    cam.rotation_euler = rotation
    cam_data.lens = 28
    bpy.context.scene.camera = cam

    bpy.context.scene.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)


def main() -> None:
    if "--" not in sys.argv:
        raise RuntimeError("Usage: blender --background file.blend --python render_previews.py -- output_dir asset_name")

    i = sys.argv.index("--")
    out_dir = Path(sys.argv[i + 1])
    asset_name = sys.argv[i + 2]
    out_dir.mkdir(parents=True, exist_ok=True)

    bpy.context.scene.render.resolution_x = 1280
    bpy.context.scene.render.resolution_y = 720

    render_view("front", (0, -4200, 900), (math.radians(78), 0, 0), out_dir / f"{asset_name}_front.png")
    render_view("side", (4200, 0, 900), (math.radians(78), 0, math.radians(90)), out_dir / f"{asset_name}_side.png")
    render_view("top", (0, 0, 5200), (0, 0, 0), out_dir / f"{asset_name}_top.png")
    render_view("perspective", (3200, -4200, 2600), (math.radians(60), 0, math.radians(38)), out_dir / f"{asset_name}_perspective.png")


if __name__ == "__main__":
    main()
