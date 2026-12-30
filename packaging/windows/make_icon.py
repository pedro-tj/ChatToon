"""Regenerate chattoon.ico from data/chattoon.svg (needs PySide6).

Usage: python packaging/windows/make_icon.py
"""

from pathlib import Path

from PySide6.QtCore import QByteArray, QBuffer, QIODevice
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parents[2]
SIZES = (16, 24, 32, 48, 64, 128, 256)


def png_bytes(renderer: QSvgRenderer, size: int) -> bytes:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def main() -> None:
    QGuiApplication([])
    renderer = QSvgRenderer(str(ROOT / "data" / "chattoon.svg"))
    images = [(size, png_bytes(renderer, size)) for size in SIZES]
    # ICO container with PNG-compressed entries (Windows Vista and newer).
    header = (0).to_bytes(2, "little") + (1).to_bytes(2, "little") + len(images).to_bytes(2, "little")
    offset = 6 + 16 * len(images)
    entries, payload = b"", b""
    for size, data in images:
        entries += bytes([size % 256, size % 256, 0, 0]) + (1).to_bytes(2, "little") \
            + (32).to_bytes(2, "little") + len(data).to_bytes(4, "little") + offset.to_bytes(4, "little")
        payload += data
        offset += len(data)
    out = Path(__file__).with_name("chattoon.ico")
    out.write_bytes(header + entries + payload)
    print(f"{out} ({out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
