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

# Real, verified outcomes vs. lanes that don't have an implementation yet.
# "placeholder_complete" used to mean both of these at once, which is how a
# receipt could say a lane finished when nothing had actually run.
STATUS_COMPLETE = "complete"
STATUS_FAILED = "failed"
STATUS_NOT_YET_IMPLEMENTED = "not_yet_implemented"

# Maps asset_type -> the Blender builder script (relative to
# BLENDER_AGENTS_DIR) that generates it headlessly, following the pattern:
#   blender.exe --background --python <script> -- <output_prefix>
# Add an entry here for each asset type as its builder script is written.
ASSET_TYPE_BUILDER_SCRIPTS: dict[str, str] = {
    "arena_proxy": "arena_map_builder.py",
}

DEFAULT_BLENDER_EXE = r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe"

# The headless inspector script (in BLENDER_AGENTS_DIR) that mesh_lane runs
# against a successfully-built .blend to get real geometry stats -- see
# MeshLane.execute(). Must be run through Blender's own Python, since bpy
# isn't a normal pip package.
MESH_INSPECTOR_SCRIPT = "mesh_inspector.py"

# The headless script (in BLENDER_AGENTS_DIR) that assembly_lane runs to
# append sub-part objects (armor, weapons, ...) into an asset's existing
# .blend and parent them -- see AssemblyLane.execute() and
# assembly_builder.py's docstring for the ticket.request["parts"] schema.
ASSEMBLY_BUILDER_SCRIPT = "assembly_builder.py"

# The headless script (in BLENDER_AGENTS_DIR) that material_lane runs to
# load real texture maps and assign materials in an asset's existing
# .blend -- see MaterialLane.execute() and material_builder.py's docstring
# for the ticket.request["materials"] schema.
MATERIAL_BUILDER_SCRIPT = "material_builder.py"

# Headless scripts for the three remaining real lanes. All run
# unconditionally (no per-asset request needed) -- they're infrastructure
# steps, not creative ones.
LIGHTING_BUILDER_SCRIPT = "lighting_builder.py"
CAMERA_PREVIEW_BUILDER_SCRIPT = "camera_preview_builder.py"
QA_BUILDER_SCRIPT = "qa_builder.py"

# ai_qa_lane talks to a local Ollama server, not Blender -- change
# OLLAMA_VISION_MODEL to whatever vision-capable model you actually have
# pulled (check with `ollama list`; pull one with e.g. `ollama pull llava`
# if none are present). The request/response plumbing is the same
# regardless of which vision model is configured here.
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

# The full lane order. The orchestrator doesn't care which of these has a
# real Lane subclass and which is still a StubLane -- see build_lanes().
WORK_LANES = [
    "mesh_lane",
    "assembly_lane",
    "material_lane",
    "lighting_lane",
    "camera_preview_lane",
    "export_lane",
    "qa_lane",
    "ai_qa_lane",
]

ASSET_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_\-]+$")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("blender_ticket_pipeline")


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def validate_asset_name(asset_name: str) -> None:
    """Asset names become filenames/dict keys downstream; keep them boring."""
    if not ASSET_NAME_PATTERN.match(asset_name):
        raise ValueError(
            f"asset_name {asset_name!r} must be alphanumeric plus '_'/'-' only "
            "(no path separators)."
        )


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


# --------------------------------------------------------------------------
# Schemas (kept as dataclasses so the JSON shape is defined in one place
# instead of being re-typed by hand in every writer).
#
# Ticket carries engineering intent, not just identifiers: `request` is the
# freeform ask, `constraints` are hard limits a lane's verify() should check
# against, `acceptance_tests` are named checks a QA-style lane can run, and
# `notes`/`history` accumulate as lanes actually run -- so the ticket itself
# becomes a readable record of what was intended and what happened, not just
# a work order that goes stale the moment work starts.
# --------------------------------------------------------------------------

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


# --------------------------------------------------------------------------
# Ticket creation and persistence. The ticket is written once here, then
# rewritten after every lane runs (see run_pipeline) since lanes append
# notes/history to it as they go -- it's a living document, not a snapshot.
# --------------------------------------------------------------------------

