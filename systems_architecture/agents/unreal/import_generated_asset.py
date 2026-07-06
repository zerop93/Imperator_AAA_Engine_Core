"""Unreal Editor asset import script.

Reads a job request JSON describing what to import and how, imports it via
Unreal's AssetImportTask API, and writes a job result JSON. Paths to the
request/result files come from environment variables (IMPORT_JOB_REQUEST /
IMPORT_JOB_RESULT) rather than command-line arguments, since Unreal's
-ExecutePythonScript doesn't offer a clean way to pass positional args into
the script itself -- UnrealAgent.run_script() sets these before launching
UnrealEditor-Cmd.exe.

Job request JSON:
    {
        "source_path": "<path to .fbx, .glb, or .gltf to import>",
        "destination_path": "<Unreal content path, e.g. /Game/Generated/arena_proxy_oval>",
        "import_as_skeletal": true | false
    }

Writes a job result JSON:
    {"success": bool, "imported_assets": [...], "error": str | null}

NOTE ON CONFIDENCE: the FBX path below mirrors this project's original,
manually-verified import script closely -- unreal.FbxImportUI is a long
stable, well-documented API. The glTF path is a best-effort guess at
Unreal's glTF import API, which has changed shape across UE versions (a
standalone glTF plugin vs. the newer Interchange pipeline) -- treat any
glTF-specific failure here as a likely API mismatch with this project's
specific UE 5.8 plugin configuration, not necessarily a logic bug.

This must run inside Unreal Editor's own Python environment (the `unreal`
module only exists there) -- it cannot be run with a normal Python
interpreter.
"""
import json
import os

import unreal


def import_fbx(source_path: str, destination_path: str, import_as_skeletal: bool):
    task = unreal.AssetImportTask()
    task.filename = source_path
    task.destination_path = destination_path
    task.automated = True
    task.save = True
    task.replace_existing = True

    options = unreal.FbxImportUI()
    options.import_mesh = True
    options.import_as_skeletal = import_as_skeletal
    options.import_materials = True
    options.import_textures = True
    task.options = options

    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    return task


def import_gltf(source_path: str, destination_path: str, import_as_skeletal: bool):
    # Best-effort: UE's glTF import API has changed across versions. This
    # tries the standalone glTF importer options class if present; if your
    # project uses the newer Interchange pipeline instead, this branch will
    # likely need adjusting once you see what actually fails.
    task = unreal.AssetImportTask()
    task.filename = source_path
    task.destination_path = destination_path
    task.automated = True
    task.save = True
    task.replace_existing = True

    if hasattr(unreal, "GLTFImportOptions"):
        options = unreal.GLTFImportOptions()
        task.options = options

    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    return task


def main() -> None:
    request_path = os.environ["IMPORT_JOB_REQUEST"]
    result_path = os.environ["IMPORT_JOB_RESULT"]

    with open(request_path, "r", encoding="utf-8") as f:
        request = json.load(f)

    source_path = request["source_path"]
    destination_path = request["destination_path"]
    import_as_skeletal = request.get("import_as_skeletal", False)

    result = {"success": False, "imported_assets": [], "error": None}

    try:
        is_gltf = source_path.lower().endswith((".glb", ".gltf"))
        task = import_gltf(source_path, destination_path, import_as_skeletal) if is_gltf else \
            import_fbx(source_path, destination_path, import_as_skeletal)

        unreal.EditorAssetLibrary.save_directory(destination_path)

        imported_paths = list(task.get_editor_property("imported_object_paths"))
        result["success"] = True
        result["imported_assets"] = imported_paths
        print(f"Imported {len(imported_paths)} asset(s) from {source_path} to {destination_path}")
    except Exception as exc:
        result["error"] = str(exc)
        print(f"Import failed: {exc}")

    with open(result_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)


main()
