"""Python environment selection and automatic .venv bootstrap/re-exec.

Uses standard-library modules only so `main.py` can bootstrap `.venv` before
importing third-party packages (requests, python-docx, playwright).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import venv
from pathlib import Path
from typing import Optional

from .user_profile import PROFILE_FILE, ROOT, UserProfile

ENV_VENV = "venv"
ENV_SYSTEM = "system"


def is_project_venv_active(root: Path = ROOT) -> bool:
    """Return True if the current Python interpreter runs inside root/.venv."""
    venv_dir = (root / ".venv").resolve()
    try:
        prefix = Path(sys.prefix).resolve()
    except OSError:
        return False
    return prefix == venv_dir


def _venv_python(root: Path = ROOT) -> Path:
    if os.name == "nt":
        return root / ".venv" / "Scripts" / "python.exe"
    return root / ".venv" / "bin" / "python"


def prompt_environment_type(current: str = "") -> str:
    """Ask the user whether to run in a local .venv or the system Python."""
    default = current if current in (ENV_VENV, ENV_SYSTEM) else ENV_VENV
    print("\nWhich Python environment should employim use?")
    print("  1. Project virtual environment (.venv) [recommended]")
    print("  2. System / active Python environment")
    while True:
        raw = input(
            f"Environment (1/2 or venv/system) [{default}]: "
        ).strip().lower()
        if not raw:
            return default
        if raw in ("1", "venv", "v"):
            return ENV_VENV
        if raw in ("2", "system", "sys", "s"):
            return ENV_SYSTEM
        print("  Please enter 'venv' (1) or 'system' (2).")


def _configured_env_type(profile: Optional[UserProfile]) -> str:
    if profile is not None and profile.environment_type:
        return profile.environment_type
    if PROFILE_FILE.exists():
        try:
            data = json.loads(PROFILE_FILE.read_text(encoding="utf-8"))
            return str(data.get("environment_type", ""))
        except (OSError, json.JSONDecodeError):
            pass
    return ""


def ensure_environment(profile: Optional[UserProfile] = None,
                       root: Path = ROOT) -> None:
    """Create/activate root/.venv and re-exec if ENV_VENV is configured."""
    env_type = _configured_env_type(profile)
    if env_type != ENV_VENV:
        return
    if is_project_venv_active(root) or os.environ.get("EMPLOYIM_VENV_ACTIVE"):
        return

    venv_dir = root / ".venv"
    py = _venv_python(root)
    if not py.exists():
        print(f"Creating virtual environment in {venv_dir} ...")
        venv.create(venv_dir, with_pip=True)
        req = root / "requirements.txt"
        if req.is_file():
            print("Installing dependencies from requirements.txt ...")
            subprocess.check_call(
                [str(py), "-m", "pip", "install", "-r", str(req)]
            )

    env = os.environ.copy()
    env["EMPLOYIM_VENV_ACTIVE"] = "1"
    existing_pp = env.get("PYTHONPATH", "")
    root_str = str(root)
    if root_str not in existing_pp.split(os.pathsep):
        env["PYTHONPATH"] = (
            f"{root_str}{os.pathsep}{existing_pp}" if existing_pp else root_str
        )

    cmd = [str(py), "-m", "apply_bot.main", *sys.argv[1:]]
    if os.name == "nt":
        raise SystemExit(subprocess.call(cmd, env=env))
    os.execve(str(py), cmd, env)