def create_ticket(
    asset_name: str,
    asset_type: str,
    request: dict[str, Any] | None = None,
    constraints: dict[str, Any] | None = None,
    acceptance_tests: list[str] | None = None,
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
    )
    path = TICKETS / f"{asset_name}_ticket.json"
    write_json(path, ticket.to_dict())
    log.info("Created ticket %s -> %s", ticket.ticket_id, path)
    return ticket, path


def save_ticket(ticket: Ticket, path: Path) -> None:
    write_json(path, ticket.to_dict())


# --------------------------------------------------------------------------
# Lanes. Every lane implements the same interface -- plan() / execute() /
# verify() -- so the orchestrator (run_pipeline) never needs to know which
# lane it's looking at. plan() decides what should happen (and can read the
# ticket's request/constraints), execute() does it, verify() checks the
# result, records a note on the ticket, and returns the LaneEvent that goes
# in the lane log. This split matters once a lane's plan/verify steps are
# handed to an LLM: the LLM reasons in plan(), Blender does the work in
# execute(), and verify() is where its own reasoning gets checked against
# what actually happened on disk.
# --------------------------------------------------------------------------

class Lane:
    name: str = "unnamed_lane"
    # None means "use the BlenderAgent's own default" -- override in a
    # subclass when a lane's work is reliably slower/faster than the rest
    # (e.g. rendering vs. a quick geometry check).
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
    """A lane with no real implementation yet. Every non-mesh lane is one of
    these today. plan()/execute() are no-ops; verify() honestly reports
    STATUS_NOT_YET_IMPLEMENTED instead of pretending to have done work."""

    def __init__(self, name: str):
        self.name = name

    def verify(self, ticket: Ticket, plan: dict[str, Any], execution: dict[str, Any]) -> LaneEvent:
        ticket.notes.append(f"{self.name}: not yet implemented, skipped.")
        return LaneEvent(
            asset_name=ticket.asset_name,
            lane=self.name,
            status=STATUS_NOT_YET_IMPLEMENTED,
            completed_at=now(),
            detail="No real implementation wired for this lane yet.",
        )


# --------------------------------------------------------------------------
# BlenderAgent: owns everything about actually talking to Blender -- how
# it's invoked, which environment variables it needs, timeouts, and turning
# a subprocess result into a plain dict. In a department/project-manager
# framing: this is the department head. Lanes (the departments) don't know
# blender.exe exists, what TBB_MALLOC_DISABLE_REPLACEMENT is, or how to
# handle a hung process -- they hand the agent a script and get back a
# result. Any lane that needs Blender (mesh, assembly, material, lighting,
# export, ...) shares this one agent instead of reimplementing subprocess
# handling itself.
# --------------------------------------------------------------------------

class BlenderAgent:
    """Owns everything about actually talking to Blender. Every call spawns
    a brand-new headless Blender process and exits -- there's no persistent
    process kept alive across calls (that's a separate, bigger change).

    timeout_seconds / max_retries set this agent's defaults; either can be
    overridden per call via run_script()'s own arguments, e.g. a lane doing
    a slow render can ask for a longer timeout without changing every other
    lane's default.
    """

    def __init__(
        self,
        blender_exe: str,
        timeout_seconds: int = 1800,
        max_retries: int = 0,
        retry_backoff_seconds: float = 5.0,
    ):
        self.blender_exe = blender_exe
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds

    def run_script(
        self,
        script: Path,
        args: list[str],
        timeout_seconds: int | None = None,
        max_retries: int | None = None,
    ) -> dict[str, Any]:
        """Runs `blender --background --python <script> -- <args...>`.
        Always returns a dict with:
            ran           bool  -- False if Blender itself never started/finished
            returncode    int | None
            stdout_tail   str   -- last ~500 chars of stdout, for diagnostics
            stderr_tail   str   -- last ~500 chars of stderr, for diagnostics
            reason        str | None -- set when ran is False
            attempts      int   -- how many times Blender was actually launched
        Never raises: FileNotFoundError / TimeoutExpired are caught and
        turned into a normal (ran=False) result so lanes don't need
        try/except around every call.

        A missing Blender executable is never retried -- a path that
        doesn't exist won't start existing on attempt 2. A timeout or a
        non-zero exit code IS retried up to max_retries times, since those
        can be transient (a GPU driver hiccup, a momentary resource
        contention, etc.).
        """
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
    """Combines a BlenderAgent result's stdout/stderr tails into one
    readable failure-detail string, so a lane failure shows what the
    script printed as well as what it errored with."""
    parts = []
    if result.get("stdout_tail"):
        parts.append(f"stdout: {result['stdout_tail']}")
    if result.get("stderr_tail"):
        parts.append(f"stderr: {result['stderr_tail']}")
    return " | ".join(parts) if parts else "(no output captured)"


