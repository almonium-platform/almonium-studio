"""The model of each line that is in use, for the dictionary's scripts: the Studio's table, read by its path.

A script names a line (`codex:astra:medium`, `claude:opus:high`) and never a version; `seat` and `current` say
which model that is today (src/almonium_studio/ai/models.py, the one place a version is written). What a script
keeps of a call (the reader of a review, the folder of a writer's answers) holds the model's full name.
"""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("almonium_current_models", Path(__file__).resolve().parents[1] / "src" / "almonium_studio" / "ai" / "models.py")
_models = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_models)

CURRENT, current, seat, superseded, kept_seat = _models.CURRENT, _models.current, _models.seat, _models.superseded, _models.kept_seat
