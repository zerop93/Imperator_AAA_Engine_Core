from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]

PRIVATE_PATTERNS = [
    "giggl",
    "barbatos",
    "C:\\Users\\",
    "/home/giggl",
    "/mnt/c/Users/giggl",
    "OneDrive",
    "AppData",
    ".ssh",
    "api_key",
    "apikey",
    "token",
    "secret",
]

SKIP_DIRS = {
    ".git",
    ".venv",
    "__pycache__",
    "Binaries",
    "Intermediate",
    "Saved",
    "DerivedDataCache",
}


def should_skip(path: Path) -> bool:
    return any(part in SKIP_DIRS for part in path.parts)


def scan() -> list[str]:
    hits: list[str] = []

    for path in ROOT.rglob("*"):
        if should_skip(path) or not path.is_file():
            continue

        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        for pattern in PRIVATE_PATTERNS:
            if pattern.lower() in text.lower():
                hits.append(f"{path}: contains {pattern}")
                break

    return hits


def main() -> None:
    hits = scan()

    if hits:
        print("SECURITY AUDIT FAILED")
        for hit in hits:
            print(hit)
        raise SystemExit(1)

    print("SECURITY AUDIT PASSED")


if __name__ == "__main__":
    main()
