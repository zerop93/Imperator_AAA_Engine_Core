from __future__ import annotations

import argparse
import base64
import json
import logging
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
PROJECT = ROOT / "projects" / "Project_Gladiator"
TICKETS = PROJECT / "generated_tickets"
LANE_LOGS = PROJECT / "generated_lane_logs"
RECEIPTS = PROJECT / "generated_receipts"
BLENDER_AGENTS_DIR = ROOT / "systems_architecture" / "agents" / "blender"
UNREAL_AGENTS_DIR = ROOT / "systems_architecture" / "agents" / "unreal"
SANDBOX_AGENTS_DIR = ROOT / "systems_architecture" / "agents" / "sandbox"

SANDBOX_BLENDER_EXE = str(SANDBOX_AGENTS_DIR / "sandbox_blender.py")
SANDBOX_UNREAL_EDITOR_EXE = str(SANDBOX_AGENTS_DIR / "sandbox_unreal_editor.py")
SANDBOX_OLLAMA_API_URL = "http://localhost:11500/api/generate"
SANDBOX_UPROJECT_PATH = "sandbox.uproject"

DEFAULT_UNREAL_EDITOR_EXE = r"C:\Program Files\Epic Games\UE_5.8\Engine\Binaries\Win64\UnrealEditor-Cmd.exe"
DEFAULT_UPROJECT_PATH = str(PROJECT / "Project_Gladiator 5.8" / "Project_Gladiator.uproject")
UNREAL_IMPORT_SCRIPT = "import_generated_asset.py"
LEVEL_BUILDER_SCRIPT = "level_builder.py"

STATUS_COMPLETE = "complete"
STATUS_FAILED = "failed"
STATUS_NOT_YET_IMPLEMENTED = "not_yet_implemented"

ASSET_TYPE_BUILDER_SCRIPTS: dict[str, str] = {
    "arena_proxy": "arena_map_builder.py",
    "decorative_column": "column_builder.py",
    "trident": "trident_builder.py",
    "throwing_net": "net_builder.py",
    "gladiator_character": "character_builder.py",
}

DEFAULT_BLENDER_EXE = r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe"

MESH_INSPECTOR_SCRIPT = "mesh_inspector.py"
ASSEMBLY_BUILDER_SCRIPT = "assembly_builder.py"
MATERIAL_BUILDER_SCRIPT = "material_builder.py"

MATERIAL_PRESETS: dict[str, dict[str, Any]] = {
    "oak":         {"base_color": [0.45, 0.32, 0.18], "roughness_value": 0.6},
    "bronze":      {"base_color": [0.55, 0.35, 0.15], "roughness_value": 0.3, "metallic_value": 1.0},
    "iron":        {"base_color": [0.35, 0.35, 0.37], "roughness_value": 0.5, "metallic_value": 1.0},
    "steel":       {"base_color": [0.55, 0.56, 0.58], "roughness_value": 0.25, "metallic_value": 1.0},
    "gold":        {"base_color": [0.83, 0.68, 0.21], "roughness_value": 0.25, "metallic_value": 1.0},
    "hemp":        {"base_color": [0.72, 0.65, 0.45], "roughness_value": 0.85},
    "linen":       {"base_color": [0.85, 0.82, 0.72], "roughness_value": 0.75},
    "cotton":      {"base_color": [0.90, 0.90, 0.87], "roughness_value": 0.70},
    "pig_leather": {"base_color": [0.55, 0.35, 0.25], "roughness_value": 0.55},
    "cow_leather": {"base_color": [0.35, 0.20, 0.12], "roughness_value": 0.50},
    "stone":       {"base_color": [0.50, 0.50, 0.50], "roughness_value": 0.80},
    "marble":      {"base_color": [0.85, 0.82, 0.75], "roughness_value": 0.35},
    "sand":        {"base_color": [0.76, 0.70, 0.50], "roughness_value": 0.90},
}


def resolve_material_preset(spec: dict[str, Any]) -> dict[str, Any]:
    preset_name = spec.get("preset")
    if not preset_name:
        return spec
    merged = dict(MATERIAL_PRESETS.get(preset_name, {}))
    merged["material_name"] = preset_name
    merged.update({k: v for k, v in spec.items() if k != "preset"})
    return merged

LIGHTING_BUILDER_SCRIPT = "lighting_builder.py"
CAMERA_PREVIEW_BUILDER_SCRIPT = "camera_preview_builder.py"
QA_BUILDER_SCRIPT = "qa_builder.py"

# export_lane now performs the actual export (see ExportLane's docstring
# for why), and rigging_lane adds an armature + auto-weights for character
# assets that request it.
EXPORT_BUILDER_SCRIPT = "export_builder.py"
RIGGING_BUILDER_SCRIPT = "rigging_builder.py"

OLLAMA_API_URL = "http://localhost:11434/api/generate"
OLLAMA_VISION_MODEL = "llava:7b"
OLLAMA_TIMEOUT_SECONDS = 120

AI_QA_PROMPT = (
    "You are doing visual quality-assurance on a 3D game asset preview render. "
    "Look at the image and check for these specific problems:\n"
    "- Missing or obviously broken textures (blank pink/checkered/white surfaces where a real material should be)\n"
    "- Geometry that looks broken, missing, or floating disconnected from the rest of the model\n"
    "- Severely stretched, distorted, or misaligned textures\n"
    "- A render that is mostly black, blank, or otherwise clearly failed to render properly\n\n"
    "Respond with ONLY a JSON object in this exact form, no other text:\n"
    '{"pass": true or false, "issues": ["short description of each problem found, empty list if none"]}'
)

WORK_LANES = [
    "mesh_lane", "rigging_lane", "assembly_lane", "material_lane", "lighting_lane",
    "camera_preview_lane", "export_lane", "qa_lane", "ai_qa_lane", "unreal_import_lane",
    "level_lane",
]

ASSET_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_\-]+$")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("blender_ticket_pipeline")


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def validate_asset_name(asset_name: str) -> None:
    if not ASSET_NAME_PATTERN.match(asset_name):
        raise ValueError(
            f"asset_name {asset_name!r} must be alphanumeric plus '_'/'-' only (no path separators)."
        )


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


@dataclass
class Ticket:
    ticket_id: str
    asset_name: str
    asset_type: str
    project: str
    status: str
    created_at: str
    meaning: str
    deliverables: list[str]
    outputs: dict[str, str]
    request: dict[str, Any] = field(default_factory=dict)
    constraints: dict[str, Any] = field(default_factory=dict)
    acceptance_tests: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)
    sandbox: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LaneEvent:
    asset_name: str
    lane: str
    status: str
    completed_at: str
    exit_code: int | None = None
    detail: str | None = None
    metrics: dict[str, Any] | None = None


