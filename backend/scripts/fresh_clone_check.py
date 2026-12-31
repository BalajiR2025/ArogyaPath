"""Fresh-clone verification script.

Clones the repository into a temporary directory (excluding all gitignored files),
runs Alembic migrations, verifies the FastAPI backend boots and serves /health,
and runs pytest. Use --skip-install when running locally in an existing Python env.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def _run(cmd: list[str], cwd: Path, env: dict[str, str]) -> None:
    print(f"[fresh-clone-check] $ {' '.join(cmd)} (cwd={cwd})")
    subprocess.run(cmd, cwd=str(cwd), env=env, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify ArogyaPath from a clean git clone.")
    parser.add_argument(
        "--source",
        default=str(Path(__file__).resolve().parents[2]),
        help="Path or URL of the git repository to clone.",
    )
    parser.add_argument(
        "--skip-install",
        action="store_true",
        help="Skip creating a virtualenv and pip-installing requirements.txt.",
    )
    parser.add_argument(
        "--pytest-args",
        nargs="*",
        default=["-q"],
        help="Extra arguments passed to pytest.",
    )
    args = parser.parse_args()

    tmp_dir = Path(tempfile.mkdtemp(prefix="arogyapath_fresh_clone_"))
    try:
        clone_dir = tmp_dir / "repo"
        base_env = os.environ.copy()
        source_arg = str(Path(args.source).resolve()) if Path(args.source).exists() else args.source
        _run(["git", "clone", "--no-hardlinks", source_arg, str(clone_dir)], cwd=tmp_dir, env=base_env)

        backend_dir = clone_dir / "backend"
        if args.skip_install:
            py_exe = sys.executable
        else:
            venv_dir = tmp_dir / "venv"
            _run([sys.executable, "-m", "venv", str(venv_dir)], cwd=tmp_dir, env=base_env)
            py_exe = str(
                venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            )
            _run([py_exe, "-m", "pip", "install", "--upgrade", "pip"], cwd=backend_dir, env=base_env)
            _run([py_exe, "-m", "pip", "install", "-r", "requirements.txt"], cwd=backend_dir, env=base_env)

        db_path = tmp_dir / "fresh_clone.db"
        run_env = base_env.copy()
        run_env["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
        run_env["JWT_SECRET"] = "fresh-clone-check-jwt-secret-0123456789abcdef0123456789abcdef"
        run_env["ENVIRONMENT"] = "development"
        run_env["LLM_PROVIDER"] = "none"
        run_env["ALLOW_EXTERNAL_LLM"] = "false"

        _run([py_exe, "-m", "alembic", "upgrade", "head"], cwd=backend_dir, env=run_env)
        _run([py_exe, "scripts/fetch_models.py"], cwd=backend_dir, env=run_env)
        _run([py_exe, "-m", "app.schemes.indexer"], cwd=backend_dir, env=run_env)
        _run(
            [
                py_exe,
                "-c",
                (
                    "from fastapi.testclient import TestClient; "
                    "from app.main import create_app; "
                    "c = TestClient(create_app()); "
                    "r = c.get('/health'); "
                    "assert r.status_code == 200, r.text; "
                    "print('health:', r.json())"
                ),
            ],
            cwd=backend_dir,
            env=run_env,
        )
        _run(
            [
                py_exe,
                "-c",
                (
                    "import faiss, pytest, sys; "
                    f"sys.exit(pytest.main({args.pytest_args!r}))"
                ),
            ],
            cwd=backend_dir,
            env=run_env,
        )
        print("[fresh-clone-check] SUCCESS")
        return 0
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
