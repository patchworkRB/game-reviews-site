#!/usr/bin/env python3
"""Generate dependency-free abstract PNG cover art for the seeded games."""

import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "static" / "images"

COVERS = {
    "astro-bot.png": ((15, 42, 80), (99, 220, 255), (246, 240, 223), 1),
    "elden-ring.png": ((24, 20, 20), (216, 177, 93), (93, 68, 39), 2),
    "forza-horizon-5.png": ((35, 19, 64), (255, 115, 149), (255, 190, 75), 3),
    "zelda-totk.png": ((8, 54, 53), (121, 230, 190), (226, 255, 221), 4),
    "street-fighter-6.png": ((31, 22, 38), (255, 121, 94), (90, 154, 255), 5),
    "baldurs-gate-3.png": ((28, 19, 43), (181, 154, 255), (255, 102, 87), 6),
}


def blend(a, b, t):
    return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))


def png(path: Path, width: int, height: int, pixels: bytes):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    scanlines = b"".join(b"\x00" + pixels[y * width * 3 : (y + 1) * width * 3] for y in range(height))
    data = b"\x89PNG\r\n\x1a\n"
    data += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    data += chunk(b"IDAT", zlib.compress(scanlines, 9))
    data += chunk(b"IEND", b"")
    path.write_bytes(data)


def make_cover(path: Path, dark, accent, highlight, seed):
    width, height = 560, 700
    buf = bytearray(width * height * 3)
    for y in range(height):
        for x in range(width):
            nx, ny = x / width, y / height
            wave = .5 + .5 * math.sin(nx * (10 + seed) + ny * (7 - seed * .3) + seed)
            ring = abs(math.sin(math.hypot(nx - .58, ny - .42) * (15 + seed)))
            stripe = 1 if ((x + y * (seed % 3 + 1)) // (52 + seed * 2)) % 2 == 0 else 0
            t = max(0, min(1, .09 + .28 * wave + .12 * stripe - .09 * ny))
            color = blend(dark, accent, t)
            cx = .22 + .11 * seed
            cy = .2 + .07 * seed
            orb = max(0, 1 - math.hypot(nx - (cx % .8 + .1), ny - (cy % .7 + .12)) * 3.1)
            if orb > 0:
                color = blend(color, highlight, orb * .78)
            if .32 < nx < .67 and .18 < ny < .82 and ring > .82:
                color = blend(color, accent, .55)
            grain = ((x * 17 + y * 29 + seed * 101) % 23) - 11
            idx = (y * width + x) * 3
            buf[idx : idx + 3] = bytes(max(0, min(255, c + grain)) for c in color)
    png(path, width, height, bytes(buf))


def make_favicon(path: Path):
    width = height = 64
    buf = bytearray(width * height * 3)
    for y in range(height):
        for x in range(width):
            d1 = abs(x - width // 2)
            d2 = abs(y - height // 2)
            on = d1 < 5 or d2 < 5 or abs(d1 - d2) < 3
            color = (216, 255, 79) if on else (11, 16, 32)
            idx = (y * width + x) * 3
            buf[idx : idx + 3] = bytes(color)
    png(path, width, height, bytes(buf))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (dark, accent, highlight, seed) in COVERS.items():
        make_cover(OUT / name, dark, accent, highlight, seed)
    make_favicon(OUT / "favicon.png")
    print(f"Generated {len(COVERS)} covers and a favicon in {OUT}")


if __name__ == "__main__":
    main()