@dataclass
class LaneLog:
    ticket_id: str
    asset_name: str
    ticket: str
    lane_events: list[LaneEvent]
    meaning: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Receipt:
    receipt_id: str
    ticket_id: str
    asset_name: str
    status: str
    ticket: str
    lane_log: str
    completed_at: str
    meaning: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def create_ticket(
    asset_name: str,
    asset_type: str,
    request: dict[str, Any] | None = None,
    constraints: dict[str, Any] | None = None,
    acceptance_tests: list[str] | None = None,
    sandbox: bool = False,
) -> tuple[Ticket, Path]:
    ticket = Ticket(
        ticket_id=f"BLEND-{uuid.uuid4().hex[:8]}",
        asset_name=asset_name,
        asset_type=asset_type,
        project="Project_Gladiator",
        status="open",
        created_at=now(),
        meaning="Ticket is the work order. It is not proof of completion.",
        deliverables=["blend", "fbx", "glb", "preview_images", "qa_report", "receipt"],
        outputs={
            "blend": str(PROJECT / "generated_models" / f"{asset_name}.blend"),
            "fbx": str(PROJECT / "generated_models" / f"{asset_name}.fbx"),
            "glb": str(PROJECT / "generated_models" / f"{asset_name}.glb"),
            "previews": str(PROJECT / "generated_previews" / asset_name),
        },
        request=request or {},
        constraints=constraints or {},
        acceptance_tests=acceptance_tests or [],
        sandbox=sandbox,
    )
    if sandbox:
        ticket.notes.append(
            "SANDBOX RUN: Blender/Unreal/Ollama were all faked. This ticket's "
            "receipt does not represent real completed work."
        )
    path = TICKETS / f"{asset_name}_ticket.json"
    write_json(path, ticket.to_dict())
    log.info("Created ticket %s -> %s", ticket.ticket_id, path)
    return ticket, path


def save_ticket(ticket: Ticket, path: Path) -> None:
    write_json(path, ticket.to_dict())


class Lane:
    name: str = "unnamed_lane"
    TIMEOUT_SECONDS: int | None = None
    MAX_RETRIES: int | None = None

    def plan(self, ticket: Ticket) -> dict[str, Any]:
        return {}

    def execute(self, ticket: Ticket, plan: dict[str, Any]) -> dict[str, Any]:
        return {}

    def verify(self, ticket: Ticket, plan: dict[str, Any], execution: dict[str, Any]) -> LaneEvent:
        raise NotImplementedError

    def run(self, ticket: Ticket) -> LaneEvent:
        plan = self.plan(ticket)
        execution = self.execute(ticket, plan)
        event = self.verify(ticket, plan, execution)
        log.info("Lane %s for %s -> %s", self.name, ticket.asset_name, event.status)
        return event


class StubLane(Lane):
    def __init__(self, name: str):
        self.name = name

    def verify(self, ticket: Ticket, plan: dict[str, Any], execution: dict[str, Any]) -> LaneEvent:
        ticket.notes.append(f"{self.name}: not yet implemented, skipped.")
        return LaneEvent(
            asset_name=ticket.asset_name, lane=self.name, status=STATUS_NOT_YET_IMPLEMENTED,
            completed_at=now(), detail="No real implementation wired for this lane yet.",
        )


class BlenderAgent:
    def __init__(
        self, blender_exe: str, timeout_seconds: int = 1800,
        max_retries: int = 0, retry_backoff_seconds: float = 5.0,
    ):
        self.blender_exe = blender_exe
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds

    def run_script(
        self, script: Path, args: list[str],
        timeout_seconds: int | None = None, max_retries: int | None = None,
    ) -> dict[str, Any]:
        effective_timeout = self.timeout_seconds if timeout_seconds is None else timeout_seconds
        effective_retries = self.max_retries if max_retries is None else max_retries

        cmd = [self.blender_exe, "--background", "--python", str(script), "--", *args]
        env = os.environ.copy()
        env["TBB_MALLOC_DISABLE_REPLACEMENT"] = "1"

        attempt = 0
        while True:
            attempt += 1
            log.info("BlenderAgent running (attempt %d/%d): %s",
                      attempt, effective_retries + 1, " ".join(cmd))
            try:
                result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=effective_timeout)
            except FileNotFoundError:
                return {"ran": False, "returncode": None, "stdout_tail": "", "stderr_tail": "",
                         "reason": f"Blender executable not found: {self.blender_exe}", "attempts": attempt}
            except subprocess.TimeoutExpired:
                outcome = {"ran": False, "returncode": None, "stdout_tail": "", "stderr_tail": "",
                            "reason": f"Blender process timed out after {effective_timeout}s.", "attempts": attempt}
            else:
                stdout_tail = (result.stdout or "")[-500:]
                stderr_tail = (result.stderr or "")[-500:]
                if result.returncode == 0:
                    return {"ran": True, "returncode": 0, "stdout_tail": stdout_tail, "stderr_tail": stderr_tail,
                             "reason": None, "attempts": attempt}
                outcome = {"ran": True, "returncode": result.returncode, "stdout_tail": stdout_tail,
                            "stderr_tail": stderr_tail, "reason": None, "attempts": attempt}

            if attempt > effective_retries:
                return outcome
            log.warning("BlenderAgent attempt %d/%d failed, retrying in %.1fs...",
                         attempt, effective_retries + 1, self.retry_backoff_seconds)
            time.sleep(self.retry_backoff_seconds)


def _format_diagnostic(result: dict[str, Any]) -> str:
    parts = []
    if result.get("stdout_tail"):
        parts.append(f"stdout: {result['stdout_tail']}")
    if result.get("stderr_tail"):
        parts.append(f"stderr: {result['stderr_tail']}")
    return " | ".join(parts) if parts else "(no output captured)"


def resolve_agent_report(
    result: dict[str, Any], report_path: Path, *,
    unavailable_stage: str, failed_stage: str, success_stage: str,
    report_key: str, script_label: str,
) -> dict[str, Any]:
    if not result["ran"]:
        return {"ran": False, "stage": unavailable_stage, "reason": result["reason"]}
    if result["returncode"] != 0:
        return {"ran": True, "stage": failed_stage, "returncode": result["returncode"],
                 "detail": _format_diagnostic(result)}
    if not report_path.exists():
        return {"ran": True, "stage": failed_stage, "returncode": result["returncode"],
                 "detail": f"{script_label} produced no report at {report_path}"}
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"ran": True, "stage": failed_stage, "returncode": result["returncode"],
                 "detail": f"Could not read {script_label} report: {exc}"}
    return {"ran": True, "stage": success_stage, "returncode": result["returncode"], report_key: report}


