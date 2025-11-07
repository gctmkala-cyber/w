from __future__ import annotations

import json
import pathlib
from typing import Dict, List


SELECTORS_PATH = pathlib.Path("selectors_db.json")


def load_selectors() -> Dict[str, List[str]]:
    if not SELECTORS_PATH.exists():
        return {}
    with SELECTORS_PATH.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    return {key: [str(value) for value in values] for key, values in data.items()}


__all__ = ["load_selectors", "SELECTORS_PATH"]
