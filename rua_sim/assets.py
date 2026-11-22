"""Find the SO-101 model that hebbian-rua installs, on any OS and install layout."""

import os
import platform
import sys
import sysconfig
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def robot_urdf() -> Path:
    """The SO-101 URDF bundled with hebbian-rua (meshes sit beside it)."""
    candidates = [
        REPO / ".venv/share/hebbian-robot-use/robots/so101/robot.urdf",
        Path(sysconfig.get_path("data")) / "share/hebbian-robot-use/robots/so101/robot.urdf",
        Path(sys.prefix) / "share/hebbian-robot-use/robots/so101/robot.urdf",
    ]
    for path in candidates:
        if path.is_file():
            return path
    raise SystemExit(
        "Can't find the SO-101 model from hebbian-rua. Run from the rua-practice folder "
        "with `uv run` so the project's .venv is used (run `uv sync` once first)."
    )


def choose_gl_backend() -> None:
    """Off-screen rendering: Apple's OpenGL on a Mac, EGL on Linux/WSL."""
    if platform.system() == "Darwin":
        os.environ.setdefault("MUJOCO_GL", "cgl")
    else:
        os.environ.setdefault("MUJOCO_GL", "egl")  # try MUJOCO_GL=osmesa if EGL fails