class MeshLane(Lane):
    name = "mesh_lane"

    def __init__(self, agent: BlenderAgent):
        self.agent = agent

    def plan(self, ticket: Ticket) -> dict[str, Any]:
        source_blend = ticket.request.get("source_blend")
        builder_name = ASSET_TYPE_BUILDER_SCRIPTS.get(ticket.asset_type)
        return {
            "source_blend": Path(source_blend) if source_blend else None,
            "builder_name": builder_name,
            "builder_script": (BLENDER_AGENTS_DIR / builder_name) if builder_name else None,
            "output_prefix": PROJECT / "generated_models" / ticket.asset_name,
        }

    def execute(self, ticket: Ticket, plan: dict[str, Any]) -> dict[str, Any]:
        output_prefix: Path = plan["output_prefix"]
        expected_blend = output_prefix.with_suffix(".blend")
        source_blend: Path | None = plan["source_blend"]

        if source_blend is not None:
            # Human-authored path: skip generation entirely, copy the finished
            # sculpt into the pipeline's standard location, and verify the copy
            # byte-for-byte before letting any later lane touch it.
            if not source_blend.exists():
                return {"ran": False, "stage": "missing_source_blend",
                         "reason": f"source_blend specified but not found: {source_blend}"}

            output_prefix.parent.mkdir(parents=True, exist_ok=True)
            data = source_blend.read_bytes()
            expected_blend.write_bytes(data)
            written = expected_blend.stat().st_size
            if written != len(data):
                return {"ran": False, "stage": "copy_verification_failed",
                         "reason": (
                             f"Byte count mismatch copying {source_blend} -> {expected_blend}: "
                             f"source {len(data)} bytes, written {written} bytes."
                         )}
            stage_returncode = 0
        else:
            if plan["builder_name"] is None:
                return {"ran": False, "stage": "unmapped",
                         "reason": f"No builder script registered for asset_type {ticket.asset_type!r}."}

            builder_script: Path = plan["builder_script"]
            if not builder_script.exists():
                return {"ran": False, "stage": "missing_builder", "reason": f"Builder script missing: {builder_script}"}

            output_prefix.parent.mkdir(parents=True, exist_ok=True)

            build = self.agent.run_script(builder_script, [str(output_prefix)])
            if not build["ran"]:
                return {**build, "stage": "blender_unavailable"}
            if build["returncode"] != 0:
                return {"ran": True, "stage": "build_failed", "returncode": build["returncode"],
                         "detail": _format_diagnostic(build)}

            if not expected_blend.exists():
                return {"ran": True, "stage": "build_failed", "returncode": build["returncode"],
                         "detail": f"Blender exited 0 but expected output missing: {expected_blend}"}
            stage_returncode = build["returncode"]

        # From here, both a copied human sculpt and a freshly generated mesh go
        # through the exact same inspection step -- same QA guarantee either way.
        report_path = output_prefix.with_name(output_prefix.name + "_geometry_report.json")
        inspect = self.agent.run_script(
            BLENDER_AGENTS_DIR / MESH_INSPECTOR_SCRIPT, [str(expected_blend), str(report_path)],
        )

        if not inspect["ran"]:
            return {"ran": True, "stage": "inspection_failed", "returncode": stage_returncode,
                     "expected_blend": expected_blend, "detail": inspect["reason"]}
        if inspect["returncode"] != 0:
            return {"ran": True, "stage": "inspection_failed", "returncode": stage_returncode,
                     "expected_blend": expected_blend,
                     "detail": f"mesh_inspector exited {inspect['returncode']}: {_format_diagnostic(inspect)}"}
        if not report_path.exists():
            return {"ran": True, "stage": "inspection_failed", "returncode": stage_returncode,
                     "expected_blend": expected_blend,
                     "detail": f"mesh_inspector produced no report at {report_path}"}

        try:
            geometry = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return {"ran": True, "stage": "inspection_failed", "returncode": stage_returncode,
                     "expected_blend": expected_blend, "detail": f"Could not read geometry report: {exc}"}

        return {"ran": True, "stage": "inspected", "returncode": stage_returncode,
                 "expected_blend": expected_blend, "geometry": geometry,
                 "source": "human_sculpt" if source_blend is not None else "generated"}

    def verify(self, ticket: Ticket, plan: dict[str, Any], execution: dict[str, Any]) -> LaneEvent:
        stage = execution.get("stage")

        if not execution.get("ran"):
            reason = execution.get("reason", "Unknown failure.")
            ticket.notes.append(f"mesh_lane: {reason}")
            status = STATUS_NOT_YET_IMPLEMENTED if stage == "unmapped" else STATUS_FAILED
            log.warning("mesh_lane for %s did not run: %s", ticket.asset_name, reason)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=status,
                              completed_at=now(), detail=reason)

        if stage in ("build_failed", "inspection_failed"):
            detail = execution.get("detail", "Unknown failure.")
            ticket.notes.append(f"mesh_lane: {detail}")
            log.error("mesh_lane for %s failed at stage %s: %s", ticket.asset_name, stage, detail)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), exit_code=execution.get("returncode"), detail=detail)

        geometry = execution["geometry"]
        violations: list[str] = []

        max_tris = ticket.constraints.get("max_tris")
        if max_tris is not None and geometry.get("tri_count", 0) > max_tris:
            violations.append(f"tri_count {geometry['tri_count']} exceeds max_tris {max_tris}")

        max_dim = ticket.constraints.get("max_dimension_m")
        if max_dim is not None and geometry.get("max_dimension_m", 0) > max_dim:
            violations.append(f"max_dimension_m {geometry['max_dimension_m']:.2f} exceeds constraint {max_dim}")

        if ticket.constraints.get("require_manifold") and not geometry.get("manifold", False):
            violations.append(f"mesh is not manifold ({geometry.get('non_manifold_edges', '?')} non-manifold edges)")

        summary = (
            f"{geometry.get('tri_count', '?')} tris, "
            f"max dimension {geometry.get('max_dimension_m', 0):.2f}m, "
            f"manifold={geometry.get('manifold')}"
        )

        if violations:
            source_label = "human-authored sculpt" if execution.get("source") == "human_sculpt" else "generated build"
            ticket.notes.append(f"mesh_lane: {source_label} succeeded but failed constraints -> {'; '.join(violations)}. ({summary})")
            log.error("mesh_lane constraint violations for %s: %s", ticket.asset_name, violations)
            return LaneEvent(
                asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                completed_at=now(), exit_code=execution.get("returncode"),
                detail="; ".join(violations), metrics=geometry,
            )

        source_label = "human-authored sculpt" if execution.get("source") == "human_sculpt" else "generated build"
        ticket.notes.append(f"mesh_lane: {source_label} succeeded and passed all constraints ({summary}).")
        log.info("mesh_lane constraints passed for %s: %s", ticket.asset_name, summary)
        return LaneEvent(
            asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
            completed_at=now(), exit_code=execution.get("returncode"),
            detail=str(execution["expected_blend"]), metrics=geometry,
        )


class AssemblyLane(Lane):
    name = "assembly_lane"

    def __init__(self, agent: BlenderAgent):
        self.agent = agent

    def plan(self, ticket: Ticket) -> dict[str, Any]:
        return {"parts": ticket.request.get("parts", []), "asset_blend": Path(ticket.outputs["blend"])}

    def execute(self, ticket: Ticket, plan: dict[str, Any]) -> dict[str, Any]:
        parts = plan["parts"]
        if not parts:
            return {"ran": False, "stage": "no_parts"}

        asset_blend: Path = plan["asset_blend"]
        if not asset_blend.exists():
            return {"ran": False, "stage": "missing_base",
                     "reason": f"Base asset .blend not found (did mesh_lane succeed?): {asset_blend}"}

        parts_json_path = asset_blend.with_name(asset_blend.stem + "_parts_request.json")
        report_path = asset_blend.with_name(asset_blend.stem + "_assembly_report.json")
        parts_json_path.write_text(json.dumps(parts, indent=2), encoding="utf-8")

        result = self.agent.run_script(
            BLENDER_AGENTS_DIR / ASSEMBLY_BUILDER_SCRIPT,
            [str(asset_blend), str(parts_json_path), str(report_path)],
        )
        return resolve_agent_report(
            result, report_path, unavailable_stage="blender_unavailable", failed_stage="assembly_failed",
            success_stage="assembled", report_key="report", script_label="assembly_builder",
        )

    def verify(self, ticket: Ticket, plan: dict[str, Any], execution: dict[str, Any]) -> LaneEvent:
        stage = execution.get("stage")

        if stage == "no_parts":
            ticket.notes.append("assembly_lane: no parts requested, nothing to assemble.")
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
                              completed_at=now(), detail="No parts requested.")

        if not execution.get("ran"):
            reason = execution.get("reason", "Unknown failure.")
            ticket.notes.append(f"assembly_lane: {reason}")
            log.warning("assembly_lane for %s did not run: %s", ticket.asset_name, reason)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), detail=reason)

        if stage == "assembly_failed":
            detail = execution.get("detail", "Unknown failure.")
            ticket.notes.append(f"assembly_lane: {detail}")
            log.error("assembly_lane for %s failed: %s", ticket.asset_name, detail)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), exit_code=execution.get("returncode"), detail=detail)

        report = execution["report"]
        failures = report.get("failures", [])
        summary = (
            f"{report.get('parts_succeeded', 0)}/{report.get('parts_requested', 0)} parts assembled, "
            f"{report.get('object_count_after', '?')} objects in scene"
        )

        if failures:
            failure_text = "; ".join(f"{f.get('source')}: {f.get('reason')}" for f in failures)
            ticket.notes.append(f"assembly_lane: {summary}, but some parts failed -> {failure_text}")
            log.error("assembly_lane part failures for %s: %s", ticket.asset_name, failures)
            return LaneEvent(
                asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                completed_at=now(), exit_code=execution.get("returncode"), detail=failure_text, metrics=report,
            )

        ticket.notes.append(f"assembly_lane: {summary}.")
        log.info("assembly_lane succeeded for %s: %s", ticket.asset_name, summary)
        return LaneEvent(
            asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
            completed_at=now(), exit_code=execution.get("returncode"), detail=summary, metrics=report,
        )


