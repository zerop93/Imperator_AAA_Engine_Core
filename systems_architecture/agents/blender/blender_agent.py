from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]

ART_DROP = ROOT / "Imperator_Art_Drop"
PROJECT = ROOT / "projects" / "Project_Gladiator"

GENERATED_MODELS = PROJECT / "generated_models"
GENERATED_FBX = PROJECT / "generated_fbx"
GENERATED_GLB = PROJECT / "generated_glb"
GENERATED_RECEIPTS = PROJECT / "generated_receipts"

SUPPORTED_IMAGES = {".jpg", ".jpeg", ".png", ".webp"}


def find_art_files() -> list[Path]:
    if not ART_DROP.exists():
        return []

    return [
        path
        for path in sorted(ART_DROP.iterdir())
        if path.is_file() and path.suffix.lower() in SUPPORTED_IMAGES
    ]


def classify_asset(path: Path) -> str:
    name = path.stem.lower()

    if "arena" in name or "map" in name:
        return "arena_proxy"
    if "shield" in name:
        return "shield_proxy"
    if "helmet" in name or "helm" in name:
        return "helmet_proxy"
    if "gladiator" in name or "character" in name or "warrior" in name:
        return "character_proxy"

    return "concept_proxy"


def build_asset_spec(path: Path) -> dict:
    asset_type = classify_asset(path)
    asset_name = path.stem.lower().replace(" ", "_").replace("-", "_")

    return {
        "asset_name": asset_name,
        "asset_type": asset_type,
        "source_image": str(path),
        "target_project": "Project_Gladiator",
        "quality": "proxy",
        "scale": "unreal_centimeters",
        "exports": {
            "blend": str(GENERATED_MODELS / f"{asset_name}.blend"),
            "fbx": str(GENERATED_FBX / f"{asset_name}.fbx"),
            "glb": str(GENERATED_GLB / f"{asset_name}.glb"),
        },
        "defaults": {
            "character_height_cm": 183,
            "collision": "simple",
            "materials": "placeholder",
            "lod": "lod0_proxy",
        },
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }


def write_receipt(spec: dict) -> Path:
    GENERATED_RECEIPTS.mkdir(parents=True, exist_ok=True)
    path = GENERATED_RECEIPTS / f"{spec['asset_name']}_receipt.json"

    receipt = {
        "status": "spec_created",
        "agent": "blender",
        "spec": spec,
        "next_step": "headless_blender_generation",
    }

    path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    return path


def run() -> None:
    for directory in [GENERATED_MODELS, GENERATED_FBX, GENERATED_GLB, GENERATED_RECEIPTS]:
        directory.mkdir(parents=True, exist_ok=True)

    art_files = find_art_files()

    print(f"Found {len(art_files)} art file(s).")

    if not art_files:
        print(f"Drop images into: {ART_DROP}")
        return

    for art_file in art_files:
        spec = build_asset_spec(art_file)
        receipt_path = write_receipt(spec)
        print(f"Created spec receipt: {receipt_path}")


if __name__ == "__main__":
    run()