class MeshLane(Lane):
    """Runs the real headless Blender build via a BlenderAgent, following the
    working pattern:
        blender.exe --background --python <builder_script> -- <output_prefix>

    Once the build succeeds, runs a second headless Blender call against the
    resulting .blend using MESH_INSPECTOR_SCRIPT to get real geometry stats
    (tri count, world-space bounds, manifold-ness) -- bpy only exists inside
    Blender's own Python, so this can't be done in-process. verify() then
    checks those stats against ticket.constraints:
        max_tris          -- int, fails if tri_count exceeds it
        max_dimension_m   -- float, fails if the largest bbox dimension exceeds it
        require_manifold  -- bool, fails if the mesh has non-manifold edges
    Any constraint left unset is simply not checked.
    """

    name = "mesh_lane"

    def __init__(self, agent: BlenderAgent):
        self.agent = agent

    def plan(self, ticket: Ticket) -> dict[str, Any]:
        builder_name = ASSET_TYPE_BUILDER_SCRIPTS.get(ticket.asset_type)
        return {
            "builder_name": builder_name,
            "builder_script": (BLENDER_AGENTS_DIR / builder_name) if builder_name else None,
            "output_prefix": PROJECT / "generated_models" / ticket.asset_name,
        }

    def execute(self, ticket: Ticket, plan: dict[str, Any]) -> dict[str, Any]:
        if plan["builder_name"] is None:
            return {"ran": False, "stage": "unmapped",
                     "reason": f"No builder script registered for asset_type {ticket.asset_type!r}."}

        builder_script: Path = plan["builder_script"]
        if not builder_script.exists():
            return {"ran": False, "stage": "missing_builder", "reason": f"Builder script missing: {builder_script}"}

        output_prefix: Path = plan["output_prefix"]
        output_prefix.parent.mkdir(parents=True, exist_ok=True)

        build = self.agent.run_script(builder_script, [str(output_prefix)])
        if not build["ran"]:
            return {**build, "stage": "blender_unavailable"}
        if build["returncode"] != 0:
            return {"ran": True, "stage": "build_failed", "returncode": build["returncode"],
                     "detail": _format_diagnostic(build)}

        expected_blend = output_prefix.with_suffix(".blend")
        if not expected_blend.exists():
            return {"ran": True, "stage": "build_failed", "returncode": build["returncode"],
                     "detail": f"Blender exited 0 but expected output missing: {expected_blend}"}

        # Build succeeded and the file exists -- now check what's actually in it.
        report_path = output_prefix.with_name(output_prefix.name + "_geometry_report.json")
        inspect = self.agent.run_script(
            BLENDER_AGENTS_DIR / MESH_INSPECTOR_SCRIPT, [str(expected_blend), str(report_path)],
        )

        if not inspect["ran"]:
            return {"ran": True, "stage": "inspection_failed", "returncode": build["returncode"],
                     "expected_blend": expected_blend, "detail": inspect["reason"]}
        if inspect["returncode"] != 0:
            return {"ran": True, "stage": "inspection_failed", "returncode": build["returncode"],
                     "expected_blend": expected_blend,
                     "detail": f"mesh_inspector exited {inspect['returncode']}: {_format_diagnostic(inspect)}"}
        if not report_path.exists():
            return {"ran": True, "stage": "inspection_failed", "returncode": build["returncode"],
                     "expected_blend": expected_blend,
                     "detail": f"mesh_inspector produced no report at {report_path}"}

        try:
            geometry = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return {"ran": True, "stage": "inspection_failed", "returncode": build["returncode"],
                     "expected_blend": expected_blend, "detail": f"Could not read geometry report: {exc}"}

        return {"ran": True, "stage": "inspected", "returncode": build["returncode"],
                 "expected_blend": expected_blend, "geometry": geometry}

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

        # stage == "inspected": build succeeded and we have real geometry data.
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
            ticket.notes.append(f"mesh_lane: build succeeded but failed constraints -> {'; '.join(violations)}. ({summary})")
            log.error("mesh_lane constraint violations for %s: %s", ticket.asset_name, violations)
            return LaneEvent(
                asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                completed_at=now(), exit_code=execution.get("returncode"),
                detail="; ".join(violations), metrics=geometry,
            )

        ticket.notes.append(f"mesh_lane: build succeeded and passed all constraints ({summary}).")
        log.info("mesh_lane constraints passed for %s: %s", ticket.asset_name, summary)
        return LaneEvent(
            asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
            completed_at=now(), exit_code=execution.get("returncode"),
            detail=str(execution["expected_blend"]), metrics=geometry,
        )


