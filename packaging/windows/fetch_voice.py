"""Download the bundled Piper voice for the Windows build (CI and local builds).

The voice model is not committed to git (63 MB). It comes from the official
piper-voices repository on Hugging Face and is checked against a pinned
SHA-256, so a changed or corrupted download fails the build instead of
shipping inside the .exe.

Usage: python packaging/windows/fetch_voice.py [destination-folder]
Default destination: build/voices/piper (where chattoon.spec looks).
"""

from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/pt/pt_BR/faber/medium"
FILES = {
    "pt_BR-faber-medium.onnx": "75e913eb463db0b6ac7ddf68d3e4c9ac19ace36dc3b710a81039b448352b8ffc",
    "pt_BR-faber-medium.onnx.json": "6b6801319e5a70aa4d75c63343515f55d1cd671ecd1ac511586bc16216812261",
}


def fetch(dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        target = dest / name
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == expected:
            print(f"{name}: already there, checksum ok")
            continue
        print(f"{name}: downloading from {BASE}/{name}")
        with urllib.request.urlopen(f"{BASE}/{name}", timeout=120) as response:  # noqa: S310 - fixed URL
            data = response.read()
        digest = hashlib.sha256(data).hexdigest()
        if digest != expected:
            raise SystemExit(f"{name}: checksum mismatch (got {digest}, expected {expected})")
        target.write_bytes(data)
        print(f"{name}: {len(data) / 1_000_000:.1f} MB, checksum ok")


if __name__ == "__main__":
    fetch(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("build/voices/piper"))
