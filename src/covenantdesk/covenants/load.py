"""Load a reviewed covenant file (data/covenants/<issuer>_<isin>.json)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from covenantdesk.covenants.model import Covenant


def load_covenant_file(path: Path) -> tuple[dict[str, Any], list[Covenant]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    covenants = [Covenant.model_validate(c) for c in raw.pop("covenants")]
    return raw, covenants