class AssemblyLane(Lane):
    """Combines separate sub-part meshes (armor, weapons, accessories, ...)
    into the asset's existing .blend -- the one MeshLane already produced --
    via a second headless Blender script (ASSEMBLY_BUILDER_SCRIPT).

    What to attach and how comes from ticket.request["parts"], a list where
    each entry looks like:
        {
            "source": "<path to a .blend file containing the part>",
            "object_name": "<optional: only import this object; omit to
                              import every object in the source file>",
            "parent_to_object": "<optional: name of an existing object in
                                  the base file to parent this part to>",
            "parent_to_bone": {"armature": "<armature object name>",
                                "bone": "<bone name>"}
                              "<optional: bone-parent this part instead,
                               e.g. attaching a sword to a hand bone>"
        }
    Give at most one of parent_to_object / parent_to_bone per part; if
    neither is given, the part is appended at its original transform with
    no parenting.

    An asset with no "parts" in its request has nothing to assemble --
    that's a normal case (not every asset has sub-parts), so it's reported
    as STATUS_COMPLETE with a note, not a failure.
    """

    name = "assembly_lane"

    def __init__(self, agent: BlenderAgent):
        self.agent = agent

    def plan(self, ticket: Ticket) -> dict[str, Any]:
        return {
            "parts": ticket.request.get("parts", []),
            "asset_blend": Path(ticket.outputs["blend"]),
        }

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

        if not result["ran"]:
            return {"ran": False, "stage": "blender_unavailable", "reason": result["reason"]}
        if result["returncode"] != 0:
            return {"ran": True, "stage": "assembly_failed", "returncode": result["returncode"],
                     "detail": _format_diagnostic(result)}
        if not report_path.exists():
            return {"ran": True, "stage": "assembly_failed", "returncode": result["returncode"],
                     "detail": f"assembly_builder produced no report at {report_path}"}

        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return {"ran": True, "stage": "assembly_failed", "returncode": result["returncode"],
                     "detail": f"Could not read assembly report: {exc}"}

        return {"ran": True, "stage": "assembled", "returncode": result["returncode"], "report": report}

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

        # stage == "assembled"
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
                completed_at=now(), exit_code=execution.get("returncode"),
                detail=failure_text, metrics=report,
            )

        ticket.notes.append(f"assembly_lane: {summary}.")
        log.info("assembly_lane succeeded for %s: %s", ticket.asset_name, summary)
        return LaneEvent(
            asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
            completed_at=now(), exit_code=execution.get("returncode"),
            detail=summary, metrics=report,
        )


