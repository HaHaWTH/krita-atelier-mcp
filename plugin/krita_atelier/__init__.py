"""Krita loads this package from its Python plugin directory."""

import json
import traceback
from pathlib import Path

from krita import Krita

_config = json.loads(Path(__file__).with_name("installation.json").read_text("utf-8-sig"))
_run = Path(_config["home"]) / ".local" / "run"
if _run.parent.parent.is_dir():
    _run.mkdir(parents=True, exist_ok=True)
    try:
        from .bridge import Atelier

        _plugin = Atelier(Krita.instance(), _config)
        Krita.instance().addExtension(_plugin)
    except Exception:
        try:
            (_run / "startup-error.log").write_text(traceback.format_exc(), encoding="utf-8")
        except OSError:
            traceback.print_exc()
        raise