class MaterialLane(Lane):
    name = "material_lane"

    def __init__(self, agent: BlenderAgent):
        self.agent = agent

    def plan(self, ticket: Ticket) -> dict[str, Any]:
        return {"materials": ticket.request.get("materials", []), "asset_blend": Path(ticket.outputs["blend"])}

    def execute(self, ticket: Ticket, plan: dict[str, Any]) -> dict[str, Any]:
        materials = plan["materials"]
        if not materials:
            return {"ran": False, "stage": "no_materials"}

        asset_blend: Path = plan["asset_blend"]
        if not asset_blend.exists():
            return {"ran": False, "stage": "missing_base",
                     "reason": f"Base asset .blend not found (did mesh_lane succeed?): {asset_blend}"}

        materials_json_path = asset_blend.with_name(asset_blend.stem + "_materials_request.json")
        report_path = asset_blend.with_name(asset_blend.stem + "_material_report.json")
        resolved_materials = [resolve_material_preset(spec) for spec in materials]
        materials_json_path.write_text(json.dumps(resolved_materials, indent=2), encoding="utf-8")

        result = self.agent.run_script(
            BLENDER_AGENTS_DIR / MATERIAL_BUILDER_SCRIPT,
            [str(asset_blend), str(materials_json_path), str(report_path)],
        )
        return resolve_agent_report(
            result, report_path, unavailable_stage="blender_unavailable", failed_stage="material_failed",
            success_stage="materialed", report_key="report", script_label="material_builder",
        )

    def verify(self, ticket: Ticket, plan: dict[str, Any], execution: dict[str, Any]) -> LaneEvent:
        stage = execution.get("stage")

        if stage == "no_materials":
            ticket.notes.append("material_lane: no materials requested, nothing to apply.")
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
                              completed_at=now(), detail="No materials requested.")

        if not execution.get("ran"):
            reason = execution.get("reason", "Unknown failure.")
            ticket.notes.append(f"material_lane: {reason}")
            log.warning("material_lane for %s did not run: %s", ticket.asset_name, reason)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), detail=reason)

        if stage == "material_failed":
            detail = execution.get("detail", "Unknown failure.")
            ticket.notes.append(f"material_lane: {detail}")
            log.error("material_lane for %s failed: %s", ticket.asset_name, detail)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), exit_code=execution.get("returncode"), detail=detail)

        report = execution["report"]
        failures = report.get("failures", [])
        summary = f"{report.get('materials_succeeded', 0)}/{report.get('materials_requested', 0)} materials applied"

        if failures:
            failure_text = "; ".join(
                f"{f.get('object_name')}" + (f" [{f.get('map_type')}]" if f.get("map_type") else "") + f": {f.get('reason')}"
                for f in failures
            )
            ticket.notes.append(f"material_lane: {summary}, but issues found -> {failure_text}")
            log.error("material_lane issues for %s: %s", ticket.asset_name, failures)
            return LaneEvent(
                asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                completed_at=now(), exit_code=execution.get("returncode"), detail=failure_text, metrics=report,
            )

        ticket.notes.append(f"material_lane: {summary}.")
        log.info("material_lane succeeded for %s: %s", ticket.asset_name, summary)
        return LaneEvent(
            asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
            completed_at=now(), exit_code=execution.get("returncode"), detail=summary, metrics=report,
        )


class LightingLane(Lane):
    name = "lighting_lane"

    def __init__(self, agent: BlenderAgent):
        self.agent = agent

    def plan(self, ticket: Ticket) -> dict[str, Any]:
        return {"asset_blend": Path(ticket.outputs["blend"])}

    def execute(self, ticket: Ticket, plan: dict[str, Any]) -> dict[str, Any]:
        asset_blend: Path = plan["asset_blend"]
        if not asset_blend.exists():
            return {"ran": False, "stage": "missing_base",
                     "reason": f"Base asset .blend not found (did mesh_lane succeed?): {asset_blend}"}

        report_path = asset_blend.with_name(asset_blend.stem + "_lighting_report.json")
        result = self.agent.run_script(
            BLENDER_AGENTS_DIR / LIGHTING_BUILDER_SCRIPT, [str(asset_blend), str(report_path)],
        )
        return resolve_agent_report(
            result, report_path, unavailable_stage="blender_unavailable", failed_stage="lighting_failed",
            success_stage="lit", report_key="report", script_label="lighting_builder",
        )

    def verify(self, ticket: Ticket, plan: dict[str, Any], execution: dict[str, Any]) -> LaneEvent:
        stage = execution.get("stage")

        if not execution.get("ran"):
            reason = execution.get("reason", "Unknown failure.")
            ticket.notes.append(f"lighting_lane: {reason}")
            log.warning("lighting_lane for %s did not run: %s", ticket.asset_name, reason)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), detail=reason)

        if stage == "lighting_failed":
            detail = execution.get("detail", "Unknown failure.")
            ticket.notes.append(f"lighting_lane: {detail}")
            log.error("lighting_lane for %s failed: %s", ticket.asset_name, detail)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), exit_code=execution.get("returncode"), detail=detail)

        report = execution["report"]
        if report.get("lights_added", 0) < 1:
            ticket.notes.append("lighting_lane: builder ran but reported zero lights added.")
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), exit_code=execution.get("returncode"),
                              detail="No lights were added.", metrics=report)

        max_dim = report.get("max_dimension_m")
        summary = f"{report['lights_added']} lights added" + (f" (scaled to {max_dim:.2f}m)" if isinstance(max_dim, (int, float)) else "")
        ticket.notes.append(f"lighting_lane: {summary}.")
        log.info("lighting_lane succeeded for %s: %s", ticket.asset_name, summary)
        return LaneEvent(
            asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
            completed_at=now(), exit_code=execution.get("returncode"), detail=summary, metrics=report,
        )