class MaterialLane(Lane):
    """Loads real texture maps (albedo/normal/roughness/metallic) and
    assigns them as materials on objects in the asset's existing .blend --
    the one MeshLane/AssemblyLane already produced -- via a second headless
    Blender script (MATERIAL_BUILDER_SCRIPT).

    What to apply comes from ticket.request["materials"], a list where each
    entry looks like:
        {
            "object_name": "<name of an existing mesh object>",
            "material_name": "<name for the new Blender material>",
            "albedo": "<optional path to a base color texture>",
            "normal": "<optional path to a normal map texture>",
            "roughness": "<optional path to a roughness texture>",
            "metallic": "<optional path to a metallic texture>"
        }
    At least one texture map must be given per entry. Any issue -- a
    missing object, a missing texture file, anything in the report's
    "failures" list -- fails the whole lane, the same policy as
    mesh_lane/assembly_lane: partial success isn't reported as success.

    An asset with no "materials" in its request has nothing to apply --
    that's a normal case, reported as STATUS_COMPLETE with a note, not a
    failure.
    """

    name = "material_lane"

    def __init__(self, agent: BlenderAgent):
        self.agent = agent

    def plan(self, ticket: Ticket) -> dict[str, Any]:
        return {
            "materials": ticket.request.get("materials", []),
            "asset_blend": Path(ticket.outputs["blend"]),
        }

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
        materials_json_path.write_text(json.dumps(materials, indent=2), encoding="utf-8")

        result = self.agent.run_script(
            BLENDER_AGENTS_DIR / MATERIAL_BUILDER_SCRIPT,
            [str(asset_blend), str(materials_json_path), str(report_path)],
        )

        if not result["ran"]:
            return {"ran": False, "stage": "blender_unavailable", "reason": result["reason"]}
        if result["returncode"] != 0:
            return {"ran": True, "stage": "material_failed", "returncode": result["returncode"],
                     "detail": _format_diagnostic(result)}
        if not report_path.exists():
            return {"ran": True, "stage": "material_failed", "returncode": result["returncode"],
                     "detail": f"material_builder produced no report at {report_path}"}

        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return {"ran": True, "stage": "material_failed", "returncode": result["returncode"],
                     "detail": f"Could not read material report: {exc}"}

        return {"ran": True, "stage": "materialed", "returncode": result["returncode"], "report": report}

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

        # stage == "materialed"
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
                completed_at=now(), exit_code=execution.get("returncode"),
                detail=failure_text, metrics=report,
            )

        ticket.notes.append(f"material_lane: {summary}.")
        log.info("material_lane succeeded for %s: %s", ticket.asset_name, summary)
        return LaneEvent(
            asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
            completed_at=now(), exit_code=execution.get("returncode"),
            detail=summary, metrics=report,
        )


