import json
import time
import subprocess
from pathlib import Path
from datetime import datetime

ROOT = Path(r"C:\Users\giggl\Desktop\Project_Gladiator")

INCOMING_ART = ROOT / "incoming_art"
INCOMING_DESIGN = ROOT / "incoming_design"
MANIFEST = ROOT / "manifest" / "game_balance_manifest.json"
LOGS = ROOT / "logs"
REPORTS = ROOT / "reports"

OLLAMA_MODEL = "qwen2.5:14b"

def log(msg):
    LOGS.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{stamp}] {msg}"
    print(line, flush=True)
    with open(LOGS / "daemon.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")

def ask_ollama(prompt):
    result = subprocess.run(
        ["ollama", "run", OLLAMA_MODEL, prompt],
        capture_output=True,
        text=True,
        timeout=180
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr)
    return result.stdout.strip()

def load_manifest():
    MANIFEST.parent.mkdir(exist_ok=True)
    if not MANIFEST.exists():
        MANIFEST.write_text(json.dumps({
            "project": "Project_Gladiator",
            "version": "0.1.0",
            "rules": {},
            "assets": [],
            "processed_files": []
        }, indent=2), encoding="utf-8")
    return json.loads(MANIFEST.read_text(encoding="utf-8"))

def save_manifest(data):
    MANIFEST.write_text(json.dumps(data, indent=2), encoding="utf-8")

def process_design_file(path, manifest):
    log(f"Found design file: {path.name}")
    text = path.read_text(encoding="utf-8", errors="ignore")

    prompt = f"""
Return strict JSON only.

Schema:
{{
  "type": "design_rule_or_asset",
  "name": "short_name",
  "category": "armor|weapon|arena|movement|combat|economy|unknown",
  "summary": "one sentence",
  "manifest_updates": {{}},
  "blender_tasks": [],
  "unreal_tasks": [],
  "risk_flags": []
}}

Design note:
{text}
"""

    response = ask_ollama(prompt)
    out_path = REPORTS / f"{path.stem}_ollama.json"
    REPORTS.mkdir(exist_ok=True)
    out_path.write_text(response, encoding="utf-8")

    manifest["processed_files"].append(str(path))
    log(f"Processed design file: {path.name}")
    log(f"Wrote report: {out_path}")

def process_art_file(path, manifest):
    log(f"Found art file: {path.name}")

    task = {
        "asset_name": path.stem,
        "source_file": str(path),
        "task": "create_low_poly_reference_blockout",
        "target_exports": [
            str(ROOT / "exported_assets" / f"{path.stem}.fbx")
        ]
    }

    task_path = ROOT / "generated_blender" / f"{path.stem}_task.json"
    task_path.parent.mkdir(exist_ok=True)
    task_path.write_text(json.dumps(task, indent=2), encoding="utf-8")

    manifest["assets"].append(task)
    manifest["processed_files"].append(str(path))
    log(f"Wrote Blender task: {task_path}")

def scan_once():
    manifest = load_manifest()
    processed = set(manifest.get("processed_files", []))

    for path in INCOMING_DESIGN.glob("*"):
        if path.is_file() and str(path) not in processed:
            process_design_file(path, manifest)

    for path in INCOMING_ART.glob("*"):
        if path.is_file() and str(path) not in processed:
            process_art_file(path, manifest)

    save_manifest(manifest)

def main():
    for folder in [INCOMING_ART, INCOMING_DESIGN, LOGS, REPORTS]:
        folder.mkdir(exist_ok=True)

    log("Project Gladiator daemon started.")
    log(f"Root: {ROOT}")
    log(f"Ollama model: {OLLAMA_MODEL}")

    while True:
        try:
            scan_once()
        except Exception as e:
            log(f"ERROR: {repr(e)}")
        time.sleep(5)

if __name__ == "__main__":
    main()