class CameraPreviewLane(Lane):
    name = "camera_preview_lane"
    TIMEOUT_SECONDS = 3600

    def __init__(self, agent: BlenderAgent):
        self.agent = agent

    def plan(self, ticket: Ticket) -> dict[str, Any]:
        return {
            "asset_blend": Path(ticket.outputs["blend"]),
            "preview_png": Path(ticket.outputs["previews"]) / "preview.png",
        }

    def execute(self, ticket: Ticket, plan: dict[str, Any]) -> dict[str, Any]:
        asset_blend: Path = plan["asset_blend"]
        if not asset_blend.exists():
            return {"ran": False, "stage": "missing_base",
                     "reason": f"Base asset .blend not found (did mesh_lane succeed?): {asset_blend}"}

        preview_png: Path = plan["preview_png"]
        preview_png.parent.mkdir(parents=True, exist_ok=True)
        report_path = preview_png.with_suffix(".report.json")

        result = self.agent.run_script(
            BLENDER_AGENTS_DIR / CAMERA_PREVIEW_BUILDER_SCRIPT,
            [str(asset_blend), str(preview_png), str(report_path)],
            timeout_seconds=self.TIMEOUT_SECONDS,
        )
        execution = resolve_agent_report(
            result, report_path, unavailable_stage="blender_unavailable", failed_stage="preview_failed",
            success_stage="previewed", report_key="report", script_label="camera_preview_builder",
        )
        if execution.get("stage") == "previewed":
            execution["preview_png"] = preview_png
        return execution

    def verify(self, ticket: Ticket, plan: dict[str, Any], execution: dict[str, Any]) -> LaneEvent:
        stage = execution.get("stage")

        if not execution.get("ran"):
            reason = execution.get("reason", "Unknown failure.")
            ticket.notes.append(f"camera_preview_lane: {reason}")
            log.warning("camera_preview_lane for %s did not run: %s", ticket.asset_name, reason)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), detail=reason)

        if stage == "preview_failed":
            detail = execution.get("detail", "Unknown failure.")
            ticket.notes.append(f"camera_preview_lane: {detail}")
            log.error("camera_preview_lane for %s failed: %s", ticket.asset_name, detail)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), exit_code=execution.get("returncode"), detail=detail)

        preview_png: Path = execution["preview_png"]
        if not preview_png.exists() or preview_png.stat().st_size == 0:
            ticket.notes.append(f"camera_preview_lane: builder reported success but no image at {preview_png}.")
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), exit_code=execution.get("returncode"),
                              detail=f"Preview image missing or empty: {preview_png}")

        ticket.notes.append(f"camera_preview_lane: preview rendered -> {preview_png}.")
        log.info("camera_preview_lane succeeded for %s: %s", ticket.asset_name, preview_png)
        return LaneEvent(
            asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
            completed_at=now(), exit_code=execution.get("returncode"),
            detail=str(preview_png), metrics=execution.get("report"),
        )


class ExportLane(Lane):
    name = "export_lane"

    def __init__(self, agent: BlenderAgent):
        self.agent = agent

    def plan(self, ticket: Ticket) -> dict[str, Any]:
        return {
            "asset_blend": Path(ticket.outputs["blend"]),
            "fbx": Path(ticket.outputs["fbx"]),
            "glb": Path(ticket.outputs["glb"]),
        }

    def execute(self, ticket: Ticket, plan: dict[str, Any]) -> dict[str, Any]:
        asset_blend: Path = plan["asset_blend"]
        if not asset_blend.exists():
            return {"ran": False, "stage": "missing_base",
                     "reason": f"Base asset .blend not found (did mesh_lane succeed?): {asset_blend}"}

        report_path = asset_blend.with_name(asset_blend.stem + "_export_report.json")
        result = self.agent.run_script(
            BLENDER_AGENTS_DIR / EXPORT_BUILDER_SCRIPT,
            [str(asset_blend), str(plan["fbx"]), str(plan["glb"]), str(report_path)],
        )
        return resolve_agent_report(
            result, report_path,
            unavailable_stage="blender_unavailable", failed_stage="export_failed",
            success_stage="exported", report_key="report", script_label="export_builder",
        )

    def verify(self, ticket: Ticket, plan: dict[str, Any], execution: dict[str, Any]) -> LaneEvent:
        stage = execution.get("stage")

        if not execution.get("ran"):
            reason = execution.get("reason", "Unknown failure.")
            ticket.notes.append(f"export_lane: {reason}")
            log.warning("export_lane for %s did not run: %s", ticket.asset_name, reason)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), detail=reason)

        if stage == "export_failed":
            detail = execution.get("detail", "Unknown failure.")
            ticket.notes.append(f"export_lane: {detail}")
            log.error("export_lane for %s failed: %s", ticket.asset_name, detail)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), exit_code=execution.get("returncode"), detail=detail)

        report = execution["report"]
        problems = []
        for key in ("fbx", "glb"):
            path: Path = plan[key]
            if not path.exists():
                problems.append(f"{key} missing: {path}")
            elif path.stat().st_size == 0:
                problems.append(f"{key} is empty: {path}")

        if problems:
            detail = "; ".join(problems)
            ticket.notes.append(f"export_lane: {detail}")
            log.error("export_lane problems for %s: %s", ticket.asset_name, problems)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), exit_code=execution.get("returncode"), detail=detail, metrics=report)

        summary = f"fbx: {report.get('fbx_bytes', '?')} bytes; glb: {report.get('glb_bytes', '?')} bytes"
        ticket.notes.append(f"export_lane: export artifacts created and verified ({summary}).")
        log.info("export_lane exported and verified for %s: %s", ticket.asset_name, summary)
        return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
                          completed_at=now(), exit_code=execution.get("returncode"), detail=summary, metrics=report)


class RiggingLane(Lane):
    name = "rigging_lane"

    def __init__(self, agent: BlenderAgent):
        self.agent = agent

    def plan(self, ticket: Ticket) -> dict[str, Any]:
        return {
            "rig_requested": bool(ticket.request.get("rig")),
            "asset_blend": Path(ticket.outputs["blend"]),
        }

    def execute(self, ticket: Ticket, plan: dict[str, Any]) -> dict[str, Any]:
        if not plan["rig_requested"]:
            return {"ran": False, "stage": "no_rig_requested"}

        asset_blend: Path = plan["asset_blend"]
        if not asset_blend.exists():
            return {"ran": False, "stage": "missing_base",
                     "reason": f"Base asset .blend not found (did mesh_lane succeed?): {asset_blend}"}

        report_path = asset_blend.with_name(asset_blend.stem + "_rigging_report.json")
        result = self.agent.run_script(
            BLENDER_AGENTS_DIR / RIGGING_BUILDER_SCRIPT, [str(asset_blend), str(report_path)],
        )
        return resolve_agent_report(
            result, report_path,
            unavailable_stage="blender_unavailable", failed_stage="rigging_failed",
            success_stage="rigged", report_key="report", script_label="rigging_builder",
        )

    def verify(self, ticket: Ticket, plan: dict[str, Any], execution: dict[str, Any]) -> LaneEvent:
        stage = execution.get("stage")

        if stage == "no_rig_requested":
            ticket.notes.append("rigging_lane: no rig requested, nothing to do.")
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
                              completed_at=now(), detail="No rig requested.")

        if not execution.get("ran"):
            reason = execution.get("reason", "Unknown failure.")
            ticket.notes.append(f"rigging_lane: {reason}")
            log.warning("rigging_lane for %s did not run: %s", ticket.asset_name, reason)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), detail=reason)

        if stage == "rigging_failed":
            detail = execution.get("detail", "Unknown failure.")
            ticket.notes.append(f"rigging_lane: {detail}")
            log.error("rigging_lane for %s failed: %s", ticket.asset_name, detail)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), exit_code=execution.get("returncode"), detail=detail)

        report = execution["report"]
        bone_count = report.get("bone_count", 0)
        if bone_count < 1:
            ticket.notes.append("rigging_lane: builder ran but reported zero bones.")
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), exit_code=execution.get("returncode"),
                              detail="No bones were created.", metrics=report)

        summary = f"{bone_count} bones, {report.get('mesh_objects_rigged', '?')} mesh objects rigged"
        ticket.notes.append(f"rigging_lane: {summary}.")
        log.info("rigging_lane succeeded for %s: %s", ticket.asset_name, summary)
        return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
                          completed_at=now(), exit_code=execution.get("returncode"), detail=summary, metrics=report)