class LightingLane(Lane):
    """Adds a simple three-point-style light rig (sun key + two area
    fill/rim lights), scaled to the asset's bounding box, via a second
    headless Blender script (LIGHTING_BUILDER_SCRIPT). This is a partial,
    automatic pass meant to make preview renders readable -- it is not
    shipped game lighting (Unreal handles its own runtime lighting) and
    takes no per-asset configuration yet. Runs unconditionally whenever the
    base .blend exists.
    """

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

        if not result["ran"]:
            return {"ran": False, "stage": "blender_unavailable", "reason": result["reason"]}
        if result["returncode"] != 0:
            return {"ran": True, "stage": "lighting_failed", "returncode": result["returncode"],
                     "detail": _format_diagnostic(result)}
        if not report_path.exists():
            return {"ran": True, "stage": "lighting_failed", "returncode": result["returncode"],
                     "detail": f"lighting_builder produced no report at {report_path}"}
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return {"ran": True, "stage": "lighting_failed", "returncode": result["returncode"],
                     "detail": f"Could not read lighting report: {exc}"}

        return {"ran": True, "stage": "lit", "returncode": result["returncode"], "report": report}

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
    """Places a camera framing the whole asset and renders a quick Eevee
    preview image, via a second headless Blender script
    (CAMERA_PREVIEW_BUILDER_SCRIPT). Runs unconditionally after
    lighting_lane, using the light rig it just added. Output goes to
    ticket.outputs["previews"]/preview.png.
    """

    name = "camera_preview_lane"
    # Rendering is the one step here reasonably likely to run long on a
    # complex scene -- give it more room than the agent's 1800s default.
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

        if not result["ran"]:
            return {"ran": False, "stage": "blender_unavailable", "reason": result["reason"]}
        if result["returncode"] != 0:
            return {"ran": True, "stage": "preview_failed", "returncode": result["returncode"],
                     "detail": _format_diagnostic(result)}
        if not report_path.exists():
            return {"ran": True, "stage": "preview_failed", "returncode": result["returncode"],
                     "detail": f"camera_preview_builder produced no report at {report_path}"}

        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return {"ran": True, "stage": "preview_failed", "returncode": result["returncode"],
                     "detail": f"Could not read preview report: {exc}"}

        return {"ran": True, "stage": "previewed", "returncode": result["returncode"],
                 "report": report, "preview_png": preview_png}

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
    """Verifies the FBX/glTF export artifacts that mesh_lane's builder
    script already produces -- export currently happens inline in the
    blockout builder, not here (an earlier, deliberate decision to leave
    that as-is). This lane's job for now is purely to confirm those files
    actually landed on disk with real content, not to perform the export
    itself. No BlenderAgent needed -- plain filesystem checks.
    """

    name = "export_lane"

    def plan(self, ticket: Ticket) -> dict[str, Any]:
        return {
            "fbx": Path(ticket.outputs["fbx"]),
            "glb": Path(ticket.outputs["glb"]),
        }

    def execute(self, ticket: Ticket, plan: dict[str, Any]) -> dict[str, Any]:
        results: dict[str, Any] = {}
        for key in ("fbx", "glb"):
            path: Path = plan[key]
            exists = path.exists()
            size = path.stat().st_size if exists else 0
            results[key] = {"path": str(path), "exists": exists, "size": size}
        return results

    def verify(self, ticket: Ticket, plan: dict[str, Any], execution: dict[str, Any]) -> LaneEvent:
        problems = []
        for key, info in execution.items():
            if not info["exists"]:
                problems.append(f"{key} missing: {info['path']}")
            elif info["size"] == 0:
                problems.append(f"{key} is empty: {info['path']}")

        if problems:
            detail = "; ".join(problems)
            ticket.notes.append(f"export_lane: {detail}")
            log.error("export_lane problems for %s: %s", ticket.asset_name, problems)
            return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_FAILED,
                              completed_at=now(), detail=detail)

        summary = "; ".join(f"{k}: {v['size']} bytes" for k, v in execution.items())
        ticket.notes.append(f"export_lane: export artifacts verified ({summary}).")
        log.info("export_lane verified exports for %s: %s", ticket.asset_name, summary)
        return LaneEvent(asset_name=ticket.asset_name, lane=self.name, status=STATUS_COMPLETE,
                          completed_at=now(), detail=summary)


