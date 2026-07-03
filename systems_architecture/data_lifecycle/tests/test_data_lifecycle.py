from pathlib import Path

from systems_architecture.data_lifecycle.data_lifecycle_manager import (
    FileRecord,
    classify_file,
)


def test_file_record_state_is_valid(tmp_path: Path) -> None:
    file_path = tmp_path / "sample.log"
    file_path.write_text("test", encoding="utf-8")

    record = classify_file(file_path, active_days=14, dormant_days=30)

    assert isinstance(record, FileRecord)
    assert record.state in {"ACTIVE", "DORMANT", "ARCHIVE_CANDIDATE"}
    assert record.size_bytes == 4