class QaLane(Lane):
    name = "qa_lane"

    def __init__(self, agent: BlenderAgent):
        self.agent = agent

    def plan(self, ticket: Ticket) -> dict[str, Any]:
        return {"asset_blend": Path(ticket.outputs["blend"])}

    def execute(self, ticket: Ticket, plan: dict[str, Any]) -> dict[str, Any]:
        asset_blend: Path = plan["asset_blend"]
        if not asset_blend.exists():
            return {"ran": False, "stage": "missing_base",
                     "reason": f"Base asset .blend not found (did mesh_lane succeed?): {asset_blend}"}

        report_path = asset_blend.with_name(asset_blend.stem + "_qa_report.json")
        result = self.agent.run_script(BLENDER_AGENTS_DIR / QA_BUILDER_SCRIPT, [str(asset_blend), str(report_path)])
        return resolve_agent_report(
            result, report_path, unavailable_stage="blender_unavailable", failed_stage="qa_failed",
            success_stage="checked", report_key="report", script_label="qa_builder",
        )

    def verify(self, ticket: Ticket, plan: dict[str, Any], execution: dict[str, Any]) -> LaneEvent:
        stage = execution.get("stage")

        if not execution.get("ran"):
            reason = execution.get("reason", "Unknown failure.")
            ticket.notes.append(f"qa_lane: {reason}")
            log.warning("qa_lane for %s did not run: %s", ticket.asset_name, reason)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), detail=reason)

        if stage == "qa_failed":
            detail = execution.get("detail", "Unknown failure.")
            ticket.notes.append(f"qa_lane: {detail}")
            log.error("qa_lane for %s failed: %s", ticket.asset_name, detail)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), exit_code=execution.get("returncode"), detail=detail)

        report = execution["report"]
        violations = []
        if not report.get("manifold", True):
            violations.append(f"{report.get('non_manifold_edges', '?')} non-manifold edges")
        missing = report.get("objects_missing_material", [])
        if missing:
            violations.append(f"objects missing material: {', '.join(missing)}")

        summary = f"{report.get('mesh_object_count', '?')} mesh objects checked"

        if violations:
            detail = "; ".join(violations)
            ticket.notes.append(f"qa_lane: {summary}, issues found -> {detail}")
            log.error("qa_lane issues for %s: %s", ticket.asset_name, violations)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), exit_code=execution.get("returncode"),
                              detail=detail, metrics=report)

        ticket.notes.append(f"qa_lane: {summary}, no issues found.")
        log.info("qa_lane passed for %s: %s", ticket.asset_name, summary)
        return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
                          completed_at=now(), exit_code=execution.get("returncode"),
                          detail=summary, metrics=report)


class AiQaLane(Lane):
    name = "ai_qa_lane"

    def plan(self, ticket: Ticket) -> dict[str, Any]:
        return {"preview_png": Path(ticket.outputs["previews"]) / "preview.png"}

    def execute(self, ticket: Ticket, plan: dict[str, Any]) -> dict[str, Any]:
        preview_png: Path = plan["preview_png"]
        if not preview_png.exists():
            return {"ran": False, "stage": "missing_preview",
                     "reason": f"Preview image not found (did camera_preview_lane succeed?): {preview_png}"}

        image_b64 = base64.b64encode(preview_png.read_bytes()).decode("ascii")
        payload = json.dumps({
            "model": OLLAMA_VISION_MODEL, "prompt": AI_QA_PROMPT,
            "images": [image_b64], "stream": False, "format": "json",
        }).encode("utf-8")

        request = urllib.request.Request(
            OLLAMA_API_URL, data=payload, headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=OLLAMA_TIMEOUT_SECONDS) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            return {"ran": False, "stage": "ollama_unreachable",
                     "reason": f"Could not reach Ollama at {OLLAMA_API_URL} (is `ollama serve` running?): {exc}"}
        except TimeoutError:
            return {"ran": False, "stage": "ollama_unreachable",
                     "reason": f"Ollama request timed out after {OLLAMA_TIMEOUT_SECONDS}s."}

        model_text = raw.get("response", "")
        try:
            verdict = json.loads(model_text)
        except json.JSONDecodeError:
            return {"ran": True, "stage": "bad_response",
                     "detail": f"Model did not return valid JSON: {model_text[:300]!r}"}

        if "pass" not in verdict:
            return {"ran": True, "stage": "bad_response",
                     "detail": f"Model response missing 'pass' field: {model_text[:300]!r}"}

        return {"ran": True, "stage": "checked", "verdict": verdict}

    def verify(self, ticket: Ticket, plan: dict[str, Any], execution: dict[str, Any]) -> LaneEvent:
        stage = execution.get("stage")

        if not execution.get("ran"):
            reason = execution.get("reason", "Unknown failure.")
            ticket.notes.append(f"ai_qa_lane: {reason}")
            log.warning("ai_qa_lane for %s did not run: %s", ticket.asset_name, reason)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), detail=reason)

        if stage == "bad_response":
            detail = execution.get("detail", "Unknown failure.")
            ticket.notes.append(f"ai_qa_lane: {detail}")
            log.error("ai_qa_lane bad response for %s: %s", ticket.asset_name, detail)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), detail=detail)

        verdict = execution["verdict"]
        issues = verdict.get("issues", [])
        passed = bool(verdict.get("pass"))

        if not passed or issues:
            detail = "; ".join(issues) if issues else "Model reported failure with no issues listed."
            ticket.notes.append(f"ai_qa_lane: visual QA failed -> {detail}")
            log.error("ai_qa_lane failed for %s: %s", ticket.asset_name, issues)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), detail=detail, metrics=verdict)

        ticket.notes.append("ai_qa_lane: visual QA passed, no issues found.")
        log.info("ai_qa_lane passed for %s", ticket.asset_name)
        return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
                          completed_at=now(), detail="No visual issues found.", metrics=verdict)


class UnrealAgent:
    def __init__(
        self, unreal_editor_exe: str, uproject_path: str, timeout_seconds: int = 600,
        max_retries: int = 0, retry_backoff_seconds: float = 5.0,
    ):
        self.unreal_editor_exe = unreal_editor_exe
        self.uproject_path = uproject_path
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds

    def run_script(
        self, script: Path, job_request_path: Path, job_result_path: Path,
        timeout_seconds: int | None = None, max_retries: int | None = None,
    ) -> dict[str, Any]:
        effective_timeout = self.timeout_seconds if timeout_seconds is None else timeout_seconds
        effective_retries = self.max_retries if max_retries is None else max_retries

        cmd = [
            self.unreal_editor_exe, self.uproject_path, f"-ExecutePythonScript={script}",
            "-unattended", "-nopause", "-nosplash",
        ]
        env = os.environ.copy()
        env["IMPORT_JOB_REQUEST"] = str(job_request_path)
        env["IMPORT_JOB_RESULT"] = str(job_result_path)

        attempt = 0
        while True:
            attempt += 1
            log.info("UnrealAgent running (attempt %d/%d): %s",
                      attempt, effective_retries + 1, " ".join(cmd))
            try:
                result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=effective_timeout)
            except FileNotFoundError:
                return {"ran": False, "returncode": None, "stdout_tail": "", "stderr_tail": "",
                         "reason": f"Unreal executable not found: {self.unreal_editor_exe}", "attempts": attempt}
            except subprocess.TimeoutExpired:
                outcome = {"ran": False, "returncode": None, "stdout_tail": "", "stderr_tail": "",
                            "reason": (
                                f"Unreal process timed out after {effective_timeout}s. "
                                "If this always happens, the editor UI may be opening and staying "
                                "open instead of running the script and exiting."
                            ), "attempts": attempt}
            else:
                stdout_tail = (result.stdout or "")[-500:]
                stderr_tail = (result.stderr or "")[-500:]
                if result.returncode == 0:
                    return {"ran": True, "returncode": 0, "stdout_tail": stdout_tail, "stderr_tail": stderr_tail,
                             "reason": None, "attempts": attempt}
                outcome = {"ran": True, "returncode": result.returncode, "stdout_tail": stdout_tail,
                            "stderr_tail": stderr_tail, "reason": None, "attempts": attempt}

            if attempt > effective_retries:
                return outcome
            log.warning("UnrealAgent attempt %d/%d failed, retrying in %.1fs...",
                         attempt, effective_retries + 1, self.retry_backoff_seconds)
            time.sleep(self.retry_backoff_seconds)


