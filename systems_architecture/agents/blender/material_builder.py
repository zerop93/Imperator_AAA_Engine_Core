"""Headless Blender material builder.

Opens an existing .blend (the asset's current state, after mesh_lane and
assembly_lane), creates a Principled BSDF material per spec and assigns it
to the named object, then saves the result back to the same file.

Each spec can supply real texture maps, flat placeholder values, or both --
a texture always takes priority over a flat value for the same channel,
so real textures can be dropped in later without changing the schema:
    {
        "object_name": "<name of an existing mesh object in the base file>",
        "material_name": "<name for the new Blender material>",
        "albedo": "<optional path to a base color texture>",
        "normal": "<optional path to a normal map texture>",
        "roughness": "<optional path to a roughness texture>",
        "metallic": "<optional path to a metallic texture>",
        "base_color": "<optional [r, g, b] floats 0-1 -- flat base color, used if no albedo texture>",
        "roughness_value": "<optional float 0-1 -- flat roughness, used if no roughness texture>",
        "metallic_value": "<optional float 0-1 -- flat metallic, used if no metallic texture>"
    }
At least one of the seven fields above must be given per entry. Any single
texture map that fails to load (missing file, bad path) is recorded as a
failure but the other maps/values for that same material still get
applied -- the file is saved with whatever succeeded. A material spec whose
object_name isn't found (or isn't a mesh) is also a failure.

Existing material slots on the target object are cleared before the new
material is assigned, so rerunning this script for the same asset doesn't
stack duplicate slots.

Usage (matches blender_ticket_pipeline.py's invocation pattern):
    blender.exe --background --python material_builder.py -- <asset_blend_path> <materials_json_path> <report_json_path>

Writes a report JSON:
    {"materials_requested": N, "materials_succeeded": N,
     "failures": [{"object_name": ..., "map_type": ... | null, "reason": ...}, ...]}

NOTE: this must run through Blender's own Python -- bpy isn't a normal pip
package -- which is why the pipeline invokes it as a second headless
Blender subprocess rather than importing it directly.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import bpy

MAP_TYPES = ("albedo", "normal", "roughness", "metallic")
VALUE_TYPES = ("base_color", "roughness_value", "metallic_value")


def load_image(path: str):
    if not Path(path).exists():
        raise FileNotFoundError(f"Texture file not found: {path}")
    return bpy.data.images.load(path, check_existing=True)


def apply_flat_values(bsdf, spec: dict) -> None:
    """Sets Principled BSDF input defaults directly from flat spec values.
    A texture node linked to the same input later will simply override
    this default -- Blender doesn't need these unset first."""
    base_color = spec.get("base_color")
    if base_color is not None:
        r, g, b = base_color
        bsdf.inputs["Base Color"].default_value = (r, g, b, 1.0)

    roughness_value = spec.get("roughness_value")
    if roughness_value is not None:
        bsdf.inputs["Roughness"].default_value = roughness_value

    metallic_value = spec.get("metallic_value")
    if metallic_value is not None:
        bsdf.inputs["Metallic"].default_value = metallic_value


def add_texture_node(nodes, links, bsdf, spec: dict, map_type: str, object_name: str, y_offset: float, failures: list) -> None:
    path = spec.get(map_type)
    if not path:
        return
    try:
        image = load_image(path)
    except Exception as exc:
        failures.append({"object_name": object_name, "map_type": map_type, "reason": str(exc)})
        return

    tex_node = nodes.new("ShaderNodeTexImage")
    tex_node.image = image
    tex_node.location = (bsdf.location.x - 600, bsdf.location.y + y_offset)

    if map_type == "albedo":
        image.colorspace_settings.name = "sRGB"
        links.new(tex_node.outputs["Color"], bsdf.inputs["Base Color"])
    elif map_type == "roughness":
        image.colorspace_settings.name = "Non-Color"
        links.new(tex_node.outputs["Color"], bsdf.inputs["Roughness"])
    elif map_type == "metallic":
        image.colorspace_settings.name = "Non-Color"
        links.new(tex_node.outputs["Color"], bsdf.inputs["Metallic"])
    elif map_type == "normal":
        image.colorspace_settings.name = "Non-Color"
        normal_map_node = nodes.new("ShaderNodeNormalMap")
        normal_map_node.location = (bsdf.location.x - 300, bsdf.location.y + y_offset)
        links.new(tex_node.outputs["Color"], normal_map_node.inputs["Color"])
        links.new(normal_map_node.outputs["Normal"], bsdf.inputs["Normal"])


def build_material(material_name: str, spec: dict, object_name: str, failures: list):
    material = bpy.data.materials.new(name=material_name)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    bsdf = nodes.get("Principled BSDF")

    apply_flat_values(bsdf, spec)

    for i, map_type in enumerate(MAP_TYPES):
        add_texture_node(nodes, links, bsdf, spec, map_type, object_name, i * 250, failures)

    uv_scale = spec.get("uv_scale")
    if uv_scale:
        tex_nodes = [n for n in nodes if n.bl_idname == "ShaderNodeTexImage"]
        if tex_nodes:
            coord_node = nodes.new("ShaderNodeTexCoord")
            mapping_node = nodes.new("ShaderNodeMapping")
            mapping_node.inputs["Scale"].default_value = (uv_scale, uv_scale, 1.0)
            coord_node.location = (bsdf.location.x - 1100, bsdf.location.y)
            mapping_node.location = (bsdf.location.x - 900, bsdf.location.y)
            links.new(coord_node.outputs["UV"], mapping_node.inputs["Vector"])
            for tn in tex_nodes:
                links.new(mapping_node.outputs["Vector"], tn.inputs["Vector"])

    return material


def run_materials(asset_blend_path: str, specs: list) -> dict:
    bpy.ops.wm.open_mainfile(filepath=asset_blend_path)

    failures = []
    succeeded = 0

    for spec in specs:
        object_name = spec.get("object_name")
        material_name = spec.get("material_name") or (f"{object_name}_material" if object_name else "material")
        try:
            if not object_name:
                raise ValueError("material spec is missing 'object_name'")
            obj = bpy.data.objects.get(object_name)
            if obj is None:
                raise ValueError(f"Object {object_name!r} not found in base file")
            if obj.type != "MESH":
                raise ValueError(f"Object {object_name!r} is not a mesh (type={obj.type})")
            has_map = any(spec.get(m) for m in MAP_TYPES)
            has_value = any(spec.get(v) is not None for v in VALUE_TYPES)
            if not has_map and not has_value:
                raise ValueError(
                    "no texture maps or flat values given (need at least one of "
                    "albedo/normal/roughness/metallic/base_color/roughness_value/metallic_value)"
                )

            material = build_material(material_name, spec, object_name, failures)

            obj.data.materials.clear()
            obj.data.materials.append(material)
            succeeded += 1
        except Exception as exc:
            failures.append({"object_name": object_name, "map_type": None, "reason": str(exc)})

    bpy.ops.wm.save_mainfile(filepath=asset_blend_path)

    return {
        "materials_requested": len(specs),
        "materials_succeeded": succeeded,
        "failures": failures,
    }


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:]
    asset_blend_path, materials_json_path, report_json_path = argv[0], argv[1], argv[2]
    specs = json.loads(open(materials_json_path, encoding="utf-8").read())
    report = run_materials(asset_blend_path, specs)
    with open(report_json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"wrote {report_json_path}")
