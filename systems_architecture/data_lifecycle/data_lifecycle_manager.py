from __future__ import annotations

import json
import zipfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
POLICY_PATH = ROOT / "systems_architecture" / "data_lifecycle" / "policy.json"
REPORT_DIR = ROOT / "systems_architecture" / "data_lifecycle" / "reports"
ARCHIVE_DIR = ROOT / "systems_architecture" / "data_lifecycle" / "archives"


@dataclass
class FileRecord:
    path: str
    size_bytes: int
    age_days: float
    state: str


def load_policy() -> dict[str, Any]:
    return json.loads(POLICY_PATH.read_text(encoding="utf-8"))


def should_skip(path: Path, skip_dirs: list[str]) -> bool:
    return any(part in skip_dirs for part in path.parts)


def classify_file(path: Path, active_days: int, dormant_days: int) -> FileRecord:
    stat = path.stat()
    modified = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
    now = datetime.now(tz=timezone.utc)
    age_days = (now - modified).total_seconds() / 86400

    if age_days <= active_days:
        state = "ACTIVE"
    elif age_days <= dormant_days:
        state = "DORMANT"
    else:
        state = "ARCHIVE_CANDIDATE"

    return FileRecord(
        path=str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path),
        size_bytes=stat.st_size,
        age_days=round(age_days, 3),
        state=state,
    )


def scan_files() -> list[FileRecord]:
    policy = load_policy()
    records: list[FileRecord] = []

    active_days = int(policy["active_days"])
    dormant_days = int(policy["dormant_days"])
    skip_dirs = list(policy["skip_dirs"])
    allowed_extensions = set(policy["archive_extensions"])

    for target in policy["scan_targets"]:
        target_path = ROOT / target
        if not target_path.exists():
            continue

        for path in target_path.rglob("*"):
            if not path.is_file() or should_skip(path, skip_dirs):
                continue

            if path.suffix.lower() not in allowed_extensions:
                continue

            records.append(classify_file(path, active_days, dormant_days))

    return records


def write_report(records: list[FileRecord]) -> Path:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    now = datetime.now().strftime("%Y%m%d_%H%M%S")
    report_path = REPORT_DIR / f"data_lifecycle_report_{now}.json"

    summary = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "total_files": len(records),
        "total_size_bytes": sum(record.size_bytes for record in records),
        "states": {
            "ACTIVE": sum(1 for record in records if record.state == "ACTIVE"),
            "DORMANT": sum(1 for record in records if record.state == "DORMANT"),
            "ARCHIVE_CANDIDATE": sum(
                1 for record in records if record.state == "ARCHIVE_CANDIDATE"
            ),
        },
        "files": [asdict(record) for record in records],
    }

    report_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return report_path


def create_safe_archive(records: list[FileRecord]) -> Path | None:
    candidates = [record for record in records if record.state == "ARCHIVE_CANDIDATE"]

    if not candidates:
        return None

    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now().strftime("%Y%m%d_%H%M%S")
    archive_path = ARCHIVE_DIR / f"archive_candidates_{now}.zip"

    with zipfile.ZipFile(archive_path, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        for record in candidates:
            source = ROOT / record.path
            if source.exists():
                archive.write(source, arcname=record.path)

    return archive_path


def main() -> None:
    records = scan_files()
    report_path = write_report(records)
    archive_path = create_safe_archive(records)

    print(f"Data lifecycle report: {report_path}")

    if archive_path:
        print(f"Safe archive created: {archive_path}")
    else:
        print("No archive candidates found.")

    print("No files deleted. Safe archive mode only.")


if __name__ == "__main__":
    main()