class UnrealImportLane(Lane):
    name = "unreal_import_lane"
    TIMEOUT_SECONDS = 600

    def __init__(self, agent: UnrealAgent):
        self.agent = agent

    def plan(self, ticket: Ticket) -> dict[str, Any]:
        import_request = ticket.request.get("unreal_import")
        if import_request is None:
            return {"import_request": None}

        fmt = import_request.get("format", "fbx")
        source_key = "fbx" if fmt == "fbx" else "glb"
        return {
            "import_request": import_request,
            "source_path": Path(ticket.outputs[source_key]),
            "destination_path": import_request.get("destination_path", f"/Game/Generated/{ticket.asset_name}"),
            "import_as_skeletal": bool(import_request.get("import_as_skeletal", False)),
        }

    def execute(self, ticket: Ticket, plan: dict[str, Any]) -> dict[str, Any]:
        if plan["import_request"] is None:
            return {"ran": False, "stage": "no_import_requested"}

        source_path: Path = plan["source_path"]
        if not source_path.exists():
            return {"ran": False, "stage": "missing_source",
                     "reason": f"Export file not found (did export_lane succeed?): {source_path}"}

        job_request_path = PROJECT / "generated_models" / f"{ticket.asset_name}_unreal_import_request.json"
        job_result_path = PROJECT / "generated_models" / f"{ticket.asset_name}_unreal_import_result.json"

        write_json(job_request_path, {
            "source_path": str(source_path),
            "destination_path": plan["destination_path"],
            "import_as_skeletal": plan["import_as_skeletal"],
        })
        if job_result_path.exists():
            job_result_path.unlink()

        result = self.agent.run_script(
            UNREAL_AGENTS_DIR / UNREAL_IMPORT_SCRIPT, job_request_path, job_result_path,
            timeout_seconds=self.TIMEOUT_SECONDS,
        )
        return resolve_agent_report(
            result, job_result_path, unavailable_stage="unreal_unavailable", failed_stage="import_failed",
            success_stage="imported", report_key="job_result", script_label="Unreal import script",
        )

    def verify(self, ticket: Ticket, plan: dict[str, Any], execution: dict[str, Any]) -> LaneEvent:
        stage = execution.get("stage")

        if stage == "no_import_requested":
            ticket.notes.append("unreal_import_lane: no import requested, nothing to do.")
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
                              completed_at=now(), detail="No import requested.")

        if not execution.get("ran"):
            reason = execution.get("reason", "Unknown failure.")
            ticket.notes.append(f"unreal_import_lane: {reason}")
            log.warning("unreal_import_lane for %s did not run: %s", ticket.asset_name, reason)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), detail=reason)

        if stage == "import_failed":
            detail = execution.get("detail", "Unknown failure.")
            ticket.notes.append(f"unreal_import_lane: {detail}")
            log.error("unreal_import_lane for %s failed: %s", ticket.asset_name, detail)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), exit_code=execution.get("returncode"), detail=detail)

        job_result = execution["job_result"]
        if not job_result.get("success"):
            error = job_result.get("error", "Unreal import reported failure with no error message.")
            ticket.notes.append(f"unreal_import_lane: {error}")
            log.error("unreal_import_lane import failed for %s: %s", ticket.asset_name, error)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), exit_code=execution.get("returncode"),
                              detail=error, metrics=job_result)

        imported = job_result.get("imported_assets", [])
        summary = f"imported {len(imported)} asset(s) to Unreal"
        ticket.notes.append(f"unreal_import_lane: {summary}.")
        log.info("unreal_import_lane succeeded for %s: %s", ticket.asset_name, summary)
        return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
                          completed_at=now(), exit_code=execution.get("returncode"),
                          detail=summary, metrics=job_result)


class LevelLane(Lane):
    name = "level_lane"

    def __init__(self, agent: UnrealAgent):
        self.agent = agent

    def plan(self, ticket: Ticket) -> dict[str, Any]:
        asset_blend = Path(ticket.outputs["blend"])
        layout_path = asset_blend.with_name(asset_blend.stem + "_layout.json")
        return {
            "build_requested": bool(ticket.request.get("build_level")),
            "layout_path": layout_path,
            "content_path": ticket.request.get("unreal_import", {}).get(
                "destination_path", f"/Game/Generated/{ticket.asset_name}"
            ),
        }

    def execute(self, ticket: Ticket, plan: dict[str, Any]) -> dict[str, Any]:
        if not plan["build_requested"]:
            return {"ran": False, "stage": "no_level_requested"}

        layout_path: Path = plan["layout_path"]
        if not layout_path.exists():
            return {"ran": False, "stage": "missing_layout",
                     "reason": f"No layout file found (this asset's builder script may not produce one): {layout_path}"}

        job_request_path = layout_path.with_name(layout_path.stem + "_level_request.json")
        job_result_path = layout_path.with_name(layout_path.stem + "_level_result.json")

        write_json(job_request_path, {
            "layout_path": str(layout_path),
            "content_path": plan["content_path"],
            "level_save_path": f"/Game/Generated/{ticket.asset_name}_Level",
        })
        if job_result_path.exists():
            job_result_path.unlink()

        result = self.agent.run_script(
            UNREAL_AGENTS_DIR / LEVEL_BUILDER_SCRIPT, job_request_path, job_result_path,
            timeout_seconds=self.TIMEOUT_SECONDS,
        )
        return resolve_agent_report(
            result, job_result_path,
            unavailable_stage="unreal_unavailable", failed_stage="level_failed",
            success_stage="level_built", report_key="job_result", script_label="Unreal level script",
        )

    TIMEOUT_SECONDS = 600

    def verify(self, ticket: Ticket, plan: dict[str, Any], execution: dict[str, Any]) -> LaneEvent:
        stage = execution.get("stage")

        if stage == "no_level_requested":
            ticket.notes.append("level_lane: no level build requested, nothing to do.")
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
                              completed_at=now(), detail="No level build requested.")

        if not execution.get("ran"):
            reason = execution.get("reason", "Unknown failure.")
            ticket.notes.append(f"level_lane: {reason}")
            log.warning("level_lane for %s did not run: %s", ticket.asset_name, reason)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), detail=reason)

        if stage == "level_failed":
            detail = execution.get("detail", "Unknown failure.")
            ticket.notes.append(f"level_lane: {detail}")
            log.error("level_lane for %s failed: %s", ticket.asset_name, detail)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), exit_code=execution.get("returncode"), detail=detail)

        job_result = execution["job_result"]
        if not job_result.get("success"):
            failures = job_result.get("failures", [])
            error = job_result.get("error")
            detail = error if error else "; ".join(f"{f.get('object_name')}: {f.get('reason')}" for f in failures)
            ticket.notes.append(f"level_lane: {detail}")
            log.error("level_lane issues for %s: %s", ticket.asset_name, detail)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), exit_code=execution.get("returncode"),
                              detail=detail, metrics=job_result)

        spawned = job_result.get("spawned", [])
        summary = f"{len(spawned)} pieces spawned into level"
        ticket.notes.append(f"level_lane: {summary}.")
        log.info("level_lane succeeded for %s: %s", ticket.asset_name, summary)
        return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
                          completed_at=now(), exit_code=execution.get("returncode"),
                          detail=summary, metrics=job_result)


