"""Render a private offline listening worksheet. No network requests or auto-pass."""

import json
from pathlib import Path

from .quality import DIMENSIONS
from .workspace import digest


def player(sheet):
    data = {"sheet": sheet, "key": digest(sheet), "dimensions": DIMENSIONS}
    template = Path(__file__).with_name("review.html").read_text(encoding="utf8")
    return template.replace("__PAYLOAD__", json.dumps(data).replace("<", r"\u003c"))
