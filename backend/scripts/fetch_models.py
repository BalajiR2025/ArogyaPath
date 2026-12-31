"""Download and SHA-256 verify quantised ONNX embedding and reranker models."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import urllib.request

BACKEND_DIR = Path(__file__).resolve().parents[1]
MANIFEST_PATH = BACKEND_DIR / "app" / "schemes" / "models_manifest.json"
MODELS_DIR = BACKEND_DIR / "app" / "schemes" / "models"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch_all(*, verify_only: bool = False) -> int:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    total_bytes = 0

    for model in manifest.get("models", []):
        for file_spec in model.get("files", []):
            rel = file_spec["local_path"]
            dest = MODELS_DIR / rel
            expected_sha = file_spec["sha256"]
            url = file_spec["url"]

            if dest.exists() and sha256_file(dest) == expected_sha:
                size = dest.stat().st_size
                total_bytes += size
                print(f"[models] OK {rel} ({size / (1024 * 1024):.2f} MB)")
                continue

            if verify_only:
                print(f"[models] MISSING OR MISMATCH: {rel}", file=sys.stderr)
                return 1

            dest.parent.mkdir(parents=True, exist_ok=True)
            print(f"[models] Downloading {rel} from {url} ...")
            tmp_dest = dest.with_suffix(dest.suffix + ".tmp")
            urllib.request.urlretrieve(url, tmp_dest)
            actual_sha = sha256_file(tmp_dest)
            if actual_sha != expected_sha:
                tmp_dest.unlink(missing_ok=True)
                print(
                    f"[models] CHECKSUM MISMATCH for {rel}: expected {expected_sha}, got {actual_sha}",
                    file=sys.stderr,
                )
                return 1
            tmp_dest.replace(dest)
            size = dest.stat().st_size
            total_bytes += size
            print(f"[models] Verified {rel} ({size / (1024 * 1024):.2f} MB)")

    print(f"[models] Total verified model footprint: {total_bytes / (1024 * 1024):.2f} MB")
    return 0


if __name__ == "__main__":
    verify_flag = "--verify-only" in sys.argv
    raise SystemExit(fetch_all(verify_only=verify_flag))
