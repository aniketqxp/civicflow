"""Saved Azure responses for the synthetic sample images, so the demo runs with no Azure calls.

Only images committed under imgs/ can be replayed: a saved response is paired with its image
by file name, and an upload is matched to the image by content hash. Anything else has no
replay, so an arbitrary file can never be answered with another document's values.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMAGES = ROOT / "imgs"
FIXTURE_DIRS = {
    "ticket": [ROOT / "fixtures" / "azure" / "tickets",
               ROOT / "runs" / "20261112T213257Z" / "adi-layout"],   # Sprint 5 run, read only
    "log": [ROOT / "fixtures" / "azure" / "logs"],
}
MODEL_ID = "prebuilt-layout"


def key_for(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def fixture_for(image_name: str, doc: str) -> Path | None:
    for folder in FIXTURE_DIRS[doc]:
        path = folder / f"{Path(image_name).stem}.raw.json"
        if path.exists():
            return path
    return None


def find(key: str, doc: str) -> Path | None:
    """The saved response for an upload with this content hash, if it is a known sample."""
    for image in sorted(IMAGES.glob("*.png")):
        if key_for(image.read_bytes()) == key:
            return fixture_for(image.name, doc)
    return None


def load(path: Path) -> dict:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if raw.get("modelId") != MODEL_ID:
        raise ValueError(f"{path.name}: not a {MODEL_ID} response")
    return raw