class QaLane(Lane):
    """Runs a lightweight validation pass over the asset's current state --
    manifold-ness across the whole combined mesh (re-checked here since
    assembly_lane can add geometry after mesh_lane's own check) and whether
    every mesh object has a material assigned -- via a second headless
    Blender script (QA_BUILDER_SCRIPT). Any problem found fails the lane,
    the same policy as the other real lanes.
    """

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

        if not result["ran"]:
            return {"ran": False, "stage": "blender_unavailable", "reason": result["reason"]}
        if result["returncode"] != 0:
            return {"ran": True, "stage": "qa_failed", "returncode": result["returncode"],
                     "detail": _format_diagnostic(result)}
        if not report_path.exists():
            return {"ran": True, "stage": "qa_failed", "returncode": result["returncode"],
                     "detail": f"qa_builder produced no report at {report_path}"}

        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return {"ran": True, "stage": "qa_failed", "returncode": result["returncode"],
                     "detail": f"Could not read QA report: {exc}"}

        return {"ran": True, "stage": "checked", "returncode": result["returncode"], "report": report}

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
    """Sends the rendered preview.png (from camera_preview_lane) to a local
    Ollama vision model for a visual QA pass -- catching problems that
    structural checks (qa_lane) can't, like a stretched texture or an
    obviously broken/missing piece that's still technically manifold and
    materialed. This is a plain HTTP call to Ollama's local API
    (OLLAMA_API_URL), not a Blender subprocess -- no BlenderAgent involved.

    Any issue the model reports fails the lane, the same strict policy as
    every other real lane here. If Ollama isn't reachable (not running, or
    no vision model pulled) that's also a failure, not a silent skip -- the
    check is meant to run, not be optional.
    """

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
            "model": OLLAMA_VISION_MODEL,
            "prompt": AI_QA_PROMPT,
            "images": [image_b64],
            "stream": False,
            "format": "json",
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


def build_lanes(blender_exe: str) -> list[Lane]:
    """Every lane in WORK_LANES now has a real implementation -- pass 1 for
    the game-asset track. WORK_LANES stays as a documentation/reference
    constant; this is the actual list run each time."""
    agent = BlenderAgent(blender_exe, max_retries=1, retry_backoff_seconds=5.0)
    return [
        MeshLane(agent),
        AssemblyLane(agent),
        MaterialLane(agent),
        LightingLane(agent),
        CameraPreviewLane(agent),
        ExportLane(),
        QaLane(agent),
        AiQaLane(),
    ]


def compute_overall_status(lane_events: list[LaneEvent]) -> str:
    """Receipt-level status derived from what actually happened, not a
    constant. FAILED beats everything; COMPLETE only if every lane is
    genuinely done; otherwise PARTIAL (a mix of complete + not-yet-wired
    lanes), which is the honest state of this pipeline today."""
    statuses = {event.status for event in lane_events}
    if STATUS_FAILED in statuses:
        return STATUS_FAILED
    if statuses == {STATUS_COMPLETE}:
        return STATUS_COMPLETE
    return "partial"


# --------------------------------------------------------------------------
# Pipeline orchestration. Note there is no per-lane branching here: every
# lane is run the same way, and the ticket is re-saved after each one so its
# notes/history reflect the pipeline's progress even if a later lane fails
# or the process is interrupted.
# --------------------------------------------------------------------------

def run_pipeline(
    asset_name: str,
    asset_type: str,
    blender_exe: str = DEFAULT_BLENDER_EXE,
    request: dict[str, Any] | None = None,
    constraints: dict[str, Any] | None = None,
    acceptance_tests: list[str] | None = None,
) -> Path:
    validate_asset_name(asset_name)

    ticket, ticket_path = create_ticket(asset_name, asset_type, request, constraints, acceptance_tests)

    lane_events: list[LaneEvent] = []
    for lane in build_lanes(blender_exe):
        event = lane.run(ticket)
        lane_events.append(event)
        ticket.history.append({
            "lane": lane.name,
            "status": event.status,
            "completed_at": event.completed_at,
        })
        save_ticket(ticket, ticket_path)

    lane_log = LaneLog(
        ticket_id=ticket.ticket_id,
        asset_name=asset_name,
        ticket=str(ticket_path),
        lane_events=lane_events,
        meaning="Lane log records what happened during work.",
    )
    lane_log_path = LANE_LOGS / f"{asset_name}_lane_log.json"
    write_json(lane_log_path, lane_log.to_dict())

    receipt = Receipt(
        receipt_id=f"RCP-{uuid.uuid4().hex[:8]}",
        ticket_id=ticket.ticket_id,
        asset_name=asset_name,
        status=compute_overall_status(lane_events),
        ticket=str(ticket_path),
        lane_log=str(lane_log_path),
        completed_at=now(),
        meaning="Receipt is proof of completed work, not the order.",
    )
    receipt_path = RECEIPTS / f"{asset_name}_receipt.json"
    write_json(receipt_path, receipt.to_dict())

    log.info("Ticket: %s", ticket_path)
    log.info("Lane log: %s", lane_log_path)
    log.info("Receipt: %s", receipt_path)
    return receipt_path