def build_lanes(
    blender_exe: str,
    unreal_editor_exe: str = DEFAULT_UNREAL_EDITOR_EXE,
    uproject_path: str = DEFAULT_UPROJECT_PATH,
) -> list[Lane]:
    agent = BlenderAgent(blender_exe, max_retries=1, retry_backoff_seconds=5.0)
    unreal_agent = UnrealAgent(unreal_editor_exe, uproject_path)
    return [
        MeshLane(agent), RiggingLane(agent), AssemblyLane(agent), MaterialLane(agent), LightingLane(agent),
        CameraPreviewLane(agent), ExportLane(agent), QaLane(agent), AiQaLane(), UnrealImportLane(unreal_agent),
        LevelLane(unreal_agent),
    ]


def compute_overall_status(lane_events: list[LaneEvent]) -> str:
    statuses = {event.status for event in lane_events}
    if STATUS_FAILED in statuses:
        return STATUS_FAILED
    if statuses == {STATUS_COMPLETE}:
        return STATUS_COMPLETE
    return "partial"


def run_pipeline(
    asset_name: str, asset_type: str, blender_exe: str = DEFAULT_BLENDER_EXE,
    request: dict[str, Any] | None = None, constraints: dict[str, Any] | None = None,
    acceptance_tests: list[str] | None = None,
    unreal_editor_exe: str = DEFAULT_UNREAL_EDITOR_EXE, uproject_path: str = DEFAULT_UPROJECT_PATH,
    sandbox: bool = False,
) -> Path:
    validate_asset_name(asset_name)
    if sandbox:
        global OLLAMA_API_URL
        OLLAMA_API_URL = SANDBOX_OLLAMA_API_URL
        log.info("SANDBOX MODE for %s -- Blender/Unreal/Ollama are all faked, this is not real work.", asset_name)

    ticket, ticket_path = create_ticket(asset_name, asset_type, request, constraints, acceptance_tests, sandbox)

    lane_events: list[LaneEvent] = []
    for lane in build_lanes(blender_exe, unreal_editor_exe, uproject_path):
        event = lane.run(ticket)
        lane_events.append(event)
        ticket.history.append({"lane": lane.name, "status": event.status, "completed_at": event.completed_at})
        save_ticket(ticket, ticket_path)
        if event.status == STATUS_FAILED:
            log.error("Pipeline halted for %s: %s failed.", asset_name, lane.name)
            break

    lane_log = LaneLog(
        ticket_id=ticket.ticket_id, asset_name=asset_name, ticket=str(ticket_path),
        lane_events=lane_events, meaning="Lane log records what happened during work.",
    )
    lane_log_path = LANE_LOGS / f"{asset_name}_lane_log.json"
    write_json(lane_log_path, lane_log.to_dict())

    receipt = Receipt(
        receipt_id=f"RCP-{uuid.uuid4().hex[:8]}", ticket_id=ticket.ticket_id, asset_name=asset_name,
        status=compute_overall_status(lane_events), ticket=str(ticket_path), lane_log=str(lane_log_path),
        completed_at=now(), meaning="Receipt is proof of completed work, not the order.",
    )
    receipt_path = RECEIPTS / f"{asset_name}_receipt.json"
    write_json(receipt_path, receipt.to_dict())

    log.info("Ticket: %s", ticket_path)
    log.info("Lane log: %s", lane_log_path)
    log.info("Receipt: %s", receipt_path)
    return receipt_path


def run_batch(
    specs: list[dict[str, Any]], blender_exe: str = DEFAULT_BLENDER_EXE,
    unreal_editor_exe: str = DEFAULT_UNREAL_EDITOR_EXE, uproject_path: str = DEFAULT_UPROJECT_PATH,
    sandbox: bool = False,
) -> dict[str, Any]:
    asset_names = [spec["asset"] for spec in specs]
    duplicates = {name for name in asset_names if asset_names.count(name) > 1}
    if duplicates:
        raise ValueError(f"Duplicate asset name(s) in batch: {sorted(duplicates)}.")

    results: dict[str, str] = {}
    errors: dict[str, str] = {}

    for spec in specs:
        asset_name = spec["asset"]
        try:
            receipt_path = run_pipeline(
                asset_name, spec["type"], blender_exe,
                spec.get("request"), spec.get("constraints"), spec.get("acceptance_tests"),
                unreal_editor_exe, uproject_path, sandbox,
            )
            results[asset_name] = str(receipt_path)
        except Exception as exc:
            log.error("Batch run failed for %s: %s", asset_name, exc)
            errors[asset_name] = str(exc)

    log.info("Batch complete: %d succeeded, %d errored.", len(results), len(errors))
    return {"results": results, "errors": errors}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the Blender ticket pipeline for one asset.")
    parser.add_argument("--asset", default="arena_proxy_oval", help="Asset name (used in filenames).")
    parser.add_argument("--type", dest="asset_type", default="arena_proxy", help="Asset type.")
    parser.add_argument("--blender-exe", dest="blender_exe", default=DEFAULT_BLENDER_EXE, help="Path to blender.exe.")
    parser.add_argument("--request-json", dest="request_json", default=None, help="JSON object describing the request.")
    parser.add_argument("--constraints-json", dest="constraints_json", default=None, help="JSON object of hard constraints.")
    parser.add_argument("--acceptance-tests-json", dest="acceptance_tests_json", default=None, help="JSON array of acceptance tests.")
    parser.add_argument("--manifest", dest="manifest", default=None, help="Path to a JSON manifest of multiple assets.")
    parser.add_argument("--unreal-editor-exe", dest="unreal_editor_exe", default=DEFAULT_UNREAL_EDITOR_EXE, help="Path to UnrealEditor-Cmd.exe.")
    parser.add_argument("--uproject-path", dest="uproject_path", default=DEFAULT_UPROJECT_PATH, help="Path to the .uproject file.")
    parser.add_argument(
        "--sandbox", action="store_true",
        help="Use local fake stand-ins for Blender/Unreal/Ollama instead of the real programs.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)

    blender_exe = SANDBOX_BLENDER_EXE if args.sandbox else args.blender_exe
    unreal_editor_exe = SANDBOX_UNREAL_EDITOR_EXE if args.sandbox else args.unreal_editor_exe
    uproject_path = SANDBOX_UPROJECT_PATH if args.sandbox else args.uproject_path

    if args.manifest:
        specs = json.loads(Path(args.manifest).read_text(encoding="utf-8-sig"))
        summary = run_batch(specs, blender_exe, unreal_editor_exe, uproject_path, args.sandbox)
        print(json.dumps(summary, indent=2))
        return

    request = json.loads(args.request_json) if args.request_json else None
    constraints = json.loads(args.constraints_json) if args.constraints_json else None
    acceptance_tests = json.loads(args.acceptance_tests_json) if args.acceptance_tests_json else None
    run_pipeline(
        args.asset, args.asset_type, blender_exe, request, constraints, acceptance_tests,
        unreal_editor_exe, uproject_path, args.sandbox,
    )


if __name__ == "__main__":
    main()




