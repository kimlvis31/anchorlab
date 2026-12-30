"""Prepare the repository virtual environment without starting the GUI."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".venv"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def install():
    if sys.version_info < (3, 11):
        sys.exit("AnchorLab requires Python 3.11 or newer. See README.md.")
    if not PYTHON.is_file():
        if ENV.exists() and any(ENV.iterdir()) and not (ENV / "pyvenv.cfg").is_file():
            sys.exit("Existing .venv is not a Python environment. See README.md.")
        print("Creating AnchorLab .venv ...", flush=True)
        subprocess.run([sys.executable, "-I", "-m", "venv", ENV], check=True)
    if not (ENV / "pyvenv.cfg").is_file():
        sys.exit("Invalid .venv. See README.md.")

    print("Installing AnchorLab and runtime dependencies ...", flush=True)
    subprocess.run(
        [PYTHON, "-I", "-m", "pip", "install", "--disable-pip-version-check", "-e", "."],
        cwd=ROOT,
        check=True,
    )
    print("AnchorLab setup complete.")


if __name__ == "__main__":
    try:
        install()
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
    except OSError as error:
        sys.exit(f"AnchorLab setup failed: {error}")
