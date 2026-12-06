"""Test-split contamination guard: tracks rules/prompts fingerprints across dev and test runs."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DEV_LOG_PATH = REPO_ROOT / "evaluation" / "results" / "dev_run_log.json"


class TestSplitGuardError(RuntimeError):
    """Raised when running --split test without --confirm-final or with stale dev fingerprint."""

    __test__ = False


def sha256_file(path: Path) -> str:
    """Compute hex SHA-256 digest of a file."""
    hasher = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def compute_artifacts_fingerprint(repo_root: Path = REPO_ROOT) -> str:
    """Compute deterministic SHA-256 across all triage rules, ontology/lexicons, and prompts."""
    patterns = [
        ("backend/app/triage/rules", "*.yaml"),
        ("backend/app/triage", "*.yaml"),
        ("backend/app/llm/prompts", "*.txt"),
        ("evaluation/prompts", "*.txt"),
    ]
    files: list[Path] = []
    for rel_dir, glob_pat in patterns:
        base = repo_root / rel_dir
        if base.exists():
            files.extend(sorted(base.glob(glob_pat)))

    # Deduplicate while preserving deterministic relative-path sort order
    unique_files = sorted(
        {p.resolve() for p in files},
        key=lambda p: p.relative_to(repo_root.resolve()).as_posix(),
    )
    hasher = hashlib.sha256()
    for path in unique_files:
        rel = path.relative_to(repo_root.resolve()).as_posix()
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\x00")
        hasher.update(path.read_bytes())
        hasher.update(b"\n")
    return hasher.hexdigest()


def load_dev_run_log(log_path: Path = DEFAULT_DEV_LOG_PATH) -> list[dict[str, Any]]:
    """Read logged dev runs from disk."""
    if not log_path.exists():
        return []
    raw = json.loads(log_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        return []
    return [dict(item) for item in raw]


def log_dev_run(
    log_path: Path = DEFAULT_DEV_LOG_PATH,
    *,
    system: str,
    ablation: str,
    provider: str,
    data_sha256: str,
    artifacts_sha256: str,
    result_file: str,
) -> dict[str, Any]:
    """Append a dev run record so subsequent test runs can verify rule/prompt parity."""
    entries = load_dev_run_log(log_path)
    entry = {
        "logged_at": datetime.now(timezone.utc).isoformat(),
        "system": system,
        "ablation": ablation,
        "provider": provider,
        "data_sha256": data_sha256,
        "artifacts_sha256": artifacts_sha256,
        "result_file": result_file,
    }
    entries.append(entry)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(json.dumps(entries, indent=2), encoding="utf-8")
    return entry


def verify_test_split_allowed(
    log_path: Path = DEFAULT_DEV_LOG_PATH,
    *,
    confirm_final: bool,
    current_artifacts_sha256: str,
) -> dict[str, Any]:
    """Enforce --confirm-final and unchanged rules/prompts since the latest logged dev run."""
    if not confirm_final:
        raise TestSplitGuardError(
            "Guard blocked --split test: pass --confirm-final explicitly to evaluate the test holdout."
        )
    entries = load_dev_run_log(log_path)
    if not entries:
        raise TestSplitGuardError(
            "Guard blocked --split test: no dev run is logged yet. Run with --split dev first."
        )
    latest_dev = entries[-1]
    if latest_dev.get("artifacts_sha256") != current_artifacts_sha256:
        raise TestSplitGuardError(
            "Guard blocked --split test: rules or prompts changed after the last dev run "
            f"(dev={latest_dev.get('artifacts_sha256')[:12]} vs current={current_artifacts_sha256[:12]}). "
            "Run --split dev again before running --split test."
        )
    return latest_dev
