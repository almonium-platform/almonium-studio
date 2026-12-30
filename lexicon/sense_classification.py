"""Pilot scripts use the same standalone renderer and prompt as production Studio."""

import importlib.util
from pathlib import Path

_path = Path(__file__).resolve().parents[1] / "src/almonium_studio/dictionary/classifier/__init__.py"
_spec = importlib.util.spec_from_file_location("almonium_sense_classifier", _path)
_classifier = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_classifier)
instructions = _classifier.instructions
