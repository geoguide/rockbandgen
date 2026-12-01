from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODELS_DIR = ROOT / "models"
STRUM_DIR = ROOT / "vendor" / "strum"
WORK_DIR = ROOT / "work"
OUT_DIR = ROOT / "out"
BP_PYTHON = ROOT / ".venvs" / "basicpitch" / "bin" / "python"