# --------------------------------------------------------------------------
# Batch orchestration: multiple assets run one after another, moving
# straight to the next as soon as one finishes. Deliberately simple for now
# -- no concurrency. Each run_pipeline call already owns everything it
# touches (its own Ticket, its own BlenderAgent, its own ticket/lane_log/
# receipt files), so if/when concurrency is wanted later, swapping this loop
# for a thread pool is a small, isolated change -- nothing about run_pipeline
# itself needs to change.
# --------------------------------------------------------------------------

def run_batch(
    specs: list[dict[str, Any]],
    blender_exe: str = DEFAULT_BLENDER_EXE,
) -> dict[str, Any]:
    """Runs multiple asset pipelines sequentially.

    Each spec is a dict: {"asset": ..., "type": ..., "request": {...},
    "constraints": {...}, "acceptance_tests": [...]} -- only "asset" and
    "type" are required.

    Returns {"results": {asset_name: receipt_path}, "errors": {asset_name: message}}.
    A failure in one asset's pipeline (including an unexpected exception) is
    isolated to that asset and doesn't stop the rest of the batch.
    """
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
            )
            results[asset_name] = str(receipt_path)
        except Exception as exc:  # noqa: BLE001 -- isolate any one asset's failure from the rest of the batch
            log.error("Batch run failed for %s: %s", asset_name, exc)
            errors[asset_name] = str(exc)

    log.info("Batch complete: %d succeeded, %d errored.", len(results), len(errors))
    return {"results": results, "errors": errors}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the Blender ticket pipeline for one asset.")
    parser.add_argument("--asset", default="arena_proxy_oval", help="Asset name (used in filenames).")
    parser.add_argument("--type", dest="asset_type", default="arena_proxy", help="Asset type.")
    parser.add_argument(
        "--blender-exe",
        dest="blender_exe",
        default=DEFAULT_BLENDER_EXE,
        help="Path to blender.exe (used for asset types with a registered builder script).",
    )
    parser.add_argument(
        "--request-json", dest="request_json", default=None,
        help="JSON object describing what's being asked for, e.g. '{\"description\": \"oval arena, 40m diameter\"}'.",
    )
    parser.add_argument(
        "--constraints-json", dest="constraints_json", default=None,
        help="JSON object of hard constraints, e.g. '{\"max_tris\": 50000}'.",
    )
    parser.add_argument(
        "--acceptance-tests-json", dest="acceptance_tests_json", default=None,
        help="JSON array of acceptance test descriptions, e.g. '[\"mesh is manifold\", \"origin at world zero\"]'.",
    )
    parser.add_argument(
        "--manifest", dest="manifest", default=None,
        help=(
            "Path to a JSON file listing multiple assets to build one after another, e.g. "
            "[{\"asset\": \"gladiator_1137\", \"type\": \"gladiator\"}, "
            "{\"asset\": \"arena_proxy_oval\", \"type\": \"arena_proxy\", \"constraints\": {\"max_tris\": 50000}}]. "
            "When given, --asset/--type/--request-json/--constraints-json/--acceptance-tests-json are ignored."
        ),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)

    if args.manifest:
        specs = json.loads(Path(args.manifest).read_text(encoding="utf-8-sig"))
        summary = run_batch(specs, args.blender_exe)
        print(json.dumps(summary, indent=2))
        return

    request = json.loads(args.request_json) if args.request_json else None
    constraints = json.loads(args.constraints_json) if args.constraints_json else None
    acceptance_tests = json.loads(args.acceptance_tests_json) if args.acceptance_tests_json else None
    run_pipeline(args.asset, args.asset_type, args.blender_exe, request, constraints, acceptance_tests)


if __name__ == "__main__":
    main()
