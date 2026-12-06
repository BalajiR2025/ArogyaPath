"""Evaluation harness for ArogyaPath (M10)."""

from pathlib import Path
import sys

# Ensure backend `app` package is importable when running `python -m evaluation.*` from repo root.
_REPO_ROOT = Path(__file__).resolve().parent.parent
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))
